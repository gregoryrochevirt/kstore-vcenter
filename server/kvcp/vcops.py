"""Opérations vCenter du plugin (pyVmomi, session de l'utilisateur) : inventaire, NFS, iSCSI logiciel, VMFS,
bonnes pratiques hôte. Aucune opération ne vise un objet que l'utilisateur n'a pas choisi dans le vSphere Client."""
from __future__ import annotations

import re
import time

from pyVmomi import vim, vmodl

URN = re.compile(r'^urn:vmomi:([A-Za-z]+):([A-Za-z0-9_-]+):([0-9A-Fa-f-]{36})$')
TYPES = {'ClusterComputeResource': vim.ClusterComputeResource, 'HostSystem': vim.HostSystem,
         'Datastore': vim.Datastore, 'Datacenter': vim.Datacenter, 'ComputeResource': vim.ComputeResource,
         'VirtualMachine': vim.VirtualMachine, 'Folder': vim.Folder, 'ResourcePool': vim.ResourcePool,
         'Network': vim.Network, 'DistributedVirtualPortgroup': vim.dvs.DistributedVirtualPortgroup}


class ErreurVc(Exception):
    pass


# ----------------------------------------------------------------------------------------------- identifiants
def analyser_urn(urn: str) -> tuple[str, str, str]:
    m = URN.match(urn or '')
    if not m:
        raise ErreurVc(f'identifiant d\'objet vSphere invalide : {urn!r}')
    return m[1], m[2], m[3]


def objet(si, urn: str):
    t, moid, _ = analyser_urn(urn)
    if t not in TYPES:
        raise ErreurVc(f'type d\'objet non pris en charge : {t}')
    o = TYPES[t](moid, si._stub)
    try:
        o.name
    except vmodl.fault.ManagedObjectNotFound:
        raise ErreurVc(f'objet {moid} introuvable') from None
    return o


def urn(o, guid: str) -> str:
    return f'urn:vmomi:{o._wsdlName}:{o._moId}:{guid}'


def hotes_de(o) -> list:
    if isinstance(o, vim.HostSystem):
        return [o]
    if isinstance(o, vim.ComputeResource):
        return list(o.host)
    if isinstance(o, vim.Datastore):
        return [m.key for m in o.host]
    raise ErreurVc('cluster, hôte ou datastore attendu')


def cluster_de(h):
    p = h.parent
    return p if isinstance(p, vim.ClusterComputeResource) else None


def datacenter_de(o):
    p = o
    while p is not None and not isinstance(p, vim.Datacenter):
        p = p.parent
    return p


# ----------------------------------------------------------------------------------------------- inventaire
def hba_logiciel(h):
    for a in h.config.storageDevice.hostBusAdapter:
        if isinstance(a, vim.host.InternetScsiHba) and a.isSoftwareBased:
            return a
    return None


def infos_hote(h, guid: str) -> dict:
    cfg = h.config
    vmk = []
    if cfg:
        for v in cfg.network.vnic:
            vmk.append({'device': v.device, 'portgroup': v.portgroup, 'ip': v.spec.ip.ipAddress,
                        'masque': v.spec.ip.subnetMask, 'mtu': v.spec.mtu})
    hba = hba_logiciel(h) if cfg else None
    return {'id': urn(h, guid), 'nom': h.name, 'connexion': str(h.runtime.connectionState),
            'maintenance': bool(h.runtime.inMaintenanceMode), 'version': cfg.product.version if cfg else None,
            'vmk': vmk, 'iscsi': {'device': hba.device, 'iqn': hba.iScsiName} if hba else None}


def ips_hote(h) -> list[str]:
    return [v.spec.ip.ipAddress for v in h.config.network.vnic if v.spec.ip.ipAddress]


