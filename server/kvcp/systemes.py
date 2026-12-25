"""Systèmes kstore gérés par l'appliance : ajout (adresse + jeton d'API de rôle « vsphere », empreinte TLS épinglée
après confirmation), état, retrait. Les jetons sont chiffrés au repos (crypto.py)."""
from __future__ import annotations

import ipaddress
import json
import re
import secrets
import socket
import time

from . import crypto, store, tlspin
from .kstore import ErreurKstore, Kstore

HOTE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$')


class ErreurSysteme(Exception):
    def __init__(self, statut: int, detail: str, donnees: dict | None = None):
        super().__init__(detail)
        self.statut, self.detail, self.donnees = statut, detail, donnees or {}


def valider_adresse(adresse: str, port: int) -> tuple[str, int]:
    """Une adresse (IP ou nom DNS), ou plusieurs séparées par des virgules (adresses de management des nœuds d'un
    cluster HA, quand l'adresse du cluster n'est pas joignable depuis l'appliance) : 4 au plus."""
    out = []
    for a in (adresse or '').split(','):
        a = a.strip()
        if not a:
            continue
        try:
            a = str(ipaddress.ip_address(a))
        except ValueError:
            if not HOTE.fullmatch(a):
                raise ErreurSysteme(400, 'adresse : IP ou nom DNS attendu') from None
        if a not in out:
            out.append(a)
    if not 1 <= len(out) <= 4:
        raise ErreurSysteme(400, 'adresse : IP ou nom DNS attendu (4 adresses au plus, séparées par des virgules)')
    if not 1 <= int(port) <= 65535:
        raise ErreurSysteme(400, 'port invalide')
    return ','.join(out), int(port)


JETON = re.compile(r'[A-Za-z0-9_.-]{20,200}')
KSTORE_MINIMUM = (1, 7, 2)                      # API /api/v1/vsphere et jeton de rôle « vsphere »


def _version(v: str) -> tuple[int, int, int] | None:
    m = re.match(r'\s*v?(\d+)\.(\d+)(?:\.(\d+))?', str(v or ''))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None


def controler_version(k: Kstore, adresse: str) -> str | None:
    """Version lue sur /api/health (publique) avant tout appel à l'API vSphere : un kstore antérieur à 1.7.2 n'a pas
    cette API (404) ; il est refusé avec un message qui dit quoi faire. Santé illisible : None (l'appel à l'API
    vSphere qui suit donne alors l'erreur)."""
    try:
        v = (k.sante() or {}).get('version')
    except (ErreurKstore, ValueError):
        return None
    t = _version(v)
    if t and t < KSTORE_MINIMUM:
        mini = '.'.join(map(str, KSTORE_MINIMUM))
        raise ErreurSysteme(400, f'kstore {v} trop ancien ({adresse}) : le plugin exige kstore {mini} ou suivante. '
                                 'Mettre à jour kstore (page Mises à jour) puis réessayer.',
                            {'code': 'kstore.version', 'version': str(v), 'minimum': mini, 'adresse': adresse})
    return str(v) if v else None


def erreur_api(e: ErreurKstore, adresse: str, version: str | None) -> ErreurSysteme:
    """Réponse d'erreur de l'API vSphere de kstore → message qui distingue jeton refusé (401 / 403) et API absente
    (404)."""
    if e.statut in (401, 403):
        return ErreurSysteme(400, f'kstore ({adresse}) refuse le jeton ({e.statut} : {e.detail}) : vérifier qu\'il '
                                  's\'agit d\'un jeton d\'API de rôle vsphere, valide, créé sur ce nœud.',
                             {'code': 'kstore.jeton', 'statut': e.statut, 'adresse': adresse})
    if e.statut == 404:
        return ErreurSysteme(502, f'kstore {version or "?"} ({adresse}) n\'a pas l\'API vSphere (/api/v1/vsphere : '
                                  '404) : le plugin exige kstore 1.7.2 ou suivante.',
                             {'code': 'kstore.api_absente', 'version': version or '?', 'adresse': adresse})
    return ErreurSysteme(502, f'kstore ({adresse}) : erreur {e.statut} : {e.detail}',
                         {'code': 'kstore.erreur', 'statut': e.statut, 'adresse': adresse})


EXEMPLE_HA = ('adresses : 192.0.2.11,192.0.2.12 ; jetons : jeton-01a,jeton-01b (un jeton créé sur chaque nœud, '
              'séparés par une virgule, dans le même ordre que les adresses)')


