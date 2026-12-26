"""QR code SVG (côté serveur) de l'URI otpauth:// d'un compte TOTP.

Bibliothèque « qrcode » (BSD) : paquet Debian python3-qrcode s'il est installé, sinon copie embarquée dans le paquet
du serveur (kvcp/_vendor/qrcode, posée par appliance/build-ova.sh depuis le même paquet Debian), pour qu'une appliance
mise à jour par un fichier .kvcp (sans nouveau paquet Debian) affiche aussi le QR code. Aucune dépendance à Pillow
(image SvgPathImage)."""
from __future__ import annotations

import io
import os
import re
import sys
import urllib.parse

_VENDOR = os.path.join(os.path.dirname(__file__), '_vendor')


def _module():
    try:
        import qrcode.image.svg  # noqa: F401
    except ImportError:
        if os.path.isdir(os.path.join(_VENDOR, 'qrcode')) and _VENDOR not in sys.path:
            sys.path.append(_VENDOR)
        import qrcode.image.svg  # noqa: F401  — absente : erreur explicite (le QR code est obligatoire)
    import qrcode
    return qrcode


def otpauth(secret: str, utilisateur: str, hote: str = '') -> str:
    """URI otpauth:// (RFC 6238 : SHA-1, 6 chiffres, 30 s) ; libellé « kstore (<hôte>):<compte> » comme kstore."""
    if not re.fullmatch(r'[A-Z2-7]{16,64}', secret or ''):
        raise ValueError('secret TOTP invalide')
    lib = f'kstore ({hote}):{utilisateur}' if hote else f'kstore:{utilisateur}'
    return (f'otpauth://totp/{urllib.parse.quote(lib)}?secret={secret}&issuer=kstore&algorithm=SHA1'
            '&digits=6&period=30')


def svg(donnees: str) -> str:
    """SVG du QR code (chemin noir, fond transparent : l'interface le pose sur un cadre blanc)."""
    qrcode = _module()
    img = qrcode.make(donnees, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf)
    t = buf.getvalue().decode()
    return t[t.index('<svg'):]
