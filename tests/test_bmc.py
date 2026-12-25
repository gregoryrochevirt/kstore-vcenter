"""Serveurs physiques par BMC : client Redfish (dialectes iDRAC / iLO, licence, média virtuel, démarrage unique,
alimentation), emplacement de configuration de l'ISO, validation des paramètres, retour arrière."""
import json
import os
import subprocess

import pytest

from kvcp import bmc, config, physique, store


class FauxRedfish(bmc.Redfish):
    """BMC en mémoire : arbre Redfish minimal d'un iDRAC 9 (≥ 6.00 : média sous le système) ou d'un iLO 5."""

    def __init__(self, famille='idrac', licence=True, allume=False, media_sous_systeme=True):
        super().__init__('192.0.2.10', 443, 'AA:' * 31 + 'AA', 'root', 'x')
        self.journal = []
        self.famille = famille
        if famille == 'idrac':
            S, M = '/redfish/v1/Systems/System.Embedded.1', '/redfish/v1/Managers/iDRAC.Embedded.1'
            cd = (S if media_sous_systeme else M) + ('/VirtualMedia/1' if media_sous_systeme else '/VirtualMedia/CD')
        else:
            S, M = '/redfish/v1/Systems/1', '/redfish/v1/Managers/1'
            cd = M + '/VirtualMedia/2'
        self.S, self.M, self.CD = S, M, cd
        self.etat = {'power': 'On' if allume else 'Off', 'inserted': False, 'image': None,
                     'boot': {'BootSourceOverrideTarget': 'None', 'BootSourceOverrideEnabled': 'Disabled'}}
        self.licence = licence

    def requete(self, methode, chemin, corps=None):
        self.journal.append((methode, chemin, corps))
        S, M, CD, e = self.S, self.M, self.CD, self.etat
        idrac = self.famille == 'idrac'
        if methode == 'GET':
            arbre = {
                '/redfish/v1': {'Systems': {'@odata.id': '/redfish/v1/Systems'},
                                'Managers': {'@odata.id': '/redfish/v1/Managers'},
                                'Vendor': 'Dell' if idrac else 'HPE'},
                '/redfish/v1/Systems': {'Members': [{'@odata.id': S}]},
                '/redfish/v1/Managers': {'Members': [{'@odata.id': M}]},
                S: {'Manufacturer': 'Dell Inc.' if idrac else 'HPE', 'Model': 'PowerEdge R650' if idrac else
                    'ProLiant DL360 Gen10', 'SerialNumber': 'ABC123', 'PowerState': e['power'], 'Boot': e['boot'],
                    'Storage': {'@odata.id': S + '/Storage'}, 'EthernetInterfaces': {'@odata.id': S + '/Eth'},
                    'Actions': {'#ComputerSystem.Reset': {'target': S + '/Actions/ComputerSystem.Reset',
                                                          'ResetType@Redfish.AllowableValues':
                                                              ['On', 'ForceOff', 'ForceRestart', 'PushPowerButton']}},
                    **({'VirtualMedia': {'@odata.id': S + '/VirtualMedia'}} if CD.startswith(S) else {})},
                M: {'Model': '15G Monolithic' if idrac else 'iLO 5', 'FirmwareVersion': '7.00.00' if idrac else '2.90',
                    'VirtualMedia': {'@odata.id': M + '/VirtualMedia'},
                    **({} if idrac else {'Oem': {'Hpe': {'License': {
                        'LicenseString': 'iLO Advanced' if self.licence else 'iLO Standard'}}}})},
                S + '/VirtualMedia': {'Members': [{'@odata.id': S + '/VirtualMedia/1'}]},
                M + '/VirtualMedia': {'Members': [{'@odata.id': M + '/VirtualMedia/1'}, {'@odata.id': M + '/VirtualMedia/2'}]
                                      if not idrac else [{'@odata.id': M + '/VirtualMedia/CD'}]},
                M + '/VirtualMedia/1': {'MediaTypes': ['Floppy', 'USBStick']},
                CD: {'MediaTypes': ['CD', 'DVD'], 'Inserted': e['inserted'], 'Image': e['image'],
                     'Actions': {'#VirtualMedia.InsertMedia': {'target': CD + '/Actions/VirtualMedia.InsertMedia'},
                                 '#VirtualMedia.EjectMedia': {'target': CD + '/Actions/VirtualMedia.EjectMedia'}}},
                S + '/Storage': {'Members': [{'@odata.id': S + '/Storage/RAID.1'}]},
                S + '/Storage/RAID.1': {'Name': 'PERC H755', 'Drives': [{'@odata.id': S + '/Storage/D0'},
                                                                         {'@odata.id': S + '/Storage/D1'}]},
                S + '/Storage/D0': {'Id': 'D0', 'CapacityBytes': 240 << 30, 'Model': 'SSD 240',
                                    'Identifiers': [{'DurableNameFormat': 'NAA', 'DurableName': '5000C500AABBCC01'}]},
                S + '/Storage/D1': {'Id': 'D1', 'CapacityBytes': 1920 << 30, 'Model': 'SSD 1.92T',
                                    'Identifiers': [{'DurableNameFormat': 'NAA', 'DurableName': '5000C500AABBCC02'}]},
                S + '/Eth': {'Members': [{'@odata.id': S + f'/Eth/{i}'} for i in range(3)]},
                **{S + f'/Eth/{i}': {'Id': f'NIC.{i}', 'MACAddress': f'AA:BB:CC:00:00:0{i}'} for i in range(3)},
                '/redfish/v1/LicenseService/Licenses': {'Members': [{'@odata.id': '/redfish/v1/L/1'}]},
                '/redfish/v1/L/1': {'Id': 'FD00000011', 'Description': 'iDRAC9 15g Enterprise License' if self.licence
                                    else 'iDRAC9 15g Basic License'},
            }
            if chemin in arbre:
                return 200, arbre[chemin]
            return 404, {'error': {'message': 'introuvable'}}
        if methode == 'POST' and chemin == CD + '/Actions/VirtualMedia.InsertMedia':
            if not self.licence:
                mid = 'IDRAC.2.8.LIC501' if idrac else 'iLO.2.21.LicenseKeyRequired'
                return 400, {'error': {'@Message.ExtendedInfo': [{'MessageId': mid, 'Message': 'licence'}]}}
            if e['inserted']:
                return 500, {'error': {'@Message.ExtendedInfo': [{'MessageId': 'IDRAC.2.1.VRM0012', 'Message': 'déjà'}]}}
            e['inserted'], e['image'] = True, corps['Image']
            return 204, {}
        if methode == 'POST' and chemin == CD + '/Actions/VirtualMedia.EjectMedia':
            e['inserted'], e['image'] = False, None
            return 204, {}
        if methode == 'POST' and chemin == S + '/Actions/ComputerSystem.Reset':
            e['power'] = 'On'
            return 204, {}
        if methode == 'PATCH' and chemin == S:
            e['boot'].update(corps['Boot'])
            return 200, {}
        return 405, {}


