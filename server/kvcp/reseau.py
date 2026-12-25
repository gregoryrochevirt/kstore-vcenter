"""Bonnes pratiques réseau et chemins pour le stockage kstore, par hôte : liaison de ports iSCSI, MTU de bout en bout,
réseau iSCSI dédié, politique de chemins des LUN kstore. Analyse d'abord (aperçu), application seulement des éléments
confirmés.

Références :
- liaison de ports iSCSI : Broadcom KB 317719 (ex-2038869, « Considerations for using software iSCSI port binding
  in ESXi ») et KB 323116 (plusieurs cartes dans un vSwitch) — seulement quand plusieurs VMkernel iSCSI et le portail
  cible sont dans le même sous-réseau, sans routage ; chaque VMkernel lié a une seule carte physique ACTIVE, les
  autres « inutilisées » (ni active ni en attente) ; jamais d'agrégation LACP pour un VMkernel iSCSI. Cible routée
  ou un seul VMkernel : pas de liaison (le plugin l'explique et ne l'applique pas) ;
- MTU : « Best Practices for Running VMware vSphere on iSCSI » — trames jumbo (9000) seulement si tout le chemin les
  porte (VMkernel, vSwitch / vDS, commutateurs physiques, cible), sinon 1500 ; contrôle par vmkping -d (sans
  fragmentation) avec une charge de MTU − 28 octets (8972 pour 9000) ; réseau iSCSI dédié (VLAN / segment, VMkernel
  sans autre service) ;
- chemins : Round Robin (VMW_PSP_RR) et limite de 1 E/S par chemin (IOPS=1) pour les LUN kstore — Broadcom KB 323117
  (« Adjusting Round Robin IOPS limit from default 1000 to 1 ») et KB 445614 réservent IOPS=1 à la recommandation du
  fournisseur du stockage ; kstore la fait pour ses LUN. Appliqué par une règle SATP ciblée sur le fabricant / modèle
  des LUN kstore (cible LIO : « LIO-ORG » / « IBLOCK »), jamais globale, et sur les LUN déjà présents ; vérifiable par
  « esxcli storage nmp device list »."""
from __future__ import annotations

import ipaddress

from pyVmomi import vim

from . import esxcli, vcops

PSP_RR = 'VMW_PSP_RR'
# règle SATP des LUN kstore (cible LIO du noyau Linux, ALUA) : Round Robin, IOPS=1 au moment de la réclamation
REGLE_SATP = {'satp': 'VMW_SATP_ALUA', 'vendor': 'LIO-ORG', 'model': 'IBLOCK', 'psp': PSP_RR, 'pspoption': 'iops=1',
              'claimoption': 'tpgs_on', 'description': 'kstore (LIO) : Round Robin, IOPS=1'}
SERVICES = ('management', 'vmotion', 'faultToleranceLogging', 'vSphereReplication', 'vSphereReplicationNFC',
            'vSphereProvisioning', 'vsan', 'vsanWitness')


def _reseau_vmk(v) -> ipaddress.IPv4Network | None:
    ip = v.spec.ip
    if not ip or not ip.ipAddress or not ip.subnetMask:
        return None
    try:
        return ipaddress.ip_interface(f'{ip.ipAddress}/{ip.subnetMask}').network
    except ValueError:
        return None


def vmk_stockage(h, portails: list[str]) -> list:
    """VMkernel dans le sous-réseau d'au moins un portail kstore, hors VMkernel de management."""
    try:
        mgmt = set(h.configManager.virtualNicManager.QueryNetConfig('management').selectedVnic or [])
    except Exception:  # noqa: BLE001
        mgmt = set()
    mgmt_dev = {k.split('-')[-1] for k in mgmt}
    out = []
    for v in h.config.network.vnic:
        r = _reseau_vmk(v)
        if not r or v.device in mgmt_dev or any(v.key == k for k in mgmt):
            continue
        if any(ipaddress.ip_address(p) in r for p in portails):
            out.append(v)
    return out


