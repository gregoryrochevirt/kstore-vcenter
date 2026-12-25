"""Installation de kstore sur des serveurs physiques par leur BMC (Redfish), nœud seul ou cluster HA à deux nœuds.

Déroulé pour un serveur :
1. contrôle préalable (modèle, état d'alimentation, lecteur CD virtuel, licence du média virtuel, disques et cartes) ;
2. fichier de configuration kstore (même document que pour une VM : système, réseau, compte, stockage, HA) avec
   `install` (disque système, installation sans question) ; les cartes sont désignées par leur adresse MAC (seule
   donnée connue de la BMC) et traduites en noms par l'installateur de l'ISO (iso/setup/macs.sh) ;
3. copie de l'ISO kstore dont l'emplacement de configuration (/kstore/config-slot.bin, iso/setup/slot.sh) reçoit le
   fichier et sa phrase de passe — l'ISO n'est pas reconstruite, l'amorçage n'est pas touché ;
4. ISO servie par l'appliance en HTTPS à une URL à jeton aléatoire (valable pendant l'opération), montée en média
   virtuel (InsertMedia), démarrage unique sur le CD virtuel, mise sous tension (ou redémarrage forcé si demandé) ;
5. suivi : kstore répond en HTTPS sur son adresse de management (installation puis premier démarrage) ;
6. éjection du média, ISO personnalisée supprimée, jeton révoqué ; ajout au plugin comme pour une VM.
Retour arrière en cas d'échec avant la fin de l'installation : média éjecté, démarrage unique annulé, ISO et jeton
supprimés ; le serveur n'est jamais éteint d'office (une installation commencée ne peut pas être annulée à distance)."""
from __future__ import annotations

import ipaddress
import json
import os
import secrets
import shutil
import time

from . import bmc, config, deploy, kcfg, ova, store

MAGIE = b'KSTORE-CONFIG-SLOT-V1\n'
TAILLE_SLOT = 1 << 20
SECTEUR = 2048
DUREE_MEDIA = 6 * 3600


class ErreurPhysique(Exception):
    pass


# ----------------------------------------------------------------------------------------------- ISO
def obtenir_iso(op, source: dict) -> str:
    t = source.get('type')
    if t == 'github':
        op.etape('recherche de la dernière ISO publique de kstore', 2)
        rel = ova.derniere_version(extension='.iso')
        op.log(f'kstore {rel["version"]} ({rel["nom"]}, {rel["taille"] >> 20} Mio)')
        return ova.telecharger(rel['url'], None, op.log, rel['sha256sums'])
    if t == 'fichier':
        p = ova.chemin_cache(source['nom'])
        if not p.endswith('.iso'):
            raise ErreurPhysique('fichier .iso attendu pour un serveur physique')
        return p
    raise ErreurPhysique('source de l\'ISO : github ou fichier')


def trouver_emplacement(chemin: str) -> int:
    """Position de l'emplacement de configuration vierge : début de secteur, magie suivie d'octets nuls."""
    trouve = []
    with open(chemin, 'rb') as f:
        pos = 0
        while True:
            bloc = f.read(SECTEUR * 512)
            if not bloc:
                break
            i = 0
            while True:
                i = bloc.find(MAGIE, i)
                if i < 0:
                    break
                if (pos + i) % SECTEUR == 0:
                    trouve.append(pos + i)
                i += 1
            pos += len(bloc)
    vierges = []
    with open(chemin, 'rb') as f:
        for p in trouve:
            f.seek(p + len(MAGIE))
            if f.read(4096) == b'\0' * 4096:
                vierges.append(p)
    if len(vierges) != 1:
        raise ErreurPhysique('ISO sans emplacement de configuration (kstore avec l\'intégration vCenter requis)'
                             if not vierges else 'ISO : plusieurs emplacements de configuration')
    return vierges[0]


