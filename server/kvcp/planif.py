"""Tâches planifiées de l'appliance : politiques de snapshots par datastore et historique de capacité.

Un seul fil d'exécution (démarré avec le service) se réveille toutes les 30 s :
- politiques de snapshots : une politique due prend un snapshot kstore du datastore, puis supprime les snapshots
  créés par cette politique au-delà de la rétention (les snapshots pris à la main ou par kstore ne sont jamais
  touchés) ; chaque exécution est historisée (table « execution ») ;
- capacité : relevé périodique de chaque système kstore (capacité globale, supports et pool fin, datastores) dans la
  table « capacite », purge au-delà de la rétention.
Les tâches n'utilisent que les jetons d'API kstore enregistrés dans l'appliance : aucune session vCenter n'est
nécessaire (le datastore est désigné par son nom côté kstore)."""
from __future__ import annotations

import datetime as dt
import json
import re
import secrets
import threading
import time
import traceback
from zoneinfo import ZoneInfo, available_timezones

from . import store, systemes

ACTEUR = 'planificateur kstore-vcenter'
FREQUENCES = ('horaire', 'quotidien', 'hebdomadaire')
HEURE = re.compile(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
RETENTION_MAX = 512
CAPA_INTERVALLE = 'capacite.intervalle_min'     # réglages (table « reglage »)
CAPA_RETENTION = 'capacite.retention_jours'
CAPA_DEFAUT = {CAPA_INTERVALLE: 15, CAPA_RETENTION: 90}
CAPA_BORNES = {CAPA_INTERVALLE: (5, 1440), CAPA_RETENTION: (1, 1825)}
EXEC_GARDEES = 200                              # exécutions gardées par politique

_fil: threading.Thread | None = None
_arret = threading.Event()
_verrou = threading.Lock()


class ErreurPolitique(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


# ----------------------------------------------------------------------------------------------- calendrier
def valider(p: dict) -> dict:
    """Contrôle et normalise une politique saisie dans l'interface."""
    f = str(p.get('frequence', ''))
    if f not in FREQUENCES:
        raise ErreurPolitique('fréquence : horaire, quotidien ou hebdomadaire')
    h = str(p.get('heure') or '00:00')
    if not HEURE.fullmatch(h):
        raise ErreurPolitique('heure au format HH:MM')
    try:
        jour = int(p.get('jour') or 0)
        intervalle = int(p.get('intervalle') or 1)
        retention = int(p.get('retention') or 0)
    except (TypeError, ValueError):
        raise ErreurPolitique('jour, intervalle et rétention : nombres entiers') from None
    if not 0 <= jour <= 6:
        raise ErreurPolitique('jour de la semaine : 0 (lundi) à 6 (dimanche)')
    if intervalle not in (1, 2, 3, 4, 6, 8, 12):
        raise ErreurPolitique('intervalle horaire : 1, 2, 3, 4, 6, 8 ou 12 heures')
    if not 1 <= retention <= RETENTION_MAX:
        raise ErreurPolitique(f'rétention : 1 à {RETENTION_MAX} snapshots')
    fuseau = str(p.get('fuseau') or 'Europe/Paris')
    if fuseau not in available_timezones():
        raise ErreurPolitique('fuseau horaire inconnu')
    return {'frequence': f, 'heure': h, 'jour': jour, 'intervalle': intervalle, 'retention': retention,
            'fuseau': fuseau, 'actif': 1 if p.get('actif', True) else 0}


def prochaine(p: dict, apres: float) -> float:
    """Prochaine échéance strictement après « apres » (horodatage), dans le fuseau de la politique.

    horaire : toutes les « intervalle » heures, à la minute de « heure », heures alignées sur minuit (0 h, 4 h, 8 h…
    pour 4) ; quotidien : chaque jour à « heure » ; hebdomadaire : le « jour » (0 = lundi) à « heure »."""
    z = ZoneInfo(p.get('fuseau') or 'Europe/Paris')
    hh, mm = (int(x) for x in p['heure'].split(':'))
    t0 = dt.datetime.fromtimestamp(apres, z)
    if p['frequence'] == 'horaire':
        n = int(p.get('intervalle') or 1)
        c = t0.replace(minute=mm, second=0, microsecond=0)
        for _ in range(24 * 8 + 2):
            if c.timestamp() > apres and c.hour % n == 0:
                return c.timestamp()
            c = (c + dt.timedelta(hours=1)).replace(minute=mm)
        raise ErreurPolitique('échéance introuvable')
    jour = t0.date()
    for _ in range(16):
        c = dt.datetime(jour.year, jour.month, jour.day, hh, mm, tzinfo=z)
        if c.timestamp() > apres and (p['frequence'] == 'quotidien' or c.weekday() == int(p.get('jour') or 0)):
            return c.timestamp()
        jour += dt.timedelta(days=1)
    raise ErreurPolitique('échéance introuvable')


def a_supprimer(auto: list[dict], existants: set[str], retention: int) -> tuple[list[str], list[str]]:
    """Rétention : (snapshots à supprimer sur kstore, entrées à oublier car déjà disparues de kstore).

    auto = snapshots créés par la politique [{nom, cree_le}] ; seuls ceux encore présents sur kstore comptent dans
    la rétention ; les plus anciens au-delà de « retention » sont supprimés."""
    presents = sorted((a for a in auto if a['nom'] in existants), key=lambda a: a['cree_le'], reverse=True)
    oublier = [a['nom'] for a in auto if a['nom'] not in existants]
    return [a['nom'] for a in presents[retention:]], oublier


# ----------------------------------------------------------------------------------------------- politiques
def _publier(r: dict) -> dict:
    r = dict(r)
    r['actif'] = bool(r['actif'])
    return r


def politique(systeme: str, datastore: str) -> dict | None:
    r = store.q('SELECT * FROM politique WHERE systeme=? AND datastore=?', (systeme, datastore))
    return _publier(r[0]) if r else None


def lister() -> list[dict]:
    return [_publier(r) for r in store.q('SELECT * FROM politique ORDER BY datastore')]


def enregistrer(systeme: str, datastore: str, nom_vc: str, saisie: dict, acteur: str) -> dict:
    systemes.lire(systeme)
    v = valider(saisie)
    maintenant = time.time()
    v['prochaine'] = prochaine(v, maintenant) if v['actif'] else None
    ex = politique(systeme, datastore)
    if ex:
        store.x('UPDATE politique SET nom_vc=?, frequence=?, heure=?, jour=?, intervalle=?, retention=?, fuseau=?, '
                'actif=?, prochaine=?, modifie_par=?, modifie_le=? WHERE id=?',
                (nom_vc, v['frequence'], v['heure'], v['jour'], v['intervalle'], v['retention'], v['fuseau'],
                 v['actif'], v['prochaine'], acteur, maintenant, ex['id']))
        pid = ex['id']
    else:
        pid = secrets.token_hex(6)
        store.x('INSERT INTO politique(id, systeme, datastore, nom_vc, frequence, heure, jour, intervalle, retention, '
                'fuseau, actif, prochaine, modifie_par, modifie_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (pid, systeme, datastore, nom_vc, v['frequence'], v['heure'], v['jour'], v['intervalle'],
                 v['retention'], v['fuseau'], v['actif'], v['prochaine'], acteur, maintenant))
    store.audit(acteur, 'politique.enregistrer', f'{datastore}', 'ok', v)
    return politique(systeme, datastore)


def supprimer(systeme: str, datastore: str, acteur: str) -> None:
    p = politique(systeme, datastore)
    if not p:
        return
    store.x('DELETE FROM politique WHERE id=?', (p['id'],))
    store.x('DELETE FROM execution WHERE politique=?', (p['id'],))
    store.x('DELETE FROM snap_auto WHERE politique=?', (p['id'],))   # snapshots déjà pris : gardés sur kstore
    store.audit(acteur, 'politique.supprimer', datastore)


def executions(pid: str, n: int = 50) -> list[dict]:
    out = store.q('SELECT * FROM execution WHERE politique=? ORDER BY t DESC LIMIT ?', (pid, n))
    for e in out:
        e['supprimes'] = json.loads(e['supprimes'] or '[]')
    return out


def snapshots_auto(systeme: str, datastore: str) -> set[str]:
    return {r['nom'] for r in store.q('SELECT nom FROM snap_auto WHERE systeme=? AND datastore=?',
                                       (systeme, datastore))}


def executer(p: dict, client=None) -> dict:
    """Une exécution : snapshot puis rétention. Toujours historisée, même en échec."""
    eid = store.conn().execute('INSERT INTO execution(politique, t, etat) VALUES(?,?,?)',
                               (p['id'], time.time(), 'en_cours')).lastrowid
    supprimes, snap = [], None
    try:
        k = client or systemes.client(p['systeme'], ACTEUR)
        r = k.prendre_snapshot(p['datastore'])
        snap = r.get('nom')
        if not snap or snap == 'GMT-None':
            raise ErreurPolitique('kstore n\'a pas rendu le nom du snapshot créé')
        store.x('INSERT OR REPLACE INTO snap_auto(politique, systeme, datastore, nom, cree_le) VALUES(?,?,?,?,?)',
                (p['id'], p['systeme'], p['datastore'], snap, time.time()))
        auto = store.q('SELECT nom, cree_le FROM snap_auto WHERE politique=?', (p['id'],))
        existants = {s['nom'] for s in k.snapshots(p['datastore'])}
        trop, oublier = a_supprimer(auto, existants, int(p['retention']))
        for nom in trop:
            k.supprimer_snapshot(p['datastore'], nom)
            supprimes.append(nom)
        for nom in trop + oublier:
            store.x('DELETE FROM snap_auto WHERE politique=? AND nom=?', (p['id'], nom))
        store.x("UPDATE execution SET fin=?, etat='termine', snapshot=?, supprimes=? WHERE id=?",
                (time.time(), snap, json.dumps(supprimes), eid))
    except Exception as e:  # noqa: BLE001 — l'erreur est historisée telle quelle
        store.x("UPDATE execution SET fin=?, etat='echec', snapshot=?, supprimes=?, erreur=? WHERE id=?",
                (time.time(), snap, json.dumps(supprimes), str(getattr(e, 'detail', e))[:1000], eid))
    store.x('DELETE FROM execution WHERE politique=? AND id NOT IN (SELECT id FROM execution WHERE politique=? '
            'ORDER BY t DESC LIMIT ?)', (p['id'], p['id'], EXEC_GARDEES))
    return store.q('SELECT * FROM execution WHERE id=?', (eid,))[0]


def tour_politiques(maintenant: float | None = None) -> int:
    maintenant = maintenant or time.time()
    n = 0
    for p in store.q('SELECT * FROM politique WHERE actif=1 AND prochaine IS NOT NULL AND prochaine<=?',
                     (maintenant,)):
        # échéance suivante calculée avant l'exécution : un échec ne relance pas la politique en boucle
        store.x('UPDATE politique SET prochaine=? WHERE id=?', (prochaine(p, maintenant), p['id']))
        executer(p)
        n += 1
    return n


# ----------------------------------------------------------------------------------------------- capacité
def reglages_capacite() -> dict:
    return {k: int(store.reglage(k, d)) for k, d in CAPA_DEFAUT.items()}


def regler_capacite(saisie: dict, acteur: str) -> dict:
    for k, (mini, maxi) in CAPA_BORNES.items():
        if k in saisie:
            try:
                v = int(saisie[k])
            except (TypeError, ValueError):
                raise ErreurPolitique(f'{k} : nombre entier attendu') from None
            if not mini <= v <= maxi:
                raise ErreurPolitique(f'{k} : {mini} à {maxi}')
            store.regler(k, v)
    r = reglages_capacite()
    store.audit(acteur, 'capacite.reglages', '', 'ok', r)
    return r


def mesures(sysinfo: dict, datastores: list[dict]) -> list[tuple[str, str, int | None, int | None]]:
    """(type, clé, total, utilisé) d'un relevé : système, supports (pool fin s'il existe), datastores."""
    out = []
    c = sysinfo.get('capacite') or {}
    out.append(('systeme', '', c.get('total_octets'), c.get('utilise_octets')))
    for s in sysinfo.get('supports') or []:
        if s.get('fin_total_octets') is not None:
            out.append(('support', f"{s['nom']} (fin)", s['fin_total_octets'],
                        s['fin_total_octets'] - (s.get('fin_libre_octets') or 0)))
        if s.get('total_octets') is not None:
            out.append(('support', s['nom'], s['total_octets'], s['total_octets'] - (s.get('libre_octets') or 0)))
    for d in datastores:
        out.append(('datastore', d['nom'], d.get('taille_octets'), d.get('utilise_octets')))
    return out


def relever(maintenant: float | None = None, clients: dict | None = None) -> int:
    maintenant = maintenant or time.time()
    n = 0
    for s in systemes.lister():
        try:
            k = (clients or {}).get(s['id']) or systemes.client(s['id'], ACTEUR)
            lignes = mesures(k.systeme(), k.datastores().get('datastores') or [])
        except Exception:  # noqa: BLE001 — système injoignable : pas de point pour ce relevé
            continue
        for type_, cle, total, utilise in lignes:
            store.x('INSERT INTO capacite(t, systeme, type, cle, total, utilise) VALUES(?,?,?,?,?,?)',
                    (maintenant, s['id'], type_, cle, total, utilise))
            n += 1
    store.x('DELETE FROM capacite WHERE t<?', (maintenant - reglages_capacite()[CAPA_RETENTION] * 86400,))
    return n


def historique(systeme: str, type_: str, cle: str, depuis: float, points: int = 400) -> list[dict]:
    """Série (t, total, utilisé), réduite à « points » valeurs au plus (moyenne par tranche)."""
    r = store.q('SELECT t, total, utilise FROM capacite WHERE systeme=? AND type=? AND cle=? AND t>=? ORDER BY t',
                (systeme, type_, cle, depuis))
    if len(r) <= points:
        return r
    pas = len(r) / points
    out = []
    for i in range(points):
        tr = r[int(i * pas):int((i + 1) * pas)] or [r[-1]]
        out.append({'t': tr[-1]['t'], 'total': tr[-1]['total'],
                    'utilise': int(sum(x['utilise'] or 0 for x in tr) / len(tr))})
    return out


def series(systeme: str) -> list[dict]:
    return store.q('SELECT DISTINCT type, cle FROM capacite WHERE systeme=? ORDER BY type, cle', (systeme,))


# ----------------------------------------------------------------------------------------------- fil
def _boucle() -> None:
    dernier = 0.0
    while not _arret.wait(30):
        with _verrou:
            try:
                tour_politiques()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            try:
                if time.time() - dernier >= reglages_capacite()[CAPA_INTERVALLE] * 60:
                    dernier = time.time()
                    relever(dernier)
            except Exception:  # noqa: BLE001
                traceback.print_exc()


def demarrer() -> None:
    global _fil
    if _fil and _fil.is_alive():
        return
    # échéances passées pendant un arrêt du service : recalculées (pas de rattrapage en rafale)
    for p in store.q('SELECT * FROM politique WHERE actif=1'):
        if not p['prochaine'] or p['prochaine'] < time.time() - 300:
            store.x('UPDATE politique SET prochaine=? WHERE id=?', (prochaine(p, time.time()), p['id']))
    _arret.clear()
    _fil = threading.Thread(target=_boucle, name='planificateur', daemon=True)
    _fil.start()