def datastore_infos(ds, guid: str) -> dict:
    s = ds.summary
    d = {'id': urn(ds, guid), 'nom': ds.name, 'type': s.type, 'capacite': s.capacity, 'libre': s.freeSpace,
         'accessible': bool(s.accessible), 'hotes': [m.key.name for m in ds.host],
         'vms': len(ds.vm), 'nfs': None, 'naa': []}
    info = ds.info
    if isinstance(info, vim.host.NasDatastoreInfo):
        d['nfs'] = {'serveur': info.nas.remoteHost, 'chemin': info.nas.remotePath,
                    'serveurs': list(info.nas.remoteHostNames or [info.nas.remoteHost])}
    elif isinstance(info, vim.host.VmfsDatastoreInfo):
        d['naa'] = [e.diskName for e in info.vmfs.extent]
        d['uuid'] = info.vmfs.uuid
    return d


def vms_sur(ds) -> list[str]:
    return sorted(v.name for v in ds.vm)


# ----------------------------------------------------------------------------------------------- NFS
def monter_nfs(h, nom: str, serveur: str, chemin: str):
    """Monte l'export NFS 3 sur un hôte (déjà monté : rien à faire)."""
    for ds in h.datastore:
        i = ds.info
        if isinstance(i, vim.host.NasDatastoreInfo) and i.nas.remoteHost == serveur and i.nas.remotePath == chemin:
            if ds.name != nom:
                raise ErreurVc(f'{h.name} : {serveur}:{chemin} déjà monté sous le nom {ds.name}')
            return ds
    spec = vim.host.NasVolume.Specification(remoteHost=serveur, remotePath=chemin, localPath=nom,
                                            accessMode='readWrite', type='NFS')
    try:
        return h.configManager.datastoreSystem.CreateNasDatastore(spec)
    except vim.fault.DuplicateName:
        raise ErreurVc(f'{h.name} : un datastore {nom} existe déjà') from None
    except vmodl.MethodFault as e:
        raise ErreurVc(f'{h.name} : montage NFS {serveur}:{chemin} refusé : {e.msg}') from None


def demonter(h, ds) -> None:
    try:
        h.configManager.datastoreSystem.RemoveDatastore(ds)
    except vmodl.MethodFault as e:
        raise ErreurVc(f'{h.name} : démontage de {ds.name} refusé : {e.msg}') from None


# ----------------------------------------------------------------------------------------------- iSCSI
def activer_iscsi(h):
    """Adaptateur iSCSI logiciel activé (créé au besoin) ; renvoie l'adaptateur."""
    hba = hba_logiciel(h)
    if hba:
        return hba
    ss = h.configManager.storageSystem
    ss.UpdateSoftwareInternetScsiEnabled(True)
    for _ in range(30):
        hba = hba_logiciel(h)
        if hba:
            return hba
        time.sleep(1)
    raise ErreurVc(f'{h.name} : adaptateur iSCSI logiciel non créé')


def ajouter_cibles(h, hba, cibles: list[tuple[str, int, str]]) -> int:
    """Cibles statiques (adresse, port, IQN) ; renvoie le nombre de cibles ajoutées."""
    existantes = {(t.address, t.port, t.iScsiName) for t in (hba.configuredStaticTarget or [])}
    nv = [vim.host.InternetScsiHba.StaticTarget(address=a, port=p, iScsiName=q)
          for a, p, q in cibles if (a, p, q) not in existantes]
    if nv:
        h.configManager.storageSystem.AddInternetScsiStaticTargets(hba.device, nv)
    return len(nv)


def retirer_cibles(h, iqn: str) -> int:
    hba = hba_logiciel(h)
    if not hba:
        return 0
    v = [t for t in (hba.configuredStaticTarget or []) if t.iScsiName == iqn]
    if v:
        h.configManager.storageSystem.RemoveInternetScsiStaticTargets(
            hba.device, [vim.host.InternetScsiHba.StaticTarget(address=t.address, port=t.port, iScsiName=t.iScsiName)
                         for t in v])
    return len(v)


def rescan(h) -> None:
    ss = h.configManager.storageSystem
    ss.RescanAllHba()
    ss.RescanVmfs()


def lun(h, naa: str):
    for x in h.config.storageDevice.scsiLun:
        if x.canonicalName == naa:
            return x
    return None


def detache(x) -> bool:
    """LUN à l'état « off » : détaché sur l'hôte (DetachScsiLun), état persistant dans la configuration ESXi."""
    return 'off' in list(x.operationalState or [])


