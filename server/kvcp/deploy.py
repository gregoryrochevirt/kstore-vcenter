"""Déploiement de kstore depuis le vSphere Client : un nœud, ou un cluster HA de deux nœuds.

Un nœud : OVA importée (thin) → disque de données, cartes réseau supplémentaires (emplacements PCI fixes : noms
d'interface prévisibles dans l'invité), disk.EnableUUID → fichier de configuration kstore en guestinfo (système,
réseau, compte admin, TOTP chiffré, stockage) → démarrage → attente de l'API → connexion admin → jeton d'API de rôle
« vsphere » → système ajouté au plugin (empreinte TLS relevée sur la VM que l'on vient de créer).

Cluster : nœud A avec la section ha « creer », puis jeton d'appairage lu sur A, nœud B avec la section ha
« rejoindre » (jeton chiffré dans le fichier), règle DRS d'anti-affinité (VM sur des hôtes différents), système
ajouté à l'adresse du cluster."""
from __future__ import annotations

import ipaddress
import json
import re
import secrets
import time

from pyVmomi import vim, vmodl

from . import crypto, kcfg, ova, store, systemes, tlspin, vcops
from .kstore import ErreurKstore, Kstore

NOM_VM = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 _.()-]{0,79}$')
# Noms d'interface dans Debian (noms prévisibles « ens<slot> ») : déduits du numéro de slot PCI de chaque carte relu
# dans la configuration de la VM après l'ajout. Les cartes ajoutées demandent des slots libres du bus 0, à la suite
# de ceux de l'OVA kstore (SCSI 32, carte 33, SATA 34) ; vSphere peut en attribuer d'autres : la valeur relue fait foi.
SLOTS_AJOUT = [35, 36, 37]


def nom_interface(slot: int) -> str:
    return f'ens{int(slot)}'


class ErreurDeploiement(Exception):
    pass


# ----------------------------------------------------------------------------------------------- vCenter
def _attendre_tache(t, quoi: str, delai: float = 3600):
    fin = time.time() + delai
    while t.info.state in (vim.TaskInfo.State.running, vim.TaskInfo.State.queued):
        if time.time() > fin:
            raise ErreurDeploiement(f'{quoi} : délai dépassé')
        time.sleep(2)
    if t.info.state != vim.TaskInfo.State.success:
        raise ErreurDeploiement(f'{quoi} : {t.info.error.msg if t.info.error else "échec"}')
    return t.info.result


def _pool_et_dossier(hote):
    cr = hote.parent
    dc = vcops.datacenter_de(hote)
    return cr.resourcePool, dc.vmFolder


def _nic(reseau, slot: int):
    if isinstance(reseau, vim.dvs.DistributedVirtualPortgroup):
        back = vim.vm.device.VirtualEthernetCard.DistributedVirtualPortBackingInfo(
            port=vim.dvs.PortConnection(portgroupKey=reseau.key,
                                        switchUuid=reseau.config.distributedVirtualSwitch.uuid))
    else:
        back = vim.vm.device.VirtualEthernetCard.NetworkBackingInfo(deviceName=reseau.name, network=reseau)
    nic = vim.vm.device.VirtualVmxnet3(key=-100 - slot, backing=back, slotInfo=vim.vm.device.VirtualDevice.PciBusSlotInfo(
        pciSlotNumber=slot), connectable=vim.vm.device.VirtualDevice.ConnectInfo(startConnected=True,
                                                                                allowGuestControl=True, connected=True))
    return vim.vm.device.VirtualDeviceSpec(operation='add', device=nic)


def _disque(vm, taille_gio: int, unite: int):
    ctrl = next(d for d in vm.config.hardware.device if isinstance(d, vim.vm.device.VirtualSCSIController))
    disk = vim.vm.device.VirtualDisk(
        key=-200 - unite, controllerKey=ctrl.key, unitNumber=unite, capacityInKB=int(taille_gio) * 1024 * 1024,
        backing=vim.vm.device.VirtualDisk.FlatVer2BackingInfo(diskMode='persistent', thinProvisioned=True))
    return vim.vm.device.VirtualDeviceSpec(operation='add', fileOperation='create', device=disk)


def _cartes(vm) -> list:
    return sorted((d for d in vm.config.hardware.device if isinstance(d, vim.vm.device.VirtualEthernetCard)),
                  key=lambda d: d.key)


