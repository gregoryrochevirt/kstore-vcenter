"""Garde-fous du provisionnement : noms, suppression refusée si des VM s'y trouvent, restauration refusée si des VM
sont allumées (objets vSphere simulés)."""
from types import SimpleNamespace

import pytest
from pyVmomi import vim

from kvcp import provision


def _ds(vms):
    return SimpleNamespace(name='kstore-test-nfs', host=[],
                           vm=[SimpleNamespace(name=n, runtime=SimpleNamespace(powerState=p)) for n, p in vms])


@pytest.mark.parametrize('nom', ['', 'Maj', '-a', 'a' * 29, 'a_b'])
def test_nom_refuse(nom):
    with pytest.raises(provision.Refus) as e:
        provision.creer(None, None, None, 's', nom, 'nfs', 10, 'vg', False, None, 'test')
    assert e.value.statut == 400


def test_protocole_refuse():
    with pytest.raises(provision.Refus):
        provision.creer(None, None, None, 's', 'ds1', 'smb', 10, 'vg', False, None, 'test')


def test_suppression_refusee_avec_vm(monkeypatch):
    monkeypatch.setattr(provision.vcops, 'vms_sur', lambda ds: ['vm1'])
    ds = _ds([('vm1', vim.VirtualMachinePowerState.poweredOff)])
    with pytest.raises(provision.Refus) as e:
        provision.supprimer(None, None, 'g', ds, ds.name, 'test')
    assert e.value.statut == 409 and e.value.donnees['vms'] == ['vm1']


def test_suppression_confirmation():
    with pytest.raises(provision.Refus) as e:
        provision.supprimer(None, None, 'g', _ds([]), 'autre', 'test')
    assert e.value.statut == 400


def test_restauration_refusee_vm_allumee():
    ds = _ds([('vm1', vim.VirtualMachinePowerState.poweredOn), ('vm2', vim.VirtualMachinePowerState.poweredOff)])
    with pytest.raises(provision.Refus) as e:
        provision.restaurer(None, None, 'g', ds, 'GMT-x', ds.name, 'test')
    assert e.value.donnees['vms'] == ['vm1']



def test_liste_operations_sans_secret():
    import json
    from kvcp import operations, store
    oid = operations.lancer('deploiement.un', 'vm-test', 'test', 'g',
                            lambda op: {'secret': 'v1:x', 'enregistre': False})
    operations._threads.get(oid) and operations._threads[oid].join(5)
    lig = next(o for o in operations.lister() if o['id'] == oid)
    assert lig['etat'] == 'termine' and lig['resultat'] == {'enregistre': False}


class _SS:
    def __init__(self, lun):
        self.lun, self.appels = lun, []

    def AttachScsiLun(self, uuid):
        self.appels.append(('attach', uuid))
        self.lun.operationalState = ['ok']

    def DeleteScsiLunState(self, naa):
        self.appels.append(('delete', naa))

    def RescanAllHba(self):
        pass

    def RescanVmfs(self):
        pass


def _hote(etat):
    from types import SimpleNamespace as N
    lun = N(canonicalName='naa.6001405abc', uuid='u1', operationalState=etat)
    ss = _SS(lun)
    h = N(name='esx', configManager=N(storageSystem=ss), config=N(storageDevice=N(scsiLun=[lun])))
    return h, ss


def test_lun_detache_rattache():
    h, ss = _hote(['off'])
    x = provision.vcops.attendre_lun(h, 'naa.6001405abc', delai=5)
    assert ss.appels == [('attach', 'u1')] and x.operationalState == ['ok']


def test_lun_actif_non_rattache():
    h, ss = _hote(['ok'])
    provision.vcops.attendre_lun(h, 'naa.6001405abc', delai=5)
    assert ss.appels == []


def test_etat_detache_oublie_sans_lun_visible():
    h, ss = _hote(['ok'])
    h.config.storageDevice.scsiLun = []          # LUN disparu après le retrait de la cible
    provision.vcops.supprimer_lun_detache(h, 'naa.6001405abc')
    assert ss.appels == [('delete', 'naa.6001405abc')]