def attendre_lun(h, naa: str, delai: float = 60):
    """Attend le LUN sur l'hôte. Un LUN détaché (même naa qu'un volume supprimé auparavant dont l'état détaché est
    resté sur l'hôte) est rattaché : sinon il n'apparaît pas dans les disques disponibles pour VMFS."""
    fin = time.time() + delai
    while time.time() < fin:
        x = lun(h, naa)
        if x and detache(x):
            try:
                h.configManager.storageSystem.AttachScsiLun(x.uuid)
            except vmodl.MethodFault as e:
                raise ErreurVc(f'{h.name} : rattachement du LUN détaché {naa} refusé : {e.msg}') from None
            rescan(h)
            x = lun(h, naa)
        if x and not detache(x):
            return x
        time.sleep(3)
        rescan(h)
    raise ErreurVc(f'{h.name} : LUN {naa} non visible après le rescan (ACL, réseau ou cible iSCSI)')


def creer_vmfs(h, nom: str, naa: str):
    dss = h.configManager.datastoreSystem
    disque = next((d for d in dss.QueryAvailableDisksForVmfs() if d.canonicalName == naa), None)
    if not disque:
        raise ErreurVc(f'{h.name} : LUN {naa} absent des disques disponibles pour VMFS (déjà utilisé ?)')
    opts = dss.QueryVmfsDatastoreCreateOptions(disque.devicePath, 6)
    if not opts:
        raise ErreurVc(f'{h.name} : aucune option de création VMFS pour {naa}')
    spec = opts[0].spec
    spec.vmfs.volumeName = nom
    try:
        return dss.CreateVmfsDatastore(spec)
    except vim.fault.DuplicateName:
        raise ErreurVc(f'un datastore {nom} existe déjà') from None


def etendre_vmfs(h, ds) -> bool:
    dss = h.configManager.datastoreSystem
    opts = dss.QueryVmfsDatastoreExpandOptions(ds)
    if not opts:
        return False
    dss.ExpandVmfsDatastore(ds, opts[0].spec)
    return True


def detacher_lun(h, naa: str) -> bool:
    x = lun(h, naa)
    if not x:
        return False
    try:
        h.configManager.storageSystem.DetachScsiLun(x.uuid)
    except vmodl.MethodFault as e:
        raise ErreurVc(f'{h.name} : détachement du LUN {naa} refusé : {e.msg}') from None
    return True


def supprimer_lun_detache(h, naa: str) -> None:
    """Oublie un LUN détaché après le retrait de la cible (équivalent de esxcli storage core device detached remove).

    Le LUN a déjà disparu de la liste de l'hôte à ce stade : l'état se retire par son nom canonique (naa), sans le
    chercher dans storageDevice.scsiLun. Sans ce retrait, un volume recréé sous le même nom (même naa) reviendrait
    détaché (« off ») sur l'hôte."""
    try:
        h.configManager.storageSystem.DeleteScsiLunState(naa)
    except vmodl.MethodFault:
        pass


# ----------------------------------------------------------------------------------------------- UNMAP (VMFS 6)
# Récupération d'espace : priorité (none / low) et méthode (vitesse fixe en Mo/s ou plage dynamique) du VMFS 6
# (HostStorageSystem.UpdateVmfsUnmapPriority / UpdateVmfsUnmapBandwidth), récupération immédiate
# (HostStorageSystem.UnmapVmfsVolumeEx_Task). Bornes de la documentation vSphere « Space Reclamation Requests from
# VMFS Datastores » : vitesse fixe de 100 à 2000 Mo/s.
UNMAP_PRIORITES = ('none', 'low')
UNMAP_METHODES = ('fixed', 'dynamic')
UNMAP_MIN, UNMAP_MAX = 100, 2000