def preparer_vm(op, vm, cpu: int, ram_gio: int, disque_gio: int, reseaux: list) -> tuple[str, list[str]]:
    """Ressources, disque de données, cartes supplémentaires ; renvoie le chemin by-id du disque de données et les
    noms d'interface (carte de management de l'OVA d'abord, puis les cartes ajoutées dans l'ordre de `reseaux`)."""
    if len(reseaux) > len(SLOTS_AJOUT):
        raise ErreurDeploiement(f'{len(SLOTS_AJOUT)} cartes réseau supplémentaires au plus')
    avant = {d.key for d in _cartes(vm)}
    spec = vim.vm.ConfigSpec(numCPUs=int(cpu), memoryMB=int(ram_gio) * 1024,
                             extraConfig=[vim.option.OptionValue(key='disk.EnableUUID', value='TRUE')],
                             deviceChange=[_disque(vm, disque_gio, 1)] +
                             [_nic(r, SLOTS_AJOUT[i]) for i, r in enumerate(reseaux)])
    _attendre_tache(vm.ReconfigVM_Task(spec), 'configuration de la VM')
    disques = [d for d in vm.config.hardware.device if isinstance(d, vim.vm.device.VirtualDisk)]
    donnees = next(d for d in disques if d.unitNumber == 1)
    cartes = _cartes(vm)
    mgmt = [d for d in cartes if d.key in avant]
    ajout = [d for d in cartes if d.key not in avant]
    if len(mgmt) != 1 or len(ajout) != len(reseaux):
        raise ErreurDeploiement(f'{vm.name} : cartes réseau inattendues après configuration')
    noms = []
    for i, d in enumerate(mgmt + ajout):
        slot = d.slotInfo.pciSlotNumber if d.slotInfo and d.slotInfo.pciSlotNumber not in (None, -1) else None
        if slot is None:
            if i == 0:
                raise ErreurDeploiement(f'{vm.name} : slot PCI de la carte de l\'OVA inconnu')
            slot = SLOTS_AJOUT[i - 1]
        noms.append(nom_interface(slot))
    op.log(f'{vm.name} : {cpu} vCPU, {ram_gio} Gio, disque de données {disque_gio} Gio (UUID {donnees.backing.uuid}), '
           f'interfaces {", ".join(noms)}')
    return kcfg.byid_vmdk(donnees.backing.uuid), noms


def poser_config(vm, yaml_txt: str, phrase: str) -> None:
    spec = vim.vm.ConfigSpec(extraConfig=[
        vim.option.OptionValue(key='guestinfo.kstore.config', value=kcfg.guestinfo(yaml_txt)),
        vim.option.OptionValue(key='guestinfo.kstore.passphrase', value=phrase)])
    _attendre_tache(vm.ReconfigVM_Task(spec), 'fichier de configuration kstore (guestinfo)')


def effacer_config(vm) -> None:
    """Après le premier démarrage : la phrase de passe et le fichier n'ont plus à rester dans la VM."""
    spec = vim.vm.ConfigSpec(extraConfig=[vim.option.OptionValue(key='guestinfo.kstore.config', value=''),
                                          vim.option.OptionValue(key='guestinfo.kstore.passphrase', value='')])
    _attendre_tache(vm.ReconfigVM_Task(spec), 'retrait du fichier de configuration (guestinfo)')


# ----------------------------------------------------------------------------------------------- kstore
def attendre_kstore(op, ip: str, delai: float = 1500) -> str:
    """Attend l'API de la VM qui démarre ; renvoie l'empreinte du certificat (relevée sur cette VM)."""
    fin = time.time() + delai
    derniere = ''
    while time.time() < fin:
        try:
            emp, _ = tlspin.lire_certificat(ip, 443, timeout=5)
            k = Kstore(ip, 443, emp, timeout=10)
            st, j, _ = k.requete('GET', '/api/health')
            if st == 200:
                op.log(f'{ip} : kstore répond (version {j.get("version", "?")}), certificat {emp}')
                return emp
            derniere = f'HTTP {st}'
        except OSError as e:
            derniere = str(e)
        time.sleep(10)
    raise ErreurDeploiement(f'{ip} : kstore ne répond pas après {int(delai)} s ({derniere})')