@pytest.mark.parametrize('famille', ['idrac', 'ilo'])
def test_inventaire(famille):
    r = FauxRedfish(famille)
    i = bmc.inventaire(r)
    assert i['famille'] == famille
    assert i['media'] == r.CD                                   # le lecteur CD, pas la disquette
    assert i['licence']['ok'] is True
    assert [d['byid'] for d in i['disques']] == ['/dev/disk/by-id/wwn-0x5000c500aabbcc01',
                                                 '/dev/disk/by-id/wwn-0x5000c500aabbcc02']
    assert [c['mac'] for c in i['cartes']] == ['aa:bb:cc:00:00:00', 'aa:bb:cc:00:00:01', 'aa:bb:cc:00:00:02']


def test_disques_derriere_raid_et_sata():
    """Relevé réel iDRAC 7 / PERC H710P : NAA Redfish d'un SSD SATA membre d'un volume = adresse SAS du port."""
    r = FauxRedfish('idrac')
    orig = r.requete

    def req(m, c, corps=None):
        st, j = orig(m, c, corps)
        if c == r.S + '/Storage/D0':
            j = {**j, 'Protocol': 'SATA', 'Identifiers': [{'DurableNameFormat': 'NAA', 'DurableName': '4433221104000000'}]}
        if c == r.S + '/Storage/D1':
            j = {**j, 'Links': {'Volumes': [{'@odata.id': r.S + '/Storage/Volumes/Disk.Virtual.0:RAID.Integrated.1-1'}]}}
        return st, j
    r.requete = req
    d0, d1 = bmc.inventaire(r)['disques']
    assert d0['byid'] is None and d0['remarque'] == 'sata'
    assert d1['byid'] is None and d1['remarque'] == 'raid' and d1['volume'] == 'Disk.Virtual.0'