def unmap_infos(ds) -> dict | None:
    info = ds.info
    if not isinstance(info, vim.host.VmfsDatastoreInfo):
        return None
    v = info.vmfs
    bw = v.unmapBandwidthSpec
    return {'version': v.majorVersion, 'uuid': v.uuid, 'priorite': v.unmapPriority,
            'granularite_octets': v.unmapGranularity * 1024 if v.unmapGranularity else None,
            'methode': bw.policy if bw else None, 'fixe_mo': bw.fixedValue if bw else None,
            'dyn_min_mo': bw.dynamicMin if bw else None, 'dyn_max_mo': bw.dynamicMax if bw else None,
            'possible': (v.majorVersion or 0) >= 6}


def valider_unmap(saisie: dict) -> dict:
    p = str(saisie.get('priorite', ''))
    if p not in UNMAP_PRIORITES:
        raise ErreurVc('priorité de récupération : none ou low')
    m = str(saisie.get('methode') or 'fixed')
    if m not in UNMAP_METHODES:
        raise ErreurVc('méthode de récupération : fixed ou dynamic')
    out = {'priorite': p, 'methode': m}
    try:
        if m == 'fixed':
            out['fixe_mo'] = int(saisie.get('fixe_mo') or 100)
            bornes = [out['fixe_mo']]
        else:
            out['dyn_min_mo'], out['dyn_max_mo'] = int(saisie.get('dyn_min_mo') or 100), int(saisie.get('dyn_max_mo') or 2000)
            bornes = [out['dyn_min_mo'], out['dyn_max_mo']]
            if out['dyn_min_mo'] > out['dyn_max_mo']:
                raise ErreurVc('plage dynamique : minimum supérieur au maximum')
    except (TypeError, ValueError):
        raise ErreurVc('vitesse de récupération : nombre entier de Mo/s') from None
    if any(not UNMAP_MIN <= b <= UNMAP_MAX for b in bornes):
        raise ErreurVc(f'vitesse de récupération : {UNMAP_MIN} à {UNMAP_MAX} Mo/s')
    return out


def regler_unmap(h, ds, saisie: dict) -> dict:
    """Règle la récupération automatique d'un VMFS 6 (réglage du volume : un seul hôte suffit)."""
    u = unmap_infos(ds)
    if not u or not u['possible']:
        raise ErreurVc(f'{ds.name} : récupération automatique réservée aux VMFS 6')
    v = valider_unmap(saisie)
    ss = h.configManager.storageSystem
    ss.UpdateVmfsUnmapPriority(u['uuid'], v['priorite'])
    if v['methode'] == 'fixed':
        spec = vim.host.VmfsVolume.UnmapBandwidthSpec(policy='fixed', fixedValue=v['fixe_mo'], dynamicMin=0,
                                                      dynamicMax=0)
    else:
        spec = vim.host.VmfsVolume.UnmapBandwidthSpec(policy='dynamic', fixedValue=0, dynamicMin=v['dyn_min_mo'],
                                                      dynamicMax=v['dyn_max_mo'])
    ss.UpdateVmfsUnmapBandwidth(u['uuid'], spec)
    return v


def recuperer_maintenant(h, ds):
    """UNMAP immédiat de tout l'espace libre du VMFS (tâche vCenter, sur un hôte qui monte le volume)."""
    u = unmap_infos(ds)
    if not u:
        raise ErreurVc(f'{ds.name} : récupération d\'espace réservée aux datastores VMFS')
    return h.configManager.storageSystem.UnmapVmfsVolumeEx_Task([u['uuid']])


def hote_montant(ds):
    """Premier hôte connecté, hors maintenance, qui monte le datastore."""
    for m in ds.host:
        h = m.key
        if h.runtime.connectionState == 'connected' and not h.runtime.inMaintenanceMode and \
                m.mountInfo.mounted and m.mountInfo.accessible:
            return h
    raise ErreurVc(f'{ds.name} : aucun hôte connecté, hors maintenance, ne monte ce datastore')