class SessionAdmin:
    """Session admin locale de kstore (compte de secours + TOTP) pour les gestes d'après déploiement."""

    def __init__(self, ip: str, emp: str, mdp: str, totp_secret: str):
        self.k = Kstore(ip, 443, emp, timeout=60)
        self.cookie, self.csrf = '', ''
        fin = time.time() + 300
        while True:
            st, j, h = self.k.requete('POST', '/api/login/local',
                                      {'username': 'kstore-admin', 'password': mdp, 'totp': kcfg.totp(totp_secret)})
            if st == 200:
                break
            if time.time() > fin:
                raise ErreurDeploiement(f'{ip} : connexion admin refusée ({st} : {j.get("detail")})')
            time.sleep(31)          # un code TOTP ne sert qu'une fois : attendre le suivant
        self.cookie = h.get('set-cookie', h.get('Set-Cookie', '')).split(';')[0]
        st, me, _ = self.k.requete('GET', '/api/me', entetes={'Cookie': self.cookie})
        self.csrf = me.get('csrf', '')

    def appel(self, methode: str, chemin: str, corps=None) -> dict:
        st, j, _ = self.k.requete(methode, chemin, corps, {'Cookie': self.cookie, 'X-CSRF-Token': self.csrf})
        if st >= 400:
            raise ErreurKstore(st, str(j.get('detail')))
        return j


def creer_jeton(sa: SessionAdmin, nom: str) -> str:
    return sa.appel('POST', '/api/access/tokens', {'name': nom, 'role': 'vsphere', 'days': 730})['token']


# ----------------------------------------------------------------------------------------------- paramètres
def _valider_noeud(p: dict, si) -> dict:
    if not NOM_VM.fullmatch(p.get('nom_vm') or ''):
        raise ErreurDeploiement('nom de VM invalide')
    for k, mn, mx in (('cpu', 2, 64), ('ram_gio', 4, 512), ('disque_gio', 10, 65536)):
        if not mn <= int(p.get(k) or 0) <= mx:
            raise ErreurDeploiement(f'{k} : entre {mn} et {mx}')
    if not 1 <= len(p.get('reseaux') or []) <= 1 + len(SLOTS_AJOUT):
        raise ErreurDeploiement(f'réseaux : 1 à {1 + len(SLOTS_AJOUT)} (management d\'abord)')
    return p


def _obtenir_ova(op, source: dict) -> str:
    t = source.get('type')
    if t == 'github':
        op.etape('recherche de la dernière version publique de kstore', 2)
        rel = ova.derniere_version()
        op.log(f'kstore {rel["version"]} ({rel["nom"]}, {rel["taille"] >> 20} Mio)')
        return ova.telecharger(rel['url'], None, op.log, rel['sha256sums'])
    if t == 'url':
        return ova.telecharger(source['url'], source.get('sha256'), op.log)
    if t == 'fichier':
        return ova.chemin_cache(source['nom'])
    raise ErreurDeploiement('source de l\'OVA : github, url ou fichier')


def _objet(si, urn: str, type_):
    o = vcops.objet(si, urn)
    if not isinstance(o, type_):
        raise ErreurDeploiement(f'{urn} : {type_.__name__} attendu')
    return o


def _importer_noeud(op, si, chemin, n: dict, pct: int):
    hote = _objet(si, n['hote'], vim.HostSystem)
    ds = _objet(si, n['datastore'], vim.Datastore)
    reseau_mgmt = vcops.objet(si, n['reseaux'][0])
    autres = [vcops.objet(si, r) for r in n['reseaux'][1:]]
    if any(v.name == n['nom_vm'] for v in vcops.datacenter_de(hote).vmFolder.childEntity
           if isinstance(v, vim.VirtualMachine)):
        raise ErreurDeploiement(f'une VM {n["nom_vm"]} existe déjà')
    pool, dossier = _pool_et_dossier(hote)
    op.etape(f'{n["nom_vm"]} : import de l\'OVA sur {hote.name} / {ds.name}', pct)
    vm = ova.importer(si, chemin, n['nom_vm'], pool, dossier, hote, ds, reseau_mgmt, op.log)
    op.log(f'{n["nom_vm"]} : VM créée ({vm._moId})')
    byid, noms = preparer_vm(op, vm, n['cpu'], n['ram_gio'], n['disque_gio'], autres)
    return vm, byid, hote, noms