def contenu_emplacement(yaml_txt: str, phrase: str) -> bytes:
    if '\n---8<--- ' in '\n' + yaml_txt or '\n' in phrase:
        raise ErreurPhysique('fichier de configuration : séparateur réservé')
    b = MAGIE + ('---8<--- pass\n' + phrase + '\n---8<--- yaml\n' + yaml_txt.rstrip('\n') + '\n---8<--- fin\n').encode()
    if len(b) > TAILLE_SLOT:
        raise ErreurPhysique('fichier de configuration trop grand pour l\'emplacement de l\'ISO (1 Mio)')
    return b + b'\0' * (TAILLE_SLOT - len(b))


def preparer_iso(base: str, yaml_txt: str, phrase: str, nom: str) -> str:
    pos = trouver_emplacement(base)
    d = os.path.join(config.VAR, 'media')
    os.makedirs(d, mode=0o700, exist_ok=True)
    dest = os.path.join(d, nom + '.iso')
    shutil.copyfile(base, dest)
    os.chmod(dest, 0o600)
    with open(dest, 'r+b') as f:
        f.seek(pos)
        f.write(contenu_emplacement(yaml_txt, phrase))
    return dest


def publier_media(chemin: str, oid: str) -> str:
    jeton = secrets.token_urlsafe(32)
    store.x('INSERT INTO media(jeton, chemin, operation, expire) VALUES(?,?,?,?)',
            (jeton, chemin, oid, time.time() + DUREE_MEDIA))
    return jeton


def media(jeton: str) -> str | None:
    store.x('DELETE FROM media WHERE expire<?', (time.time(),))
    r = store.q('SELECT chemin FROM media WHERE jeton=?', (jeton,))
    return r[0]['chemin'] if r and os.path.isfile(r[0]['chemin']) else None


def retirer_media(chemin: str) -> None:
    store.x('DELETE FROM media WHERE chemin=?', (chemin,))
    try:
        os.unlink(chemin)
    except OSError:
        pass


def url_media(jeton: str, adresse: str | None) -> str:
    reg = config.reglages()
    a = adresse or reg.get('adresse')
    if not a:
        raise ErreurPhysique('adresse de l\'appliance inconnue : l\'indiquer dans l\'assistant (vue par la BMC)')
    port = int(reg.get('port') or 443)
    return f'https://{a}{"" if port == 443 else ":" + str(port)}/kvcp/media/{jeton}.iso'


# ----------------------------------------------------------------------------------------------- paramètres
def _mac(v: str) -> str:
    v = (v or '').strip().lower()
    if not bmc.MAC.fullmatch(v):
        raise ErreurPhysique(f'adresse MAC invalide : {v!r}')
    return v


def valider_serveur(s: dict, inv: dict, n_cartes: int) -> dict:
    """{bmc, disque_systeme, disques_donnees, cartes[mgmt, stockage?, réplication?], redemarrer} contrôlé contre
    l'inventaire de la BMC."""
    # disques : chemins by-id de l'inventaire, ou saisis (volume RAID ou disque SATA dont la BMC ne donne pas
    # l'identifiant vu par Linux) ; l'installateur kstore refuse un chemin absent du serveur
    sysd = s.get('disque_systeme') or ''
    donnees = list(s.get('disques_donnees') or [])
    for d in [sysd] + donnees:
        if not kcfg.BYID.fullmatch(d or ''):
            raise ErreurPhysique(f'disque {d!r} : chemin /dev/disk/by-id/… attendu')
    if not donnees:
        raise ErreurPhysique('au moins un disque de données')
    if sysd in donnees or len(set(donnees)) != len(donnees):
        raise ErreurPhysique('disque système et disques de données distincts')
    macs = [_mac(m) for m in s.get('cartes') or []]
    if len(macs) != n_cartes or len(set(macs)) != len(macs):
        raise ErreurPhysique(f'{n_cartes} carte(s) réseau distinctes attendues')
    connues = {c['mac'] for c in inv['cartes']}
    for m in macs:
        if connues and m not in connues:
            raise ErreurPhysique(f'carte {m} absente de l\'inventaire de la BMC')
    if not inv.get('media'):
        raise ErreurPhysique('BMC sans lecteur CD virtuel (média virtuel)')
    if inv['licence'].get('ok') is False:
        raise ErreurPhysique(f'licence du média virtuel absente : {inv["licence"]["detail"]} — iDRAC Enterprise / '
                             'Datacenter ou iLO Advanced requis')
    if inv.get('alimentation') == 'On' and not s.get('redemarrer'):
        raise ErreurPhysique('serveur allumé : cocher « redémarrer le serveur » pour l\'installer (son système '
                             'actuel sera remplacé)')
    return {'disque_systeme': sysd, 'disques_donnees': donnees, 'cartes': macs,
            'redemarrer': bool(s.get('redemarrer'))}