# ----------------------------------------------------------------------------------------------- disques d'une VM
def disques_vm(vm) -> list[dict]:
    """Disques virtuels d'une VM : libellé, taille, fichier, datastore (et RDM)."""
    out = []
    for d in vm.config.hardware.device if vm.config else []:
        if not isinstance(d, vim.vm.device.VirtualDisk):
            continue
        b = d.backing
        ds = getattr(b, 'datastore', None)
        out.append({'libelle': d.deviceInfo.label if d.deviceInfo else str(d.key), 'cle': d.key,
                    'taille_octets': d.capacityInBytes or (d.capacityInKB or 0) * 1024,
                    'fichier': getattr(b, 'fileName', ''), 'datastore': ds,
                    'fin': bool(getattr(b, 'thinProvisioned', False)),
                    'rdm': getattr(b, 'lunUuid', None) if isinstance(
                        b, vim.vm.device.VirtualDisk.RawDiskMappingVer1BackingInfo) else None})
    return out


# ----------------------------------------------------------------------------------------------- bonnes pratiques
# Réglages d'hôte recommandés pour un stockage kstore (NFS 3 et iSCSI logiciel). Chaque entrée : clé, valeur,
# portée (nfs / iscsi), redémarrage requis, raison (FR, EN), source.
BONNES_PRATIQUES = [
    {'cle': 'Disk.PathEvalTime', 'valeur': 30, 'type': 'int', 'portee': 'iscsi', 'redemarrage': False,
     'fr': 'Chemin iSCSI réévalué toutes les 30 s (300 par défaut) : reprise rapide après une bascule HA kstore.',
     'en': 'iSCSI paths re-evaluated every 30 s (default 300): fast recovery after a kstore HA failover.',
     'source': 'Broadcom KB 316417'},
    {'cle': 'NFS.MaxVolumes', 'valeur': 256, 'type': 'int', 'mode': 'min', 'portee': 'nfs', 'redemarrage': False,
     'fr': 'Jusqu\'à 256 datastores NFS par hôte.',
     'en': 'Up to 256 NFS datastores per host.',
     'source': 'VMware vSphere Configuration Maximums ; Dell PowerStore Host Configuration Guide'},
    {'cle': 'Net.TcpipHeapSize', 'valeur': 32, 'type': 'int', 'mode': 'min', 'portee': 'nfs', 'redemarrage': True,
     'fr': 'Mémoire initiale de la pile TCP/IP adaptée à de nombreux montages NFS.',
     'en': 'Initial TCP/IP stack heap sized for many NFS mounts.',
     'source': 'Broadcom KB 2239 ; Dell PowerStore Host Configuration Guide'},
    {'cle': 'Net.TcpipHeapMax', 'valeur': 512, 'type': 'int', 'mode': 'min', 'portee': 'nfs', 'redemarrage': True,
     'fr': 'Mémoire maximale de la pile TCP/IP adaptée à de nombreux montages NFS.',
     'en': 'Maximum TCP/IP stack heap sized for many NFS mounts.',
     'source': 'Broadcom KB 2239 ; Dell PowerStore Host Configuration Guide'},
    {'cle': 'NFS.HeartbeatFrequency', 'valeur': 12, 'type': 'int', 'portee': 'nfs', 'redemarrage': False,
     'fr': 'Battement NFS toutes les 12 s : la bascule HA kstore (IP flottante) ne déclare pas le datastore perdu.',
     'en': 'NFS heartbeat every 12 s: a kstore HA failover (floating IP) does not mark the datastore lost.',
     'source': 'Broadcom KB 2239'},
    {'cle': 'NFS.HeartbeatTimeout', 'valeur': 5, 'type': 'int', 'portee': 'nfs', 'redemarrage': False,
     'fr': 'Délai d\'un battement NFS : 5 s.',
     'en': 'NFS heartbeat timeout: 5 s.',
     'source': 'Broadcom KB 2239'},
    {'cle': 'NFS.HeartbeatMaxFailures', 'valeur': 10, 'type': 'int', 'portee': 'nfs', 'redemarrage': False,
     'fr': '10 battements manqués (environ 125 s) avant de déclarer le datastore NFS indisponible.',
     'en': '10 missed heartbeats (about 125 s) before an NFS datastore is marked unavailable.',
     'source': 'Broadcom KB 2239'},
    {'cle': 'iscsi:LoginTimeout', 'valeur': 60, 'type': 'int', 'portee': 'iscsi', 'redemarrage': False,
     'fr': 'Connexion iSCSI : 60 s (5 par défaut). VMware renvoie au fournisseur ; la bascule HA de kstore (adresse '
           'flottante reprise par le nœud survivant) dure environ 33 s : le délai doit la couvrir avec une marge. '
           'Même valeur que Dell PowerStore (Pure Storage : 30 s, trop court pour une bascule kstore).',
     'en': 'iSCSI login timeout: 60 s (default 5). VMware defers to the storage vendor; a kstore HA failover (floating '
           'address taken over by the surviving node) takes about 33 s: the timeout must cover it with a margin. Same '
           'value as Dell PowerStore (Pure Storage: 30 s, too short for a kstore failover).',
     'source': 'Best Practices for Running VMware vSphere on iSCSI (renvoi au fournisseur) ; Dell PowerStore Host '
               'Configuration Guide ; durée de bascule kstore HA (environ 33 s)'},
    {'cle': 'iscsi:DelayedAck', 'valeur': False, 'type': 'bool', 'portee': 'iscsi', 'redemarrage': False,
     'fr': 'Accusé de réception TCP différé désactivé sur l\'adaptateur iSCSI (latence en charge). VMware renvoie au '
           'fournisseur ; recommandation kstore, comme Dell et Pure Storage.',
     'en': 'TCP delayed ACK disabled on the iSCSI adapter (latency under load). VMware defers to the storage vendor; '
           'kstore recommendation, as Dell and Pure Storage.',
     'source': 'Best Practices for Running VMware vSphere on iSCSI ; Broadcom KB 1002598 ; Dell PowerStore Host '
               'Configuration Guide'},
]


