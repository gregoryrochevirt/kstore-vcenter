"""Enregistrement préparé au déploiement de l'OVA (vcattente) : trois cas d'empreinte (absente, correcte, différente),
confirmation « Oui » sans ressaisie, « Non », mot de passe chiffré ; adresse du vCenter normalisée ; message clair
quand le compte n'a pas les droits (vim.fault.NoPermission)."""
import datetime
import hashlib
import json
import os
import ssl

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from pyVmomi import vim

from kvcp import config, store, tlspin, vcattente, vcregister

MDP = 'Secret-vCenter-42!'


def _certificat(cn='vcenter.exemple.local', emetteur='CA exemple'):
    k = ec.generate_private_key(ec.SECP256R1())
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder()
         .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
         .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, emetteur)]))
         .public_key(k.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(maintenant - datetime.timedelta(days=1))
         .not_valid_after(maintenant + datetime.timedelta(days=365))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName(cn)]), critical=False)
         .sign(k, hashes.SHA256()))
    pem = c.public_bytes(serialization.Encoding.PEM).decode()
    emp = tlspin.formater(hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).digest())
    return emp, pem, k


EMP, PEM, _ = _certificat()
AUTRE, _p, _k = _certificat('autre')


class Appels:
    def __init__(self, erreur=None):
        self.connexions, self.enregistrements, self.erreur = [], [], erreur

    def connecter(self, hote, utilisateur, mdp, empreinte, port=443):
        self.connexions.append((hote, utilisateur, mdp, empreinte, port))
        return object()

    def enregistrer(self, si, adresse, port, acteur, hote_vc, empreinte_vc, **kw):
        if self.erreur:
            raise self.erreur
        self.enregistrements.append((adresse, port, acteur, hote_vc, empreinte_vc, kw))
        return {'action': 'enregistré', 'guid': 'g', 'vcenter': 'VMware vCenter Server', 'url': 'u', 'empreinte': 'e'}


def lire_cert(hote, port=443):
    return EMP, PEM


@pytest.fixture(autouse=True)
def propre():
    vcattente.effacer()
    yield
    vcattente.effacer()


def _brut_db() -> str:
    return json.dumps(store.q('SELECT * FROM reglage')) + json.dumps(store.q('SELECT * FROM audit'))


# ------------------------------------------------------------------------------------------- adresse du vCenter
@pytest.mark.parametrize('saisie, attendu', [
    ('vcenter.exemple.local', ('vcenter.exemple.local', 443)),
    ('VCenter.Exemple.Local.', ('vcenter.exemple.local', 443)),
    ('https://vcenter.exemple.local', ('vcenter.exemple.local', 443)),
    ('https://vcenter.exemple.local/', ('vcenter.exemple.local', 443)),
    ('https://vcenter.exemple.local/ui', ('vcenter.exemple.local', 443)),
    ('HTTPS://vcenter.exemple.local:8443/ui/', ('vcenter.exemple.local', 8443)),
    ('vcenter.exemple.local:443', ('vcenter.exemple.local', 443)),
    ('  192.0.2.10  ', ('192.0.2.10', 443)),
    ('https://192.0.2.10:443/', ('192.0.2.10', 443)),
    ('[2001:db8::10]:443', ('2001:db8::10', 443)),
    ('https://[2001:db8::10]/ui', ('2001:db8::10', 443)),
    ('2001:db8::10', ('2001:db8::10', 443)),
    ('vcenter', ('vcenter', 443)),
])
def test_normaliser_hote_accepte(saisie, attendu):
    assert vcattente.normaliser_hote(saisie) == attendu


@pytest.mark.parametrize('saisie', [
    '', '   ', 'http://vcenter.exemple.local', 'ftp://vc', 'https://user:pw@vc.exemple.local', 'user@vc',
    'vc.exemple.local/ui', 'https://vc.exemple.local/?a=1', 'https://vc.exemple.local/#x', 'vc.exemple.local:',
    'vc.exemple.local:0', 'vc.exemple.local:70000', 'vc.exemple.local:44a', 'vc exemple', '999.1.1.1',
    'vc_exemple.local', '-vc.local', 'vc.local;rm', '[2001:db8::zz]:443', 'https://', '2001:db8::zz',
])
def test_normaliser_hote_refuse(saisie):
    with pytest.raises(ValueError):
        vcattente.normaliser_hote(saisie)