def mtu_commutateur(h, v) -> tuple[str, int | None]:
    """(nom, MTU) du vSwitch standard ou du vDS qui porte le VMkernel."""
    n = h.config.network
    if v.portgroup:
        for pg in n.portgroup:
            if pg.spec.name == v.portgroup:
                for s in n.vswitch:
                    if s.name == pg.spec.vswitchName:
                        return s.name, s.mtu
    if v.spec.distributedVirtualPort:
        uuid = v.spec.distributedVirtualPort.switchUuid
        for s in n.proxySwitch or []:
            if s.dvsUuid == uuid:
                return s.dvsName, s.mtu
    return '?', None


def teaming(h, v) -> dict:
    """Cartes physiques actives / en attente du groupe de ports du VMkernel ; LACP si une carte active est un LAG."""
    n = h.config.network
    if v.portgroup:
        for pg in n.portgroup:
            if pg.spec.name == v.portgroup:
                o = pg.computedPolicy.nicTeaming.nicOrder if pg.computedPolicy and pg.computedPolicy.nicTeaming else None
                return {'actifs': list(getattr(o, 'activeNic', None) or []),
                        'attente': list(getattr(o, 'standbyNic', None) or []), 'lacp': False}
    dvp = v.spec.distributedVirtualPort
    if dvp:
        for r in h.network:
            if isinstance(r, vim.dvs.DistributedVirtualPortgroup) and r.key == dvp.portgroupKey:
                pol = r.config.defaultPortConfig.uplinkTeamingPolicy
                o = pol.uplinkPortOrder if pol else None
                actifs = list(getattr(o, 'activeUplinkPort', None) or [])
                lags = {g.name for g in getattr(r.config.distributedVirtualSwitch.config, 'lacpGroupConfig', None) or []}
                return {'actifs': actifs, 'attente': list(getattr(o, 'standbyUplinkPort', None) or []),
                        'lacp': any(a in lags for a in actifs)}
    return {'actifs': [], 'attente': [], 'lacp': False}


def motif_teaming(t: dict) -> str | None:
    if t['lacp']:
        return 'lacp'
    if len(t['actifs']) != 1:
        return 'teaming_actifs'
    if t['attente']:
        return 'teaming_attente'
    return None


def services_vmk(h, v) -> list[str]:
    """Services portés par le VMkernel en plus du stockage (un VMkernel iSCSI dédié n'en a aucun)."""
    out = []
    m = h.configManager.virtualNicManager
    for t in SERVICES:
        try:
            sel = m.QueryNetConfig(t).selectedVnic or []
        except Exception:  # noqa: BLE001
            continue
        if any(k.split('-')[-1] == v.device for k in sel):
            out.append(t)
    return out


def regle_satp_presente(regles: list) -> bool:
    for r in regles or []:
        if (r.get('Name') == REGLE_SATP['satp'] and (r.get('Vendor') or '').strip() == REGLE_SATP['vendor'] and
                (r.get('Model') or '').strip() == REGLE_SATP['model'] and r.get('DefaultPSP') == PSP_RR and
                'iops=1' in (r.get('PSPOptions') or '').replace(' ', '')):
            return True
    return False


def _hba_portails(h) -> tuple[object, list[str]]:
    hba = vcops.hba_logiciel(h)
    if not hba:
        return None, []
    return hba, sorted({t.address for t in hba.configuredStaticTarget or []} |
                       {t.address for t in hba.configuredSendTarget or []})