def _demarrer(op, vm, hote):
    _attendre_tache(vm.PowerOnVM_Task(hote), f'démarrage de {vm.name}')
    op.log(f'{vm.name} : démarrée')


def _secret_deploiement(oid: str, mdp: str, totp: str) -> str:
    return crypto.chiffrer(json.dumps({'mdp': mdp, 'totp': totp}), f'deploiement:{oid}')


def lire_secret_deploiement(oid: str, blob: str) -> dict:
    return json.loads(crypto.dechiffrer(blob, f'deploiement:{oid}'))


def _garder(op, res: dict) -> None:
    """Résultat conservé dès que le kstore est en place (reprise de l'ajout si la suite échoue)."""
    store.x('UPDATE operation SET resultat=? WHERE id=?', (json.dumps(res, ensure_ascii=False, default=str), op.id))


def _enregistrer(op, ip, emp, mdp, totp, acteur, nom_jeton, vm_nom, autres_emp=()) -> dict:
    """Jeton « vsphere » et ajout au plugin. Un échec ici ne défait pas le déploiement : le kstore reste en place et
    l'ajout se reprend par « Finaliser l'ajout »."""
    try:
        # un jeton par nœud : les comptes et jetons d'API de kstore sont propres à chaque nœud d'un cluster
        jeton = ','.join(creer_jeton(SessionAdmin(a, emp, mdp, totp), nom_jeton) for a in ip.split(','))
    except ErreurKstore as e:
        op.log(f'jeton « vsphere » refusé par cette version de kstore ({e.detail}) : système non ajouté au plugin ; '
               'mettre kstore à jour puis « Finaliser l\'ajout » depuis la liste des opérations')
        return {'enregistre': False, 'raison': e.detail}
    except OSError as e:
        op.log(f'{ip} injoignable depuis l\'appliance ({e}) : système non ajouté au plugin ; « Finaliser l\'ajout » '
               'depuis la liste des opérations une fois le kstore joignable')
        return {'enregistre': False, 'raison': str(e)}
    try:
        s = systemes.ajouter(ip, 443, jeton, emp, acteur, list(autres_emp), vm=vm_nom)
    except systemes.ErreurSysteme as e:
        op.log(f'ajout au plugin refusé : {e.detail}')
        return {'enregistre': False, 'raison': e.detail}
    op.log(f'système {s["nom"]} ajouté au plugin ({ip})')
    return {'enregistre': True, 'systeme': s['id']}


# ----------------------------------------------------------------------------------------------- un nœud
def deployer_un(op, si, p: dict, acteur: str) -> dict:
    n = _valider_noeud(p['noeud'], si)
    if len(p.get('interfaces') or []) != len(n['reseaux']) - 1:
        raise ErreurDeploiement('une adresse par carte réseau supplémentaire')
    mdp = p['mot_de_passe']
    h = kcfg.hash_mot_de_passe(mdp)
    totp = kcfg.totp_nouveau()
    phrase = secrets.token_urlsafe(24)
    store.x('UPDATE operation SET resultat=? WHERE id=?',
            (json.dumps({'secret': _secret_deploiement(op.id, mdp, totp)}), op.id))
    chemin = _obtenir_ova(op, p['source'])
    op.log('OVA : ' + chemin.rsplit('/', 1)[-1] + ', version ' + str(ova.version_ova(ova.descripteur(chemin)[0])))
    vm, byid, hote, ifs = _importer_noeud(op, si, chemin, n, 20)
    mgmt = dict(p['mgmt'], interface=ifs[0])
    autres = [{'interface': ifs[i + 1], 'adresse': it['adresse'], 'role': it.get('role', 'storage')}
              for i, it in enumerate(p.get('interfaces') or [])]
    doc = kcfg.base(p['hostname'], mgmt, h, p.get('fuseau') or 'Europe/Paris', p.get('ntp') or None, autres)
    doc['storage'] = kcfg.stockage_simple(byid, int(n['disque_gio']), p.get('vg') or 'vsphere')
    poser_config(vm, kcfg.finaliser(doc, {'admin_totp': totp}, phrase), phrase)
    op.etape(f'{vm.name} : démarrage, premier démarrage de kstore (configuration par fichier)', 70)
    _demarrer(op, vm, hote)
    ip = mgmt['adresse'].split('/')[0]
    emp = attendre_kstore(op, ip)
    effacer_config(vm)
    res = {'vm': vm._moId, 'nom_vm': vm.name, 'adresse': ip, 'empreinte': emp,
           'secret': _secret_deploiement(op.id, mdp, totp), 'enregistre': False}
    _garder(op, res)
    if p.get('enregistrer', True):
        op.etape('connexion admin, jeton d\'API « vsphere », ajout au plugin', 90)
        res.update(_enregistrer(op, ip, emp, mdp, totp, acteur, 'vcenter-plugin', vm.name))
    return res