# ------------------------------------------------------------------------------------------- trois cas d'empreinte
def test_empreinte_absente_attente_puis_oui_sans_ressaisie():
    a = Appels()
    r = vcattente.premier_demarrage('https://vcenter.exemple.local/ui', 'adm@vsphere.local', MDP, '', '192.0.2.50',
                                    443, journal=lambda m: None, lire_cert=lire_cert, connecter=a.connecter,
                                    enregistrer=a.enregistrer)
    assert r == 'attente' and not a.connexions
    vue = vcattente.lire()
    assert vue['motif'] == 'absente' and vue['hote'] == 'vcenter.exemple.local' and vue['port'] == 443
    assert vue['utilisateur'] == 'adm@vsphere.local' and vue['empreinte'] == EMP
    assert vue['certificat']['sujet'] == 'CN=vcenter.exemple.local'
    assert vue['certificat']['emetteur'] == 'CN=CA exemple' and vue['certificat']['valide']
    assert 'mdp' not in vue and 'pem' not in vue
    assert MDP not in json.dumps(vue) and MDP not in _brut_db()       # chiffré au repos, jamais en clair
    # « Oui » : enregistrement avec les valeurs du déploiement, connexion épinglée sur l'empreinte affichée
    res = vcattente.confirmer(EMP.replace(':', '').lower(), '192.0.2.50', 443, 'admin@appliance',
                              connecter=a.connecter, enregistrer=a.enregistrer)
    assert res['action'] == 'enregistré'
    assert a.connexions == [('vcenter.exemple.local', 'adm@vsphere.local', MDP, EMP, 443)]
    assert a.enregistrements[0][:5] == ('192.0.2.50', 443, 'admin@appliance', 'vcenter.exemple.local', EMP)
    assert vcattente.lire() is None


def test_empreinte_absente_non_conserve_les_valeurs():
    vcattente.premier_demarrage('vcenter.exemple.local', 'adm@vsphere.local', MDP, '', '192.0.2.50', 443,
                                journal=lambda m: None, lire_cert=lire_cert)
    v = vcattente.refuser('admin@appliance')
    assert v['decision'] == 'non' and v['utilisateur'] == 'adm@vsphere.local'
    # redémarrage : le « Non » est gardé pour le même vCenter, compte et certificat
    vcattente.premier_demarrage('vcenter.exemple.local', 'adm@vsphere.local', MDP, '', '192.0.2.50', 443,
                                journal=lambda m: None, lire_cert=lire_cert)
    assert vcattente.lire()['decision'] == 'non'
    assert vcattente.mot_de_passe(vcattente._brut()) == MDP


def test_empreinte_correcte_enregistrement_automatique():
    a = Appels()
    journal = []
    r = vcattente.premier_demarrage('vcenter.exemple.local:443', 'adm@vsphere.local', MDP, EMP.lower(),
                                    '192.0.2.50', 443, journal=journal.append, lire_cert=lire_cert,
                                    connecter=a.connecter, enregistrer=a.enregistrer)
    assert r == 'enregistre' and vcattente.lire() is None
    assert a.connexions == [('vcenter.exemple.local', 'adm@vsphere.local', MDP, EMP, 443)]
    assert a.enregistrements[0][5]['lire_service'] is False      # service web pas encore lancé au 1er démarrage
    assert not any(MDP in m for m in journal)


def test_empreinte_differente_refus_et_meme_ecran():
    a = Appels()
    journal = []
    r = vcattente.premier_demarrage('vcenter.exemple.local', 'adm@vsphere.local', MDP, AUTRE, '192.0.2.50', 443,
                                    journal=journal.append, lire_cert=lire_cert, connecter=a.connecter,
                                    enregistrer=a.enregistrer)
    assert r == 'attente' and not a.connexions                    # aucune connexion vers un certificat inattendu
    v = vcattente.lire()
    assert v['motif'] == 'differente' and v['empreinte'] == EMP and v['empreinte_fournie'] == AUTRE
    assert any('différente' in m for m in journal) and not any(MDP in m for m in journal)
    # confirmer une autre empreinte que celle affichée est refusé
    with pytest.raises(vcregister.ErreurEnregistrement):
        vcattente.confirmer(AUTRE, '192.0.2.50', 443, 'admin@appliance', connecter=a.connecter,
                            enregistrer=a.enregistrer)
    assert not a.connexions
    vcattente.confirmer(EMP, '192.0.2.50', 443, 'admin@appliance', connecter=a.connecter, enregistrer=a.enregistrer)
    assert len(a.enregistrements) == 1 and vcattente.lire() is None