def analyser(si, guid: str, h, kstore_naa: set[str], kstore_portails: set[str], kstore_mtu: dict,
             tester_mtu: bool = True) -> dict:
    """Aperçu pour un hôte : liaison de ports, MTU, chemins. Aucune modification."""
    hba, portails_hba = _hba_portails(h)
    portails = sorted(set(portails_hba) & kstore_portails) or sorted(kstore_portails)
    vmks = vmk_stockage(h, portails)
    out = {'hote': h.name, 'iscsi': bool(hba), 'portails': portails, 'liaison': [], 'mtu': [], 'chemins': []}
    # liaison de ports (KB 317719) : plusieurs VMkernel dans le sous-réseau du portail, une carte active chacun
    out['liaison_motif'] = None
    if hba:
        lies = {p.vnicDevice: p for p in h.configManager.iscsiManager.QueryBoundVnics(hba.device) or []}
        cand = {p.vnicDevice: p for p in h.configManager.iscsiManager.QueryCandidateNics(hba.device) or []}
        if not vmks:
            out['liaison_motif'] = 'routee'          # portail hors du sous-réseau des VMkernel : pas de liaison
        elif len(vmks) < 2:
            out['liaison_motif'] = 'un_seul_vmk'     # pas de multichemin à construire : pas de liaison
        for v in vmks:
            c = cand.get(v.device) or lies.get(v.device)
            statut = getattr(getattr(c, 'complianceStatus', None), 'status', None)
            t = teaming(h, v)
            motif = out['liaison_motif'] or motif_teaming(t) or (None if statut in (None, 'compliant') else 'esxi')
            out['liaison'].append({
                'vmk': v.device, 'ip': v.spec.ip.ipAddress, 'portgroup': v.portgroup or '',
                'lie': v.device in lies, 'candidat': v.device in cand, 'conforme': statut in (None, 'compliant'),
                'actifs': t['actifs'], 'attente': t['attente'], 'lacp': t['lacp'],
                'detail': ', '.join(getattr(d, 'message', '') or '' for d in
                                    getattr(getattr(c, 'complianceStatus', None), 'description', None) or []),
                'motif': motif, 'recommande': motif is None})
    # MTU
    for v in vmks:
        sw, sw_mtu = mtu_commutateur(h, v)
        km = [kstore_mtu.get(p) for p in portails if kstore_mtu.get(p)]
        cible = min([v.spec.mtu or 1500, sw_mtu or 1500] + km)
        test = None
        if tester_mtu and portails:
            test = ping(si, guid, h, v.device, portails[0], (v.spec.mtu or 1500) - 28)
        coherent = (v.spec.mtu or 1500) <= (sw_mtu or 1500) and all((v.spec.mtu or 1500) <= m for m in km)
        autres = services_vmk(h, v)
        out['mtu'].append({'vmk': v.device, 'vmk_mtu': v.spec.mtu or 1500, 'commutateur': sw,
                           'services': autres, 'dedie': not autres,
                           'commutateur_mtu': sw_mtu, 'kstore_mtu': km[0] if km else None, 'mtu_utile': cible,
                           'coherent': coherent and (test is None or test['ok']), 'test': test})
    # chemins des LUN kstore
    mp = h.config.storageDevice.multipathInfo
    luns = {x.key: x for x in h.config.storageDevice.scsiLun}
    for lu in (mp.lun if mp else []) or []:
        sl = luns.get(lu.lun)
        if not sl or sl.canonicalName not in kstore_naa:
            continue
        actifs = [p for p in lu.path if p.pathState == 'active']
        psp = lu.policy.policy if lu.policy else None
        iops = None
        if psp == PSP_RR:
            iops = iops_rr(si, guid, h, sl.canonicalName)
        out['chemins'].append({'naa': sl.canonicalName, 'id': lu.id, 'politique': psp, 'chemins': len(lu.path),
                               'actifs': len(actifs), 'iops': iops,
                               'rr_conforme': psp == PSP_RR, 'iops_conforme': iops == 1})
    # règle SATP ciblée des LUN kstore (KB 323117)
    try:
        out['regle_satp'] = regle_satp_presente(esxcli.executer(si, guid, h, ['storage', 'nmp', 'satp', 'rule', 'list'],
                                                                satp=REGLE_SATP['satp']))
    except esxcli.ErreurEsxcli:
        out['regle_satp'] = None
    return out


def ping(si, guid: str, h, vmk: str, cible: str, taille: int) -> dict:
    """vmkping -I vmk -d -s taille cible (esxcli network diag ping) : 3 paquets."""
    try:
        r = esxcli.executer(si, guid, h, ['network', 'diag', 'ping'], host=cible, interface=vmk, df=True,
                            size=taille, count=3)
    except esxcli.ErreurEsxcli as e:
        return {'ok': False, 'taille': taille, 'erreur': str(e)}
    s = esxcli.premier(r).get('Summary') or {}
    recus = int(s.get('Received') or 0) if isinstance(s, dict) else 0
    envoyes = int(s.get('Transmitted') or 0) if isinstance(s, dict) else 0
    return {'ok': recus > 0, 'taille': taille, 'envoyes': envoyes, 'recus': recus}


