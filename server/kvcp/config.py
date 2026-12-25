"""Emplacements et réglages de l'appliance (surchargeables par l'environnement, pour les tests)."""
from __future__ import annotations

import json
import os

ETC = os.environ.get('KVCP_ETC', '/etc/kstore-vcenter')
VAR = os.environ.get('KVCP_VAR', '/var/lib/kstore-vcenter')
DB = os.path.join(VAR, 'kvcp.db')
CLE = os.path.join(VAR, 'cle-donnees')          # clé AES-256 des secrets au repos (0600)
OVA_CACHE = os.path.join(VAR, 'ova')
TLS_CERT = os.path.join(ETC, 'tls', 'serveur.crt')
TLS_KEY = os.path.join(ETC, 'tls', 'serveur.key')
REGLAGES = os.path.join(ETC, 'reglages.json')

MAJ = os.path.join(VAR, 'maj')                  # dépôt des mises à jour de l'appliance (lu par kstore-vcenter-maj)
APP = os.environ.get('KVCP_APP', '/opt/kstore-vcenter')   # versions installées (APP/versions/<v>, APP/courant)

# dépôt public des versions du plugin (mise à jour de l'appliance)
KVCP_REPO = os.environ.get('KVCP_REPO', 'gregoryrochevirt/kstore-vcenter')
# dépôt public des versions de kstore (assistant de déploiement)
GITHUB_REPO = os.environ.get('KVCP_GITHUB_REPO', 'gregoryrochevirt/kstore')


def reglages() -> dict:
    """Réglages de l'appliance (adresse publiée vers vCenter, port) ; défauts sûrs si le fichier manque."""
    d = {'adresse': None, 'port': 8443}
    try:
        with open(REGLAGES, encoding='utf-8') as f:
            d.update(json.load(f))
    except (OSError, ValueError):
        pass
    return d


def ecrire_reglages(d: dict) -> None:
    os.makedirs(ETC, exist_ok=True)
    tmp = REGLAGES + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, REGLAGES)