# ----------------------------------------------------------------------------------------------- cluster
def deployer_cluster(op, si, p: dict, acteur: str) -> dict:
    a, b = (_valider_noeud(x, si) for x in p['noeuds'])
    if len(a['reseaux']) != 3 or len(b['reseaux']) != 3:
        raise ErreurDeploiement('cluster : trois réseaux par nœud (management, stockage, réplication)')
    if a['hote'] == b['hote']:
        raise ErreurDeploiement('les deux nœuds doivent être sur des hôtes différents')
    cl = p['cluster']                              # {nom, vip, prefixe}
    na, nb = p['noms']                             # noms des nœuds kstore (hostname = nom HA)
    ma, mb = p['mgmt']                             # {adresse, passerelle, dns, recherche}
    sa_, sb_ = p['stockage']                       # adresses de stockage (cidr) : 2e carte, porte l'IP du cluster
    ra, rb = p['replication']                      # adresses de réplication (cidr) : 3e carte
    vip = kcfg._ip(cl['vip'], 'adresse du cluster')
    pref = int(cl.get('prefixe') or ipaddress.ip_interface(sa_).network.prefixlen)
    if ipaddress.ip_address(vip) not in ipaddress.ip_interface(sa_).network:
        raise ErreurDeploiement(f'adresse du cluster {vip} hors du réseau de stockage {ipaddress.ip_interface(sa_).network}')
    mdp = p['mot_de_passe']
    h = kcfg.hash_mot_de_passe(mdp)
    totp = kcfg.totp_nouveau()
    phrase = secrets.token_urlsafe(24)
    store.x('UPDATE operation SET resultat=? WHERE id=?',
            (json.dumps({'secret': _secret_deploiement(op.id, mdp, totp)}), op.id))
    chemin = _obtenir_ova(op, p['source'])
    vm_a, byid_a, hote_a, ifa = _importer_noeud(op, si, chemin, a, 10)
    vm_b, byid_b, hote_b, ifb = _importer_noeud(op, si, chemin, b, 30)
    regle = _anti_affinite(op, hote_a, [vm_a, vm_b], p.get('regle_drs') or f'kstore-{cl["nom"]}-separation')

    ip_a, ip_b = ma['adresse'].split('/')[0], mb['adresse'].split('/')[0]
    doc_a = kcfg.base(na, dict(ma, interface=ifa[0]), h, p.get('fuseau') or 'Europe/Paris', p.get('ntp') or None,
                      [{'interface': ifa[1], 'adresse': sa_, 'role': 'storage'}])
    doc_a['storage'] = kcfg.services_seuls()
    doc_a['ha'] = kcfg.ha_creer(cl['nom'], na, nb, nb, rb.split('/')[0], ip_b, vip, pref, ifa[1], ifa[0],
                                byid_a, [ifa[2]], ra)
    poser_config(vm_a, kcfg.finaliser(doc_a, {'admin_totp': totp}, phrase), phrase)
    op.etape(f'{na} : démarrage, création du cluster {cl["nom"]}', 50)
    _demarrer(op, vm_a, hote_a)
    emp_a = attendre_kstore(op, ip_a)
    sess_a = SessionAdmin(ip_a, emp_a, mdp, totp)
    jeton_ha = _attendre_jeton(op, sess_a)
    effacer_config(vm_a)

    doc_b = kcfg.base(nb, dict(mb, interface=ifb[0]), h, p.get('fuseau') or 'Europe/Paris', p.get('ntp') or None,
                      [{'interface': ifb[1], 'adresse': sb_, 'role': 'storage'}])
    doc_b['storage'] = kcfg.services_seuls()
    doc_b['ha'] = kcfg.ha_rejoindre(ifb[1], ifb[0], byid_b, [ifb[2]], rb)
    poser_config(vm_b, kcfg.finaliser(doc_b, {'admin_totp': totp, 'ha_jeton': jeton_ha}, phrase), phrase)
    op.etape(f'{nb} : démarrage, jonction au cluster {cl["nom"]}', 65)
    _demarrer(op, vm_b, hote_b)
    emp_b = attendre_kstore(op, ip_b)
    effacer_config(vm_b)
    op.etape('attente de la réplication (pair vu, copie à jour)', 80)
    etat = _attendre_ha(op, sess_a)
    op.etape('groupe LVM « vsphere » sur le disque répliqué', 86)
    groupe = groupe_replique(op, sess_a, totp, int(a['disque_gio']), p.get('vg') or 'vsphere')
    res = {'vms': [vm_a._moId, vm_b._moId], 'noms_vm': [vm_a.name, vm_b.name], 'adresses': [ip_a, ip_b],
           'vip': vip, 'regle_drs': regle, 'ha': etat, 'groupe': groupe,
           'secret': _secret_deploiement(op.id, mdp, totp), 'enregistre': False}
    _garder(op, res)
    if p.get('enregistrer', True):
        op.etape('jeton d\'API « vsphere », ajout du cluster au plugin', 92)
        # l'adresse du cluster est sur le réseau de stockage (montée par les hôtes) : l'appliance pilote le cluster
        # par les adresses de management des deux nœuds (nœud actif choisi à chaque opération)
        res.update(_enregistrer(op, f'{ip_a},{ip_b}', emp_a, mdp, totp, acteur, 'vcenter-plugin', vm_a.name,
                                [emp_b]))
    return res