def test_media_sous_manager_idrac_ancien():
    r = FauxRedfish('idrac', media_sous_systeme=False)
    assert bmc.inventaire(r)['media'] == '/redfish/v1/Managers/iDRAC.Embedded.1/VirtualMedia/CD'


@pytest.mark.parametrize('famille', ['idrac', 'ilo'])
def test_licence_absente(famille):
    r = FauxRedfish(famille, licence=False)
    i = bmc.inventaire(r)
    assert i['licence']['ok'] is False
    with pytest.raises(bmc.ErreurBmc, match='licence du média virtuel absente'):
        bmc.inserer(r, i['media'], 'https://192.0.2.1/kvcp/media/x.iso')


def test_gestes_installation():
    r = FauxRedfish('idrac')
    i = bmc.inventaire(r)
    bmc.inserer(r, i['media'], 'https://192.0.2.1/kvcp/media/j.iso')
    assert r.etat['inserted'] and r.etat['image'].endswith('j.iso')
    assert r.journal[-2][2] == {'Image': 'https://192.0.2.1/kvcp/media/j.iso', 'Inserted': True, 'WriteProtected': True}
    bmc.demarrage_unique_cd(r, i['systeme'])
    assert r.etat['boot'] == {'BootSourceOverrideTarget': 'Cd', 'BootSourceOverrideEnabled': 'Once'}
    assert bmc.alimenter(r, i, False) == 'On'
    bmc.inserer(r, i['media'], 'https://192.0.2.1/kvcp/media/k.iso')     # déjà inséré : éjecté puis réinséré
    assert r.etat['image'].endswith('k.iso')
    bmc.ejecter(r, i['media'])
    bmc.annuler_demarrage(r, i['systeme'])
    assert not r.etat['inserted'] and r.etat['boot']['BootSourceOverrideEnabled'] == 'Disabled'


def test_serveur_allume_sans_accord():
    r = FauxRedfish('ilo', allume=True)
    i = bmc.inventaire(r)
    with pytest.raises(bmc.ErreurBmc, match='redémarrer'):
        bmc.alimenter(r, i, False)
    assert bmc.alimenter(r, i, True) == 'ForceRestart'


