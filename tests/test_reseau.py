"""esxcli par vCenter (encodage, décodage), réglages UNMAP, VMkernel de stockage et application réseau."""
import xml.etree.ElementTree as ET
from types import SimpleNamespace as N

import pytest

from kvcp import esxcli, manifest, reseau, vcops


def test_arguments_tries_et_encodes():
    a = esxcli.arguments(size=8972, host='10.0.0.1', df=True, interface='vmk1', count=None)
    noms = [x.split('</name>')[0] for x in a.split('<name>')[1:]]
    assert noms == ['df', 'host', 'interface', 'size']             # ordre alphabétique des paramètres
    assert '&lt;df&gt;true&lt;/df&gt;' in a and 'count' not in a


def test_decodage_reponse():
    rep = ('<obj xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns="urn:vim25" xsi:type="ArrayOfDataObject">'
           '<DataObject xsi:type="X"><Summary><Received>3</Received><Transmitted>3</Transmitted></Summary>'
           '<Trace><Host>a</Host></Trace><Trace><Host>b</Host></Trace></DataObject></obj>')
    r = esxcli._valeur(ET.fromstring(rep))
    assert isinstance(r, list) and esxcli.premier(r)['Summary']['Received'] == '3'
    assert [t['Host'] for t in esxcli.premier(r)['Trace']] == ['a', 'b']


def test_message_faute():
    f = ET.fromstring('<fault>EsxCLI.CLIFault.summary &lt;obj xmlns="urn:vim25"&gt;&lt;fault&gt;&lt;errMsg&gt; '
                      'sendto() failed (Message too long)&lt;/errMsg&gt;&lt;/fault&gt;&lt;/obj&gt;</fault>')
    assert esxcli.message_faute(f) == 'sendto() failed (Message too long)'


def test_valider_unmap():
    assert vcops.valider_unmap({'priorite': 'low', 'methode': 'fixed', 'fixe_mo': 500}) == \
        {'priorite': 'low', 'methode': 'fixed', 'fixe_mo': 500}
    assert vcops.valider_unmap({'priorite': 'low', 'methode': 'dynamic', 'dyn_min_mo': 100, 'dyn_max_mo': 800})[
        'dyn_max_mo'] == 800
    for mauvais in ({'priorite': 'high'}, {'priorite': 'low', 'fixe_mo': 50}, {'priorite': 'low', 'fixe_mo': 3000},
                    {'priorite': 'low', 'methode': 'dynamic', 'dyn_min_mo': 900, 'dyn_max_mo': 200},
                    {'priorite': 'low', 'methode': 'auto'}):
        with pytest.raises(vcops.ErreurVc):
            vcops.valider_unmap(mauvais)


def _vnic(dev, ip, pg='Stockage'):
    return N(device=dev, key=f'key-vim.host.VirtualNic-{dev}', portgroup=pg,
             spec=N(ip=N(ipAddress=ip, subnetMask='255.255.255.0'), mtu=1500, distributedVirtualPort=None))


def _pg(nom, actifs, attente=()):
    return N(spec=N(name=nom, vswitchName='vSwitch1'),
             computedPolicy=N(nicTeaming=N(nicOrder=N(activeNic=list(actifs), standbyNic=list(attente)))))


def _hote(deux=True, pg1=('vmnic1',), pg2=('vmnic2',), attente2=()):
    vn = [_vnic('vmk0', '198.51.100.154', 'Management Network'), _vnic('vmk1', '203.0.113.154', 'iSCSI-A'),
          _vnic('vmk3', '10.9.9.1', 'Autre')]
    if deux:
        vn.append(_vnic('vmk2', '203.0.113.164', 'iSCSI-B'))
    mgmt = N(selectedVnic=['management.key-vim.host.VirtualNic-vmk0'])
    vide = N(selectedVnic=[])
    return N(name='esx1', network=[],
             config=N(network=N(vnic=vn, portgroup=[_pg('iSCSI-A', pg1), _pg('iSCSI-B', pg2, attente2)],
                                vswitch=[N(name='vSwitch1', mtu=9000)], proxySwitch=[])),
             configManager=N(virtualNicManager=N(QueryNetConfig=lambda t: mgmt if t == 'management' else vide)))


def test_vmk_stockage_exclut_management_et_autres_reseaux():
    h = _hote()
    assert [v.device for v in reseau.vmk_stockage(h, ['203.0.113.144'])] == ['vmk1', 'vmk2']
    assert reseau.vmk_stockage(h, ['198.51.100.141']) == []             # vmk0 = management : jamais lié
    assert reseau.mtu_commutateur(h, h.config.network.vnic[1]) == ('vSwitch1', 9000)
    assert reseau.services_vmk(h, h.config.network.vnic[1]) == []      # VMkernel iSCSI dédié
    assert reseau.services_vmk(h, h.config.network.vnic[0]) == ['management']