DISQUE_REPLIQUE = '/dev/drbd/by-res/kha/0'


def etat_avec_groupe(desire: dict, vg: str, disque_gio: int) -> dict | None:
    """État désiré + groupe LVM `vg` (pool fin à 90 %) sur le disque répliqué du cluster ; None s'il y est déjà."""
    groupes = desire.get('volume_groups') or []
    if any(DISQUE_REPLIQUE in (g.get('pvs') or []) or g.get('name') == vg for g in groupes):
        return None
    d = dict(desire)
    d['volume_groups'] = groupes + [{'name': vg, 'pvs': [DISQUE_REPLIQUE],
                                     'thin_pool': {'name': 'tp0', 'size_gib': max(1, int(disque_gio * 0.9))}}]
    return d


def groupe_replique(op, sa: SessionAdmin, totp_secret: str, disque_gio: int, vg: str = 'vsphere',
                    delai: float = 900) -> str:
    """Support des datastores d'un cluster : groupe LVM sur le disque répliqué, créé par le plan kstore du nœud actif
    (plan puis application, comme la page Disques ; les étapes destructives sont confirmées avec un code TOTP)."""
    d = etat_avec_groupe(sa.appel('GET', '/api/state').get('desired') or {}, vg, disque_gio)
    if d is None:
        op.log(f'groupe {vg} déjà présent sur le disque répliqué')
        return vg
    plan = sa.appel('POST', '/api/plan', {'desired': d})
    op.log(f'plan : {sum(len(u.get("steps") or []) for u in plan.get("units") or [])} étape(s), confirmation '
           f'{", ".join(plan.get("confirm") or []) or "aucune"}')
    corps = {'desired': d, 'hash': plan.get('hash'), 'confirm': plan.get('confirm') or [], 'secrets': {},
             'reason': 'kstore vCenter Plugin : support des datastores du cluster', 'plan': plan}
    if corps['confirm']:
        corps['totp'] = kcfg.totp(totp_secret, time.time() + 30)    # code de la connexion déjà consommé
    jid = sa.appel('POST', '/api/apply', corps)['job']
    fin = time.time() + delai
    while True:
        j = sa.appel('GET', f'/api/jobs/{jid}')
        if j.get('state') == 'done':
            res = j.get('result') or {}
            if res.get('error'):
                raise ErreurDeploiement(f'groupe {vg} : {res["error"]}')
            op.log(f'groupe {vg} créé sur {DISQUE_REPLIQUE} (pool fin tp0)')
            return vg
        if j.get('state') != 'running':
            raise ErreurDeploiement(f'groupe {vg} : {j.get("error") or j.get("result") or j.get("state")}')
        if time.time() > fin:
            raise ErreurDeploiement(f'groupe {vg} : application non terminée après {int(delai)} s')
        time.sleep(5)