def valider_jetons(jeton: str, adresse: str) -> str:
    """Un jeton par adresse : une adresse → un jeton ; cluster HA (n adresses) → n jetons, dans l'ordre des adresses
    (les jetons kstore sont propres à chaque nœud : un même jeton serait refusé par l'autre nœud)."""
    jetons = [j.strip() for j in (jeton or '').split(',') if j.strip()]
    n = len(adresse.split(','))
    if not jetons or not all(JETON.fullmatch(j) for j in jetons):
        raise ErreurSysteme(400, 'jeton d\'API kstore invalide', {'code': 'kstore.jeton_invalide'})
    if len(jetons) != n:
        raise ErreurSysteme(400, f'{n} adresse(s) et {len(jetons)} jeton(s) : il faut un jeton par adresse. Cluster HA : '
                                 f'les adresses de management des deux nœuds et un jeton par nœud, ex. {EXEMPLE_HA}',
                            {'code': 'kstore.jetons_nombre', 'adresses': n, 'jetons': len(jetons)})
    return ','.join(jetons)


def sonder(adresse: str, port: int = 443) -> dict:
    """Première étape de l'ajout : certificat présenté par chaque adresse (à faire confirmer par l'utilisateur)."""
    adresse, port = valider_adresse(adresse, port)
    certs = []
    for a in adresse.split(','):
        try:
            emp, pem = tlspin.lire_certificat(a, port)
        except (OSError, socket.timeout) as e:
            raise ErreurSysteme(502, f'{a}:{port} injoignable : {e}') from None
        certs.append({'adresse': a, 'empreinte': emp, 'certificat': pem, 'sujet': tlspin.decrire(pem)})
    c0 = certs[0]
    return {'adresse': adresse, 'port': port, 'empreinte': ','.join(dict.fromkeys(c['empreinte'] for c in certs)),
            'certificat': c0['certificat'], 'sujet': c0['sujet'], 'certificats': certs}


def ajouter(adresse: str, port: int, jeton: str, empreinte: str, acteur: str, empreintes_autres: list[str] = (),
            vm: str | None = None) -> dict:
    adresse, port = valider_adresse(adresse, port)
    jeton = valider_jetons(jeton, adresse)
    try:
        emp = ','.join(dict.fromkeys(tlspin.normaliser(e) for x in [empreinte, *empreintes_autres]
                                     for e in (x or '').split(',') if e.strip()))
    except ValueError as e:
        raise ErreurSysteme(400, str(e)) from None
    if store.q('SELECT id FROM systeme WHERE adresse=? AND port=?', (adresse, port)):
        raise ErreurSysteme(409, f'{adresse}:{port} est déjà enregistré')
    a, version = adresse, None
    try:
        for a in adresse.split(','):            # chaque nœud contrôlé avec son propre jeton
            k = Kstore(a, port, emp, valider_un(jeton, adresse, a), acteur)
            version = controler_version(k, a)
            cap = k.capacites()
            sy = k.systeme()
            if ',' not in adresse and (sy.get('ha') or {}).get('cluster'):
                raise ErreurSysteme(400, f'{a} est un nœud du cluster HA {sy["ha"]["cluster"]} : ajouter le cluster par '
                                         'les adresses de management de ses deux nœuds, avec un jeton par nœud (un '
                                         'jeton kstore ne vaut que sur son nœud ; après une bascule, l\'autre nœud le '
                                         f'refuserait), ex. {EXEMPLE_HA}',
                                    {'code': 'kstore.noeud_ha', 'adresse': a, 'cluster': sy['ha']['cluster']})
        if ',' in adresse:
            sy = next((Kstore(a, port, emp, valider_un(jeton, adresse, a)).systeme() for a in adresse.split(',')
                       if _role(a, port, emp, valider_un(jeton, adresse, a)) == 'actif'), sy)
    except ErreurKstore as e:
        raise erreur_api(e, a, version) from None
    except tlspin.EmpreinteInattendue as e:
        raise ErreurSysteme(409, f'certificat présenté différent de celui confirmé ({e.vue})') from None
    except OSError as e:
        raise ErreurSysteme(502, f'{adresse}:{port} injoignable : {e}') from None
    sid = secrets.token_hex(6)
    nom = (sy.get('ha') or {}).get('cluster') or cap.get('hostname') or adresse
    store.x('INSERT INTO systeme(id, nom, adresse, port, empreinte, jeton, ajoute_par, ajoute_le, version, vu_le, '
            'etat, vm) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (sid, nom, adresse, port, emp, crypto.chiffrer(jeton, f'systeme:{sid}'), acteur, time.time(),
             cap.get('kstore'), time.time(), json.dumps({'capacites': cap, 'systeme': sy}), vm))
    store.audit(acteur, 'systeme.ajout', f'{adresse}:{port}', 'ok', {'empreinte': emp, 'nom': nom})
    return publier(store.q('SELECT * FROM systeme WHERE id=?', (sid,))[0])


