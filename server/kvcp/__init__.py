"""kstore vCenter Plugin : remote plugin du vSphere Client qui pilote un ou plusieurs systèmes kstore."""
import os as _os


def _version() -> str:
    """Version : fichier VERSION posé par la construction (appliance), sinon KVCP_VERSION (développement)."""
    try:
        with open(_os.path.join(_os.path.dirname(__file__), 'VERSION'), encoding='ascii') as f:
            return f.read().strip()
    except OSError:
        return _os.environ.get('KVCP_VERSION', '1.0.0')


__version__ = _version()
EXTENSION_KEY = 'io.github.gregoryrochevirt.kstore-vcenter'
