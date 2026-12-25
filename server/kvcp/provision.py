"""Provisionnement des datastores kstore : création côté kstore puis présentation à tous les hôtes (NFS 3 ou VMFS sur
iSCSI logiciel), agrandissement, accès d'un hôte ajouté, suppression contrôlée, snapshots, correspondance
datastore vCenter ↔ objet kstore."""
from __future__ import annotations

import re

from pyVmomi import vim

from . import planif, systemes, vcops
from .kstore import ErreurKstore

NOM_DS = re.compile(r'^[a-z0-9][a-z0-9-]{0,27}$')


class Refus(Exception):
    def __init__(self, statut: int, detail: str, donnees: dict | None = None):
        super().__init__(detail)
        self.statut, self.detail, self.donnees = statut, detail, donnees or {}


def hotes_actifs(cible) -> list:
    hs = [h for h in vcops.hotes_de(cible)
          if h.runtime.connectionState == 'connected' and not h.runtime.inMaintenanceMode]
    if not hs:
        raise Refus(409, 'aucun hôte connecté hors maintenance dans la cible')
    return hs


def _clients_nfs(hotes) -> list[str]:
    ips = []
    for h in hotes:
        for ip in vcops.ips_hote(h):
            if ip not in ips:
                ips.append(ip)
    return ips


def kstore_de(ds_kstore_liste: list[dict], nom: str) -> dict:
    d = next((x for x in ds_kstore_liste if x['nom'] == nom), None)
    if not d:
        raise Refus(404, f'datastore {nom} absent du kstore')
    return d


