"""Chiffrement au repos des secrets de l'appliance (jetons d'API kstore, mots de passe de déploiement).

AES-256-GCM, clé de 32 octets dans config.CLE (0600, créée au premier usage), nonce aléatoire de 12 octets, données
associées = identifiant de l'enregistrement (un secret recopié sur une autre ligne ne se déchiffre pas)."""
from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config

_cle: bytes | None = None


def cle() -> bytes:
    global _cle
    if _cle is None:
        try:
            with open(config.CLE, 'rb') as f:
                k = f.read()
        except FileNotFoundError:
            os.makedirs(os.path.dirname(config.CLE), exist_ok=True)
            k = AESGCM.generate_key(256)
            fd = os.open(config.CLE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as f:
                f.write(k)
        if len(k) != 32:
            raise RuntimeError(f'{config.CLE} : clé de 32 octets attendue')
        _cle = k
    return _cle


def chiffrer(clair: str, aad: str) -> str:
    n = os.urandom(12)
    ct = AESGCM(cle()).encrypt(n, clair.encode(), aad.encode())
    return 'v1:' + base64.b64encode(n + ct).decode()


def dechiffrer(blob: str, aad: str) -> str:
    if not blob.startswith('v1:'):
        raise ValueError('secret chiffré illisible')
    raw = base64.b64decode(blob[3:])
    return AESGCM(cle()).decrypt(raw[:12], raw[12:], aad.encode()).decode()
