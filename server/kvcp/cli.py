"""kstore-vcenter-ctl : commandes de l'appliance (service, certificat, compte admin, enregistrement dans vCenter)."""
from __future__ import annotations

import argparse
import datetime
import getpass
import ipaddress
import os
import sys

from . import __version__, config, tlspin


def certificat(adresse: str, noms: list[str]) -> None:
    """Certificat autosigné (RSA 3072, 5 ans) dont le SAN contient l'adresse publiée vers vCenter (RFC 2818)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    cle = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    san = []
    for n in [adresse, *noms]:
        try:
            san.append(x509.IPAddress(ipaddress.ip_address(n)))
        except ValueError:
            san.append(x509.DNSName(n))
    nom = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, adresse),
                     x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'kstore vCenter Plugin')])
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nom).issuer_name(nom).public_key(cle.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(maintenant - datetime.timedelta(minutes=5))
            .not_valid_after(maintenant + datetime.timedelta(days=5 * 365))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(cle, hashes.SHA256()))
    os.makedirs(os.path.dirname(config.TLS_CERT), exist_ok=True)
    fd = os.open(config.TLS_KEY + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    with open(config.TLS_CERT + '.tmp', 'wb') as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    os.replace(config.TLS_KEY + '.tmp', config.TLS_KEY)
    os.replace(config.TLS_CERT + '.tmp', config.TLS_CERT)
    import hashlib
    print('certificat :', config.TLS_CERT)
    print('empreinte SHA-256 :', tlspin.formater(hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).digest()))


def servir(hote: str, port: int) -> None:
    import uvicorn
    if not os.path.exists(config.TLS_CERT):
        sys.exit(f'{config.TLS_CERT} absent : kstore-vcenter-ctl tls <adresse>')
    uvicorn.run('kvcp.app:app', host=hote, port=port, ssl_certfile=config.TLS_CERT, ssl_keyfile=config.TLS_KEY,
                proxy_headers=False, server_header=False, log_level='info', timeout_keep_alive=30)


def _vc(a):
    from . import vcregister
    emp, _ = tlspin.lire_certificat(a.vcenter, 443)
    print(f'vCenter {a.vcenter} : certificat SHA-256 {emp}')
    if a.empreinte:
        if tlspin.normaliser(a.empreinte) != emp:
            sys.exit('empreinte différente de celle attendue : arrêt')
    elif input('Faire confiance à ce certificat ? [o/N] ').strip().lower() not in ('o', 'oui', 'y', 'yes'):
        sys.exit('abandon')
    mdp = os.environ.get('KVCP_VC_PASSWORD') or getpass.getpass(f'mot de passe de {a.utilisateur} : ')
    return vcregister.connecter(a.vcenter, a.utilisateur, mdp, emp), emp


def main(argv=None):
    ap = argparse.ArgumentParser(prog='kstore-vcenter-ctl', description=f'kstore vCenter Plugin {__version__}')
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('serve', help='lancer le serveur du plugin (HTTPS)')
    s.add_argument('--host', default='0.0.0.0')
    s.add_argument('--port', type=int, default=config.reglages().get('port') or 8443)
    t = sub.add_parser('tls', help='créer le certificat du serveur (autosigné, SAN = adresse)')
    t.add_argument('adresse')
    t.add_argument('noms', nargs='*')
    sub.add_parser('password', help='définir le mot de passe du compte admin de l\'appliance')
    for nom in ('register', 'unregister', 'status'):
        r = sub.add_parser(nom, help={'register': 'enregistrer le plugin dans un vCenter',
                                      'unregister': 'retirer le plugin d\'un vCenter',
                                      'status': 'état de l\'enregistrement dans un vCenter'}[nom])
        r.add_argument('--vcenter', required=True)
        r.add_argument('--utilisateur', '--user', required=True)
        r.add_argument('--empreinte', help='empreinte SHA-256 attendue du certificat de vCenter (sinon question)')
        if nom == 'register':
            r.add_argument('--adresse', help='adresse de l\'appliance vue par vCenter', default=None)
            r.add_argument('--port', type=int, default=None)
    a = ap.parse_args(argv)
    if a.cmd == 'serve':
        servir(a.host, a.port)
    elif a.cmd == 'tls':
        certificat(a.adresse, a.noms)
        reg = config.reglages()
        reg['adresse'] = a.adresse
        config.ecrire_reglages(reg)
    elif a.cmd == 'password':
        from . import admin
        p1 = getpass.getpass('nouveau mot de passe (12 caractères minimum) : ')
        if p1 != getpass.getpass('confirmation : '):
            sys.exit('les deux saisies diffèrent')
        admin.definir_mdp(p1)
        print('mot de passe enregistré')
    else:
        from pyVim.connect import Disconnect
        from . import vcregister
        si, emp = _vc(a)
        try:
            if a.cmd == 'register':
                reg = config.reglages()
                adr = a.adresse or reg.get('adresse')
                port = a.port or reg.get('port') or 8443
                if not adr:
                    sys.exit('--adresse requise (ou kstore-vcenter-ctl tls <adresse>)')
                print(vcregister.enregistrer(si, adr, port, f'cli:{a.utilisateur}', a.vcenter, emp))
                reg.update({'adresse': adr, 'port': port})
                config.ecrire_reglages(reg)
            elif a.cmd == 'unregister':
                print(vcregister.desenregistrer(si, f'cli:{a.utilisateur}'))
            else:
                print(vcregister.etat(si))
        finally:
            Disconnect(si)


if __name__ == '__main__':
    main()
