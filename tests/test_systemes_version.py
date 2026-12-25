"""Ajout d'un système kstore : version lue sur /api/health avant l'API vSphere (kstore < 1.7.2 refusé avec un message
clair), jeton refusé (401 / 403) distingué de l'API absente (404)."""
import pytest

from kvcp import systemes
from kvcp.kstore import ErreurKstore

EMP = 'AB' * 32
JETON = 'kst_' + 'x' * 30


def faux_kstore(version, erreur_api=None, sante_erreur=None):
    class K:
        appels = []

        def __init__(self, adresse, port, empreinte, jeton=None, acteur='', timeout=30):
            self.adresse = adresse

        def sante(self):
            K.appels.append('sante')
            if sante_erreur:
                raise sante_erreur
            return {'status': 'ok', 'version': version}

        def capacites(self):
            K.appels.append('capacites')
            if erreur_api:
                raise erreur_api
            return {'kstore': version, 'hostname': 'kstore-exemple'}

        def systeme(self):
            return {'ha': None}
    return K


def _ajouter(monkeypatch, K):
    monkeypatch.setattr(systemes, 'Kstore', K)
    return systemes.ajouter('198.51.100.10', 443, JETON, EMP, 'test@vsphere.local')


def test_kstore_trop_ancien(monkeypatch):
    K = faux_kstore('1.6.2', erreur_api=ErreurKstore(404, 'Not Found'))
    with pytest.raises(systemes.ErreurSysteme) as e:
        _ajouter(monkeypatch, K)
    assert e.value.donnees['code'] == 'kstore.version' and e.value.donnees['version'] == '1.6.2'
    assert e.value.statut == 400
    assert 'kstore 1.6.2 trop ancien' in e.value.detail and '1.7.2 ou suivante' in e.value.detail
    assert 'Mettre à jour kstore (page Mises à jour) puis réessayer' in e.value.detail
    assert K.appels == ['sante']                       # l'API vSphere n'est pas appelée


@pytest.mark.parametrize('statut', [401, 403])
def test_jeton_refuse(monkeypatch, statut):
    K = faux_kstore('1.7.2', erreur_api=ErreurKstore(statut, 'jeton invalide'))
    with pytest.raises(systemes.ErreurSysteme) as e:
        _ajouter(monkeypatch, K)
    assert e.value.donnees['code'] == 'kstore.jeton' and e.value.donnees['statut'] == statut
    assert e.value.statut == 400 and 'rôle vsphere' in e.value.detail and '404' not in e.value.detail


def test_api_vsphere_absente(monkeypatch):
    K = faux_kstore('1.7.3', erreur_api=ErreurKstore(404, 'Not Found'))
    with pytest.raises(systemes.ErreurSysteme) as e:
        _ajouter(monkeypatch, K)
    assert e.value.donnees['code'] == 'kstore.api_absente' and e.value.donnees['version'] == '1.7.3'
    assert e.value.statut == 502 and '404' in e.value.detail


def test_version_suffisante_et_sante_illisible(monkeypatch):
    for v in ('1.7.2', '1.8.0', '2.0.0-rc1'):
        K = faux_kstore(v)
        r = _ajouter(monkeypatch, K)
        assert r['version'] == v and K.appels == ['sante', 'capacites']
        systemes.retirer(r['id'], 'test')
    K = faux_kstore(None, erreur_api=ErreurKstore(404, 'Not Found'), sante_erreur=ErreurKstore(404, 'Not Found'))
    with pytest.raises(systemes.ErreurSysteme) as e:
        _ajouter(monkeypatch, K)
    assert e.value.donnees['code'] == 'kstore.api_absente' and e.value.donnees['version'] == '?'


def test_comparaison_versions():
    assert systemes._version('1.6.2') == (1, 6, 2) and systemes._version('v1.7') == (1, 7, 0)
    assert systemes._version('1.10.0') > systemes._version('1.7.2') and systemes._version('dev') is None


def test_nombre_de_jetons_cluster_ha():
    a, b = 'kst_' + 'a' * 30, 'kst_' + 'b' * 30
    assert systemes.valider_jetons(a, '198.51.100.10') == a
    assert systemes.valider_jetons(f'{a}, {b}', '198.51.100.10,198.51.100.11') == f'{a},{b}'
    for jetons, adresses, n, j in ((a, '198.51.100.10,198.51.100.11', 2, 1),
                                   (f'{a},{b}', '198.51.100.10', 1, 2),
                                   (f'{a},{b},{a}', '198.51.100.10,198.51.100.11', 2, 3)):
        with pytest.raises(systemes.ErreurSysteme) as e:
            systemes.valider_jetons(jetons, adresses)
        assert e.value.donnees == {'code': 'kstore.jetons_nombre', 'adresses': n, 'jetons': j}
        assert f'{n} adresse(s) et {j} jeton(s)' in e.value.detail
        assert '192.0.2.11,192.0.2.12' in e.value.detail and 'jeton-01a,jeton-01b' in e.value.detail
        assert 'même ordre que les adresses' in e.value.detail


def test_noeud_ha_seul_message_avec_exemple(monkeypatch):
    K = faux_kstore('1.7.2')
    K.systeme = lambda self: {'ha': {'cluster': 'kha', 'role': 'actif'}}
    with pytest.raises(systemes.ErreurSysteme) as e:
        _ajouter(monkeypatch, K)
    assert e.value.donnees['code'] == 'kstore.noeud_ha' and e.value.donnees['cluster'] == 'kha'
    assert '192.0.2.11,192.0.2.12' in e.value.detail and 'jeton-01a,jeton-01b' in e.value.detail
