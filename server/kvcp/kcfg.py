"""Fichier de configuration kstore (format « kstore-config », version 1) produit par l'assistant de déploiement.

Le fichier est remis à la VM par la propriété guestinfo.kstore.config (« base64:… ») et lu par kstore au premier
démarrage (kstore/firstconfig.py). Les secrets (TOTP du compte admin, jeton d'appairage HA) sont chiffrés comme le
fait kstore : scrypt N=2^15 r=8 p=1 → clé AES-256-GCM, sel 16 octets, nonce 12 octets, données associées
« kstore-config-file-1 » ; la phrase de passe passe par guestinfo.kstore.passphrase."""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import secrets
import struct
import hmac
import time

import yaml
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AAD = b'kstore-config-file-1'
HOSTNAME = re.compile(r'^[a-z][a-z0-9-]{0,14}$')
NOM_HA = re.compile(r'^[a-z][a-z0-9-]{0,30}$')
IFNAME = re.compile(r'^[a-z][a-z0-9.]{1,14}$')
NTP = re.compile(r'^[a-z0-9]([a-z0-9.-]{0,250})$')
TZ = re.compile(r'^[A-Za-z]+(?:/[A-Za-z0-9_+-]+){0,2}$')
BYID = re.compile(r'^/dev/disk/by-id/[A-Za-z0-9:._-]{1,200}$')


class ErreurConfig(ValueError):
    pass


# ----------------------------------------------------------------------------------------------- secrets
def hash_mot_de_passe(pw: str, sel: bytes | None = None) -> str:
    """Même format que kstore (auth.hash_password) : scrypt$15$8$1$<sel b64>$<hash b64>."""
    if len(pw) < 12:
        raise ErreurConfig('mot de passe admin : 12 caractères minimum')
    sel = sel or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=sel, n=2 ** 15, r=8, p=1, maxmem=64 << 20, dklen=32)
    return f'scrypt$15$8$1${base64.b64encode(sel).decode()}${base64.b64encode(h).decode()}'


def totp_nouveau() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


