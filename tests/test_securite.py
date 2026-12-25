"""Secrets au repos (AES-256-GCM lié à l'enregistrement) et empreintes TLS épinglées."""
import os
import socket
import ssl
import subprocess
import threading

import pytest
from cryptography.exceptions import InvalidTag

from kvcp import crypto, tlspin


def test_chiffrement_aller_retour():
    b = crypto.chiffrer('jeton-secret', 'systeme:1')
    assert b.startswith('v1:') and 'jeton-secret' not in b
    assert crypto.dechiffrer(b, 'systeme:1') == 'jeton-secret'


def test_chiffrement_lie_a_l_enregistrement():
    b = crypto.chiffrer('jeton-secret', 'systeme:1')
    with pytest.raises(InvalidTag):
        crypto.dechiffrer(b, 'systeme:2')


def test_cle_privee():
    crypto.chiffrer('x', 'y')
    from kvcp import config
    assert os.stat(config.CLE).st_mode & 0o077 == 0


def test_normaliser():
    h = 'b0ebe3a597bbb34e2ba78e66010d7711da0b947f26e781e8715e567c17d89873'
    assert tlspin.normaliser(h) == ':'.join(h.upper()[i:i + 2] for i in range(0, 64, 2))
    with pytest.raises(ValueError):
        tlspin.normaliser('abcd')
    assert len(tlspin.empreintes(f'{h}, {h.upper()}')) == 2


def _serveur(tmp_path):
    """Serveur TLS local à certificat auto-signé ; renvoie (port, empreinte)."""
    cle, crt = tmp_path / 'k.pem', tmp_path / 'c.pem'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', cle, '-out', crt,
                    '-days', '1', '-subj', '/CN=kvcp-test', '-addext', 'subjectAltName=IP:127.0.0.1'],
                   check=True, capture_output=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, cle)
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    s.listen(4)

    def boucle():
        for _ in range(4):
            try:
                c, _a = s.accept()
                with ctx.wrap_socket(c, server_side=True) as t:
                    t.recv(1024)
                    t.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok')
            except (OSError, ssl.SSLError):
                pass
    threading.Thread(target=boucle, daemon=True).start()
    port = s.getsockname()[1]
    vue, pem = tlspin.lire_certificat('127.0.0.1', port)
    assert 'kvcp-test' in tlspin.decrire(pem)
    return port, vue


def test_epinglage(tmp_path):
    port, bonne = _serveur(tmp_path)
    c = tlspin.ConnexionEpinglee('127.0.0.1', port, bonne)
    c.request('GET', '/')
    assert c.getresponse().read() == b'ok'
    fausse = ':'.join(['00'] * 32)
    c = tlspin.ConnexionEpinglee('127.0.0.1', port, fausse)
    with pytest.raises(tlspin.EmpreinteInattendue):
        c.request('GET', '/')


def test_adresses_multiples():
    from kvcp import systemes
    assert systemes.valider_adresse(' 198.51.100.142, 198.51.100.143 ,198.51.100.142', 443) == ('198.51.100.142,198.51.100.143', 443)
    with pytest.raises(systemes.ErreurSysteme):
        systemes.valider_adresse('a,b,c,d,e', 443)
    with pytest.raises(systemes.ErreurSysteme):
        systemes.valider_adresse('mauvais nom', 443)


def test_bascule_adresse(tmp_path):
    """Première adresse injoignable : le client passe à la suivante (même certificat épinglé)."""
    from kvcp import kstore
    port, emp = _serveur(tmp_path)
    k = kstore.Kstore('127.0.0.2,127.0.0.1', port, emp, timeout=2)
    k.adresses = ['127.0.0.9', '127.0.0.1']; k.adresse = '127.0.0.9'
    st, j, _ = k.requete('GET', '/')
    assert st == 200 and k.adresse == '127.0.0.1'


def test_jetons_par_noeud():
    from kvcp import systemes, kstore
    a, b = 'a' * 24, 'b' * 24
    assert systemes.valider_jetons(f' {a} , {b} ', '10.0.0.1,10.0.0.2') == f'{a},{b}'
    with pytest.raises(systemes.ErreurSysteme):
        systemes.valider_jetons(a, '10.0.0.1,10.0.0.2')          # un seul jeton pour deux nœuds : refusé
    with pytest.raises(systemes.ErreurSysteme):
        systemes.valider_jetons(f'{a},{b}', '10.0.0.1')
    with pytest.raises(systemes.ErreurSysteme):
        systemes.valider_jetons('court', '10.0.0.1')
    k = kstore.Kstore('10.0.0.1,10.0.0.2', 443, 'AA', f'{a},{b}')
    assert k.jeton == a
    k.ordonner('10.0.0.2')
    assert k.jeton == b and k.adresse == '10.0.0.2'
    assert systemes.valider_un(f'{a},{b}', '10.0.0.1,10.0.0.2', '10.0.0.2') == b