def test_teaming_kb_317719():
    h = _hote(pg2=('vmnic2', 'vmnic3'))
    assert reseau.motif_teaming(reseau.teaming(h, h.config.network.vnic[1])) is None          # 1 actif, autres inutilisés
    assert reseau.motif_teaming(reseau.teaming(h, h.config.network.vnic[3])) == 'teaming_actifs'
    h = _hote(attente2=('vmnic1',))
    assert reseau.motif_teaming(reseau.teaming(h, h.config.network.vnic[3])) == 'teaming_attente'
    assert reseau.motif_teaming({'actifs': ['lag1'], 'attente': [], 'lacp': True}) == 'lacp'


def _iscsi(h, monkeypatch):
    lies = []
    hba = N(device='vmhba65', configuredStaticTarget=[], configuredSendTarget=[])
    monkeypatch.setattr(reseau.vcops, 'hba_logiciel', lambda x: hba)
    monkeypatch.setattr(reseau.vcops, 'rescan', lambda x: None)
    h.configManager.iscsiManager = N(QueryBoundVnics=lambda d: [], BindVnic=lambda d, v: lies.append((d, v)))
    h.config.storageDevice = N(multipathInfo=None, scsiLun=[])
    return lies


def test_appliquer_refuse_un_vmk_hors_stockage(monkeypatch):
    h = _hote()
    lies = _iscsi(h, monkeypatch)
    with pytest.raises(vcops.ErreurVc):
        reseau.appliquer(None, 'g', h, {'liaison': ['vmk0']}, set(), {'203.0.113.144'})
    assert lies == []
    assert reseau.appliquer(None, 'g', h, {'liaison': ['vmk1', 'vmk2']}, set(), {'203.0.113.144'}) == \
        ['liaison vmk1 → vmhba65', 'liaison vmk2 → vmhba65']


def test_liaison_refusee_un_seul_vmk_ou_teaming(monkeypatch):
    h = _hote(deux=False)
    lies = _iscsi(h, monkeypatch)
    with pytest.raises(vcops.ErreurVc, match='un seul VMkernel'):
        reseau.appliquer(None, 'g', h, {'liaison': ['vmk1']}, set(), {'203.0.113.144'})
    h = _hote(attente2=('vmnic1',))
    lies = _iscsi(h, monkeypatch)
    with pytest.raises(vcops.ErreurVc, match='inutilisées'):
        reseau.appliquer(None, 'g', h, {'liaison': ['vmk2']}, set(), {'203.0.113.144'})
    assert lies == []


def test_regle_satp_ciblee(monkeypatch):
    regles = [{'Name': 'VMW_SATP_ALUA', 'Vendor': 'NETAPP', 'Model': '', 'DefaultPSP': 'VMW_PSP_RR', 'PSPOptions': ''}]
    assert not reseau.regle_satp_presente(regles)
    ok = {'Name': 'VMW_SATP_ALUA', 'Vendor': 'LIO-ORG', 'Model': 'IBLOCK', 'DefaultPSP': 'VMW_PSP_RR',
          'PSPOptions': 'iops=1'}
    assert reseau.regle_satp_presente(regles + [ok])
    assert not reseau.regle_satp_presente([{**ok, 'PSPOptions': ''}])
    appels = []

    def faux(si, guid, h, cmd, **kw):
        appels.append((cmd, kw))
        return regles
    monkeypatch.setattr(reseau.esxcli, 'executer', faux)
    h = _hote()
    _iscsi(h, monkeypatch)
    assert reseau.appliquer(None, 'g', h, {'satp': True}, set(), {'203.0.113.144'}) == \
        ['règle SATP LIO-ORG / IBLOCK : Round Robin, IOPS=1']
    cmd, kw = appels[-1]
    assert cmd[-1] == 'add' and kw['vendor'] == 'LIO-ORG' and kw['model'] == 'IBLOCK' and kw['pspoption'] == 'iops=1'


def test_login_timeout_couvre_la_bascule():
    lt = next(b for b in vcops.BONNES_PRATIQUES if b['cle'] == 'iscsi:LoginTimeout')
    assert lt['valeur'] >= 60 > 33


def test_manifeste_onglet_vm():
    m = manifest.manifeste()
    v = m['objects']['VirtualMachine']['monitor']['views'][0]
    assert v['uri'].endswith('#/vm') and v['labelKey'] in manifest.T
