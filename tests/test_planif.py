"""Politiques de snapshots planifiés (calendrier, rétention, exécution) et historique de capacité."""
import datetime as dt
import time
from zoneinfo import ZoneInfo

import pytest

from kvcp import crypto, planif, store

Z = ZoneInfo('Europe/Paris')


def _ts(*a):
    return dt.datetime(*a, tzinfo=Z).timestamp()


def _p(**kw):
    return planif.valider({'frequence': 'quotidien', 'heure': '01:30', 'retention': 3, **kw})


def test_valider_refus():
    for mauvais in ({'frequence': 'mensuel'}, {'heure': '25:00'}, {'retention': 0}, {'retention': 9999},
                    {'jour': 7}, {'intervalle': 5}, {'fuseau': 'Mars/Olympus'}):
        with pytest.raises(planif.ErreurPolitique):
            _p(**mauvais)


def test_prochaine_quotidien():
    p = _p()
    assert planif.prochaine(p, _ts(2026, 12, 25, 0, 0)) == _ts(2026, 12, 25, 1, 30)
    assert planif.prochaine(p, _ts(2026, 12, 25, 1, 30)) == _ts(2026, 12, 26, 1, 30)   # strictement après


def test_prochaine_hebdomadaire():
    p = _p(frequence='hebdomadaire', jour=0, heure='22:00')        # lundi
    assert dt.datetime.fromtimestamp(planif.prochaine(p, _ts(2026, 12, 25, 12, 0)), Z) == \
        dt.datetime(2026, 12, 28, 22, 0, tzinfo=Z)


def test_prochaine_horaire_aligne_sur_minuit():
    p = _p(frequence='horaire', intervalle=4, heure='00:15')
    assert planif.prochaine(p, _ts(2026, 12, 25, 5, 0)) == _ts(2026, 12, 25, 8, 15)
    assert planif.prochaine(p, _ts(2026, 12, 25, 23, 0)) == _ts(2026, 12, 26, 0, 15)


def test_prochaine_changement_heure():
    p = _p(heure='02:30')                    # 29 mars 2026 : 2 h 30 n'existe pas à Paris
    t = planif.prochaine(p, _ts(2026, 3, 28, 12, 0))
    assert _ts(2026, 3, 29, 0, 0) < t < _ts(2026, 3, 29, 4, 0)


def test_retention():
    auto = [{'nom': f's{i}', 'cree_le': i} for i in range(6)]
    supprimer, oublier = planif.a_supprimer(auto, {'s0', 's1', 's2', 's4', 's5'}, 3)
    assert supprimer == ['s1', 's0'] and oublier == ['s3']
    assert planif.a_supprimer(auto[:2], {'s0', 's1'}, 3) == ([], [])


class FauxKstore:
    def __init__(self):
        self.snaps, self.n, self.supprimes = [{'nom': 'GMT-manuel'}], 0, []

    def prendre_snapshot(self, ds):
        self.n += 1
        nom = f'GMT-2026.12.25-0{self.n}.00.00'
        self.snaps.append({'nom': nom})
        return {'nom': nom}

    def snapshots(self, ds):
        return list(self.snaps)

    def supprimer_snapshot(self, ds, nom):
        self.supprimes.append(nom)
        self.snaps = [s for s in self.snaps if s['nom'] != nom]

    def systeme(self):
        return {'capacite': {'total_octets': 100, 'utilise_octets': 40},
                'supports': [{'nom': 'vsphere', 'total_octets': 50, 'libre_octets': 5, 'fin_total_octets': 45,
                              'fin_libre_octets': 30}]}

    def datastores(self):
        return {'datastores': [{'nom': 'ds1', 'taille_octets': 20, 'utilise_octets': 7}]}


def _systeme(sid='s1'):
    store.x('DELETE FROM systeme WHERE id=?', (sid,))
    store.x('INSERT INTO systeme(id, nom, adresse, port, empreinte, jeton) VALUES(?,?,?,?,?,?)',
            (sid, 'k1', f'192.0.2.{sum(map(ord, sid)) % 250}', 443, 'AA', crypto.chiffrer('j', f'systeme:{sid}')))