def test_valider_serveur():
    i = bmc.inventaire(FauxRedfish('idrac'))
    d0, d1 = (d['byid'] for d in i['disques'])
    ok = {'disque_systeme': d0, 'disques_donnees': [d1], 'cartes': ['AA:BB:CC:00:00:00', 'aa:bb:cc:00:00:01']}
    v = physique.valider_serveur(ok, i, 2)
    assert v['cartes'] == ['aa:bb:cc:00:00:00', 'aa:bb:cc:00:00:01'] and v['disques_donnees'] == [d1]
    for mauvais in ({'disques_donnees': [d0]}, {'disques_donnees': []}, {'cartes': ['aa:bb:cc:00:00:00']},
                    {'cartes': ['aa:bb:cc:00:00:00', 'aa:bb:cc:00:00:09']}, {'disque_systeme': '/dev/sda'},
                    {'disques_donnees': ['/dev/disk/by-id/a b']}):
        with pytest.raises(physique.ErreurPhysique):
            physique.valider_serveur({**ok, **mauvais}, i, 2)
    saisi = physique.valider_serveur({**ok, 'disques_donnees': ['/dev/disk/by-id/wwn-0x6b8ca3a0fad5010025a7d8940b8a03e8']}, i, 2)
    assert saisi['disques_donnees'] == ['/dev/disk/by-id/wwn-0x6b8ca3a0fad5010025a7d8940b8a03e8']   # volume RAID saisi
    allume = bmc.inventaire(FauxRedfish('idrac', allume=True))
    with pytest.raises(physique.ErreurPhysique, match='redémarrer'):
        physique.valider_serveur(ok, allume, 2)
    assert physique.valider_serveur({**ok, 'redemarrer': True}, allume, 2)['redemarrer']
    sans = bmc.inventaire(FauxRedfish('ilo', licence=False))
    with pytest.raises(physique.ErreurPhysique, match='licence'):
        physique.valider_serveur(ok, sans, 2)


def _iso(tmp_path):
    """ISO factice : secteurs de 2048 octets, emplacement vierge au secteur 20 (comme build-iso.sh)."""
    p = tmp_path / 'kstore.iso'
    slot = physique.MAGIE + b'\0' * (physique.TAILLE_SLOT - len(physique.MAGIE))
    p.write_bytes(b'\x01' * (20 * 2048) + slot + b'\x02' * 4096)
    return p


def test_emplacement_iso_lu_par_l_installateur(tmp_path):
    base = _iso(tmp_path)
    assert physique.trouver_emplacement(str(base)) == 20 * 2048
    yaml = 'format: kstore-config\nversion: 1\nsystem:\n  hostname: k1\n'
    p = physique.preparer_iso(str(base), yaml, 'phrase de passe', 'essai')
    assert os.path.getsize(p) == os.path.getsize(base) and oct(os.stat(p).st_mode)[-3:] == '600'
    with open(p, 'rb') as f:
        f.seek(20 * 2048)
        slot = f.read(physique.TAILLE_SLOT)
    (tmp_path / 'slot.bin').write_bytes(slot)
    # même lecteur que la phase 1 de l'installateur kstore (iso/setup/slot.sh, copie de référence ci-dessous)
    sh = os.path.join(os.path.dirname(__file__), 'slot.sh')
    r = subprocess.run(['sh', '-c', f'. {sh}; lire_emplacement {tmp_path}/slot.bin {tmp_path}/c.yaml {tmp_path}/c.pass'])
    assert r.returncode == 0
    assert (tmp_path / 'c.yaml').read_text() == yaml and (tmp_path / 'c.pass').read_text() == 'phrase de passe\n'
    with pytest.raises(physique.ErreurPhysique, match='sans emplacement'):
        physique.trouver_emplacement(p)                          # emplacement déjà écrit : plus vierge
    physique.retirer_media(p)
    assert not os.path.exists(p)


def test_emplacement_refus(tmp_path):
    with pytest.raises(physique.ErreurPhysique):
        physique.contenu_emplacement('a: 1\n---8<--- fin\n', 'x')
    with pytest.raises(physique.ErreurPhysique):
        physique.contenu_emplacement('a: 1\n', 'deux\nlignes')
    with pytest.raises(physique.ErreurPhysique):
        physique.contenu_emplacement('a' * physique.TAILLE_SLOT, 'x')


