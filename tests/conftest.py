"""Environnement de test : dossiers de l'appliance dans un répertoire temporaire, paquet server/ importable."""
import os
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix='kvcp-test-')
os.environ['KVCP_ETC'] = os.path.join(_TMP, 'etc')
os.environ['KVCP_VAR'] = os.path.join(_TMP, 'var')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