def stockage_disques(byids: list[str], total_gio: int, vg: str = 'vsphere') -> dict:
    """État désiré : groupe LVM « vg » sur les disques de données (effacés) avec un pool fin à 90 %, services NFS et
    iSCSI — comme kcfg.stockage_simple pour une VM, sur un ou plusieurs disques."""
    d = kcfg.stockage_simple(byids[0], total_gio, vg)
    d['volume_groups'][0]['pvs'] = list(byids)
    return d


def _install(doc: dict, disque: str) -> dict:
    doc['install'] = {'language': 'fr', 'disks': [disque], 'mirror': False, 'unattended': True}
    doc.setdefault('options', {})['wipe_disks'] = True
    return doc


# ----------------------------------------------------------------------------------------------- un serveur
class Serveur:
    """Un serveur en cours d'installation : BMC, inventaire, ISO personnalisée ; retour arrière."""

    def __init__(self, op, bid: str):
        self.op, self.bid = op, bid
        self.r = bmc.client(bid)
        self.b = bmc.lire(bid)
        self.inv = None
        self.iso = None
        self.insere = False
        self.boot = False

    def controler(self) -> dict:
        self.inv = bmc.inventaire(self.r)
        i = self.inv
        self.op.log(f'{self.b["adresse"]} : {i["fabricant"]} {i["modele"]} (n° {i["serie"]}), BMC {i["bmc"]["modele"]} '
                    f'{i["bmc"]["firmware"]}, alimentation {i["alimentation"]}, licence : {i["licence"]["detail"]}')
        return i

    def installer(self, yaml_txt: str, phrase: str, base_iso: str, adresse_app: str | None, redemarrer: bool,
                  pct: int) -> None:
        nom = f'{self.op.id}-{self.bid}'
        self.op.etape(f'{self.b["adresse"]} : ISO kstore avec le fichier de configuration', pct)
        self.iso = preparer_iso(base_iso, yaml_txt, phrase, nom)
        url = url_media(publier_media(self.iso, self.op.id), adresse_app)
        self.op.log(f'{self.b["adresse"]} : ISO servie par l\'appliance (URL à jeton, valable pendant l\'opération)')
        self.op.etape(f'{self.b["adresse"]} : média virtuel, démarrage unique sur le CD, mise sous tension', pct + 2)
        bmc.inserer(self.r, self.inv['media'], url)
        self.insere = True
        bmc.demarrage_unique_cd(self.r, self.inv['systeme'])
        self.boot = True
        geste = bmc.alimenter(self.r, self.inv, redemarrer)
        self.op.log(f'{self.b["adresse"]} : {geste} — installation de kstore depuis le CD virtuel')

    def terminer(self) -> None:
        """Après l'installation : média éjecté, ISO et jeton supprimés."""
        try:
            if self.insere:
                bmc.ejecter(self.r, self.inv['media'])
                self.op.log(f'{self.b["adresse"]} : média virtuel éjecté')
        except (bmc.ErreurBmc, OSError) as e:
            self.op.log(f'{self.b["adresse"]} : éjection du média refusée ({getattr(e, "detail", e)}) — à éjecter '
                        'depuis la BMC')
        self.insere = False
        if self.iso:
            retirer_media(self.iso)
            self.iso = None

    def annuler(self) -> None:
        """Retour arrière : démarrage unique annulé, média éjecté, ISO supprimée. Le serveur n'est pas éteint."""
        if self.boot:
            try:
                bmc.annuler_demarrage(self.r, self.inv['systeme'])
                self.op.log(f'{self.b["adresse"]} : démarrage unique annulé')
            except (bmc.ErreurBmc, OSError) as e:
                self.op.log(f'{self.b["adresse"]} : annulation du démarrage unique refusée '
                            f'({getattr(e, "detail", e)})')
        self.terminer()


