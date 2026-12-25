"""Fichiers de configuration kstore générés par l'assistant de déploiement, validés par le modèle de kstore lui-même
(kstore/configfile.py) quand le dépôt kstore est disponible (KSTORE_SRC ou dépôt voisin)."""
import os
import sys

import pytest
import yaml

from kvcp import kcfg

SRC = os.environ.get('KSTORE_SRC') or next(
    (p for p in (os.path.join(os.path.dirname(__file__), '..', '..', d) for d in ('kstore-wt/feat-vcenter', 'kstore'))
     if os.path.isfile(os.path.join(p, 'kstore', 'configfile.py'))), None)
DISQUE = '/dev/disk/by-id/wwn-0x6000c29aabbccddeeff00112233445566'
PHRASE = 'phrase-de-passe-longue'


@pytest.fixture(scope='module')
def cf():
    if not SRC:
        pytest.skip('dépôt kstore introuvable (KSTORE_SRC)')
    sys.path.insert(0, SRC)
    from kstore import configfile
    return configfile


def _base():
    return kcfg.base('kstore-a', {'interface': 'ens33', 'adresse': '198.51.100.141/24', 'passerelle': '198.51.100.254',
                                  'dns': ['198.51.100.254']}, kcfg.hash_mot_de_passe('motdepasse-test-123'),
                     interfaces=[{'interface': 'ens192', 'adresse': '203.0.113.141/24'}])


def test_noeud_seul(cf):
    doc = _base()
    doc['storage'] = kcfg.stockage_simple(DISQUE, 100)
    assert doc['storage']['volume_groups'][0]['thin_pool']['size_gib'] == 90
    t = kcfg.totp_nouveau()
    c = cf.KstoreConfig.model_validate(yaml.safe_load(kcfg.finaliser(doc, {'admin_totp': t}, PHRASE)))
    assert cf.decrypt_secrets(c.secrets, PHRASE).admin_totp == t


def test_ha(cf):
    doc = _base()
    doc['storage'] = kcfg.services_seuls()
    doc['ha'] = kcfg.ha_creer('kvcp', 'kstore-a', 'kstore-b', 'kstore-b', '192.0.2.143', '198.51.100.143',
                              '203.0.113.144', 24, 'ens192', 'ens33', DISQUE, ['ens224'], '192.0.2.142/24')
    cf.KstoreConfig.model_validate(yaml.safe_load(kcfg.finaliser(doc, {'admin_totp': kcfg.totp_nouveau()}, PHRASE)))
    doc['ha'] = kcfg.ha_rejoindre('ens192', 'ens33', DISQUE, ['ens224'], '192.0.2.143/24')
    cf.KstoreConfig.model_validate(yaml.safe_load(
        kcfg.finaliser(doc, {'admin_totp': kcfg.totp_nouveau(), 'ha_jeton': 'a' * 40}, PHRASE)))


@pytest.mark.parametrize('nom', ['Kstore', '1kstore', 'kstore-trop-long-x', 'ks_a'])
def test_hostname_refuse(nom):
    with pytest.raises(kcfg.ErreurConfig):
        kcfg.base(nom, {'interface': 'ens33', 'adresse': '198.51.100.141/24'}, 'h')


def test_passerelle_hors_reseau():
    with pytest.raises(kcfg.ErreurConfig):
        kcfg.base('kstore-a', {'interface': 'ens33', 'adresse': '198.51.100.141/24', 'passerelle': '10.0.0.1'}, 'h')


def test_meme_noeud_refuse():
    with pytest.raises(kcfg.ErreurConfig):
        kcfg.ha_creer('kvcp', 'kstore-a', 'kstore-a', 'x', '192.0.2.143', '198.51.100.143', '203.0.113.144', 24,
                      'ens192', 'ens33', DISQUE, ['ens224'], '192.0.2.142/24')


def test_guestinfo_et_byid():
    assert kcfg.guestinfo('a: 1\n').startswith('base64:')
    assert kcfg.byid_vmdk('6000C29a-abbc-cdde-eff0-0112233445566'[:36]).startswith('/dev/disk/by-id/wwn-0x')


def test_groupe_sur_disque_replique():
    from kvcp import deploy
    d = deploy.etat_avec_groupe({'volume_groups': [], 'services': []}, 'vsphere', 50)
    g = d['volume_groups'][0]
    assert g == {'name': 'vsphere', 'pvs': ['/dev/drbd/by-res/kha/0'], 'thin_pool': {'name': 'tp0', 'size_gib': 45}}
    assert deploy.etat_avec_groupe(d, 'vsphere', 50) is None          # déjà présent : rien à refaire
    autre = {'volume_groups': [{'name': 'vg-cl', 'pvs': ['/dev/drbd/by-res/kha/0']}]}
    assert deploy.etat_avec_groupe(autre, 'vsphere', 50) is None      # disque répliqué déjà utilisé
