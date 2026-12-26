"""QR code de l'écran « Accès administrateur » (1.1.5) : SVG généré côté serveur, URI otpauth au format de kstore."""
import pytest

from kvcp import kcfg, qr


def test_otpauth_format():
    s = kcfg.totp_nouveau()
    u = qr.otpauth(s, 'kstore-admin', 'kstore-exemple-01')
    assert u == (f'otpauth://totp/kstore%20%28kstore-exemple-01%29%3Akstore-admin?secret={s}&issuer=kstore'
                 '&algorithm=SHA1&digits=6&period=30')
    assert qr.otpauth(s, 'kstore-admin').startswith('otpauth://totp/kstore%3Akstore-admin?')


@pytest.mark.parametrize('mauvais', ['', 'abc', 'A' * 15, 'ABCDEFGH0123456789', 'A' * 65])
def test_otpauth_secret_refuse(mauvais):
    with pytest.raises(ValueError):
        qr.otpauth(mauvais, 'kstore-admin')


def test_svg_genere():
    t = qr.svg(qr.otpauth(kcfg.totp_nouveau(), 'kstore-admin', 'k1'))
    assert t.startswith('<svg') and t.rstrip().endswith('</svg>')
    assert '<path' in t and '<script' not in t