# ----------------------------------------------------------------------------------------------- création
def creer(op, si, cible, sid: str, nom: str, protocole: str, taille_gio: int, support: str, fin: bool,
          serveur: str | None, acteur: str) -> dict:
    if not NOM_DS.fullmatch(nom or ''):
        raise Refus(400, 'nom : minuscules, chiffres et tirets (28 caractères au plus)')
    if protocole not in ('nfs', 'iscsi'):
        raise Refus(400, 'protocole : nfs ou iscsi')
    hotes = hotes_actifs(cible)
    noms_vc = {d.name for h in hotes for d in h.datastore}
    if nom in noms_vc:
        raise Refus(409, f'un datastore {nom} est déjà présenté à ces hôtes')
    k = systemes.client(sid, acteur)
    op.etape(f'kstore {k.adresse} : création du volume et de son accès ({protocole.upper()})', 10)
    if protocole == 'nfs':
        r = k.creer(nom, 'nfs', taille_gio, support, fin, clients=_clients_nfs(hotes))
    else:
        iqns = []
        for h in hotes:
            op.log(f'{h.name} : adaptateur iSCSI logiciel')
            iqns.append(vcops.activer_iscsi(h).iScsiName)
        r = k.creer(nom, 'iscsi', taille_gio, support, fin, initiateurs=iqns)
    k.attendre(r, op.log)
    d = kstore_de(k.datastores()['datastores'], nom)
    montes = []
    try:
        if protocole == 'nfs':
            srv = serveur or d['nfs']['serveurs'][0]
            if srv not in d['nfs']['serveurs']:
                raise Refus(400, f'{srv} n\'est pas une adresse NFS de ce kstore')
            for i, h in enumerate(hotes):
                op.etape(f'{h.name} : montage NFS {srv}:{d["nfs"]["chemin"]}', 40 + 50 * i // len(hotes))
                ds = vcops.monter_nfs(h, nom, srv, d['nfs']['chemin'])
                montes.append(h)
        else:
            cibles = [(p.rsplit(':', 1)[0], int(p.rsplit(':', 1)[1]), d['iscsi']['iqn'])
                      for p in d['iscsi']['portails']]
            for h in hotes:
                op.etape(f'{h.name} : cibles iSCSI statiques {", ".join(p for p in d["iscsi"]["portails"])}, rescan', 40)
                vcops.ajouter_cibles(h, vcops.hba_logiciel(h), cibles)
                vcops.rescan(h)
                montes.append(h)
            naa = d['iscsi']['naa']
            premier = hotes[0]
            vcops.attendre_lun(premier, naa)
            op.etape(f'{premier.name} : création du VMFS 6 sur {naa}', 70)
            ds = vcops.creer_vmfs(premier, nom, naa)
            for h in hotes[1:]:
                op.log(f'{h.name} : rescan VMFS')
                vcops.attendre_lun(h, naa)
                h.configManager.storageSystem.RescanVmfs()
        manquants = [h.name for h in hotes if ds not in h.datastore]
        if manquants:
            raise Refus(500, f'datastore {nom} non visible sur : {", ".join(manquants)}')
    except Exception as e:
        op.log(f'échec de la présentation ({e}) : retour arrière')
        _retour_arriere(op, k, nom, protocole, d, montes)
        raise
    op.etape(f'datastore {nom} présenté à {len(hotes)} hôte(s)', 95)
    return {'datastore': ds._moId, 'nom': nom, 'hotes': [h.name for h in hotes]}


def _retour_arriere(op, k, nom, protocole, d, montes) -> None:
    for h in montes:
        try:
            for ds in h.datastore:
                if ds.name == nom:
                    vcops.demonter(h, ds)
            if protocole == 'iscsi':
                vcops.retirer_cibles(h, d['iscsi']['iqn'])
                vcops.rescan(h)
        except Exception as e:  # noqa: BLE001
            op.log(f'{h.name} : retour arrière incomplet : {e}')
    try:
        k.attendre(k.supprimer(nom), op.log)
        op.log(f'kstore : {nom} retiré')
    except ErreurKstore as e:
        op.log(f'kstore : retrait de {nom} impossible : {e}')


# ----------------------------------------------------------------------------------------------- correspondance
def correspondance(si, guid: str, datastores_vc: list, acteur: str) -> list[dict]:
    """Pour chaque datastore vCenter : le système et l'objet kstore qui le portent (ou rien)."""
    index = []
    for s in systemes.lister():
        try:
            k = systemes.client(s['id'], acteur)
            for d in k.datastores()['datastores']:
                index.append((s, d))
        except Exception:  # noqa: BLE001 — système injoignable : ses datastores restent « inconnus »
            continue
    out = []
    for ds in datastores_vc:
        info = vcops.datastore_infos(ds, guid)
        info['kstore'] = None
        for s, d in index:
            if info['nfs'] and d.get('nfs') and info['nfs']['chemin'] == d['nfs']['chemin'] and \
                    set(info['nfs']['serveurs']) & set(d['nfs']['serveurs'] + _adresses_systeme(s)):
                info['kstore'] = {'systeme': s['id'], 'nom_systeme': s['nom'], **d}
            elif info['naa'] and d.get('iscsi') and d['iscsi']['naa'] in info['naa']:
                info['kstore'] = {'systeme': s['id'], 'nom_systeme': s['nom'], **d}
        out.append(info)
    return out


def _adresses_systeme(s: dict) -> list[str]:
    return [s['adresse']]


def trouver(si, guid, ds, acteur) -> tuple[dict, dict]:
    c = correspondance(si, guid, [ds], acteur)[0]
    if not c['kstore']:
        raise Refus(404, f'{ds.name} n\'est pas porté par un kstore enregistré')
    return c, c['kstore']


# ----------------------------------------------------------------------------------------------- agrandir
def agrandir(op, si, guid, ds, taille_gio: int, acteur: str) -> dict:
    c, kd = trouver(si, guid, ds, acteur)
    if taille_gio * 2 ** 30 <= kd['taille_octets']:
        raise Refus(400, f'nouvelle taille ({taille_gio} Gio) inférieure ou égale à la taille actuelle')
    k = systemes.client(kd['systeme'], acteur)
    op.etape(f'kstore : agrandissement de {kd["volume"]} à {taille_gio} Gio', 10)
    k.attendre(k.agrandir(kd['nom'], taille_gio), op.log)
    hotes = [m.key for m in ds.host]
    if kd['protocole'] == 'iscsi':
        for h in hotes:
            op.log(f'{h.name} : rescan')
            vcops.rescan(h)
        op.etape(f'{hotes[0].name} : extension du VMFS', 70)
        if not vcops.etendre_vmfs(hotes[0], ds):
            raise Refus(500, 'aucune option d\'extension VMFS proposée par l\'hôte (LUN pas encore agrandi ?)')
        for h in hotes[1:]:
            h.configManager.storageSystem.RescanVmfs()
    ds.RefreshDatastore()
    return {'nom': ds.name, 'capacite': ds.summary.capacity}


# ----------------------------------------------------------------------------------------------- présentation
def presenter(op, si, guid, ds, cible, acteur: str) -> dict:
    """Présente un datastore kstore existant aux hôtes de la cible qui ne l'ont pas encore (hôte ajouté au cluster)."""
    c, kd = trouver(si, guid, ds, acteur)
    hotes = [h for h in hotes_actifs(cible) if ds not in h.datastore]
    if not hotes:
        return {'nom': ds.name, 'hotes': []}
    k = systemes.client(kd['systeme'], acteur)
    tous = list({h for h in [m.key for m in ds.host] + hotes})
    if kd['protocole'] == 'nfs':
        k.attendre(k.acces(kd['nom'], clients=sorted(set(kd['nfs']['clients']) | set(_clients_nfs(tous)))), op.log)
        for h in hotes:
            op.etape(f'{h.name} : montage NFS', 50)
            vcops.monter_nfs(h, ds.name, c['nfs']['serveur'], kd['nfs']['chemin'])
    else:
        iqns = {vcops.activer_iscsi(h).iScsiName for h in hotes}
        k.attendre(k.acces(kd['nom'], initiateurs=sorted(set(kd['iscsi']['initiateurs']) | iqns)), op.log)
        cibles = [(p.rsplit(':', 1)[0], int(p.rsplit(':', 1)[1]), kd['iscsi']['iqn']) for p in kd['iscsi']['portails']]
        for h in hotes:
            op.etape(f'{h.name} : cibles iSCSI, rescan', 50)
            vcops.ajouter_cibles(h, vcops.hba_logiciel(h), cibles)
            vcops.rescan(h)
            vcops.attendre_lun(h, kd['iscsi']['naa'])
            h.configManager.storageSystem.RescanVmfs()
    return {'nom': ds.name, 'hotes': [h.name for h in hotes]}


# ----------------------------------------------------------------------------------------------- suppression
def supprimer(op, si, guid, ds, confirmation: str, acteur: str) -> dict:
    if confirmation != ds.name:
        raise Refus(400, 'confirmation : saisir le nom exact du datastore')
    vms = vcops.vms_sur(ds)
    if vms:
        raise Refus(409, f'{ds.name} contient {len(vms)} VM ou modèle(s) : suppression refusée', {'vms': vms})
    c, kd = trouver(si, guid, ds, acteur)
    k = systemes.client(kd['systeme'], acteur)
    hotes = [m.key for m in ds.host]
    nom = ds.name
    if kd['protocole'] == 'nfs':
        for h in hotes:
            op.etape(f'{h.name} : démontage NFS', 30)
            vcops.demonter(h, ds)
    else:
        op.etape(f'{hotes[0].name} : suppression du VMFS', 20)
        vcops.demonter(hotes[0], ds)
        for h in hotes:
            op.log(f'{h.name} : détachement du LUN {kd["iscsi"]["naa"]}, retrait de la cible')
            vcops.detacher_lun(h, kd['iscsi']['naa'])
            vcops.retirer_cibles(h, kd['iscsi']['iqn'])
    op.etape(f'kstore : retrait de {kd["volume"]}', 60)
    k.attendre(k.supprimer(kd['nom']), op.log)
    if planif.politique(kd['systeme'], kd['nom']):
        planif.supprimer(kd['systeme'], kd['nom'], acteur)    # un datastore recréé du même nom repart sans politique
        op.log(f'politique de snapshots de {nom} supprimée')
    if kd['protocole'] == 'iscsi':
        for h in hotes:
            vcops.rescan(h)
            vcops.supprimer_lun_detache(h, kd['iscsi']['naa'])
    return {'nom': nom, 'hotes': [h.name for h in hotes]}


# ----------------------------------------------------------------------------------------------- snapshots
def vms_allumees(ds) -> list[str]:
    return sorted(v.name for v in ds.vm if v.runtime.powerState != vim.VirtualMachinePowerState.poweredOff)


def restaurer(op, si, guid, ds, snap: str, confirmation: str, acteur: str) -> dict:
    if confirmation != ds.name:
        raise Refus(400, 'confirmation : saisir le nom exact du datastore')
    on = vms_allumees(ds)
    if on:
        raise Refus(409, f'{len(on)} VM allumée(s) sur {ds.name} : les éteindre avant de restaurer', {'vms': on})
    c, kd = trouver(si, guid, ds, acteur)
    k = systemes.client(kd['systeme'], acteur)
    op.etape(f'kstore : restauration de {kd["volume"]} au snapshot {snap}', 20)
    k.attendre(k.restaurer_snapshot(kd['nom'], snap), op.log)
    for m in ds.host:
        vcops.rescan(m.key)
    ds.RefreshDatastore()
    return {'nom': ds.name, 'snapshot': snap}