def _attendre_jeton(op, sa: SessionAdmin, delai: float = 900) -> str:
    fin = time.time() + delai
    while True:
        try:
            return sa.appel('GET', '/api/ha/jeton')['jeton']
        except ErreurKstore as e:
            if time.time() > fin:
                raise ErreurDeploiement(f'jeton d\'appairage indisponible sur le premier nœud : {e.detail}')
            time.sleep(10)


def _attendre_ha(op, sa: SessionAdmin, delai: float = 3600) -> dict:
    fin = time.time() + delai
    dernier = ''
    while time.time() < fin:
        try:
            d = sa.appel('GET', '/api/ha').get('daemon') or {}
            loc = d.get('local') or {}
            dr = loc.get('drbd') or {}
            s = f'rôle {loc.get("role")}, pair vivant {d.get("peer_alive")}, DRBD {dr.get("cs")}/{dr.get("disk")}'
            if s != dernier:
                op.log(s)
                dernier = s
            if d.get('peer_alive') and dr.get('cs') == 'Connected' and dr.get('disk') == 'UpToDate':
                return {'role': loc.get('role'), 'drbd': dr}
        except ErreurKstore as e:
            op.log(f'état HA : {e.detail}')
        time.sleep(15)
    raise ErreurDeploiement('cluster : réplication non établie dans le délai')


def _anti_affinite(op, hote, vms: list, nom: str) -> str | None:
    cl = vcops.cluster_de(hote)
    if not cl:
        op.log('hôtes hors cluster : pas de règle DRS (les nœuds sont déjà sur deux hôtes différents)')
        return None
    if not all(vcops.cluster_de(v.runtime.host) == cl for v in vms):
        op.log('nœuds dans des clusters différents : pas de règle DRS')
        return None
    if not cl.configurationEx.drsConfig.enabled:
        op.log(f'DRS désactivé sur {cl.name} : règle créée, appliquée dès l\'activation de DRS')
    regle = vim.cluster.AntiAffinityRuleSpec(name=nom, enabled=True, mandatory=False, vm=vms)
    spec = vim.cluster.ConfigSpecEx(rulesSpec=[vim.cluster.RuleSpec(operation='add', info=regle)])
    _attendre_tache(cl.ReconfigureComputeResource_Task(spec, True), f'règle DRS {nom}')
    op.log(f'{cl.name} : règle DRS d\'anti-affinité « {nom} » ({", ".join(v.name for v in vms)})')
    return nom


def finaliser_ajout(op, oid: str, acteur: str) -> dict:
    """Ajout au plugin d'un kstore déployé dont la version n'acceptait pas encore le rôle « vsphere »."""
    d = store.q('SELECT * FROM operation WHERE id=?', (oid,))
    if not d or not d[0].get('resultat'):
        raise ErreurDeploiement('déploiement inconnu')
    r = json.loads(d[0]['resultat'])
    s = lire_secret_deploiement(oid, r['secret'])
    if r.get('adresses'):                          # cluster : adresses de management des deux nœuds
        ip = ','.join(r['adresses'])
        emps = [tlspin.lire_certificat(a, 443)[0] for a in r['adresses']]
        emp, autres = emps[0], emps[1:]
    else:
        ip = r.get('adresse')
        emp, autres = tlspin.lire_certificat(ip, 443)[0], []
        if r.get('empreinte') and r.get('empreinte') != emp:
            raise ErreurDeploiement(f'{ip} : certificat changé depuis le déploiement ({emp})')
    if r.get('enregistre'):
        raise ErreurDeploiement('système déjà ajouté au plugin')
    res = _enregistrer(op, ip, emp, s['mdp'], s['totp'], acteur, 'vcenter-plugin',
                       r.get('nom_vm') or (r.get('noms_vm') or [''])[0], autres)
    if res.get('enregistre'):                     # le déploiement d'origine n'est plus à finaliser
        r.update(enregistre=True, systeme=res['systeme'])
        r.pop('raison', None)
        store.x('UPDATE operation SET resultat=? WHERE id=?', (json.dumps(r, ensure_ascii=False), oid))
    return res
