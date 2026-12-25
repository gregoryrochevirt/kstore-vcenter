"""Premier démarrage de l'appliance (root, unité kstore-vcenter-premier) : propriétés OVF → nom d'hôte, réseau,
mot de passe admin, certificat TLS, puis enregistrement du plugin dans vCenter si les propriétés le demandent.

Propriétés (transport com.vmware.guestInfo, lues par « vmware-rpctool info-get guestinfo.ovfEnv ») :
  kvcp.hostname, kvcp.ip (adresse/préfixe, vide = DHCP), kvcp.gateway, kvcp.dns (liste), kvcp.domain,
  kvcp.ntp (liste), kvcp.admin_password, kvcp.vcenter (nom DNS ou IP, https:// et port acceptés), kvcp.vcenter_thumbprint
  (SHA-256, facultatif : sans elle, confirmation sur la page d'administration), kvcp.vcenter_user,
  kvcp.vcenter_password.
Relancé à chaque démarrage : la configuration réseau suit les propriétés (modifiables dans vCenter, VM éteinte) ;
le mot de passe admin n'est posé que s'il n'existe pas encore ; le certificat n'est recréé que si l'adresse change ;
l'enregistrement n'est tenté qu'une fois par couple (vCenter, adresse)."""
from __future__ import annotations

import ipaddress
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from . import admin, cli, config, store

ETAT = os.path.join(config.VAR, 'premier.json')
NETWORKD = '/etc/systemd/network/10-kvcp.network'
HOSTNAME = re.compile(r'^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$')
NS = {'oe': 'http://schemas.dmtf.org/ovf/environment/1'}


def journal(m: str) -> None:
    print(f'kstore-vcenter-premier: {m}', flush=True)