def _attendre(op, ip: str, delai: float = 5400) -> str:
    """Installation par l'ISO (10 à 30 min selon le serveur) puis premier démarrage."""
    return deploy.attendre_kstore(op, ip, delai)


def _doc(hostname: str, mgmt: dict, h: str, p: dict, autres: list) -> dict:
    return kcfg.base(hostname, mgmt, h, p.get('fuseau') or 'Europe/Paris', p.get('ntp') or None, autres)


def deployer_un(op, p: dict, acteur: str) -> dict:
    s_ = p['serveur']
    srv = Serveur(op, s_['bmc'])
    op.etape('contrôle préalable du serveur par sa BMC', 5)
    inv = srv.controler()
    n_cartes = 1 + len(p.get('interfaces') or [])
    v = valider_serveur(s_, inv, n_cartes)
    mdp = p['mot_de_passe']
    h = kcfg.hash_mot_de_passe(mdp)
    totp = kcfg.totp_nouveau()
    phrase = secrets.token_urlsafe(24)
    store.x('UPDATE operation SET resultat=? WHERE id=?',
            (json.dumps({'secret': deploy._secret_deploiement(op.id, mdp, totp)}), op.id))
    base = obtenir_iso(op, p['source'])
    mgmt = dict(p['mgmt'], interface=v['cartes'][0])
    autres = [{'interface': v['cartes'][i + 1], 'adresse': it['adresse'], 'role': it.get('role', 'storage')}
              for i, it in enumerate(p.get('interfaces') or [])]
    doc = _install(_doc(p['hostname'], mgmt, h, p, autres), v['disque_systeme'])
    total = sum(int(d.get('taille') or 0) for d in inv['disques'] if d.get('byid') in v['disques_donnees']) >> 30
    doc['storage'] = stockage_disques(v['disques_donnees'], total or int(p.get('disque_gio') or 0), p.get('vg') or 'vsphere')
    yaml_txt = kcfg.finaliser(doc, {'admin_totp': totp}, phrase)
    try:
        srv.installer(yaml_txt, phrase, base, p.get('adresse_appliance'), v['redemarrer'], 20)
        op.etape(f'{srv.b["adresse"]} : installation de kstore et premier démarrage', 40)
        ip = mgmt['adresse'].split('/')[0]
        emp = _attendre(op, ip)
    except Exception:
        srv.annuler()
        raise
    srv.terminer()
    res = {'bmc': srv.bid, 'serveur': f'{inv["fabricant"]} {inv["modele"]} ({inv["serie"]})', 'adresse': ip,
           'empreinte': emp, 'secret': deploy._secret_deploiement(op.id, mdp, totp), 'enregistre': False}
    deploy._garder(op, res)
    if p.get('enregistrer', True):
        op.etape('connexion admin, jeton d\'API « vsphere », ajout au plugin', 90)
        res.update(deploy._enregistrer(op, ip, emp, mdp, totp, acteur, 'vcenter-plugin', None))
    return res