def _option(h, cle: str):
    try:
        v = h.configManager.advancedOption.QueryOptions(cle)
        return v[0].value if v else None
    except vim.fault.InvalidName:
        return None


def _param_iscsi(hba, cle: str):
    for p in (hba.advancedOptions or []):
        if p.key == cle:
            return p.value
    return None


def _conforme(bp: dict, actuel) -> bool:
    if bp['type'] == 'bool':
        return bool(actuel) == bp['valeur']
    if bp.get('mode') == 'min':           # valeur minimale recommandée : une valeur plus haute convient
        return int(actuel) >= bp['valeur']
    return int(actuel) == bp['valeur']


def analyser_pratiques(h) -> list[dict]:
    hba = hba_logiciel(h)
    out = []
    for bp in BONNES_PRATIQUES:
        if bp['cle'].startswith('iscsi:'):
            actuel = _param_iscsi(hba, bp['cle'][6:]) if hba else None
            applicable = hba is not None
        else:
            actuel = _option(h, bp['cle'])
            applicable = actuel is not None
        out.append(dict(bp, actuel=actuel, applicable=applicable,
                        conforme=applicable and actuel is not None and _conforme(bp, actuel)))
    return out


def appliquer_pratiques(h, cles: list[str]) -> list[str]:
    """Applique les réglages choisis (non conformes seulement) ; renvoie la liste des réglages modifiés."""
    faits = []
    etat = {x['cle']: x for x in analyser_pratiques(h)}
    opts, iscsi = [], []
    for c in cles:
        x = etat.get(c)
        if not x:
            raise ErreurVc(f'réglage inconnu : {c}')
        if not x['applicable'] or x['conforme']:
            continue
        if c.startswith('iscsi:'):
            iscsi.append(vim.host.InternetScsiHba.ParamValue(key=c[6:], value=x['valeur']))
        else:
            # les options avancées entières sont des « long » côté vSphere
            opts.append(vim.option.OptionValue(key=c, value=vmodl_long(x['valeur'])))
        faits.append(c)
    if opts:
        h.configManager.advancedOption.UpdateOptions(opts)
    if iscsi:
        hba = hba_logiciel(h)
        h.configManager.storageSystem.UpdateInternetScsiAdvancedOptions(hba.device, None, iscsi)
    return faits


def vmodl_long(v: int):
    from pyVmomi import VmomiSupport
    return VmomiSupport.vmodlTypes['long'](v)