def test_media_jeton(tmp_path):
    f = tmp_path / 'm.iso'
    f.write_bytes(b'x')
    j = physique.publier_media(str(f), 'op1')
    assert len(j) >= 40 and physique.media(j) == str(f)
    assert physique.media('inconnu') is None
    store.x('UPDATE media SET expire=0 WHERE jeton=?', (j,))
    assert physique.media(j) is None                             # expiré : purgé


def test_url_media():
    config.ecrire_reglages({**config.reglages(), 'adresse': '192.0.2.5', 'port': 443})
    assert physique.url_media('J', None) == 'https://192.0.2.5/kvcp/media/J.iso'
    assert physique.url_media('J', '198.51.100.7') == 'https://198.51.100.7/kvcp/media/J.iso'


def test_bmc_enregistree_chiffree(monkeypatch):
    monkeypatch.setattr(bmc, 'inventaire', lambda r: {'famille': 'idrac', 'modele': 'PowerEdge R650', 'serie': 'S1'})
    b = bmc.enregistrer('192.0.2.20', 443, 'root', 'mot-de-passe-bmc', 'AB:' * 31 + 'AB', 'test')
    brut = store.q('SELECT identifiants FROM bmc WHERE id=?', (b['id'],))[0]['identifiants']
    assert 'mot-de-passe-bmc' not in brut and 'root' not in brut
    assert 'identifiants' not in b and b['famille'] == 'idrac'
    c = bmc.client(b['id'])
    assert c.empreinte == 'AB:' * 31 + 'AB'
    assert bmc.lister()[0]['adresse'] == '192.0.2.20'
    bmc.retirer(b['id'], 'test')
    assert bmc.lister() == []
    with pytest.raises(bmc.ErreurBmc):
        bmc.valider_adresse('192.0.2.1; rm -rf /')


def test_annuler_retour_arriere(tmp_path, monkeypatch):
    r = FauxRedfish('idrac')
    monkeypatch.setattr(bmc, 'client', lambda bid, timeout=60: r)
    monkeypatch.setattr(bmc, 'lire', lambda bid: {'id': bid, 'adresse': '192.0.2.10'})

    class Op:
        id = 'op-test'
        lignes = []

        def log(self, m):
            self.lignes.append(m)

        def etape(self, m, p):
            self.lignes.append(m)

    config.ecrire_reglages({**config.reglages(), 'adresse': '192.0.2.5', 'port': 443})
    s = physique.Serveur(Op(), 'b1')
    s.controler()
    s.installer('format: kstore-config\n', 'p', str(_iso(tmp_path)), None, False, 10)
    assert r.etat['inserted'] and r.etat['boot']['BootSourceOverrideTarget'] == 'Cd' and r.etat['power'] == 'On'
    iso = s.iso
    assert os.path.exists(iso) and physique.media(r.etat['image'].rsplit('/', 1)[1][:-4]) == iso
    s.annuler()
    assert not r.etat['inserted'] and r.etat['boot']['BootSourceOverrideEnabled'] == 'Disabled'
    assert not os.path.exists(iso)


def test_kcfg_carte_par_mac():
    from kvcp import kcfg
    d = kcfg.base('k1', {'interface': 'aa:bb:cc:00:00:00', 'adresse': '192.0.2.50/24'}, '$6$x', 'Europe/Paris', None,
                  [{'interface': 'aa:bb:cc:00:00:01', 'adresse': '198.51.100.50/24', 'role': 'storage'}])
    assert [e['name'] for e in d['network']['full']['ethernets']] == ['aa:bb:cc:00:00:00', 'aa:bb:cc:00:00:01']
    s = physique.stockage_disques(['/dev/disk/by-id/wwn-0x1', '/dev/disk/by-id/wwn-0x2'], 100)
    assert s['volume_groups'][0]['pvs'] == ['/dev/disk/by-id/wwn-0x1', '/dev/disk/by-id/wwn-0x2']
    assert s['volume_groups'][0]['thin_pool']['size_gib'] == 90
    assert json.dumps(s)
