"""Fichiers de mise à jour .kvcp : structure, empreintes internes, version."""
import hashlib
import io
import tarfile

import pytest

from kvcp import maj


def _kvcp(version='9.9.9', fichiers=None, sums=None, extra=None):
    fichiers = fichiers or {'kvcp/VERSION': version.encode() + b'\n', 'kvcp/app.py': b'# app\n'}
    if sums is None:
        sums = ''.join(f'{hashlib.sha256(d).hexdigest()}  {n}\n' for n, d in fichiers.items())
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode='w:gz') as t:
        for n, d in {**fichiers, 'SHA256SUMS': sums.encode(), **(extra or {})}.items():
            i = tarfile.TarInfo(n)
            i.size = len(d)
            t.addfile(i, io.BytesIO(d))
    return b.getvalue()


def test_valide():
    assert maj.controler(_kvcp(), 'kstore-vcenter-9.9.9.kvcp') == '9.9.9'


def test_nom_invalide():
    with pytest.raises(maj.ErreurMaj):
        maj.controler(_kvcp(), 'autre.tar.gz')


def test_version_differente():
    with pytest.raises(maj.ErreurMaj, match='version'):
        maj.controler(_kvcp('9.9.9'), 'kstore-vcenter-9.9.8.kvcp')


def test_empreinte_fausse():
    f = {'kvcp/VERSION': b'9.9.9\n', 'kvcp/app.py': b'# app\n'}
    sums = f'{hashlib.sha256(b"x").hexdigest()}  kvcp/app.py\n{hashlib.sha256(f["kvcp/VERSION"]).hexdigest()}  kvcp/VERSION\n'
    with pytest.raises(maj.ErreurMaj, match='empreinte'):
        maj.controler(_kvcp(fichiers=f, sums=sums), 'kstore-vcenter-9.9.9.kvcp')


def test_chemin_interdit():
    with pytest.raises(maj.ErreurMaj, match='chemin'):
        maj.controler(_kvcp(extra={'../etc/passwd': b'x'}), 'kstore-vcenter-9.9.9.kvcp')


def test_fichier_non_couvert():
    with pytest.raises(maj.ErreurMaj):
        maj.controler(_kvcp(extra={'kvcp/ajout.py': b'x'}), 'kstore-vcenter-9.9.9.kvcp')


def test_depot(tmp_path, monkeypatch):
    from kvcp import config
    monkeypatch.setattr(config, 'MAJ', str(tmp_path))
    d = _kvcp()
    with pytest.raises(maj.ErreurMaj, match='SHA-256'):
        maj.deposer(d, 'kstore-vcenter-9.9.9.kvcp', '0' * 64, 'test')
    r = maj.deposer(d, 'kstore-vcenter-9.9.9.kvcp', hashlib.sha256(d).hexdigest(), 'test')
    assert r['version'] == '9.9.9' and (tmp_path / 'demande.json').exists()


def test_version_anterieure_refusee(tmp_path, monkeypatch):
    from kvcp import config
    monkeypatch.setattr(config, 'MAJ', str(tmp_path))
    d = _kvcp('0.0.1')
    with pytest.raises(maj.ErreurMaj, match='antérieure'):
        maj.deposer(d, 'kstore-vcenter-0.0.1.kvcp', hashlib.sha256(d).hexdigest(), 'test')
