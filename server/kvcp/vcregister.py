"""Enregistrement du plugin dans vCenter (ExtensionManager) : manifeste, empreinte SHA-256 ET certificat complet du
serveur du plugin (recommandation VMware, certificat exigé à terme), privilèges propres au plugin (rôles vCenter)."""
from __future__ import annotations

import datetime
import time

from pyVim.connect import Disconnect, SmartConnect
from pyVmomi import vim

from . import EXTENSION_KEY, __version__, config, store, tlspin

SOCIETE = 'kstore'
LIBELLE = {'en': 'kstore vCenter Plugin', 'fr': 'kstore vCenter Plugin'}
RESUME = {'en': 'Provision and protect kstore datastores, deploy kstore appliances and HA clusters.',
          'fr': 'Provisionner et protéger des datastores kstore, déployer des kstore et des clusters HA.'}
GROUPE = 'KstoreVcenter'
PRIVILEGES = {
    'KstoreVcenter.Systemes': ('Manage kstore systems', 'Add and remove kstore systems in the plug-in',
                               'Gérer les systèmes kstore', 'Ajouter et retirer des systèmes kstore dans le plugin'),
    'KstoreVcenter.Provisionner': ('Provision kstore datastores',
                                   'Create, expand, present and delete kstore datastores, manage their snapshots',
                                   'Provisionner des datastores kstore',
                                   'Créer, agrandir, présenter et supprimer des datastores kstore, gérer leurs snapshots'),
    'KstoreVcenter.Deployer': ('Deploy kstore', 'Deploy kstore appliances and kstore HA clusters',
                               'Déployer kstore', 'Déployer des kstore et des clusters HA kstore'),
}


class ErreurEnregistrement(Exception):
    pass


def connecter(hote: str, utilisateur: str, mdp: str, empreinte_vc: str, port: int = 443):
    try:
        return SmartConnect(host=hote, port=port, user=utilisateur, pwd=mdp, sslContext=tlspin.contexte_sans_ca(),
                            thumbprint=tlspin.normaliser(empreinte_vc).replace(':', '').lower())
    except vim.fault.InvalidLogin:
        raise ErreurEnregistrement('identifiants vCenter refusés') from None


def url_manifeste(adresse: str, port: int) -> str:
    return f'https://{adresse}:{port}/kvcp/plugin.json'


def extension(adresse: str, port: int, empreinte: str, pem: str | None, version: str = __version__) -> vim.Extension:
    url = url_manifeste(adresse, port)
    desc = vim.Description(label=LIBELLE['en'], summary=RESUME['en'])
    srv = vim.Extension.ServerInfo(url=url, description=desc, company=SOCIETE, type='MANIFEST_SERVER',
                                   adminEmail=['kstore-vcenter@users.noreply.github.com'],
                                   serverThumbprint=empreinte)
    if pem and 'serverCertificate' in [p.name for p in vim.Extension.ServerInfo._GetPropertyList()]:
        srv.serverCertificate = pem
    cli = vim.Extension.ClientInfo(version=version, description=desc, company=SOCIETE,
                                   type='vsphere-client-remote', url=url)
    ressources = []
    for loc, i in (('en', 0), ('fr', 2)):
        data = [vim.KeyValue(key=f'{GROUPE}.label', value='kstore'),
                vim.KeyValue(key=f'{GROUPE}.summary', value='kstore vCenter Plugin')]
        for pid, t in PRIVILEGES.items():
            data += [vim.KeyValue(key=f'{pid}.label', value=t[i]), vim.KeyValue(key=f'{pid}.summary', value=t[i + 1])]
        ressources.append(vim.Extension.ResourceInfo(locale=loc, module='privilege', data=data))
    return vim.Extension(key=EXTENSION_KEY, version=version, company=SOCIETE, description=desc,
                         server=[srv], client=[cli], shownInSolutionManager=False,
                         lastHeartbeatTime=datetime.datetime.now(datetime.timezone.utc),
                         privilegeList=[vim.Extension.PrivilegeInfo(privID=p, privGroupName=GROUPE) for p in PRIVILEGES],
                         resourceList=ressources)


def enregistrer(si, adresse: str, port: int, acteur: str, hote_vc: str, empreinte_vc: str) -> dict:
    """Enregistre (ou met à jour) l'extension avec le certificat actuel du serveur du plugin."""
    with open(config.TLS_CERT) as f:
        pem = f.read()
    emp = tlspin.lire_certificat(adresse, port)[0]
    import hashlib, ssl
    der = ssl.PEM_cert_to_DER_cert(pem)
    if tlspin.formater(hashlib.sha256(der).digest()) != emp:
        raise ErreurEnregistrement(f'{adresse}:{port} ne présente pas le certificat de cette appliance ({emp})')
    em = si.content.extensionManager
    ext = extension(adresse, port, emp, pem)
    if em.FindExtension(EXTENSION_KEY):
        em.UpdateExtension(ext)
        action = 'mis à jour'
    else:
        em.RegisterExtension(ext)
        action = 'enregistré'
    a = si.content.about
    store.x('INSERT OR REPLACE INTO vcenter(guid, hote, port, empreinte, nom, enregistre_le, version_plugin) '
            'VALUES(?,?,?,?,?,?,?)', (a.instanceUuid, hote_vc, 443, tlspin.normaliser(empreinte_vc), a.fullName,
                                      time.time(), __version__))
    store.audit(acteur, 'vcenter.enregistrement', a.instanceUuid, 'ok', {'url': url_manifeste(adresse, port)})
    return {'action': action, 'guid': a.instanceUuid, 'vcenter': a.fullName, 'url': url_manifeste(adresse, port),
            'empreinte': emp}


def desenregistrer(si, acteur: str) -> dict:
    em = si.content.extensionManager
    a = si.content.about
    present = bool(em.FindExtension(EXTENSION_KEY))
    if present:
        em.UnregisterExtension(EXTENSION_KEY)
    store.x('DELETE FROM vcenter WHERE guid=?', (a.instanceUuid,))
    store.audit(acteur, 'vcenter.desenregistrement', a.instanceUuid, 'ok' if present else 'absent')
    return {'retire': present, 'guid': a.instanceUuid}


def etat(si) -> dict:
    e = si.content.extensionManager.FindExtension(EXTENSION_KEY)
    if not e:
        return {'enregistre': False}
    return {'enregistre': True, 'version': e.version, 'url': e.client[0].url if e.client else None,
            'empreinte': e.server[0].serverThumbprint if e.server else None,
            'certificat': bool(getattr(e.server[0], 'serverCertificate', None)) if e.server else False}