def proprietes() -> dict:
    try:
        xml = subprocess.run(['vmware-rpctool', 'info-get guestinfo.ovfEnv'], capture_output=True, text=True,
                             timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if not xml.strip():
        return {}
    out = {}
    for p in ET.fromstring(xml).iter('{%s}Property' % NS['oe']):
        out[p.get('{%s}key' % NS['oe'])] = (p.get('{%s}value' % NS['oe']) or '').strip()
    return out


def _liste(s: str) -> list[str]:
    return [x for x in re.split(r'[\s,;]+', s or '') if x]


def reseau(p: dict) -> str | None:
    """Fichier systemd-networkd de la première carte ; renvoie l'adresse IPv4 statique (ou None en DHCP)."""
    lignes = ['[Match]', 'Name=en*', '', '[Network]']
    ip = p.get('kvcp.ip', '')
    adresse = None
    if ip:
        itf = ipaddress.ip_interface(ip if '/' in ip else ip + '/24')
        adresse = str(itf.ip)
        lignes.append(f'Address={itf.with_prefixlen}')
        if p.get('kvcp.gateway'):
            gw = ipaddress.ip_address(p['kvcp.gateway'])
            lignes.append(f'Gateway={gw}')
    else:
        lignes.append('DHCP=ipv4')
    for d in _liste(p.get('kvcp.dns', '')):
        lignes.append(f'DNS={ipaddress.ip_address(d)}')
    if p.get('kvcp.domain') and HOSTNAME.fullmatch(p['kvcp.domain']):
        lignes.append(f'Domains={p["kvcp.domain"]}')
    for n in _liste(p.get('kvcp.ntp', '')):
        if HOSTNAME.fullmatch(n) or re.fullmatch(r'[0-9.:a-f]+', n):
            lignes.append(f'NTP={n}')
    contenu = '\n'.join(lignes) + '\n'
    try:
        with open(NETWORKD) as f:
            ancien = f.read()
    except OSError:
        ancien = ''
    if contenu != ancien:
        with open(NETWORKD, 'w') as f:
            f.write(contenu)
        subprocess.run(['networkctl', 'reload'], check=False)
        journal('réseau : ' + (f'{ip}' if ip else 'DHCP'))
    return adresse


def adresse_courante(statique: str | None, delai: float = 90) -> str | None:
    if statique:
        return statique
    fin = time.time() + delai
    while time.time() < fin:
        r = subprocess.run(['ip', '-4', '-o', 'addr', 'show', 'scope', 'global'], capture_output=True, text=True)
        m = re.search(r'inet (\d+\.\d+\.\d+\.\d+)/', r.stdout)
        if m:
            return m.group(1)
        time.sleep(3)
    return None


def enregistrement_initial(p: dict, cible: str, etat: dict, **injecte) -> str | None:
    """Enregistrement du plugin demandé par les propriétés OVF (voir vcattente) : une fois par couple (vCenter,
    adresse de l'appliance). Sans empreinte, ou avec une empreinte différente, l'enregistrement est mis en attente de
    confirmation sur la page d'administration, avec le compte et le mot de passe conservés (chiffré) : rien n'est à
    ressaisir. Renvoie 'enregistre', 'attente', ou None (rien à faire / propriété invalide)."""
    from . import vcattente
    try:
        hote, port = vcattente.normaliser_hote(p['kvcp.vcenter'])
    except ValueError as e:
        journal(f'kvcp.vcenter invalide ({e}) : enregistrement à faire depuis la page d\'administration')
        return None
    cle_reg = f'{hote}:{port}|{cible}'
    if etat.get('enregistre') == cle_reg:
        return None
    if store.q('SELECT 1 FROM vcenter WHERE hote=? AND port=?', (hote, port)) and etat.get('attente') == cle_reg:
        etat['enregistre'] = cle_reg            # confirmé depuis la page d'administration (« Oui »)
        return None
    try:
        cible_vc = f'[{hote}]' if ':' in hote else hote
        r = vcattente.premier_demarrage(cible_vc if port == 443 else f'{cible_vc}:{port}', p['kvcp.vcenter_user'],
                                        p['kvcp.vcenter_password'], p.get('kvcp.vcenter_thumbprint', ''), cible,
                                        443, journal=journal, **injecte)
    except Exception as e:  # noqa: BLE001 — l'appliance démarre quand même ; l'erreur est journalisée
        journal(f'enregistrement dans {hote} impossible : {type(e).__name__}')
        return None
    etat['enregistre' if r == 'enregistre' else 'attente'] = cle_reg
    return r


def main() -> int:
    os.makedirs(config.VAR, exist_ok=True)
    os.makedirs(config.ETC, exist_ok=True)
    try:
        with open(ETAT) as f:
            etat = json.load(f)
    except (OSError, ValueError):
        etat = {}
    p = proprietes()
    h = p.get('kvcp.hostname', '').lower()
    if h and HOSTNAME.fullmatch(h):
        court = h.split('.')[0]
        if open('/etc/hostname').read().strip() != court:
            subprocess.run(['hostnamectl', 'set-hostname', court], check=False)
            journal(f'nom d\'hôte : {court}')
    try:
        statique = reseau(p)
    except ValueError as e:
        journal(f'propriétés réseau invalides ({e}) : DHCP')
        statique = None
        with open(NETWORKD, 'w') as f:
            f.write('[Match]\nName=en*\n\n[Network]\nDHCP=ipv4\n')
        subprocess.run(['networkctl', 'reload'], check=False)
    adresse = adresse_courante(statique)
    # mot de passe admin : posé au premier démarrage, puis de nouveau chaque fois que la propriété OVF change
    # (réinitialisation d'un mot de passe oublié : Modifier les paramètres > Options vApp, puis redémarrer) ;
    # seule une empreinte salée de la dernière valeur appliquée est conservée.
    mdp_ovf = p.get('kvcp.admin_password') or ''
    if mdp_ovf:
        sel = bytes.fromhex(etat.get('mdp_ovf_sel') or os.urandom(16).hex())
        trace = hashlib.pbkdf2_hmac('sha256', mdp_ovf.encode(), sel, 100_000).hex()
        if not os.path.exists(admin.FICHIER) or etat.get('mdp_ovf') != trace:
            try:
                admin.definir_mdp(mdp_ovf)
                etat.update(mdp_ovf=trace, mdp_ovf_sel=sel.hex())
                journal('mot de passe du compte admin posé (propriété OVF)')
            except ValueError as e:
                journal(f'mot de passe admin refusé : {e}')
    nom = (p.get('kvcp.hostname') or '').lower()
    cible = adresse or nom
    if cible and (etat.get('certificat_pour') != cible or not os.path.exists(config.TLS_CERT)):
        noms = [x for x in {nom, nom.split('.')[0] if nom else ''} - {'', cible}]
        cli.certificat(cible, noms)
        etat['certificat_pour'] = cible
        journal(f'certificat TLS créé pour {cible}')
    if cible:
        reg = config.reglages()
        reg.update({'adresse': cible, 'port': 443})
        config.ecrire_reglages(reg)
    for chemin in (config.ETC, config.VAR):          # le service tourne sous le compte « kvcp »
        subprocess.run(['chown', '-R', 'kvcp:kvcp', chemin], check=False)
    os.chmod(config.ETC, 0o750)
    vc = p.get('kvcp.vcenter', '')
    if vc and p.get('kvcp.vcenter_user') and p.get('kvcp.vcenter_password') and cible:
        enregistrement_initial(p, cible, etat)
    with open(ETAT, 'w') as f:
        json.dump(etat, f)
    subprocess.run(['chown', '-R', 'kvcp:kvcp', config.VAR, config.ETC], check=False)
    return 0


if __name__ == '__main__':
    sys.exit(main())