def test_execution_et_retention_ne_touche_pas_aux_snapshots_manuels():
    _systeme()
    p = planif.enregistrer('s1', 'ds1', 'kstore-ds1', {'frequence': 'quotidien', 'heure': '01:00', 'retention': 2},
                           'test')
    assert p['prochaine'] > time.time()
    k = FauxKstore()
    for _ in range(4):
        e = planif.executer(p, k)
        assert e['etat'] == 'termine'
    assert k.supprimes == ['GMT-2026.12.25-01.00.00', 'GMT-2026.12.25-02.00.00']
    assert {s['nom'] for s in k.snaps} == {'GMT-manuel', 'GMT-2026.12.25-03.00.00', 'GMT-2026.12.25-04.00.00'}
    ex = planif.executions(p['id'])
    assert len(ex) == 4 and ex[0]['supprimes'] == ['GMT-2026.12.25-02.00.00']
    assert planif.snapshots_auto('s1', 'ds1') == {'GMT-2026.12.25-03.00.00', 'GMT-2026.12.25-04.00.00'}


def test_execution_en_echec_historisee():
    _systeme('s2')
    p = planif.enregistrer('s2', 'ds2', 'x', {'frequence': 'quotidien', 'heure': '01:00', 'retention': 2}, 'test')

    class Panne(FauxKstore):
        def prendre_snapshot(self, ds):
            raise OSError('kstore injoignable')
    e = planif.executer(p, Panne())
    assert e['etat'] == 'echec' and 'injoignable' in e['erreur']


def test_tour_politiques_avance_l_echeance(monkeypatch):
    _systeme('s3')
    p = planif.enregistrer('s3', 'ds3', 'x', {'frequence': 'quotidien', 'heure': '01:00', 'retention': 2}, 'test')
    store.x('UPDATE politique SET prochaine=? WHERE id=?', (time.time() - 10, p['id']))
    vus = []
    monkeypatch.setattr(planif, 'executer', lambda pol, client=None: vus.append(pol['id']))
    planif.tour_politiques()
    assert p['id'] in vus
    assert planif.politique('s3', 'ds3')['prochaine'] > time.time()


def test_capacite_releve_historique_et_purge(monkeypatch):
    _systeme('s4')
    monkeypatch.setattr(planif.systemes, 'lister', lambda: [{'id': 's4'}])
    t0 = time.time() - 3 * 86400
    n = planif.relever(t0, {'s4': FauxKstore()})
    assert n == 4        # système, support (fin), support, datastore
    planif.relever(time.time(), {'s4': FauxKstore()})
    h = planif.historique('s4', 'support', 'vsphere (fin)', 0)
    assert [x['utilise'] for x in h] == [15, 15] and h[0]['total'] == 45
    assert {(s['type'], s['cle']) for s in planif.series('s4')} >= {('datastore', 'ds1'), ('systeme', '')}
    planif.regler_capacite({planif.CAPA_RETENTION: 1}, 'test')
    planif.relever(time.time(), {'s4': FauxKstore()})
    assert len(planif.historique('s4', 'datastore', 'ds1', 0)) == 2      # le relevé d'il y a 3 jours est purgé
    with pytest.raises(planif.ErreurPolitique):
        planif.regler_capacite({planif.CAPA_INTERVALLE: 1}, 'test')


def test_historique_reduit():
    _systeme('s5')
    for i in range(1000):
        store.x('INSERT INTO capacite(t, systeme, type, cle, total, utilise) VALUES(?,?,?,?,?,?)',
                (i, 's5', 'datastore', 'd', 100, i))
    h = planif.historique('s5', 'datastore', 'd', 0, points=100)
    assert len(h) == 100 and h[-1]['t'] == 999


def test_suppression_du_datastore_retire_sa_politique(monkeypatch):
    from types import SimpleNamespace as N
    from kvcp import provision
    _systeme('s9')
    planif.enregistrer('s9', 'ds9', 'kstore-ds9', {'frequence': 'quotidien', 'heure': '01:00', 'retention': 2}, 't')
    kd = {'systeme': 's9', 'nom': 'ds9', 'protocole': 'nfs', 'volume': 'vs-ds9'}
    k = N(supprimer=lambda n: 'op', attendre=lambda o, log: None)
    monkeypatch.setattr(provision, 'trouver', lambda si, g, ds, a: (None, kd))
    monkeypatch.setattr(provision.systemes, 'client', lambda s, a: k)
    monkeypatch.setattr(provision.vcops, 'vms_sur', lambda ds: [])
    monkeypatch.setattr(provision.vcops, 'demonter', lambda h, ds: None)
    journal = []
    op = N(etape=lambda *a: None, log=journal.append)
    ds = N(name='kstore-ds9', host=[N(key=N(name='esx1'))])
    provision.supprimer(op, None, 'g', ds, 'kstore-ds9', 't')
    assert planif.politique('s9', 'ds9') is None
    assert any('politique' in j for j in journal)