def iops_rr(si, guid: str, h, naa: str) -> int | None:
    try:
        r = esxcli.executer(si, guid, h, ['storage', 'nmp', 'psp', 'roundrobin', 'deviceconfig', 'get'], device=naa)
    except esxcli.ErreurEsxcli:
        return None
    r = esxcli.premier(r)
    if str(r.get('LimitType', '')).lower() == 'iops':
        try:
            return int(r.get('IOOperationLimit'))
        except (TypeError, ValueError):
            return None
    return None


def appliquer(si, guid: str, h, choix: dict, kstore_naa: set[str], kstore_portails: set[str]) -> list[str]:
    """Applique les éléments confirmés : choix = {liaison: [vmk], rr: [naa], iops: [naa]}. Rend ce qui a changé."""
    faits = []
    hba, _ = _hba_portails(h)
    if choix.get('liaison'):
        if not hba:
            raise vcops.ErreurVc(f'{h.name} : adaptateur iSCSI logiciel absent')
        vlist = vmk_stockage(h, sorted(kstore_portails))
        vmks = {v.device for v in vlist}
        if len(vlist) < 2:
            raise vcops.ErreurVc(f'{h.name} : un seul VMkernel dans le sous-réseau des portails kstore — liaison de '
                                 'ports non recommandée (Broadcom KB 317719)')
        lies = {p.vnicDevice for p in h.configManager.iscsiManager.QueryBoundVnics(hba.device) or []}
        for vmk in choix['liaison']:
            if vmk not in vmks:
                raise vcops.ErreurVc(f'{h.name} : {vmk} n\'est pas un VMkernel de stockage kstore (même sous-réseau '
                                     'que les portails, hors management)')
            if vmk in lies:
                continue
            m = motif_teaming(teaming(h, next(v for v in vlist if v.device == vmk)))
            if m:
                raise vcops.ErreurVc(f'{h.name} : {vmk} — ' + {
                    'lacp': 'carte active agrégée (LACP) : interdit pour un VMkernel iSCSI',
                    'teaming_actifs': 'il faut une seule carte physique active',
                    'teaming_attente': 'les autres cartes doivent être « inutilisées », pas en attente'}[m] +
                    ' (Broadcom KB 317719)')
            h.configManager.iscsiManager.BindVnic(hba.device, vmk)
            faits.append(f'liaison {vmk} → {hba.device}')
        if faits:
            vcops.rescan(h)
    mp = h.config.storageDevice.multipathInfo
    luns = {x.key: x for x in h.config.storageDevice.scsiLun}
    par_naa = {}
    for lu in (mp.lun if mp else []) or []:
        sl = luns.get(lu.lun)
        if sl and sl.canonicalName in kstore_naa:
            par_naa[sl.canonicalName] = lu
    for naa in choix.get('rr') or []:
        lu = par_naa.get(naa)
        if not lu:
            raise vcops.ErreurVc(f'{h.name} : LUN kstore {naa} absent')
        if lu.policy and lu.policy.policy == PSP_RR:
            continue
        h.configManager.storageSystem.SetMultipathLunPolicy(
            lu.id, vim.host.MultipathInfo.LogicalUnitPolicy(policy=PSP_RR))
        faits.append(f'{naa} : Round Robin')
    for naa in choix.get('iops') or []:
        lu = par_naa.get(naa)
        if not lu:
            raise vcops.ErreurVc(f'{h.name} : LUN kstore {naa} absent')
        esxcli.executer(si, guid, h, ['storage', 'nmp', 'psp', 'roundrobin', 'deviceconfig', 'set'],
                        device=naa, type='iops', iops=1)
        faits.append(f'{naa} : IOPS=1')
    if choix.get('satp'):
        try:
            present = regle_satp_presente(esxcli.executer(si, guid, h, ['storage', 'nmp', 'satp', 'rule', 'list'],
                                                          satp=REGLE_SATP['satp']))
        except esxcli.ErreurEsxcli:
            present = False
        if not present:
            esxcli.executer(si, guid, h, ['storage', 'nmp', 'satp', 'rule', 'add'], **REGLE_SATP)
            faits.append(f'règle SATP {REGLE_SATP["vendor"]} / {REGLE_SATP["model"]} : Round Robin, IOPS=1')
    return faits
