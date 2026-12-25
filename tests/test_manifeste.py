"""Manifeste du remote plugin : versions acceptées par le vSphere Client 8.0.3, identifiants uniques, traductions."""
import json

from kvcp import manifest


def _ids(o, out):
    if isinstance(o, dict):
        for k in ('id', 'navigationId'):
            if k in o:
                out.append(o[k])
        for v in o.values():
            _ids(v, out)
    elif isinstance(o, list):
        for v in o:
            _ids(v, out)
    return out


def _cles(o, out):
    if isinstance(o, dict):
        for k, v in o.items():
            if k.endswith('Key') and isinstance(v, str):
                out.add(v)
            _cles(v, out)
    elif isinstance(o, list):
        for v in o:
            _cles(v, out)
    return out


def test_versions_acceptees():
    m = manifest.manifeste()
    assert m['manifestVersion'] in ('1.0.0', '1.0.1', '1.1.0', '1.2.0')
    assert m['requirements']['plugin.api.version'] in ('1.0.0', '1.0.1', '1.1.0', '1.2.0')


def test_identifiants_uniques():
    ids = _ids(manifest.manifeste(), [])
    assert ids and len(ids) == len(set(ids))


def test_cles_traduites_en_et_fr():
    m = manifest.manifeste()
    defs = m['definitions']['i18n']['definitions']
    for cle in _cles(m, set()):
        assert cle in defs, cle
        assert defs[cle]['en-US'] and defs[cle]['fr-FR'], cle


def test_emplacements():
    o = manifest.manifeste()['objects']
    assert set(o) == {'ClusterComputeResource', 'HostSystem', 'Datastore', 'VirtualMachine'}
    cl = [a.get('id') for a in o['ClusterComputeResource']['menu']['actions']]
    h = [a.get('id') for a in o['HostSystem']['menu']['actions']]
    assert 'kvcp.cl.cluster' in cl and 'kvcp.cl.deployer' in cl and 'kvcp.cl.creer' in cl
    assert 'kvcp.h.cluster' not in h          # un cluster HA se déploie depuis un cluster vSphere
    ds = [a.get('id') for a in o['Datastore']['menu']['actions']]
    assert {'kvcp.ds.agrandir', 'kvcp.ds.snapshot', 'kvcp.ds.supprimer'} <= set(ds)


def test_serialisable():
    json.dumps(manifest.manifeste())
