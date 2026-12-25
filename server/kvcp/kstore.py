"""Client de l'API vSphere d'un kstore (`/api/v1/vsphere`, jeton de rôle « vsphere »), TLS épinglé."""
from __future__ import annotations

import json
import time
import urllib.parse

from . import tlspin

API = '/api/v1/vsphere'


class ErreurKstore(Exception):
    def __init__(self, statut: int, detail: str):
        super().__init__(f'kstore {statut} : {detail}')
        self.statut, self.detail = statut, detail


class Kstore:
    """Client de l'API vSphere de kstore. `adresse` : une adresse, ou plusieurs séparées par des virgules (nœuds
    d'un cluster HA, nœud actif d'abord) : une adresse injoignable fait passer à la suivante. `jeton` : un jeton, ou un
    jeton par adresse séparés par des virgules dans le même ordre (les jetons kstore sont propres à chaque nœud)."""

    def __init__(self, adresse: str, port: int, empreinte: str, jeton: str | None = None, acteur: str = '',
                 timeout: float = 30):
        self.adresses = [a.strip() for a in adresse.split(',') if a.strip()]
        jetons = [j.strip() for j in (jeton or '').split(',') if j.strip()]
        if len(jetons) > 1 and len(jetons) != len(self.adresses):
            raise ValueError('un jeton par adresse attendu')
        self.jetons = {a: (jetons[i] if len(jetons) > 1 else (jetons[0] if jetons else None))
                       for i, a in enumerate(self.adresses)}
        self.adresse, self.port, self.empreinte = self.adresses[0], port, empreinte
        self.acteur, self.timeout = acteur, timeout

    @property
    def jeton(self) -> str | None:
        return self.jetons.get(self.adresse)

    def ordonner(self, premiere: str) -> None:
        """Essayer d'abord `premiere` (nœud actif)."""
        if premiere in self.adresses:
            self.adresse = premiere

    def requete(self, methode: str, chemin: str, corps=None, entetes: dict | None = None) -> tuple[int, dict, dict]:
        derniere = None
        for a in [self.adresse] + [x for x in self.adresses if x != self.adresse]:
            try:
                r = self._requete(a, methode, chemin, corps, entetes)
                self.adresse = a
                return r
            except (ConnectionError, TimeoutError, OSError) as e:
                if isinstance(e, tlspin.EmpreinteInattendue):
                    raise
                derniere = e
        raise derniere

    def _requete(self, adresse: str, methode: str, chemin: str, corps=None,
                 entetes: dict | None = None) -> tuple[int, dict, dict]:
        c = tlspin.ConnexionEpinglee(adresse, self.port, self.empreinte, timeout=self.timeout)
        h = {'Accept': 'application/json', 'User-Agent': 'kstore-vcenter'}
        if self.jetons.get(adresse):
            h['Authorization'] = 'Bearer ' + self.jetons[adresse]
        if self.acteur:
            h['X-Kstore-Acteur'] = self.acteur[:128]
        data = None
        if corps is not None:
            data = json.dumps(corps).encode()
            h['Content-Type'] = 'application/json'
        h.update(entetes or {})
        try:
            c.request(methode, chemin, body=data, headers=h)
            r = c.getresponse()
            brut = r.read()
            try:
                j = json.loads(brut) if brut else {}
            except ValueError:
                j = {'detail': brut.decode(errors='replace')[:500]}
            return r.status, j, dict(r.getheaders())
        finally:
            c.close()

    def _ok(self, methode: str, chemin: str, corps=None, entetes=None) -> dict:
        st, j, _ = self.requete(methode, chemin, corps, entetes)
        if st >= 400:
            d = j.get('detail') if isinstance(j, dict) else j
            if isinstance(d, list):
                d = '; '.join(str(x.get('msg', x)) if isinstance(x, dict) else str(x) for x in d)
            raise ErreurKstore(st, str(d or 'erreur'))
        return j

    # ------------------------------------------------------------------------------------------- lecture
    def sante(self) -> dict:
        return self._ok('GET', '/api/health')

    def capacites(self) -> dict:
        return self._ok('GET', API + '/capacites')

    def systeme(self) -> dict:
        return self._ok('GET', API + '/systeme')

    def datastores(self) -> dict:
        return self._ok('GET', API + '/datastores')

    def snapshots(self, nom: str) -> list[dict]:
        return self._ok('GET', f'{API}/datastores/{_q(nom)}/snapshots').get('snapshots', [])

    # ------------------------------------------------------------------------------------------- écriture
    def _ecrire(self, methode, chemin, corps, revision: str | None = None) -> dict:
        return self._ok(methode, chemin, corps, {'If-Match': revision} if revision else None)

    def creer(self, nom, protocole, taille_gio, support, fin=True, clients=None, initiateurs=None, revision=None):
        corps = {'nom': nom, 'protocole': protocole, 'taille_gio': int(taille_gio), 'support': support,
                 'fin': bool(fin)}
        if protocole == 'nfs':
            corps['clients'] = clients or []
        else:
            corps['initiateurs'] = initiateurs or []
        return self._ecrire('POST', API + '/datastores', corps, revision)

    def agrandir(self, nom, taille_gio, revision=None):
        return self._ecrire('POST', f'{API}/datastores/{_q(nom)}/agrandir', {'taille_gio': int(taille_gio)}, revision)

    def acces(self, nom, clients=None, initiateurs=None, revision=None):
        corps = {'clients': clients} if clients is not None else {'initiateurs': initiateurs}
        return self._ecrire('PUT', f'{API}/datastores/{_q(nom)}/acces', corps, revision)

    def supprimer(self, nom, revision=None):
        return self._ecrire('DELETE', f'{API}/datastores/{_q(nom)}', {'confirmer': nom}, revision)

    def prendre_snapshot(self, nom, snap: str | None = None):
        return self._ok('POST', f'{API}/datastores/{_q(nom)}/snapshots', {'nom': snap} if snap else {})

    def supprimer_snapshot(self, nom, snap):
        return self._ok('DELETE', f'{API}/datastores/{_q(nom)}/snapshots/{_q(snap)}')

    def restaurer_snapshot(self, nom, snap):
        return self._ok('POST', f'{API}/datastores/{_q(nom)}/snapshots/{_q(snap)}/restaurer', {'confirmer': nom})

    def job(self, jid: str) -> dict:
        return self._ok('GET', f'{API}/jobs/{_q(jid)}')

    def attendre(self, r: dict, journal=None, delai: float = 1800) -> dict:
        """Suit un job kstore (réponse 202 {"job"}) jusqu'à son terme ; renvoie le job, lève en cas d'échec."""
        jid = r.get('job')
        if not jid:
            return r
        fin = time.time() + delai
        vu = 0
        while time.time() < fin:
            j = self.job(jid)
            lignes = j.get('journal') or []
            if journal:
                for ligne in lignes[vu:]:
                    journal(ligne)
            vu = len(lignes)
            if j.get('etat') == 'termine':
                return j
            if j.get('etat') == 'echec':
                raise ErreurKstore(500, j.get('erreur') or 'job en échec')
            time.sleep(2)
        raise ErreurKstore(504, f'job {jid} : délai dépassé')


def _q(s: str) -> str:
    return urllib.parse.quote(s, safe='')
