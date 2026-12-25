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


# privilèges vCenter du compte d'enregistrement (rôle Administrateur, ou rôle dédié avec ces trois privilèges,
# attribué à la racine du vCenter et propagé aux enfants)
PRIVILEGES_ENREGISTREMENT = ('Extension.Register', 'Extension.Update', 'Extension.Unregister')


class ErreurEnregistrement(Exception):
    code = 'vcenter.erreur'

    def detail(self) -> dict:
        return {'code': self.code, 'message': str(self)}


class ErreurDroits(ErreurEnregistrement):
    """vim.fault.NoPermission : le compte n'a pas le privilège demandé par vCenter."""
    code = 'vcenter.droits'

    def __init__(self, compte: str, privileges: list[str], objet: str, operation: str):
        self.compte, self.privileges, self.objet, self.operation = compte, privileges, objet, operation
        super().__init__(
            f'le compte vCenter « {compte} » n\'a pas le privilège {", ".join(privileges) or "demandé"} '
            f'({operation}, objet {objet}). Il lui faut le rôle Administrateur, ou un rôle avec les privilèges '
            f'{", ".join(PRIVILEGES_ENREGISTREMENT)}, attribué à la racine du vCenter avec « Propager vers les '
            'enfants » (docs/installation.md, « Compte d\'enregistrement »)')

    def detail(self) -> dict:
        return {'code': self.code, 'message': str(self), 'compte': self.compte, 'privileges': self.privileges,
                'objet': self.objet, 'operation': self.operation, 'requis': list(PRIVILEGES_ENREGISTREMENT)}


def _droits(e, compte: str, operation: str) -> ErreurDroits:
    privs = []
    for m in getattr(e, 'missingPrivileges', None) or []:
        privs += list(getattr(m, 'privileges', None) or [])
    if getattr(e, 'privilegeId', None) and e.privilegeId not in privs:
        privs.insert(0, e.privilegeId)
    o = getattr(e, 'object', None)
    objet = getattr(o, '_moId', None) or (str(o) if o is not None else 'racine du vCenter')
    if objet == 'ExtensionManager':
        objet = 'racine du vCenter (ExtensionManager)'
    return ErreurDroits(compte, privs, objet, operation)


def detail_erreur(e: Exception, compte: str = '') -> dict:
    """Erreur → {code, message, …} lisible, jamais une trace pyVmomi brute."""
    if isinstance(e, ErreurEnregistrement):
        return e.detail()
    if isinstance(e, vim.fault.NoPermission):
        return _droits(e, compte, 'vCenter').detail()
    if isinstance(e, tlspin.EmpreinteInattendue):
        return {'code': 'vcenter.empreinte', 'message': f'le certificat présenté par vCenter a changé ({e.vue})',
                'empreinte': e.vue}
    msg = getattr(e, 'msg', None) or (str(e).splitlines()[0] if str(e) else type(e).__name__)
    if isinstance(e, OSError):
        return {'code': 'vcenter.injoignable', 'message': f'vCenter injoignable : {msg}', 'cible': 'vCenter',
                'raison': str(msg)}
    return {'code': 'vcenter.erreur', 'message': str(msg)[:500]}


def connecter(hote: str, utilisateur: str, mdp: str, empreinte_vc: str, port: int = 443):
    try:
        return SmartConnect(host=hote, port=port, user=utilisateur, pwd=mdp, sslContext=tlspin.contexte_sans_ca(),
                            thumbprint=tlspin.normaliser(empreinte_vc).replace(':', '').lower())
    except vim.fault.InvalidLogin:
        raise ErreurEnregistrement('identifiants vCenter refusés') from None
    except vim.fault.NoPermission as e:
        raise _droits(e, utilisateur, 'connexion') from None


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


def enregistrer(si, adresse: str, port: int, acteur: str, hote_vc: str, empreinte_vc: str, port_vc: int = 443,
                compte: str = '', lire_service: bool = True) -> dict:
    """Enregistre (ou met à jour) l'extension avec le certificat actuel du serveur du plugin. lire_service=False :
    premier démarrage, le service web n'est pas encore lancé (unité ordonnée avant lui) : empreinte prise dans le
    fichier du certificat au lieu de l'adresse publiée."""
    with open(config.TLS_CERT) as f:
        pem = f.read()
    import hashlib, ssl
    der = ssl.PEM_cert_to_DER_cert(pem)
    emp_fichier = tlspin.formater(hashlib.sha256(der).digest())
    emp = tlspin.lire_certificat(adresse, port)[0] if lire_service else emp_fichier
    if emp_fichier != emp:
        raise ErreurEnregistrement(f'{adresse}:{port} ne présente pas le certificat de cette appliance ({emp})')
    em = si.content.extensionManager
    ext = extension(adresse, port, emp, pem)
    compte = compte or _compte(si)
    try:
        if em.FindExtension(EXTENSION_KEY):
            em.UpdateExtension(ext)
            action = 'mis à jour'
        else:
            em.RegisterExtension(ext)
            action = 'enregistré'
    except vim.fault.NoPermission as e:
        raise _droits(e, compte, 'enregistrement de l\'extension') from None
    a = si.content.about
    store.x('INSERT OR REPLACE INTO vcenter(guid, hote, port, empreinte, nom, enregistre_le, version_plugin) '
            'VALUES(?,?,?,?,?,?,?)', (a.instanceUuid, hote_vc, port_vc, tlspin.normaliser(empreinte_vc), a.fullName,
                                      time.time(), __version__))
    store.audit(acteur, 'vcenter.enregistrement', a.instanceUuid, 'ok', {'url': url_manifeste(adresse, port)})
    return {'action': action, 'guid': a.instanceUuid, 'vcenter': a.fullName, 'url': url_manifeste(adresse, port),
            'empreinte': emp}


def desenregistrer(si, acteur: str) -> dict:
    em = si.content.extensionManager
    a = si.content.about
    present = bool(em.FindExtension(EXTENSION_KEY))
    if present:
        try:
            em.UnregisterExtension(EXTENSION_KEY)
        except vim.fault.NoPermission as e:
            raise _droits(e, _compte(si), 'retrait de l\'extension') from None
    store.x('DELETE FROM vcenter WHERE guid=?', (a.instanceUuid,))
    store.audit(acteur, 'vcenter.desenregistrement', a.instanceUuid, 'ok' if present else 'absent')
    return {'retire': present, 'guid': a.instanceUuid}


def _compte(si) -> str:
    try:
        return si.content.sessionManager.currentSession.userName
    except Exception:  # noqa: BLE001 — affichage seulement
        return '?'


def etat(si) -> dict:
    e = si.content.extensionManager.FindExtension(EXTENSION_KEY)
    if not e:
        return {'enregistre': False}
    return {'enregistre': True, 'version': e.version, 'url': e.client[0].url if e.client else None,
            'empreinte': e.server[0].serverThumbprint if e.server else None,
            'certificat': bool(getattr(e.server[0], 'serverCertificate', None)) if e.server else False}