def test_vcenter_injoignable_puis_relire():
    def hs(h, p=443):
        raise ConnectionRefusedError(111, 'Connection refused')
    r = vcattente.premier_demarrage('vcenter.exemple.local', 'adm@vsphere.local', MDP, '', '192.0.2.50', 443,
                                    journal=lambda m: None, lire_cert=hs)
    assert r == 'attente' and vcattente.lire()['motif'] == 'injoignable' and vcattente.lire()['certificat'] is None
    v = vcattente.relire(lire_cert=lire_cert)
    assert v['motif'] == 'absente' and v['empreinte'] == EMP and v['erreur'] is None


# ------------------------------------------------------------------------------------------- droits insuffisants
class _EM:
    def __init__(self, faute):
        self.faute = faute

    def FindExtension(self, k):
        return None

    def RegisterExtension(self, ext):
        raise self.faute


class _SI:
    def __init__(self, faute):
        self.content = type('C', (), {'extensionManager': _EM(faute)})()


def _cert_appliance():
    emp, pem, k = _certificat('kvcp.exemple.local', 'kvcp.exemple.local')
    os.makedirs(os.path.dirname(config.TLS_CERT), exist_ok=True)
    with open(config.TLS_CERT, 'w') as f:
        f.write(pem)


def test_nopermission_message_clair():
    _cert_appliance()
    faute = vim.fault.NoPermission(msg='Permission to perform this operation was denied.',
                                   privilegeId='Extension.Register')
    with pytest.raises(vcregister.ErreurDroits) as e:
        vcregister.enregistrer(_SI(faute), '192.0.2.50', 443, 'admin@appliance', 'vcenter.exemple.local', EMP,
                               compte='lecteur@vsphere.local', lire_service=False)
    m = str(e.value)
    assert 'lecteur@vsphere.local' in m and 'Extension.Register' in m and 'Administrateur' in m
    assert 'racine du vCenter' in m and 'Propager vers les enfants' in m
    assert 'vim.fault' not in m and 'dynamicType' not in m
    d = e.value.detail()
    assert d['code'] == 'vcenter.droits' and d['privileges'] == ['Extension.Register']
    assert d['requis'] == ['Extension.Register', 'Extension.Update', 'Extension.Unregister']


def test_nopermission_pendant_confirmation_garde_les_valeurs():
    faute = vim.fault.NoPermission(msg='Permission to perform this operation was denied.',
                                   privilegeId='Extension.Register')
    vcattente.premier_demarrage('vcenter.exemple.local', 'lecteur@vsphere.local', MDP, '', '192.0.2.50', 443,
                                journal=lambda m: None, lire_cert=lire_cert)
    a = Appels(erreur=vcregister._droits(faute, 'lecteur@vsphere.local', 'enregistrement de l\'extension'))
    with pytest.raises(vcregister.ErreurDroits):
        vcattente.confirmer(EMP, '192.0.2.50', 443, 'admin@appliance', connecter=a.connecter,
                            enregistrer=a.enregistrer)
    v = vcattente.lire()
    assert v['erreur']['code'] == 'vcenter.droits' and 'Extension.Register' in v['erreur']['message']
    assert vcattente.mot_de_passe(vcattente._brut()) == MDP


def test_detail_erreur_sans_trace_brute():
    d = vcregister.detail_erreur(vim.fault.NoPermission(msg='denied', privilegeId='Extension.Update'), 'x@y')
    assert d['code'] == 'vcenter.droits' and 'Extension.Update' in d['message'] and 'vim.fault' not in d['message']
    d = vcregister.detail_erreur(vim.fault.InvalidLogin(msg='Cannot complete login'))
    assert d == {'code': 'vcenter.erreur', 'message': 'Cannot complete login'}


def test_premier_demarrage_proprietes_ovf():
    from kvcp import premier
    p = {'kvcp.vcenter': 'https://vcenter.exemple.local/', 'kvcp.vcenter_user': 'adm@vsphere.local',
         'kvcp.vcenter_password': MDP, 'kvcp.vcenter_thumbprint': ''}
    etat = {}
    assert premier.enregistrement_initial(p, '192.0.2.50', etat, lire_cert=lire_cert) == 'attente'
    assert etat == {'attente': 'vcenter.exemple.local:443|192.0.2.50'}
    assert premier.enregistrement_initial({**p, 'kvcp.vcenter': 'http://vc'}, '192.0.2.50', {}) is None
    a = Appels()
    etat = {}
    p['kvcp.vcenter_thumbprint'] = EMP
    assert premier.enregistrement_initial(p, '192.0.2.50', etat, lire_cert=lire_cert, connecter=a.connecter,
                                          enregistrer=a.enregistrer) == 'enregistre'
    assert etat == {'enregistre': 'vcenter.exemple.local:443|192.0.2.50'}
    assert premier.enregistrement_initial(p, '192.0.2.50', etat, lire_cert=lire_cert) is None   # une seule fois