def totp(secret: str, t: float | None = None) -> str:
    t = int(time.time() if t is None else t)
    key = base64.b32decode(secret + '=' * (-len(secret) % 8))
    h = hmac.new(key, struct.pack('>Q', t // 30), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return f'{(struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}'


def chiffrer_secrets(sec: dict, phrase: str, sel: bytes | None = None, nonce: bytes | None = None) -> dict:
    if len(phrase) < 12:
        raise ErreurConfig('phrase de passe : 12 caractères minimum')
    sel = sel or os.urandom(16)
    nonce = nonce or os.urandom(12)
    cle = hashlib.scrypt(phrase.encode(), salt=sel, n=2 ** 15, r=8, p=1, maxmem=64 << 20, dklen=32)
    raw = json.dumps({k: v for k, v in sec.items() if v is not None}, separators=(',', ':')).encode()
    ct = AESGCM(cle).encrypt(nonce, raw, AAD)
    return {'kdf': 'scrypt-n15-r8-p1', 'cipher': 'AES-256-GCM', 'salt': base64.b64encode(sel).decode(),
            'nonce': base64.b64encode(nonce).decode(), 'ct': base64.b64encode(ct).decode()}


def dechiffrer_secrets(enc: dict, phrase: str) -> dict:
    cle = hashlib.scrypt(phrase.encode(), salt=base64.b64decode(enc['salt']), n=2 ** 15, r=8, p=1,
                         maxmem=64 << 20, dklen=32)
    return json.loads(AESGCM(cle).decrypt(base64.b64decode(enc['nonce']), base64.b64decode(enc['ct']), AAD))


# ----------------------------------------------------------------------------------------------- validation
def _cidr(v: str, quoi: str) -> str:
    try:
        i = ipaddress.ip_interface(v)
    except ValueError:
        raise ErreurConfig(f'{quoi} : adresse IPv4/préfixe attendue (ex. 192.0.2.20/24)') from None
    if i.version != 4 or '/' not in v or i.network.prefixlen in (0, 32):
        raise ErreurConfig(f'{quoi} : adresse IPv4/préfixe attendue (ex. 192.0.2.20/24)')
    return str(i)


def _ip(v: str, quoi: str) -> str:
    try:
        a = ipaddress.ip_address(v)
    except ValueError:
        raise ErreurConfig(f'{quoi} : adresse IPv4 attendue') from None
    if a.version != 4:
        raise ErreurConfig(f'{quoi} : adresse IPv4 attendue')
    return str(a)


MAC = re.compile(r'^([0-9a-f]{2}:){5}[0-9a-f]{2}$')


def _ifname(v: str) -> str:
    """Nom de carte, ou adresse MAC (serveur physique : traduite en nom par l'installateur de l'ISO kstore)."""
    if not (IFNAME.fullmatch(v or '') or MAC.fullmatch(v or '')):
        raise ErreurConfig(f'interface {v!r} invalide')
    return v


# ----------------------------------------------------------------------------------------------- documents
def base(hostname: str, mgmt: dict, mot_de_passe_hash: str, fuseau: str = 'Europe/Paris',
         ntp: list[str] | None = None, interfaces: list[dict] | None = None) -> dict:
    """Document commun : système, réseau complet (management + cartes supplémentaires), compte admin.

    mgmt = {interface, adresse (cidr), passerelle, dns[], recherche[]} ; interfaces = [{interface, adresse, role}]."""
    if not HOSTNAME.fullmatch(hostname or ''):
        raise ErreurConfig('nom d\'hôte : minuscules, chiffres et tirets, 15 caractères au plus, commence par une '
                           'lettre')
    if not TZ.fullmatch(fuseau or ''):
        raise ErreurConfig('fuseau horaire invalide')
    for s in ntp or []:
        if not NTP.fullmatch(s):
            raise ErreurConfig(f'serveur NTP {s} invalide')
    adr = _cidr(mgmt['adresse'], 'adresse de management')
    gw = _ip(mgmt['passerelle'], 'passerelle') if mgmt.get('passerelle') else None
    if gw and ipaddress.ip_address(gw) not in ipaddress.ip_interface(adr).network:
        raise ErreurConfig(f'passerelle {gw} hors du réseau {ipaddress.ip_interface(adr).network}')
    eth = [{'name': _ifname(mgmt['interface']), 'role': 'mgmt', 'addresses': [adr],
            **({'gateway4': gw} if gw else {}),
            'dns': [_ip(d, 'DNS') for d in mgmt.get('dns') or []][:6],
            'search': [s for s in mgmt.get('recherche') or [] if re.fullmatch(r'^[a-z0-9.-]{1,253}$', s)][:6]}]
    vus = {adr.split('/')[0]}
    for it in interfaces or []:
        a = _cidr(it['adresse'], f'adresse de {it["interface"]}')
        if a.split('/')[0] in vus:
            raise ErreurConfig(f'adresse {a} en double')
        vus.add(a.split('/')[0])
        eth.append({'name': _ifname(it['interface']), 'role': it.get('role') or 'storage', 'addresses': [a]})
    if len({e['name'] for e in eth}) != len(eth):
        raise ErreurConfig('interface en double')
    return {
        'format': 'kstore-config', 'version': 1,
        'meta': {'generator': 'kstore-vcenter', 'created': time.strftime('%Y-%m-%dT%H:%M:%S%z')},
        'system': {'hostname': hostname, 'timezone': fuseau, **({'ntp': ntp} if ntp else {})},
        'network': {'full': {'ethernets': eth}},
        'admin': {'username': 'kstore-admin', 'password_hash': mot_de_passe_hash},
        'options': {'wipe_disks': True},
    }


def stockage_simple(disque_byid: str, disque_gio: int, vg: str = 'vsphere') -> dict:
    """Nœud seul : groupe de volumes sur le disque de données avec un pool fin (90 % du disque : volumes fins et
    snapshots kstore), services NFS et iSCSI actifs."""
    if not BYID.fullmatch(disque_byid):
        raise ErreurConfig('disque de données : chemin /dev/disk/by-id/ attendu')
    pool = max(1, int(disque_gio * 0.9))
    return {'format': 1, 'volume_groups': [{'name': vg, 'pvs': [disque_byid],
                                            'thin_pool': {'name': 'tp0', 'size_gib': pool}}],
            'services': [{'name': 'nfs', 'enabled': True}, {'name': 'iscsi', 'enabled': True}]}


def services_seuls() -> dict:
    return {'format': 1, 'services': [{'name': 'nfs', 'enabled': True}, {'name': 'iscsi', 'enabled': True}]}


def ha_creer(cluster: str, noeud: str, pair: str, pair_hote: str, pair_ip_repl: str, pair_mgmt: str, vip: str,
             prefixe: int, iface: str, mgmt_iface: str, disque: str, repl_ifaces: list[str], repl_adresse: str) -> dict:
    for n, v in (('cluster', cluster), ('nœud', noeud), ('pair', pair)):
        if not NOM_HA.fullmatch(v or ''):
            raise ErreurConfig(f'nom de {n} invalide : {v!r}')
    if noeud == pair:
        raise ErreurConfig('les deux nœuds doivent avoir des noms différents')
    if not BYID.fullmatch(disque):
        raise ErreurConfig('disque répliqué : chemin /dev/disk/by-id/ attendu')
    return {'mode': 'creer', 'cluster_mode': 'ap', 'cluster': cluster, 'node': noeud, 'peer': pair,
            'peer_host': pair_hote, 'peer_ip': _ip(pair_ip_repl, 'réplication du pair'),
            'peer_mgmt': _ip(pair_mgmt, 'management du pair'), 'vip': _ip(vip, 'adresse du cluster'),
            'prefix': int(prefixe), 'iface': _ifname(iface), 'mgmt_iface': _ifname(mgmt_iface), 'disk': disque,
            'replication': {'ifaces': [_ifname(x) for x in repl_ifaces],
                            'address': _cidr(repl_adresse, 'adresse de réplication')}}


def ha_rejoindre(iface: str, mgmt_iface: str, disque: str, repl_ifaces: list[str], repl_adresse: str) -> dict:
    if not BYID.fullmatch(disque):
        raise ErreurConfig('disque répliqué : chemin /dev/disk/by-id/ attendu')
    return {'mode': 'rejoindre', 'iface': _ifname(iface), 'mgmt_iface': _ifname(mgmt_iface), 'disk': disque,
            'replication': {'ifaces': [_ifname(x) for x in repl_ifaces],
                            'address': _cidr(repl_adresse, 'adresse de réplication')}}


def finaliser(doc: dict, secrets_clairs: dict, phrase: str) -> str:
    """Document YAML final (secrets chiffrés), à passer en guestinfo.kstore.config (« base64:… »)."""
    d = dict(doc)
    if secrets_clairs:
        d['secrets'] = chiffrer_secrets(secrets_clairs, phrase)
    return yaml.safe_dump(d, sort_keys=False, allow_unicode=True)


def guestinfo(yaml_txt: str) -> str:
    return 'base64:' + base64.b64encode(yaml_txt.encode()).decode()


def byid_vmdk(uuid_vmdk: str) -> str:
    """Chemin /dev/disk/by-id/ d'un disque virtuel VMware vu par Linux (disk.EnableUUID=TRUE) : wwn-0x + UUID."""
    h = uuid_vmdk.replace('-', '').replace(' ', '').lower()
    if not re.fullmatch(r'[0-9a-f]{32}', h):
        raise ErreurConfig(f'UUID de disque virtuel inattendu : {uuid_vmdk!r}')
    return '/dev/disk/by-id/wwn-0x' + h