def deployer_cluster(op, p: dict, acteur: str) -> dict:
    """Deux serveurs physiques : création du cluster sur A puis jonction de B (fichier de configuration), groupe LVM
    sur le disque répliqué. Pas de règle DRS (serveurs physiques)."""
    cl = p['cluster']
    na, nb = p['noms']
    ma, mb = p['mgmt']
    sa_, sb_ = p['stockage']
    ra, rb = p['replication']
    vip = kcfg._ip(cl['vip'], 'adresse du cluster')
    pref = int(cl.get('prefixe') or ipaddress.ip_interface(sa_).network.prefixlen)
    if ipaddress.ip_address(vip) not in ipaddress.ip_interface(sa_).network:
        raise ErreurPhysique(f'adresse du cluster {vip} hors du réseau de stockage {ipaddress.ip_interface(sa_).network}')
    sa_p, sb_p = p['serveurs']
    if sa_p['bmc'] == sb_p['bmc']:
        raise ErreurPhysique('deux serveurs distincts attendus')
    A, B = Serveur(op, sa_p['bmc']), Serveur(op, sb_p['bmc'])
    op.etape('contrôle préalable des deux serveurs par leur BMC', 4)
    va = valider_serveur(sa_p, A.controler(), 3)
    vb = valider_serveur(sb_p, B.controler(), 3)
    if len(va['disques_donnees']) != 1 or len(vb['disques_donnees']) != 1:
        raise ErreurPhysique('cluster : un disque de données (répliqué) par serveur')
    mdp = p['mot_de_passe']
    h = kcfg.hash_mot_de_passe(mdp)
    totp = kcfg.totp_nouveau()
    phrase = secrets.token_urlsafe(24)
    store.x('UPDATE operation SET resultat=? WHERE id=?',
            (json.dumps({'secret': deploy._secret_deploiement(op.id, mdp, totp)}), op.id))
    base = obtenir_iso(op, p['source'])
    ca, cb = va['cartes'], vb['cartes']
    ip_a, ip_b = ma['adresse'].split('/')[0], mb['adresse'].split('/')[0]
    doc_a = _install(_doc(na, dict(ma, interface=ca[0]), h, p, [{'interface': ca[1], 'adresse': sa_,
                                                                  'role': 'storage'}]), va['disque_systeme'])
    doc_a['storage'] = kcfg.services_seuls()
    doc_a['ha'] = kcfg.ha_creer(cl['nom'], na, nb, nb, rb.split('/')[0], ip_b, vip, pref, ca[1], ca[0],
                                va['disques_donnees'][0], [ca[2]], ra)
    try:
        A.installer(kcfg.finaliser(doc_a, {'admin_totp': totp}, phrase), phrase, base, p.get('adresse_appliance'),
                    va['redemarrer'], 10)
        op.etape(f'{na} : installation, création du cluster {cl["nom"]}', 20)
        emp_a = _attendre(op, ip_a)
    except Exception:
        A.annuler()
        raise
    A.terminer()
    sess_a = deploy.SessionAdmin(ip_a, emp_a, mdp, totp)
    jeton_ha = deploy._attendre_jeton(op, sess_a)
    doc_b = _install(_doc(nb, dict(mb, interface=cb[0]), h, p, [{'interface': cb[1], 'adresse': sb_,
                                                                  'role': 'storage'}]), vb['disque_systeme'])
    doc_b['storage'] = kcfg.services_seuls()
    doc_b['ha'] = kcfg.ha_rejoindre(cb[1], cb[0], vb['disques_donnees'][0], [cb[2]], rb)
    try:
        B.installer(kcfg.finaliser(doc_b, {'admin_totp': totp, 'ha_jeton': jeton_ha}, phrase), phrase, base,
                    p.get('adresse_appliance'), vb['redemarrer'], 45)
        op.etape(f'{nb} : installation, jonction au cluster {cl["nom"]}', 55)
        emp_b = _attendre(op, ip_b)
    except Exception:
        B.annuler()
        raise
    B.terminer()
    op.etape('attente de la réplication (pair vu, copie à jour)', 80)
    etat = deploy._attendre_ha(op, sess_a)
    op.etape('groupe LVM « vsphere » sur le disque répliqué', 86)
    taille = next((d['taille'] for d in A.inv['disques'] if d.get('byid') == va['disques_donnees'][0]), None)
    groupe = deploy.groupe_replique(op, sess_a, totp, int((taille or 0) >> 30) or 0, p.get('vg') or 'vsphere')
    res = {'bmc': [A.bid, B.bid], 'adresses': [ip_a, ip_b], 'vip': vip, 'regle_drs': None, 'ha': etat,
           'groupe': groupe, 'secret': deploy._secret_deploiement(op.id, mdp, totp), 'enregistre': False}
    deploy._garder(op, res)
    if p.get('enregistrer', True):
        op.etape('jeton d\'API « vsphere », ajout du cluster au plugin', 92)
        res.update(deploy._enregistrer(op, f'{ip_a},{ip_b}', emp_a, mdp, totp, acteur, 'vcenter-plugin', None,
                                       [emp_b]))
    return res