def valider_un(jetons: str, adresses: str, adresse: str) -> str:
    """Jeton d'une adresse parmi des jetons alignés sur les adresses (ou le jeton unique)."""
    j = jetons.split(',')
    return j[adresses.split(',').index(adresse)] if len(j) > 1 else j[0]


def _role(adresse: str, port: int, emp: str, jeton: str) -> str | None:
    try:
        return (Kstore(adresse, port, emp, jeton, timeout=6).systeme().get('ha') or {}).get('role')
    except (ErreurKstore, OSError):
        return None


def publier(r: dict) -> dict:
    """Vue publique d'un système (jamais le jeton)."""
    etat = json.loads(r['etat']) if r.get('etat') else {}
    return {'id': r['id'], 'nom': r['nom'], 'adresse': r['adresse'], 'port': r['port'],
            'empreinte': r['empreinte'], 'version': r['version'], 'ajoute_par': r['ajoute_par'],
            'ajoute_le': r['ajoute_le'], 'vu_le': r['vu_le'], 'vm': r.get('vm'),
            'capacites': etat.get('capacites'), 'systeme': etat.get('systeme'), 'erreur': etat.get('erreur')}


def lister() -> list[dict]:
    return [publier(r) for r in store.q('SELECT * FROM systeme ORDER BY nom')]


def lire(sid: str) -> dict:
    r = store.q('SELECT * FROM systeme WHERE id=?', (sid,))
    if not r:
        raise ErreurSysteme(404, 'système kstore inconnu')
    return r[0]


_actif: dict[str, tuple[str, float]] = {}      # système → (adresse du nœud actif, relevé le)


def _noeud_actif(sid: str, r: dict, jeton: str) -> str | None:
    """Cluster HA enregistré par les adresses de ses nœuds : adresse du nœud actif (mémorisée 30 s)."""
    a, t = _actif.get(sid, (None, 0))
    if a and time.time() - t < 30:
        return a
    for x in r['adresse'].split(','):
        if _role(x, r['port'], r['empreinte'], valider_un(jeton, r['adresse'], x)) == 'actif':
            _actif[sid] = (x, time.time())
            return x
    return None


def client(sid: str, acteur: str = '') -> Kstore:
    r = lire(sid)
    jeton = crypto.dechiffrer(r['jeton'], f'systeme:{sid}')
    k = Kstore(r['adresse'], r['port'], r['empreinte'], jeton, acteur)
    if ',' in r['adresse']:
        a = _noeud_actif(sid, r, jeton)
        if a:
            k.ordonner(a)
    return k


def rafraichir(sid: str, acteur: str = '') -> dict:
    r = lire(sid)
    k = client(sid, acteur)
    try:
        etat = {'capacites': k.capacites(), 'systeme': k.systeme()}
        store.x('UPDATE systeme SET etat=?, vu_le=?, version=? WHERE id=?',
                (json.dumps(etat), time.time(), etat['capacites'].get('kstore'), sid))
    except (ErreurKstore, OSError, tlspin.EmpreinteInattendue) as e:
        ancien = json.loads(r['etat']) if r.get('etat') else {}
        ancien['erreur'] = str(e)
        store.x('UPDATE systeme SET etat=? WHERE id=?', (json.dumps(ancien), sid))
    return publier(lire(sid))


def changer_jeton(sid: str, jeton: str, acteur: str) -> dict:
    jeton = valider_jetons(jeton, lire(sid)['adresse'])
    store.x('UPDATE systeme SET jeton=? WHERE id=?', (crypto.chiffrer(jeton, f'systeme:{sid}'), sid))
    store.audit(acteur, 'systeme.jeton', sid)
    return rafraichir(sid, acteur)


def retirer(sid: str, acteur: str) -> None:
    r = lire(sid)
    store.x('DELETE FROM systeme WHERE id=?', (sid,))
    # politiques de snapshots et historique de capacité du système : retirés avec lui (snapshots gardés sur kstore)
    for p in store.q('SELECT id FROM politique WHERE systeme=?', (sid,)):
        store.x('DELETE FROM execution WHERE politique=?', (p['id'],))
    store.x('DELETE FROM politique WHERE systeme=?', (sid,))
    store.x('DELETE FROM snap_auto WHERE systeme=?', (sid,))
    store.x('DELETE FROM capacite WHERE systeme=?', (sid,))
    store.audit(acteur, 'systeme.retrait', f'{r["adresse"]}:{r["port"]}')
