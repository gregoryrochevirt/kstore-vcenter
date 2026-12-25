"""Connexions HTTPS à empreinte SHA-256 épinglée (kstore, vCenter) : le certificat présenté doit être exactement
celui vu et accepté à l'ajout, sinon la requête n'est pas envoyée."""
from __future__ import annotations

import hashlib
import http.client
import socket
import ssl


class EmpreinteInattendue(ssl.SSLError):
    def __init__(self, vue: str, attendue: str):
        super().__init__(f'certificat inattendu : empreinte {vue}, attendue {attendue}')
        self.vue, self.attendue = vue, attendue


def formater(digest: bytes) -> str:
    return ':'.join(f'{b:02X}' for b in digest)


def normaliser(e: str) -> str:
    """Empreinte au format AA:BB:… ; SHA-256 (64 chiffres hexadécimaux) ou SHA-1 (40, empreintes des baux
    HttpNfcLease fournies par vCenter)."""
    h = e.replace(':', '').replace(' ', '').upper()
    if len(h) not in (40, 64) or any(c not in '0123456789ABCDEF' for c in h):
        raise ValueError('empreinte SHA-256 attendue (64 chiffres hexadécimaux)')
    return ':'.join(h[i:i + 2] for i in range(0, len(h), 2))


def empreintes(e: str) -> list[str]:
    """Liste d'empreintes acceptées (séparées par des virgules : nœuds d'un cluster HA)."""
    return [normaliser(x) for x in (e or '').split(',') if x.strip()]


def calculer(der: bytes, longueur: int) -> str:
    return formater((hashlib.sha1 if longueur == 59 else hashlib.sha256)(der).digest())


def contexte_sans_ca() -> ssl.SSLContext:
    """Contexte TLS ≥ 1.2 sans vérification de CA : l'identité est prouvée par l'empreinte, contrôlée juste après la
    poignée de main et avant tout envoi."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def lire_certificat(hote: str, port: int = 443, timeout: float = 10) -> tuple[str, str]:
    """(empreinte SHA-256, certificat PEM) présentés par hote:port (avant épinglage, pour affichage)."""
    with socket.create_connection((hote, port), timeout=timeout) as s:
        with contexte_sans_ca().wrap_socket(s, server_hostname=hote if not _est_ip(hote) else None) as t:
            der = t.getpeercert(binary_form=True)
    return formater(hashlib.sha256(der).digest()), ssl.DER_cert_to_PEM_cert(der)


def _est_ip(h: str) -> bool:
    try:
        socket.inet_pton(socket.AF_INET6 if ':' in h else socket.AF_INET, h)
        return True
    except OSError:
        return False


class ConnexionEpinglee(http.client.HTTPSConnection):
    def __init__(self, hote: str, port: int, empreinte: str, timeout: float = 30):
        super().__init__(hote, port, timeout=timeout, context=contexte_sans_ca())
        self._attendues = empreintes(empreinte)
        if not self._attendues:
            raise ValueError('aucune empreinte épinglée')

    def connect(self):
        super().connect()
        der = self.sock.getpeercert(binary_form=True)
        vues = {calculer(der, len(a)) for a in self._attendues}
        if not vues & set(self._attendues):
            self.sock.close()
            self.sock = None
            raise EmpreinteInattendue(calculer(der, 95), ', '.join(self._attendues))


def decrire(pem: str) -> str:
    """Sujet, noms alternatifs et validité d'un certificat (affichés pour la confirmation de l'empreinte)."""
    from cryptography import x509
    c = x509.load_pem_x509_certificate(pem.encode())
    try:
        san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        noms = [str(n.value) for n in san]
    except x509.ExtensionNotFound:
        noms = []
    fin = getattr(c, 'not_valid_after_utc', None) or c.not_valid_after
    return f'{c.subject.rfc4514_string()} ; {", ".join(noms) or "-"} ; expire le {fin:%Y-%m-%d}'
