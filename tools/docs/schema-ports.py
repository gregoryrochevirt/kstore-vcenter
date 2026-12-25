#!/usr/bin/env python3
"""Ports et flux réseau du kstore vCenter Plugin : une seule source (FLUX, PARE_FEU ci-dessous) pour la page Ports de
l'appliance, docs/ports.md, docs/ports.html et les schémas SVG.

Chaque flux est relevé dans le code (colonne « code ») : aucun port supposé. Les ports de kstore (NFS, iSCSI, HA)
viennent de kstore (kstore/agent/network.py, kstore/configfile.py, kstore/had.py).

Produit :
  ui/src/assets/ports/ports.json            tableau des flux et règles de pare-feu (FR / EN), lu par la page Ports
  ui/src/assets/ports/schema-<n>-<fr|en>.svg schémas (couleurs par variables CSS, valeurs claires par défaut)
  docs/ports.md                             documentation (français), schémas en clair
  docs/ports.html                           page autonome : thèmes Auto / Clair / Sombre, FR / EN, sans flash

Contrôles (échec = code de sortie 1, rien n'est écrit) : chaque lien part du bord de sa boîte de départ et arrive au
bord de sa boîte d'arrivée, segments horizontaux ou verticaux ; textes dans leurs boîtes ; étiquettes, légendes et
boîtes sans chevauchement, étiquettes hors des autres liens ; police ≥ 12 px ; chaque texte en français ET en
anglais ; adresses des schémas et de la doc dans les plages de documentation (RFC 5737) ; chaque flux étiqueté
port/TCP ou port/UDP, TCP et UDP tracés différemment (couleur et trait).

Usage : python3 tools/docs/schema-ports.py            (écrit les fichiers)
        python3 tools/docs/schema-ports.py --controle (contrôles seuls)
"""
from __future__ import annotations

import ipaddress
import json
import re
import sys
from html import escape
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
ASSETS = RACINE / 'ui' / 'src' / 'assets' / 'ports'
MD = RACINE / 'docs' / 'ports.md'
HTML = RACINE / 'docs' / 'ports.html'
LANGUES = ('fr', 'en')


def T(fr: str, en: str) -> dict:
    return {'fr': fr, 'en': en}


# ============================================================================================ données (une source)
# Colonnes : source, destination, ports, protocole, sens (vu de l'appliance), service, condition, chiffrement,
# défaut et où le changer, code (fichiers où le flux est relevé).
ENTRANT, SORTANT, HORS = T('entrant', 'inbound'), T('sortant', 'outbound'), T('hors appliance', 'not via appliance')
OBLIG = T('obligatoire', 'required')
TLS_EPINGLE = T('TLS, certificat épinglé (SHA-256)', 'TLS, pinned certificate (SHA-256)')
TLS_CA = T('TLS, autorités de certification du système', 'TLS, system certificate authorities')
TLS_APPLI = T("TLS, certificat de l'appliance", "TLS, appliance certificate")
NON_CHIFFRE = T('non chiffré', 'not encrypted')

FLUX = [
    dict(id='admin', source=T("Navigateur de l'administrateur", "Administrator's browser"),
         destination=T('Appliance', 'Appliance'), ports='443', proto='TCP', sens=ENTRANT,
         service=T("Page d'administration de l'appliance (https://<appliance>/, API /admin/api) : enregistrement dans "
                   "vCenter, mise à jour par fichier .kvcp, journal d'audit, pages Ports et À propos",
                   "Appliance administration page (https://<appliance>/, /admin/api API): vCenter registration, update "
                   "from a .kvcp file, audit log, Ports and About pages"),
         condition=OBLIG, chiffrement=TLS_APPLI,
         defaut=T('443, fixe (service kstore-vcenter, pare-feu de l\'appliance)',
                  '443, fixed (kstore-vcenter service, appliance firewall)'),
         code='appliance/systemd/kstore-vcenter.service, appliance/nftables.conf, server/kvcp/admin.py'),
    dict(id='client-vc', source=T('Navigateur (vSphere Client)', 'Browser (vSphere Client)'),
         destination=T('vCenter Server', 'vCenter Server'), ports='443', proto='TCP', sens=HORS,
         service=T("Vues, actions et API du plugin, dépôt d'OVA / ISO : servis par le proxy du vSphere Client (le "
                   "navigateur ne joint pas l'appliance)",
                   "Plugin views, actions and API, OVA / ISO upload: served through the vSphere Client proxy (the "
                   "browser does not reach the appliance)"),
         condition=OBLIG, chiffrement=T('TLS, certificat de vCenter', 'TLS, vCenter certificate'),
         defaut=T('443 (vCenter)', '443 (vCenter)'),
         code='ui/src/app/services/api.service.ts, server/kvcp/manifest.py'),
    dict(id='vc-appli', source=T('vCenter Server', 'vCenter Server'), destination=T('Appliance', 'Appliance'),
         ports='443', proto='TCP', sens=ENTRANT,
         service=T("Manifeste du plugin (/kvcp/plugin.json), puis vues et API du plugin relayées pour le vSphere Client",
                   "Plugin manifest (/kvcp/plugin.json), then plugin views and API relayed for the vSphere Client"),
         condition=OBLIG, chiffrement=T("TLS, empreinte de l'appliance enregistrée dans l'extension",
                                        "TLS, appliance fingerprint registered in the extension"),
         defaut=T("443 : port publié (reglages.json, posé au premier démarrage) ; écoute fixe sur 443",
                  "443: published port (reglages.json, set at first boot); always listens on 443"),
         code='server/kvcp/vcregister.py, server/kvcp/premier.py, appliance/systemd/kstore-vcenter.service'),
    dict(id='appli-vc', source=T('Appliance', 'Appliance'), destination=T('vCenter Server', 'vCenter Server'),
         ports='443', proto='TCP', sens=SORTANT,
         service=T("SDK vSphere (/sdk) avec la session clonée de l'utilisateur (/api/ui/vcenter/session/clone-ticket), "
                   "commandes esxcli des hôtes relayées par vCenter, import d'OVA, enregistrement de l'extension, "
                   "lecture du certificat",
                   "vSphere SDK (/sdk) with the user's cloned session (/api/ui/vcenter/session/clone-ticket), host "
                   "esxcli commands relayed by vCenter, OVA import, extension registration, certificate read"),
         condition=OBLIG, chiffrement=TLS_EPINGLE,
         defaut=T('443, fixe', '443, fixed'),
         code='server/kvcp/vcsession.py, server/kvcp/esxcli.py, server/kvcp/vcregister.py, server/kvcp/admin.py'),
    dict(id='appli-kstore', source=T('Appliance', 'Appliance'),
         destination=T('kstore (adresse de management de chaque nœud)', 'kstore (management address of each node)'),
         ports='443', proto='TCP', sens=SORTANT,
         service=T("API de kstore (/api/v1/vsphere, jeton de rôle vsphere) : volumes, exports, LUN, snapshots, "
                   "capacité ; configuration d'un kstore déployé par le plugin",
                   "kstore API (/api/v1/vsphere, token with the vsphere role): volumes, exports, LUNs, snapshots, "
                   "capacity; configuration of a kstore deployed by the plugin"),
         condition=OBLIG, chiffrement=TLS_EPINGLE,
         defaut=T("443 (port de l'interface web de kstore)", '443 (kstore web interface port)'),
         code='server/kvcp/kstore.py, server/kvcp/systemes.py, server/kvcp/deploy.py, server/kvcp/physique.py'),
    dict(id='esxi-nfs-tcp', source=T('Hôtes ESXi (VMkernel de stockage)', 'ESXi hosts (storage VMkernel)'),
         destination=T("kstore (adresse de stockage ou du cluster)", 'kstore (storage or cluster address)'),
         ports='111, 2049, 20048', proto='TCP', sens=HORS,
         service=T('Datastores NFS 3 : rpcbind (111), nfsd (2049), mountd (20048)',
                   'NFS 3 datastores: rpcbind (111), nfsd (2049), mountd (20048)'),
         condition=T('datastores NFS', 'NFS datastores'), chiffrement=NON_CHIFFRE,
         defaut=T('fixés par kstore', 'set by kstore'),
         code='server/kvcp/provision.py ; kstore : kstore/agent/network.py'),
    dict(id='esxi-nfs-udp', source=T('Hôtes ESXi (VMkernel de stockage)', 'ESXi hosts (storage VMkernel)'),
         destination=T("kstore (adresse de stockage ou du cluster)", 'kstore (storage or cluster address)'),
         ports='111, 2049, 20048', proto='UDP', sens=HORS,
         service=T('NFS 3 : mêmes services en UDP, ouverts par le pare-feu de kstore',
                   'NFS 3: the same services over UDP, opened by the kstore firewall'),
         condition=T('datastores NFS', 'NFS datastores'), chiffrement=NON_CHIFFRE,
         defaut=T('fixés par kstore', 'set by kstore'),
         code='kstore : kstore/agent/network.py'),
    dict(id='esxi-iscsi', source=T('Hôtes ESXi (adaptateur iSCSI logiciel)', 'ESXi hosts (software iSCSI adapter)'),
         destination=T("kstore (adresse de stockage ou du cluster)", 'kstore (storage or cluster address)'),
         ports='3260', proto='TCP', sens=HORS,
         service=T('Datastores VMFS sur iSCSI (portail donné par kstore)',
                   'VMFS datastores on iSCSI (portal given by kstore)'),
         condition=T('datastores VMFS', 'VMFS datastores'), chiffrement=NON_CHIFFRE,
         defaut=T('3260, portail publié par kstore', '3260, portal published by kstore'),
         code='server/kvcp/provision.py ; kstore : kstore/agent/network.py'),
    dict(id='esxi-nvme', source=T('Hôtes ESXi', 'ESXi hosts'),
         destination=T('kstore', 'kstore'), ports='4420', proto='TCP', sens=HORS,
         service=T("NVMe/TCP de kstore : le plugin ne crée pas de datastore NVMe/TCP, port inutile pour le plugin",
                   "kstore NVMe/TCP: the plugin does not create NVMe/TCP datastores, port not needed by the plugin"),
         condition=T('non utilisé par le plugin', 'not used by the plugin'), chiffrement=NON_CHIFFRE,
         defaut=T('fixé par kstore', 'set by kstore'),
         code='server/kvcp/provision.py ; kstore : kstore/agent/network.py'),
    dict(id='appli-esxi', source=T('Appliance', 'Appliance'), destination=T('Hôte ESXi cible', 'Target ESXi host'),
         ports='443', proto='TCP', sens=SORTANT,
         service=T("Envoi des disques de l'OVA kstore au déploiement d'une VM (URL du bail HttpNfcLease donnée par "
                   "vCenter)",
                   "Upload of the kstore OVA disks when deploying a VM (HttpNfcLease URL given by vCenter)"),
         condition=T('déploiement en VM', 'VM deployment'),
         chiffrement=T("TLS, empreinte de l'hôte donnée par vCenter", 'TLS, host fingerprint given by vCenter'),
         defaut=T("port de l'URL du bail (443)", 'port of the lease URL (443)'),
         code='server/kvcp/ova.py'),
    dict(id='appli-bmc', source=T('Appliance', 'Appliance'), destination=T('BMC (iDRAC / iLO)', 'BMC (iDRAC / iLO)'),
         ports='443', proto='TCP', sens=SORTANT,
         service=T("Redfish : inventaire, contrôle préalable, média virtuel (InsertMedia / EjectMedia), démarrage "
                   "unique sur le CD, alimentation",
                   "Redfish: inventory, pre-check, virtual media (InsertMedia / EjectMedia), one-time boot from the CD, "
                   "power"),
         condition=T('serveurs physiques', 'physical servers'), chiffrement=TLS_EPINGLE,
         defaut=T("443 ; champ « Port HTTPS » de la BMC dans l'assistant", '443; BMC "HTTPS port" field in the wizard'),
         code='server/kvcp/bmc.py, server/kvcp/physique.py'),
    dict(id='bmc-appli', source=T('BMC (iDRAC / iLO)', 'BMC (iDRAC / iLO)'), destination=T('Appliance', 'Appliance'),
         ports='443', proto='TCP', sens=ENTRANT,
         service=T("Lecture de l'ISO kstore montée en média virtuel (/kvcp/media/<jeton>.iso, jeton de 256 bits "
                   "révoqué à la fin de l'opération)",
                   "Read of the kstore ISO mounted as virtual media (/kvcp/media/<token>.iso, 256-bit token revoked "
                   "at the end of the operation)"),
         condition=T('serveurs physiques', 'physical servers'), chiffrement=TLS_APPLI,
         defaut=T("443 : port publié (reglages.json) ; adresse de l'appliance vue par la BMC dans l'assistant",
                  '443: published port (reglages.json); appliance address as seen by the BMC in the wizard'),
         code='server/kvcp/physique.py, server/kvcp/app.py'),
    dict(id='appli-github', source=T('Appliance', 'Appliance'),
         destination=T('GitHub : api.github.com, github.com, release-assets.githubusercontent.com',
                       'GitHub: api.github.com, github.com, release-assets.githubusercontent.com'),
         ports='443', proto='TCP', sens=SORTANT,
         service=T("Dernière version du plugin (.kvcp) et de kstore (OVA, ISO), SHA256SUMS ; les téléchargements de "
                   "github.com sont redirigés vers release-assets.githubusercontent.com",
                   "Latest plugin (.kvcp) and kstore (OVA, ISO) versions, SHA256SUMS; github.com downloads are "
                   "redirected to release-assets.githubusercontent.com"),
         condition=T('facultatif (sinon fichier déposé)', 'optional (otherwise an uploaded file)'),
         chiffrement=TLS_CA, defaut=T('443', '443'),
         code='server/kvcp/maj.py, server/kvcp/ova.py, server/kvcp/config.py'),
    dict(id='appli-url', source=T('Appliance', 'Appliance'),
         destination=T("Serveur HTTPS indiqué dans l'assistant", 'HTTPS server given in the wizard'),
         ports='443', proto='TCP', sens=SORTANT,
         service=T("Téléchargement d'une OVA kstore par URL https://", 'Download of a kstore OVA from an https:// URL'),
         condition=T('facultatif', 'optional'), chiffrement=TLS_CA,
         defaut=T("443 ou port écrit dans l'URL", '443 or the port written in the URL'),
         code='server/kvcp/ova.py, server/kvcp/deploy.py'),
    dict(id='dns-udp', source=T('Appliance', 'Appliance'), destination=T('Serveurs DNS', 'DNS servers'),
         ports='53', proto='UDP', sens=SORTANT,
         service=T('Résolution de noms (systemd-resolved)', 'Name resolution (systemd-resolved)'),
         condition=T('si des noms sont utilisés (vCenter, GitHub, kstore)', 'if names are used (vCenter, GitHub, kstore)'),
         chiffrement=NON_CHIFFRE,
         defaut=T('serveurs : propriété OVF kvcp.dns ou DHCP', 'servers: OVF property kvcp.dns or DHCP'),
         code='server/kvcp/premier.py, appliance/configurer-systeme.sh'),
    dict(id='dns-tcp', source=T('Appliance', 'Appliance'), destination=T('Serveurs DNS', 'DNS servers'),
         ports='53', proto='TCP', sens=SORTANT,
         service=T('Résolution de noms, réponses longues (systemd-resolved)',
                   'Name resolution, long answers (systemd-resolved)'),
         condition=T('si des noms sont utilisés', 'if names are used'), chiffrement=NON_CHIFFRE,
         defaut=T('serveurs : propriété OVF kvcp.dns ou DHCP', 'servers: OVF property kvcp.dns or DHCP'),
         code='server/kvcp/premier.py, appliance/configurer-systeme.sh'),
    dict(id='ntp', source=T('Appliance', 'Appliance'), destination=T('Serveurs NTP', 'NTP servers'),
         ports='123', proto='UDP', sens=SORTANT,
         service=T("Heure du système (systemd-timesyncd) : snapshots planifiés, validité des certificats",
                   'System time (systemd-timesyncd): scheduled snapshots, certificate validity'),
         condition=T('recommandé', 'recommended'), chiffrement=NON_CHIFFRE,
         defaut=T('serveurs : propriété OVF kvcp.ntp ou DHCP', 'servers: OVF property kvcp.ntp or DHCP'),
         code='server/kvcp/premier.py, appliance/build-ova.sh'),
    dict(id='dhcp', source=T('Serveur DHCP', 'DHCP server'), destination=T('Appliance', 'Appliance'),
         ports='67 → 68', proto='UDP', sens=ENTRANT,
         service=T("Adresse de l'appliance par DHCP (réponse du serveur acceptée par le pare-feu)",
                   "Appliance address over DHCP (server reply accepted by the firewall)"),
         condition=T('propriété OVF kvcp.ip vide', 'OVF property kvcp.ip left empty'), chiffrement=NON_CHIFFRE,
         defaut=T('—', '—'), code='appliance/nftables.conf, server/kvcp/premier.py'),
]

# Flux internes d'un cluster HA kstore (schéma 2) : réglés et ouverts par kstore, rappelés pour le pare-feu.
FLUX_HA = [
    dict(id='ha-drbd', source=T('Nœud kstore', 'kstore node'), destination=T('Nœud pair', 'Peer node'),
         ports='7789', proto='TCP', service=T('Réplication des données (DRBD), réseau de réplication',
                                              'Data replication (DRBD), replication network'),
         defaut=T('port_drbd de la configuration HA de kstore', 'port_drbd of the kstore HA configuration'),
         code='kstore : kstore/configfile.py, kstore/agent/ha.py'),
    dict(id='ha-pouls', source=T('Nœud kstore', 'kstore node'), destination=T('Nœud pair', 'Peer node'),
         ports='7795', proto='UDP', service=T('Surveillance mutuelle (démon kstore-ha), réplication et management',
                                              'Mutual monitoring (kstore-ha daemon), replication and management'),
         defaut=T('port_ha de la configuration HA de kstore', 'port_ha of the kstore HA configuration'),
         code='kstore : kstore/configfile.py, kstore/had.py'),
    dict(id='ha-temoin', source=T('Nœud kstore', 'kstore node'), destination=T('Témoin', 'Witness'),
         ports='7796', proto='UDP',
         service=T('Témoin du mode actif / actif de kstore (réseau de management)',
                   'Witness of the kstore active / active mode (management network)'),
         defaut=T('port_temoin de la configuration HA de kstore', 'port_temoin of the kstore HA configuration'),
         code='kstore : kstore/had.py, kstore/agent/ha.py'),
]

# Pare-feu réel de l'appliance (appliance/nftables.conf) : relu par les tests.
PARE_FEU_APPLIANCE = [
    T('Entrée : politique « drop » (tout ce qui n\'est pas listé est rejeté sans réponse)',
      'Input: "drop" policy (anything not listed is silently dropped)'),
    T('Connexions établies et associées acceptées ; paquets invalides rejetés ; boucle locale acceptée',
      'Established and related connections accepted; invalid packets dropped; loopback accepted'),
    T('TCP 443 accepté (plugin, page d\'administration, ISO des serveurs physiques)',
      'TCP 443 accepted (plugin, administration page, ISO for physical servers)'),
    T('ICMP echo-request, destination-unreachable, time-exceeded et ICMPv6 acceptés',
      'ICMP echo-request, destination-unreachable, time-exceeded and ICMPv6 accepted'),
    T('UDP du port 67 vers le port 68 accepté (réponses DHCP)', 'UDP from port 67 to port 68 accepted (DHCP replies)'),
    T('Transfert : politique « drop » ; sortie : aucune restriction',
      'Forward: "drop" policy; output: no restriction'),
    T('Aucun serveur SSH : le paquet n\'est pas installé, le port 22 est fermé (administration par la page web et la '
      'console de la VM)',
      'No SSH server: the package is not installed, port 22 is closed (administration through the web page and the VM '
      'console)'),
]

# Annexe : règles à ouvrir sur les pare-feu entre les zones (source, destination, protocole/ports, objet).
PARE_FEU = [
    ('vsphere-client', 'vcenter', 'TCP', '443', T('vSphere Client et plugin', 'vSphere Client and plugin')),
    ('vcenter', 'appliance', 'TCP', '443', T('manifeste, vues et API du plugin', 'plugin manifest, views and API')),
    ('appliance', 'vcenter', 'TCP', '443', T('SDK vSphere, sessions, esxcli, enregistrement',
                                              'vSphere SDK, sessions, esxcli, registration')),
    ('admin', 'appliance', 'TCP', '443', T("page d'administration", 'administration page')),
    ('appliance', 'kstore-mgmt', 'TCP', '443', T('API de kstore (chaque nœud d\'un cluster)',
                                                 'kstore API (each node of a cluster)')),
    ('esxi-stockage', 'kstore-stockage', 'TCP', '111, 2049, 20048', T('datastores NFS 3', 'NFS 3 datastores')),
    ('esxi-stockage', 'kstore-stockage', 'UDP', '111, 2049, 20048', T('datastores NFS 3', 'NFS 3 datastores')),
    ('esxi-stockage', 'kstore-stockage', 'TCP', '3260', T('datastores VMFS sur iSCSI', 'VMFS datastores on iSCSI')),
    ('esxi-stockage', 'kstore-stockage', 'ICMP', 'echo', T('contrôle du MTU (vmkping -d)', 'MTU check (vmkping -d)')),
    ('appliance', 'esxi-mgmt', 'TCP', '443', T("déploiement en VM : disques de l'OVA", 'VM deployment: OVA disks')),
    ('appliance', 'bmc', 'TCP', '443', T('serveurs physiques : Redfish', 'physical servers: Redfish')),
    ('bmc', 'appliance', 'TCP', '443', T("serveurs physiques : ISO en média virtuel", 'physical servers: ISO as virtual media')),
    ('appliance', 'github', 'TCP', '443', T('facultatif : versions publiées', 'optional: published versions')),
    ('appliance', 'dns', 'UDP', '53', T('résolution de noms', 'name resolution')),
    ('appliance', 'dns', 'TCP', '53', T('résolution de noms', 'name resolution')),
    ('appliance', 'ntp', 'UDP', '123', T('heure', 'time')),
    ('kstore-repl', 'kstore-repl', 'TCP', '7789', T('cluster HA : réplication (réglé dans kstore)',
                                                     'HA cluster: replication (set in kstore)')),
    ('kstore-repl', 'kstore-repl', 'UDP', '7795', T('cluster HA : surveillance mutuelle (réglé dans kstore)',
                                                     'HA cluster: mutual monitoring (set in kstore)')),
    ('kstore-mgmt', 'temoin', 'UDP', '7796', T('cluster actif / actif : témoin (réglé dans kstore)',
                                                'active / active cluster: witness (set in kstore)')),
]
ZONES = {
    'vsphere-client': T('postes du vSphere Client', 'vSphere Client workstations'),
    'admin': T("poste d'administration", 'administration workstation'),
    'vcenter': T('vCenter Server', 'vCenter Server'),
    'appliance': T('appliance du plugin', 'plugin appliance'),
    'kstore-mgmt': T('kstore, adresses de management', 'kstore, management addresses'),
    'kstore-stockage': T('kstore, adresse de stockage ou du cluster', 'kstore, storage or cluster address'),
    'kstore-repl': T('kstore, réseau de réplication', 'kstore, replication network'),
    'esxi-stockage': T('ESXi, VMkernel de stockage', 'ESXi, storage VMkernel'),
    'esxi-mgmt': T('ESXi, adresse de management', 'ESXi, management address'),
    'bmc': T('BMC des serveurs physiques', 'physical server BMCs'),
    'github': T('Internet (GitHub)', 'Internet (GitHub)'),
    'dns': T('serveurs DNS', 'DNS servers'),
    'ntp': T('serveurs NTP', 'NTP servers'),
    'temoin': T('témoin', 'witness'),
}
# adresses d'exemple (RFC 5737) des règles prêtes à copier
EXEMPLE = {
    'vsphere-client': '198.51.100.0/24', 'admin': '198.51.100.10', 'vcenter': '192.0.2.10',
    'appliance': '192.0.2.40', 'kstore-mgmt': '192.0.2.21, 192.0.2.22', 'kstore-stockage': '203.0.113.20',
    'kstore-repl': '203.0.113.128/30', 'esxi-stockage': '203.0.113.31, 203.0.113.32',
    'esxi-mgmt': '192.0.2.31, 192.0.2.32', 'bmc': '192.0.2.51, 192.0.2.52', 'github': 'internet',
    'dns': '192.0.2.53', 'ntp': '192.0.2.123', 'temoin': '192.0.2.25',
}

# ================================================================================================ schémas (SVG)
W = 1160
FS_TITRE, FS_SOUS, FS_PILL, FS_LEG = 14, 12, 12.5, 12
PILL_H = 20


def largeur(t: str, fs: float, gras: bool = False) -> float:
    """Largeur estimée (prudente) d'un texte en police sans empattement."""
    w = 0.0
    for c in t:
        if c in 'iljtf.,:;\'|!·()[] ':
            w += 0.33
        elif c in 'mwMW':
            w += 0.88
        elif c.isupper() or c in '/→↔':
            w += 0.70
        elif c.isdigit():
            w += 0.58
        else:
            w += 0.56
    return w * fs * (1.07 if gras else 1.0)


class Schema:
    def __init__(self, cle: str, h: int, titre: dict):
        self.cle, self.h, self.titre = cle, h, titre
        self.noeuds: dict[str, dict] = {}
        self.zones: list[dict] = []
        self.liens: list[dict] = []
        self.textes: list[dict] = []
        self.erreurs: list[str] = []

    def noeud(self, nid, x, y, w, h, titre, sous=None, icone='serveur'):
        self.noeuds[nid] = dict(x=x, y=y, w=w, h=h, titre=titre, sous=sous or [], icone=icone)

    def zone(self, x, y, w, h, titre):
        self.zones.append(dict(x=x, y=y, w=w, h=h, titre=titre))

    def bord(self, nid, cote, pos):
        """Point du bord : cote n/s/e/o, pos = abscisse (n/s) ou ordonnée (e/o) absolue."""
        n = self.noeuds[nid]
        return {'n': (pos, n['y']), 's': (pos, n['y'] + n['h']), 'o': (n['x'], pos), 'e': (n['x'] + n['w'], pos)}[cote]

    def lien(self, de, vers, points, proto, ports, pill_seg=0, pill_t=0.5, legende=None, leg_pos=None,
             bidir=False, interne=False, leg='d'):
        self.liens.append(dict(de=de, vers=vers, points=points, proto=proto, ports=ports, pill_seg=pill_seg,
                               pill_t=pill_t, legende=legende, leg_pos=leg_pos, bidir=bidir, interne=interne, leg=leg))

    def note(self, x, y, texte, ancre='start'):
        self.textes.append(dict(x=x, y=y, t=texte, ancre=ancre))

    # ------------------------------------------------------------------ géométrie
    def _pill(self, l, lang):
        a, b = l['points'][l['pill_seg']], l['points'][l['pill_seg'] + 1]
        cx, cy = a[0] + (b[0] - a[0]) * l['pill_t'], a[1] + (b[1] - a[1]) * l['pill_t']
        t = f"{l['ports']}/{l['proto']}"
        w = largeur(t, FS_PILL) + 16
        return (cx - w / 2, cy - PILL_H / 2, w, PILL_H), t

    def _leg_place(self, l, lang):
        """Légende d'un lien, placée par rapport à son étiquette : d(roite), g(auche), h(aut), b(as) ; ou leg_pos."""
        lignes = l['legende'][lang].split('\n')
        w = max(largeur(x, FS_SOUS) for x in lignes)
        hl = FS_SOUS * 1.35
        if l['leg_pos']:
            x, y, ancre = l['leg_pos']
        else:
            (px, py, pw, ph), _ = self._pill(l, lang)
            c = l['leg']
            if c in ('d', 'g'):
                y = py + ph / 2 - (len(lignes) - 1) * hl / 2 + 4
                x, ancre = (px + pw + 8, 'start') if c == 'd' else (px - 8, 'end')
            else:
                x, ancre = px + pw / 2, 'mid'
                y = py - 10 - (len(lignes) - 1) * hl if c == 'h' else py + ph + 14
        return x, y, ancre, lignes, w

    def _leg_rect(self, l, lang):
        if not l['legende']:
            return None
        x, y, ancre, lignes, w = self._leg_place(l, lang)
        x0 = x if ancre == 'start' else x - w if ancre == 'end' else x - w / 2
        return (x0, y - FS_SOUS, w, FS_SOUS * 1.35 * len(lignes) + 2)

    def _note_rect(self, n, lang):
        lignes = n['t'][lang].split('\n')
        w = max(largeur(s, FS_SOUS) for s in lignes)
        x0 = n['x'] if n['ancre'] == 'start' else n['x'] - w if n['ancre'] == 'end' else n['x'] - w / 2
        return (x0, n['y'] - FS_SOUS, w, FS_SOUS * 1.35 * len(lignes) + 2)

    def controler(self):
        E = self.erreurs

        def sur_bord(p, n):
            x, y = p
            dans_x = n['x'] - .01 <= x <= n['x'] + n['w'] + .01
            dans_y = n['y'] - .01 <= y <= n['y'] + n['h'] + .01
            return (dans_x and (abs(y - n['y']) < .01 or abs(y - n['y'] - n['h']) < .01)) or \
                   (dans_y and (abs(x - n['x']) < .01 or abs(x - n['x'] - n['w']) < .01))

        def chevauche(a, b, marge=2):
            return not (a[0] + a[2] + marge <= b[0] or b[0] + b[2] + marge <= a[0] or
                        a[1] + a[3] + marge <= b[1] or b[1] + b[3] + marge <= a[1])

        def seg_coupe_rect(p, q, r, marge=1):
            (x1, y1), (x2, y2) = p, q
            rx0, ry0, rx1, ry1 = r[0] - marge, r[1] - marge, r[0] + r[2] + marge, r[1] + r[3] + marge
            if x1 == x2:
                return rx0 < x1 < rx1 and max(min(y1, y2), ry0) < min(max(y1, y2), ry1)
            return ry0 < y1 < ry1 and max(min(x1, x2), rx0) < min(max(x1, x2), rx1)

        boites = {k: (n['x'], n['y'], n['w'], n['h']) for k, n in self.noeuds.items()}
        for k, r in boites.items():
            if r[0] < 0 or r[1] < 0 or r[0] + r[2] > W or r[1] + r[3] > self.h:
                E.append(f'{self.cle} : boîte {k} hors du schéma')
        ks = list(boites)
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                if chevauche(boites[a], boites[b], 8):
                    E.append(f'{self.cle} : boîtes {a} et {b} se chevauchent')
        for lang in LANGUES:
            # textes dans leurs boîtes
            for k, n in self.noeuds.items():
                if largeur(n['titre'][lang], FS_TITRE, True) + 52 + 10 > n['w']:
                    E.append(f'{self.cle}/{lang} : titre de {k} plus large que sa boîte')
                for s in n['sous']:
                    if largeur(s[lang], FS_SOUS) + 52 + 10 > n['w']:
                        E.append(f'{self.cle}/{lang} : sous-titre « {s[lang]} » de {k} plus large que sa boîte')
                if 16 + 20 + len(n['sous']) * 17 + 8 > n['h']:
                    E.append(f'{self.cle}/{lang} : textes de {k} plus hauts que sa boîte')
            for z in self.zones:
                if largeur(z['titre'][lang], FS_SOUS, True) + 24 > z['w']:
                    E.append(f'{self.cle}/{lang} : titre de zone plus large que la zone')
            rects = [('boîte ' + k, r) for k, r in boites.items()]
            rects.append(('légende du schéma', (0, self.h - 40, W, 30)))
            for z in self.zones:
                if z['y'] + z['h'] > self.h - 44 or z['x'] < 0 or z['x'] + z['w'] > W:
                    E.append(f'{self.cle} : zone {z["titre"]["fr"]} hors du schéma ou sur la légende')
                for k, n in self.noeuds.items():
                    r = boites[k]
                    dedans = z['x'] < r[0] and r[0] + r[2] < z['x'] + z['w'] and z['y'] < r[1] and r[1] + r[3] < z['y'] + z['h']
                    dehors = not chevauche(r, (z['x'], z['y'], z['w'], z['h']), 0)
                    if not (dedans or dehors):
                        E.append(f'{self.cle} : boîte {k} à cheval sur la zone {z["titre"]["fr"]}')
            for z in self.zones:
                rects.append(('titre de zone ' + z['titre']['fr'],
                              (z['x'] + 10, z['y'] + 6, largeur(z['titre'][lang], FS_SOUS, True) + 4, FS_SOUS + 6)))
            pills, legs = [], []
            for i, l in enumerate(self.liens):
                pr, _ = self._pill(l, lang)
                pills.append((f'étiquette {l["de"]}→{l["vers"]} {l["ports"]}/{l["proto"]}', pr, i))
                lr = self._leg_rect(l, lang)
                if lr:
                    legs.append((f'légende {l["de"]}→{l["vers"]} {l["ports"]}/{l["proto"]}', lr, i))
            for n in self.textes:
                legs.append(('note ' + n['t']['fr'][:30], self._note_rect(n, lang), -1))
            tout = rects + [(a, r) for a, r, _ in pills + legs]
            for i, (na, ra) in enumerate(tout):
                for nb, rb in tout[i + 1:]:
                    if na.startswith('boîte') and nb.startswith('boîte'):
                        continue
                    if chevauche(ra, rb):
                        E.append(f'{self.cle}/{lang} : {na} et {nb} se chevauchent')
            for na, r, _ in pills + legs:
                if r[0] < 0 or r[0] + r[2] > W or r[1] < 0 or r[1] + r[3] > self.h:
                    E.append(f'{self.cle}/{lang} : {na} hors du schéma')
            # étiquettes et légendes hors des autres liens
            for na, r, i in pills + legs:
                for j, l in enumerate(self.liens):
                    if na.startswith('étiquette') and j == i:
                        continue
                    for p, q in zip(l['points'], l['points'][1:]):
                        if seg_coupe_rect(p, q, r):
                            E.append(f'{self.cle}/{lang} : {na} coupée par le lien {l["de"]}→{l["vers"]} '
                                     f'{l["ports"]}/{l["proto"]}')
                            break
        for l in self.liens:
            nom = f'{self.cle} : lien {l["de"]}→{l["vers"]} {l["ports"]}/{l["proto"]}'
            pts = l['points']
            if l['de'] not in self.noeuds or l['vers'] not in self.noeuds:
                E.append(nom + ' : boîte inconnue')
                continue
            if not sur_bord(pts[0], self.noeuds[l['de']]):
                E.append(nom + ' : ne part pas du bord de sa boîte de départ')
            if not sur_bord(pts[-1], self.noeuds[l['vers']]):
                E.append(nom + " : n'arrive pas au bord de sa boîte d'arrivée")
            for p, q in zip(pts, pts[1:]):
                if p[0] != q[0] and p[1] != q[1]:
                    E.append(nom + f' : segment oblique {p} → {q}')
                if p == q:
                    E.append(nom + ' : segment nul')
            for k, r in boites.items():
                for s, (p, q) in enumerate(zip(pts, pts[1:])):
                    if seg_coupe_rect(p, q, r, -1):
                        E.append(nom + f' : traverse la boîte {k}')
            if l['proto'] not in ('TCP', 'UDP'):
                E.append(nom + ' : protocole TCP ou UDP attendu')
            if not re.fullmatch(r'\d+(?: · \d+)*', l['ports']):
                E.append(nom + ' : étiquette de ports invalide')
        for n in list(self.noeuds.values()):
            for t in [n['titre']] + n['sous']:
                _adresses(t, E, self.cle)
        return E

    # ------------------------------------------------------------------ rendu
    def svg(self, lang: str) -> str:
        sfx = f'{self.cle}-{lang}'
        o = [f'<svg xmlns="http://www.w3.org/2000/svg" class="kp-schema" width="{W}" height="{self.h}" '
             f'viewBox="0 0 {W} {self.h}" role="img" aria-label="{escape(self.titre[lang])}">',
             f'<title>{escape(self.titre[lang])}</title>', '<style>', SVG_CSS, '</style>',
             '<defs>']
        for p in ('tcp', 'udp'):
            o.append(f'<marker id="kp-f-{p}-{sfx}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                     f'markerHeight="7" orient="auto-start-reverse"><path class="kp-fl-{p}" d="M0,0 L10,5 L0,10 z"/>'
                     f'</marker>')
        o.append('</defs>')
        o.append(f'<rect class="kp-fond" x="0.5" y="0.5" width="{W - 1}" height="{self.h - 1}" rx="3"/>')
        for z in self.zones:
            o.append(f'<rect class="kp-zone" x="{z["x"]}" y="{z["y"]}" width="{z["w"]}" height="{z["h"]}" rx="6"/>')
            o.append(f'<text class="kp-zone-t" x="{z["x"] + 12}" y="{z["y"] + 18}">{escape(z["titre"][lang])}</text>')
        for l in self.liens:
            p = l['proto'].lower()
            d = 'M' + ' L'.join(f'{x},{y}' for x, y in l['points'])
            fin = f' marker-end="url(#kp-f-{p}-{sfx})"'
            debut = f' marker-start="url(#kp-f-{p}-{sfx})"' if l['bidir'] else ''
            o.append(f'<path class="kp-l kp-{p}" d="{d}"{debut}{fin}/>')
        for k, n in self.noeuds.items():
            x, y, w, h = n['x'], n['y'], n['w'], n['h']
            o.append(f'<g class="kp-n"><rect class="kp-boite" x="{x}" y="{y}" width="{w}" height="{h}" rx="4"/>')
            o.append(f'<svg class="kp-ico" x="{x + 14}" y="{y + 14}" width="26" height="26" viewBox="0 0 24 24" '
                     f'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
                     f'stroke-linejoin="round">{ICO[n["icone"]]}</svg>')
            o.append(f'<text class="kp-titre" x="{x + 52}" y="{y + 26}">{escape(n["titre"][lang])}</text>')
            for i, s in enumerate(n['sous']):
                o.append(f'<text class="kp-sous" x="{x + 52}" y="{y + 44 + i * 17}">{escape(s[lang])}</text>')
            o.append('</g>')
        for l in self.liens:
            (px, py, pw, ph), t = self._pill(l, lang)
            p = l['proto'].lower()
            o.append(f'<g class="kp-pill kp-p-{p}"><rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph}" '
                     f'rx="10"/><text x="{px + pw / 2:.1f}" y="{py + 14:.1f}" text-anchor="middle">{escape(t)}</text></g>')
            if l['legende']:
                x, y, ancre, lignes, _ = self._leg_place(l, lang)
                for i, s in enumerate(lignes):
                    o.append(f'<text class="kp-leg" x="{x}" y="{y + i * FS_SOUS * 1.35:.1f}" text-anchor="'
                             f'{ancre if ancre != "mid" else "middle"}">{escape(s)}</text>')
        for n in self.textes:
            for i, s in enumerate(n['t'][lang].split('\n')):
                o.append(f'<text class="kp-note" x="{n["x"]}" y="{n["y"] + i * FS_SOUS * 1.35:.1f}" text-anchor="'
                         f'{n["ancre"] if n["ancre"] != "mid" else "middle"}">{escape(s)}</text>')
        # légende du schéma
        y = self.h - 22
        lg = LEGENDE[lang]
        x = 24
        o.append(f'<path class="kp-l kp-tcp" d="M{x},{y} L{x + 46},{y}" marker-end="url(#kp-f-tcp-{sfx})"/>')
        o.append(f'<text class="kp-leg" x="{x + 56}" y="{y + 4}">{escape(lg[0])}</text>')
        x2 = x + 56 + largeur(lg[0], FS_LEG) + 28
        o.append(f'<path class="kp-l kp-udp" d="M{x2},{y} L{x2 + 46},{y}" marker-end="url(#kp-f-udp-{sfx})"/>')
        o.append(f'<text class="kp-leg" x="{x2 + 56}" y="{y + 4}">{escape(lg[1])}</text>')
        x3 = x2 + 56 + largeur(lg[1], FS_LEG) + 28
        o.append(f'<text class="kp-leg" x="{x3}" y="{y + 4}">{escape(lg[2])}</text>')
        if x3 + largeur(lg[2], FS_LEG) > W - 10:
            self.erreurs.append(f'{self.cle}/{lang} : légende plus large que le schéma')
        o.append('</svg>')
        return '\n'.join(o)


LEGENDE = {
    'fr': ('TCP : trait plein, bleu', 'UDP : tirets, orange',
           'Flèche : vers le service qui reçoit la connexion (double : dans les deux sens)'),
    'en': ('TCP: solid line, blue', 'UDP: dashed line, orange',
           'Arrow: toward the service that accepts the connection (double: both ways)'),
}

ICO = {
    'navigateur': '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 8.5h18M6 6.3h.01M8.5 6.3h.01"/>',
    'vcenter': '<rect x="3" y="3.5" width="18" height="17" rx="2"/><path d="M7 9l2.5 6L12 9l2.5 6L17 9"/>',
    'appliance': '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9h10M7 12.5h10M7 16h6"/>',
    'serveur': '<rect x="4" y="3.5" width="16" height="5" rx="1.2"/><rect x="4" y="9.5" width="16" height="5" rx="1.2"/>'
               '<rect x="4" y="15.5" width="16" height="5" rx="1.2"/><path d="M7 6h.01M7 12h.01M7 18h.01M11 6h6M11 12h6M11 18h6"/>',
    'hyperviseur': '<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="6.5" y="7.5" width="4.5" height="4" rx=".8"/>'
                   '<rect x="13" y="7.5" width="4.5" height="4" rx=".8"/><rect x="6.5" y="13" width="4.5" height="4" rx=".8"/>'
                   '<rect x="13" y="13" width="4.5" height="4" rx=".8"/>',
    'disque': '<ellipse cx="12" cy="6" rx="7.5" ry="2.8"/><path d="M4.5 6v12c0 1.55 3.36 2.8 7.5 2.8s7.5-1.25 7.5-2.8V6"/>'
              '<path d="M4.5 12c0 1.55 3.36 2.8 7.5 2.8s7.5-1.25 7.5-2.8"/>',
    'nuage': '<path d="M7 18h10a4 4 0 0 0 .6-7.95A5.5 5.5 0 0 0 7 9.5 4.25 4.25 0 0 0 7 18z"/>',
    'horloge': '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    'temoin': '<path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z"/><circle cx="12" cy="12" r="2.8"/>',
    'bmc': '<rect x="4" y="5" width="16" height="14" rx="1.5"/><rect x="8" y="9" width="8" height="6" rx=".8"/>'
           '<path d="M10 5V3M14 5V3M10 21v-2M14 21v-2M4 10H2M4 14H2M22 10h-2M22 14h-2"/>',
    'vm': '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8M12 17v4"/>',
}

SVG_CSS = """
.kp-schema { font-family: Metropolis, "Avenir Next", "Segoe UI", "Helvetica Neue", Arial, sans-serif; }
.kp-fond { fill: var(--kp-fond, #ffffff); stroke: var(--kp-cadre, #c9d2d8); }
.kp-zone { fill: var(--kp-zone, #f4f7f9); stroke: var(--kp-zone-bord, #8c9ba5); stroke-dasharray: 5 4; }
.kp-zone-t { fill: var(--kp-sous, #4f616d); font-size: 12px; font-weight: 600; }
.kp-boite { fill: var(--kp-boite, #ffffff); stroke: var(--kp-bord, #6b7c87); stroke-width: 1.2; }
.kp-ico { color: var(--kp-ico, #314351); }
.kp-titre { fill: var(--kp-titre, #21333b); font-size: 14px; font-weight: 600; }
.kp-sous { fill: var(--kp-sous, #4f616d); font-size: 12px; }
.kp-l { fill: none; stroke-width: 2; stroke-linejoin: round; }
.kp-tcp { stroke: var(--kp-tcp, #0072a3); }
.kp-udp { stroke: var(--kp-udp, #c25400); stroke-dasharray: 7 5; }
.kp-fl-tcp { fill: var(--kp-tcp, #0072a3); }
.kp-fl-udp { fill: var(--kp-udp, #c25400); }
.kp-pill rect { fill: var(--kp-fond, #ffffff); stroke-width: 1.2; }
.kp-pill text { font-size: 12.5px; font-weight: 600; font-variant-numeric: tabular-nums; }
.kp-p-tcp rect { stroke: var(--kp-tcp, #0072a3); } .kp-p-tcp text { fill: var(--kp-tcp-t, #00567a); }
.kp-p-udp rect { stroke: var(--kp-udp, #c25400); } .kp-p-udp text { fill: var(--kp-udp-t, #8a3c00); }
.kp-leg { fill: var(--kp-sous, #4f616d); font-size: 12px; }
.kp-note { fill: var(--kp-sous, #4f616d); font-size: 12px; font-style: italic; }
""".strip()

# valeurs sombres des variables (les valeurs claires sont les valeurs par défaut du SVG)
SOMBRE = {
    '--kp-fond': '#1c2a33', '--kp-cadre': '#26353f', '--kp-zone': '#22323c', '--kp-zone-bord': '#6f808b',
    '--kp-boite': '#2b3a45', '--kp-bord': '#8a9aa5', '--kp-ico': '#cfd8de', '--kp-titre': '#e9ecef',
    '--kp-sous': '#b4c0c8', '--kp-tcp': '#49afd9', '--kp-tcp-t': '#8fd0ec', '--kp-udp': '#e8922f',
    '--kp-udp-t': '#f2b066',
}


def _adresses(t: dict, E: list, ou: str):
    for lang in LANGUES:
        for m in re.finditer(r'\b\d{1,3}(?:\.\d{1,3}){3}(?:/\d+)?\b', t[lang]):
            a = m.group(0)
            try:
                net = ipaddress.ip_network(a, strict=False)
            except ValueError:
                E.append(f'{ou} : adresse invalide {a}')
                continue
            if not any(net.subnet_of(ipaddress.ip_network(d)) for d in DOC_NETS):
                E.append(f'{ou} : adresse {a} hors des plages de documentation (RFC 5737)')


DOC_NETS = ('192.0.2.0/24', '198.51.100.0/24', '203.0.113.0/24')


def S(fr, en):
    return T(fr, en)


def schema_seul() -> Schema:
    s = Schema('1', 720, T('Plugin et un système kstore', 'Plugin and one kstore system'))
    s.noeud('admin', 40, 30, 270, 64, T('Navigateur', 'Browser'),
            [T("page d'administration", 'administration page')], 'navigateur')
    s.noeud('client', 445, 30, 270, 64, T('Navigateur', 'Browser'), [T('vSphere Client', 'vSphere Client')], 'navigateur')
    s.noeud('github', 830, 190, 310, 82, T('GitHub (facultatif)', 'GitHub (optional)'),
            [T('api.github.com, github.com', 'api.github.com, github.com'),
             T('release-assets.githubusercontent.com', 'release-assets.githubusercontent.com')], 'nuage')
    s.noeud('vc', 445, 190, 270, 64, T('vCenter Server', 'vCenter Server'), [T('192.0.2.10', '192.0.2.10')], 'vcenter')
    s.noeud('appli', 445, 360, 270, 82, T('Appliance du plugin', 'Plugin appliance'),
            [T('192.0.2.40', '192.0.2.40'), T('pare-feu : 443/TCP entrant', 'firewall: 443/TCP inbound')], 'appliance')
    s.noeud('dns', 870, 400, 270, 64, T('DNS, NTP', 'DNS, NTP'), [T('192.0.2.53, 192.0.2.123', '192.0.2.53, 192.0.2.123')],
            'horloge')
    s.noeud('esxi', 40, 560, 250, 82, T('Hôtes ESXi', 'ESXi hosts'),
            [T('stockage 203.0.113.31-32', 'storage 203.0.113.31-32'),
             T('esxcli relayé par vCenter', 'esxcli relayed by vCenter')], 'hyperviseur')
    s.noeud('kstore', 870, 560, 250, 82, T('kstore', 'kstore'),
            [T('management 192.0.2.20', 'management 192.0.2.20'), T('stockage 203.0.113.20', 'storage 203.0.113.20')],
            'disque')
    s.lien('client', 'vc', [(580, 94), (580, 190)], 'TCP', '443',
           legende=T('vues et API du plugin\npar le proxy de vCenter', 'plugin views and API\nthrough the vCenter proxy'))
    s.lien('vc', 'appli', [(520, 254), (520, 360)], 'TCP', '443', leg='g',
           legende=T('manifeste plugin.json,\nvues et API relayées', 'plugin.json manifest,\nrelayed views and API'))
    s.lien('appli', 'vc', [(640, 360), (640, 254)], 'TCP', '443',
           legende=T('SDK vSphere, session\nclonée, esxcli,\nenregistrement', 'vSphere SDK, cloned\nsession, esxcli,\nregistration'))
    s.lien('admin', 'appli', [(175, 94), (175, 380), (445, 380)], 'TCP', '443', pill_seg=0, pill_t=0.3,
           legende=T("administration\nde l'appliance", 'appliance\nadministration'))
    s.lien('appli', 'github', [(715, 372), (985, 372), (985, 272)], 'TCP', '443', pill_seg=1, pill_t=0.5,
           legende=T('versions publiées', 'published versions'))
    s.lien('appli', 'dns', [(715, 414), (870, 414)], 'TCP', '53', pill_t=0.5)
    s.lien('appli', 'dns', [(715, 436), (870, 436)], 'UDP', '53 · 123', pill_t=0.5)
    s.lien('appli', 'kstore', [(580, 442), (580, 500), (995, 500), (995, 560)], 'TCP', '443', pill_seg=1, pill_t=0.62,
           leg='h', legende=T('API de kstore (jeton vsphere)', 'kstore API (vsphere token)'))
    s.lien('esxi', 'kstore', [(290, 580), (870, 580)], 'TCP', '111 · 2049 · 20048', pill_t=0.3)
    s.lien('esxi', 'kstore', [(290, 606), (870, 606)], 'UDP', '111 · 2049 · 20048', pill_t=0.3)
    s.lien('esxi', 'kstore', [(290, 632), (870, 632)], 'TCP', '3260', pill_t=0.3)
    s.note(580, 664, T('ESXi vers kstore : NFS 3 (111, 2049, 20048 en TCP et UDP), iSCSI 3260/TCP (VMFS)',
                       'ESXi to kstore: NFS 3 (111, 2049, 20048 over TCP and UDP), iSCSI 3260/TCP (VMFS)'), 'mid')
    return s


def schema_ha() -> Schema:
    s = Schema('2', 820, T('Plugin et un cluster HA kstore à deux nœuds avec témoin',
                           'Plugin and a two-node kstore HA cluster with witness'))
    s.noeud('client', 445, 30, 270, 64, T('Navigateur', 'Browser'), [T('vSphere Client', 'vSphere Client')], 'navigateur')
    s.noeud('vc', 445, 180, 270, 64, T('vCenter Server', 'vCenter Server'), [T('192.0.2.10', '192.0.2.10')], 'vcenter')
    s.noeud('temoin', 850, 180, 270, 64, T('Témoin', 'Witness'), [T('192.0.2.25', '192.0.2.25')], 'temoin')
    s.noeud('appli', 445, 330, 270, 64, T('Appliance du plugin', 'Plugin appliance'), [T('192.0.2.40', '192.0.2.40')],
            'appliance')
    s.noeud('esxi', 30, 560, 240, 100, T('Hôtes ESXi', 'ESXi hosts'),
            [T('stockage', 'storage'), T('203.0.113.31-32', '203.0.113.31-32')], 'hyperviseur')
    s.noeud('a', 465, 560, 230, 100, T('kstore — nœud A', 'kstore — node A'),
            [T('actif', 'active'), T('management 192.0.2.21', 'management 192.0.2.21'),
             T('cluster 203.0.113.20', 'cluster 203.0.113.20')], 'disque')
    s.noeud('b', 880, 560, 230, 100, T('kstore — nœud B', 'kstore — node B'),
            [T('passif', 'passive'), T('management 192.0.2.22', 'management 192.0.2.22')], 'disque')
    s.zone(445, 520, 690, 234, T('Cluster HA kstore', 'kstore HA cluster'))
    s.lien('client', 'vc', [(580, 94), (580, 180)], 'TCP', '443',
           legende=T('par le proxy de vCenter', 'through the vCenter proxy'))
    s.lien('vc', 'appli', [(520, 244), (520, 330)], 'TCP', '443', leg='g',
           legende=T('manifeste, vues, API', 'manifest, views, API'))
    s.lien('appli', 'vc', [(640, 330), (640, 244)], 'TCP', '443',
           legende=T('SDK vSphere, esxcli', 'vSphere SDK, esxcli'))
    s.lien('appli', 'a', [(580, 394), (580, 560)], 'TCP', '443', pill_t=0.4,
           legende=T('API, adresse de\nmanagement de A', 'API, management\naddress of A'))
    s.lien('appli', 'b', [(715, 362), (960, 362), (960, 560)], 'TCP', '443', pill_seg=1, pill_t=0.35, leg='g',
           legende=T('API, adresse de\nmanagement de B', 'API, management\naddress of B'))
    s.lien('esxi', 'a', [(270, 578), (465, 578)], 'TCP', '111 · 2049 · 20048', pill_t=0.5)
    s.lien('esxi', 'a', [(270, 610), (465, 610)], 'UDP', '111 · 2049 · 20048', pill_t=0.5)
    s.lien('esxi', 'a', [(270, 642), (465, 642)], 'TCP', '3260', pill_t=0.5)
    s.note(150, 690, T("NFS 3 et iSCSI vers l'adresse\ndu cluster, portée par le nœud actif",
                       'NFS 3 and iSCSI to the cluster\naddress, carried by the active node'), 'mid')
    s.lien('a', 'b', [(695, 590), (880, 590)], 'TCP', '7789', bidir=True)
    s.lien('a', 'b', [(695, 630), (880, 630)], 'UDP', '7795', bidir=True)
    s.lien('b', 'temoin', [(1060, 560), (1060, 244)], 'UDP', '7796', pill_t=0.5)
    s.lien('a', 'temoin', [(580, 660), (580, 700), (1145, 700), (1145, 212), (1120, 212)], 'UDP', '7796',
           pill_seg=1, pill_t=0.55)
    s.note(790, 724, T('Flux internes de kstore : réplication 7789/TCP, surveillance 7795/UDP,\ntémoin 7796/UDP '
                       '(mode actif / actif, réglé dans kstore)',
                       'kstore internal flows: replication 7789/TCP, monitoring 7795/UDP,\nwitness 7796/UDP '
                       '(active / active mode, set in kstore)'), 'mid')
    return s


def schema_deploiement() -> Schema:
    s = Schema('3', 720, T("Déploiement d'un kstore par le plugin : VM (OVA) et serveur physique (BMC)",
                           'kstore deployment by the plugin: VM (OVA) and physical server (BMC)'))
    s.noeud('github', 445, 30, 270, 82, T('GitHub (facultatif)', 'GitHub (optional)'),
            [T('OVA ou ISO de la dernière', 'OVA or ISO of the latest'), T('version de kstore', 'kstore release')], 'nuage')
    s.noeud('appli', 445, 200, 270, 64, T('Appliance du plugin', 'Plugin appliance'), [T('192.0.2.40', '192.0.2.40')],
            'appliance')
    s.noeud('vc', 40, 200, 230, 64, T('vCenter Server', 'vCenter Server'), [T('192.0.2.10', '192.0.2.10')], 'vcenter')
    s.zone(20, 340, 330, 320, T('Déploiement en VM (OVA)', 'VM deployment (OVA)'))
    s.noeud('esxi', 40, 380, 230, 64, T('Hôte ESXi cible', 'Target ESXi host'), [T('192.0.2.31', '192.0.2.31')],
            'hyperviseur')
    s.noeud('vm', 40, 540, 230, 82, T('VM kstore', 'kstore VM'),
            [T('créée sur cet hôte', 'created on this host'), T('192.0.2.20', '192.0.2.20')], 'vm')
    s.zone(810, 340, 330, 320, T('Serveur physique (BMC)', 'Physical server (BMC)'))
    s.noeud('bmc', 870, 380, 250, 82, T('BMC Redfish', 'Redfish BMC'),
            [T('iDRAC 9, iLO 5 / 6', 'iDRAC 9, iLO 5 / 6'), T('192.0.2.51', '192.0.2.51')], 'bmc')
    s.noeud('phys', 870, 540, 250, 100, T('kstore installé', 'Installed kstore'),
            [T("démarré sur l'ISO, montée", 'booted from the ISO, mounted'),
             T('en CD virtuel par la BMC', 'as a virtual CD by the BMC'), T('192.0.2.21', '192.0.2.21')], 'serveur')
    s.lien('appli', 'github', [(580, 200), (580, 112)], 'TCP', '443',
           legende=T('téléchargement,\nSHA256SUMS', 'download,\nSHA256SUMS'))
    s.lien('appli', 'vc', [(445, 232), (270, 232)], 'TCP', '443', pill_t=0.5, leg='b',
           legende=T('import, réglages\nde la VM', 'import,\nVM settings'))
    s.lien('appli', 'esxi', [(470, 264), (470, 412), (270, 412)], 'TCP', '443', pill_seg=1, pill_t=0.5, leg='b',
           legende=T("disques de l'OVA\n(bail NFC)", 'OVA disks\n(NFC lease)'))
    s.lien('appli', 'vm', [(530, 264), (530, 572), (270, 572)], 'TCP', '443', pill_seg=1, pill_t=0.5, leg='b',
           legende=T('finalisation, jeton,\najout au plugin', 'completion, token,\nadded to the plugin'))
    s.lien('appli', 'phys', [(620, 264), (620, 572), (870, 572)], 'TCP', '443', pill_seg=1, pill_t=0.5, leg='b',
           legende=T('finalisation, jeton,\najout au plugin', 'completion, token,\nadded to the plugin'))
    s.lien('bmc', 'appli', [(870, 444), (660, 444), (660, 264)], 'TCP', '443', pill_seg=0, pill_t=0.45, leg='b',
           legende=T("lecture de l'ISO\n(média virtuel)", 'ISO read\n(virtual media)'))
    s.lien('appli', 'bmc', [(700, 264), (700, 396), (870, 396)], 'TCP', '443', pill_seg=1, pill_t=0.55, leg='h',
           legende=T('Redfish', 'Redfish'))
    return s


SCHEMAS = (schema_seul, schema_ha, schema_deploiement)

# ======================================================================================= tableau, textes des pages
COLONNES = [
    ('source', T('Source', 'Source')), ('destination', T('Destination', 'Destination')),
    ('ports', T('Port', 'Port')), ('proto', T('Protocole', 'Protocol')), ('sens', T('Sens (appliance)', 'Direction (appliance)')),
    ('service', T('Service', 'Service')), ('condition', T('Obligatoire / optionnel', 'Required / optional')),
    ('chiffrement', T('Chiffrement', 'Encryption')), ('defaut', T('Défaut, où le changer', 'Default, where to change it')),
    ('code', T('Relevé dans', 'Found in')),
]
COL_HA = [('source', T('Source', 'Source')), ('destination', T('Destination', 'Destination')),
          ('ports', T('Port', 'Port')), ('proto', T('Protocole', 'Protocol')), ('service', T('Service', 'Service')),
          ('defaut', T('Réglage', 'Setting')), ('code', T('Relevé dans', 'Found in'))]
COL_PF = [('de', T('Source', 'Source')), ('vers', T('Destination', 'Destination')), ('proto', T('Protocole', 'Protocol')),
          ('ports', T('Ports', 'Ports')), ('objet', T('Objet', 'Purpose'))]

TXT = {
    'titre': T('Ports et flux réseau', 'Ports and network flows'),
    'produit': T('kstore vCenter Plugin', 'kstore vCenter Plugin'),
    'chapo': T("Flux réseau du plugin selon le mode de déploiement, avec le port, le protocole (TCP ou UDP) et le sens "
               "de chaque connexion. Tous les flux sont relevés dans le code du plugin et de kstore. Les adresses des "
               "schémas sont des exemples (plages de documentation RFC 5737).",
               'Network flows of the plugin for each deployment mode, with the port, the protocol (TCP or UDP) and the '
               'direction of each connection. All flows come from the plugin and kstore source code. Addresses in the '
               'diagrams are examples (RFC 5737 documentation ranges).'),
    'schemas': T('Schémas', 'Diagrams'),
    'tableau': T('Tableau des flux', 'Flow table'),
    'tableau_note': T("Sens : vu de l'appliance (entrant, sortant) ; « hors appliance » : flux entre d'autres "
                      "équipements, nécessaires au fonctionnement du plugin.",
                      'Direction: as seen from the appliance (inbound, outbound); "not via appliance": flows between '
                      'other devices that the plugin needs.'),
    'ha': T('Flux internes d\'un cluster HA kstore', 'Internal flows of a kstore HA cluster'),
    'ha_note': T("Réglés et ouverts par kstore ; le plugin crée les clusters en mode actif / passif (sans témoin). Le "
                 "témoin sert au mode actif / actif, configuré dans kstore.",
                 'Set and opened by kstore; the plugin creates clusters in active / passive mode (no witness). The '
                 'witness is used by the active / active mode, configured in kstore.'),
    'appliance': T("Pare-feu de l'appliance", 'Appliance firewall'),
    'appliance_note': T('Fichier appliance/nftables.conf, chargé au démarrage (nftables.service).',
                        'File appliance/nftables.conf, loaded at boot (nftables.service).'),
    'annexe': T('Annexe : règles de pare-feu à ouvrir', 'Appendix: firewall rules to open'),
    'annexe_note': T("Entre les zones, sur les pare-feu du réseau. Adresses d'exemple à remplacer par les vôtres.",
                     'Between zones, on the network firewalls. Example addresses, to be replaced with yours.'),
    'zones': T('Adresses d\'exemple des zones', 'Example zone addresses'),
    'nft': T("Règles nftables d'exemple (pare-feu Linux placé entre les zones)",
             'Example nftables rules (Linux firewall placed between the zones)'),
    'zone': T('Zone', 'Zone'), 'exemple': T('Exemple', 'Example'),
    'genere': T('Page générée par tools/docs/schema-ports.py', 'Page generated by tools/docs/schema-ports.py'),
    'theme': T('Thème', 'Theme'), 'clair': T('Clair', 'Light'), 'sombre': T('Sombre', 'Dark'),
    'langue': T('Langue', 'Language'), 'auto': T('Auto', 'Auto'), 'doc': T('Documentation', 'Documentation'),
}


def donnees() -> dict:
    sch = [f() for f in SCHEMAS]
    return {
        'genere_par': 'tools/docs/schema-ports.py',
        'schemas': [{'fichier': f'schema-{s.cle}', 'titre': s.titre} for s in sch],
        'colonnes': [{'cle': k, 'titre': t} for k, t in COLONNES],
        'flux': [{k: f[k] for k in ('id', 'source', 'destination', 'ports', 'proto', 'sens', 'service', 'condition',
                                    'chiffrement', 'defaut', 'code')} for f in FLUX],
        'colonnes_ha': [{'cle': k, 'titre': t} for k, t in COL_HA],
        'flux_ha': FLUX_HA,
        'pare_feu_appliance': PARE_FEU_APPLIANCE,
        'colonnes_pare_feu': [{'cle': k, 'titre': t} for k, t in COL_PF],
        'pare_feu': [{'de': ZONES[a], 'vers': ZONES[b], 'proto': p, 'ports': ports, 'objet': o,
                      'de_ex': EXEMPLE[a], 'vers_ex': EXEMPLE[b]} for a, b, p, ports, o in PARE_FEU],
        'zones': [{'zone': ZONES[k], 'exemple': EXEMPLE[k]} for k in ZONES],
        'nft': {l: '\n'.join(nft_exemple(l)) for l in LANGUES},
        'textes': TXT,
    }


def val(v, lang):
    return v[lang] if isinstance(v, dict) else str(v)


# ============================================================================================== docs/ports.md
def md() -> str:
    d = donnees()
    L = ['# Ports et flux réseau — kstore vCenter Plugin', '',
         '<!-- Généré par tools/docs/schema-ports.py : modifier le script, pas ce fichier. -->', '',
         TXT['chapo']['fr'], '',
         "Page autonome (schémas, thème clair / sombre, français / anglais) : [ports.html](ports.html). La même page est "
         "affichée dans l'appliance : page d'administration, onglet **Ports** (visible aussi sans connexion).", '',
         '## Schémas', '']
    for i, s in enumerate(d['schemas'], 1):
        L += [f'### {i}. {s["titre"]["fr"]}', '', f'![{s["titre"]["fr"]}](../ui/src/assets/ports/{s["fichier"]}-fr.svg)', '']
    L += ['## Tableau des flux', '', TXT['tableau_note']['fr'], '',
          '| ' + ' | '.join(t['fr'] for _, t in COLONNES) + ' |', '|' + '---|' * len(COLONNES)]
    for f in d['flux']:
        L.append('| ' + ' | '.join(_md_cell(val(f[k], 'fr'), k) for k, _ in COLONNES) + ' |')
    L += ['', '## ' + TXT['ha']['fr'], '', TXT['ha_note']['fr'], '',
          '| ' + ' | '.join(t['fr'] for _, t in COL_HA) + ' |', '|' + '---|' * len(COL_HA)]
    for f in FLUX_HA:
        L.append('| ' + ' | '.join(_md_cell(val(f[k], 'fr'), k) for k, _ in COL_HA) + ' |')
    L += ['', '## ' + TXT['appliance']['fr'], '', TXT['appliance_note']['fr'], '']
    L += [f'- {r["fr"]}' for r in PARE_FEU_APPLIANCE]
    L += ['', '## ' + TXT['annexe']['fr'], '', TXT['annexe_note']['fr'], '',
          '| ' + ' | '.join(t['fr'] for _, t in COL_PF) + ' |', '|' + '---|' * len(COL_PF)]
    for r in d['pare_feu']:
        L.append(f'| {r["de"]["fr"]} | {r["vers"]["fr"]} | {r["proto"]} | {r["ports"]} | {r["objet"]["fr"]} |')
    L += ['', '### ' + TXT['nft']['fr'], '', '```', *nft_exemple(), '```',
          '', '### ' + TXT['zones']['fr'], '', '| Zone | Exemple |', '|---|---|']
    L += [f'| {z["zone"]["fr"]} | `{z["exemple"]}` |' for z in d['zones']]
    L.append('')
    return '\n'.join(L)


def _md_cell(t: str, k: str) -> str:
    t = t.replace('|', '\\|')
    if k == 'code':
        return ', '.join(f'`{x.strip()}`' if '/' in x else x.strip() for x in re.split(r',(?![^()]*\))', t))
    if k == 'ports':
        return t
    return re.sub(r'(<[^>]+>)', r'`\1`', t) if '<' in t else t


def nft_exemple(lang: str = 'fr') -> list[str]:
    """Chaîne « forward » d'un pare-feu Linux entre les zones (adresses d'exemple)."""
    out = ['table inet kstore_vcenter {', '  chain forward {', '    type filter hook forward priority 0; policy drop;',
           '    ct state established,related accept']
    for a, b, p, ports, o in PARE_FEU:
        sa, sb = EXEMPLE[a], EXEMPLE[b]
        src = '' if sa == 'internet' else f'ip saddr {{ {sa} }} '
        dst = '' if sb == 'internet' else f'ip daddr {{ {sb} }} '
        if p == 'ICMP':
            out.append(f'    {src}{dst}icmp type echo-request accept    # {o[lang]}')
        else:
            out.append(f'    {src}{dst}{p.lower()} dport {{ {ports} }} accept    # {o[lang]}')
    out += ['  }', '}']
    return out


# ============================================================================================ docs/ports.html
CSS_PAGE = """
:root { --page: #fafafa; --carte: #ffffff; --bord: #d7dee3; --titre: #21333b; --corps: #314351; --sous: #4f616d;
  --lien: #0072a3; --th: #eef2f5; --font: Metropolis, "Avenir Next", "Segoe UI", "Helvetica Neue", Arial, sans-serif; }
html[data-theme="dark"] { --page: #17242b; --carte: #21333b; --bord: #33434f; --titre: #e9ecef; --corps: #c5d0d7;
  --sous: #aab7c0; --lien: #49afd9; --th: #1b2730;__SOMBRE__ }
html { color-scheme: light; } html[data-theme="dark"] { color-scheme: dark; }
html[lang="en"] [data-l="fr"], html[lang="fr"] [data-l="en"] { display: none !important; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--page); color: var(--corps); font: 14px/1.5 var(--font); }
.topbar { height: 48px; background: #25333d; display: flex; align-items: center; gap: 12px; padding: 0 22px; color: #e9ecef; }
.topbar .produit { font-size: 16px; } .topbar .sep { width: 1px; height: 28px; background: #4b5b66; }
.topbar .doc { color: #dce3e8; }
.reglages { margin-left: auto; display: flex; gap: 18px; align-items: center; }
.choix-lib { color: #dce3e8; font-size: 12px; margin-right: 8px; }
.chx { font: 500 12px/1 var(--font); height: 28px; padding: 0 12px; border: 1px solid #8c9ba5; margin-left: -1px;
  background: transparent; color: #e9ecef; cursor: pointer; }
.chx:first-of-type { border-radius: 3px 0 0 3px; margin-left: 0; } .chx:last-of-type { border-radius: 0 3px 3px 0; }
.chx[aria-pressed="true"] { background: #49afd9; border-color: #49afd9; color: #0e1a20; }
.chx:focus-visible { outline: 2px solid #49afd9; outline-offset: 1px; }
main { max-width: 1256px; margin: 0 auto; padding: 26px 24px 48px; }
h1 { color: var(--titre); font-weight: 300; font-size: 26px; margin: 0 0 6px; }
h2 { color: var(--titre); font-weight: 500; font-size: 18px; margin: 30px 0 10px; }
h3 { color: var(--titre); font-weight: 500; font-size: 15px; margin: 18px 0 8px; }
.chapo { max-width: 900px; }
.schema { background: var(--carte); border: 1px solid var(--bord); border-radius: 3px; overflow-x: auto; padding: 0; }
.schema svg { display: block; margin: 0 auto; max-width: 100%; height: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; background: var(--carte); border: 1px solid var(--bord); }
th { text-align: left; font-weight: 600; color: var(--titre); background: var(--th); padding: 8px 10px; border-bottom: 1px solid var(--bord); }
td { padding: 8px 10px; border-bottom: 1px solid var(--bord); vertical-align: top; color: var(--corps); }
td.code, code, pre { font-family: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace; font-size: 12px; }
td.code { overflow-wrap: anywhere; min-width: 14em; }
.tab { overflow-x: auto; }
td.p { white-space: nowrap; font-weight: 600; color: var(--titre); }
.proto { display: inline-block; padding: 0 8px; border-radius: 9px; font-size: 12px; font-weight: 600; border: 1px solid; }
.proto.tcp { color: var(--kp-tcp-t, #00567a); border-color: var(--kp-tcp, #0072a3); }
.proto.udp { color: var(--kp-udp-t, #8a3c00); border-color: var(--kp-udp, #c25400); border-style: dashed; }
.proto.icmp { color: var(--sous); border-color: var(--sous); }
pre { background: var(--carte); border: 1px solid var(--bord); padding: 12px; overflow-x: auto; color: var(--titre); }
a { color: var(--lien); }
footer { text-align: center; color: var(--sous); font-size: 12px; margin-top: 30px; }
""".strip()

JS_TETE = """(function () {
  var R = document.documentElement, t = null, l = null;
  try { t = localStorage.getItem('kvcp-doc.theme'); l = localStorage.getItem('kvcp-doc.lang'); } catch (e) {}
  if (t !== 'light' && t !== 'dark') t = 'auto';
  var sombre = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  R.setAttribute('data-theme', t === 'auto' ? (sombre ? 'dark' : 'light') : t);
  R.setAttribute('data-theme-pref', t);
  if (l !== 'fr' && l !== 'en') l = String(navigator.language || '').toLowerCase().indexOf('fr') === 0 ? 'fr' : 'en';
  R.setAttribute('lang', l);
})();"""

JS_PAGE = """(function () {
  var R = document.documentElement, TI = __TITRES__;
  var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function lit(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function ecrit(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  var pref = lit('kvcp-doc.theme'); if (pref !== 'light' && pref !== 'dark') pref = 'auto';
  function theme() {
    R.setAttribute('data-theme', pref === 'auto' ? (mq && mq.matches ? 'dark' : 'light') : pref);
    R.setAttribute('data-theme-pref', pref);
    document.querySelectorAll('[data-theme-choix]').forEach(function (b) {
      b.setAttribute('aria-pressed', b.getAttribute('data-theme-choix') === pref ? 'true' : 'false'); });
  }
  function langue(l) {
    R.setAttribute('lang', l); document.title = TI[l];
    document.querySelectorAll('[data-lang-choix]').forEach(function (b) {
      b.setAttribute('aria-pressed', b.getAttribute('data-lang-choix') === l ? 'true' : 'false'); });
  }
  if (mq) { var suit = function () { if (pref === 'auto') theme(); };
    if (mq.addEventListener) mq.addEventListener('change', suit); else if (mq.addListener) mq.addListener(suit); }
  document.querySelectorAll('[data-theme-choix]').forEach(function (b) { b.addEventListener('click', function () {
    pref = b.getAttribute('data-theme-choix'); ecrit('kvcp-doc.theme', pref); theme(); }); });
  document.querySelectorAll('[data-lang-choix]').forEach(function (b) { b.addEventListener('click', function () {
    var l = b.getAttribute('data-lang-choix'); ecrit('kvcp-doc.lang', l); langue(l); }); });
  theme(); langue(R.getAttribute('lang') === 'fr' ? 'fr' : 'en');
})();"""


def h2l(t: dict, tag='span', cls='') -> str:
    c = f' class="{cls}"' if cls else ''
    return ''.join(f'<{tag}{c} data-l="{l}">{escape(t[l])}</{tag}>' for l in LANGUES)


def _cellule(v, k, lang):
    t = val(v, lang)
    if k == 'proto':
        return f'<span class="proto {t.lower()}">{escape(t)}</span>'
    if k == 'code':
        return '<br>'.join(escape(x.strip()) for x in re.split(r', | ; ', t))
    return escape(t)


def _table_html(colonnes, lignes, cls_cellule=None) -> str:
    o = []
    for lang in LANGUES:
        o.append(f'<div class="tab" data-l="{lang}"><table class="kp-table"><thead><tr>' +
                 ''.join(f'<th>{escape(t[lang])}</th>' for _, t in colonnes) + '</tr></thead><tbody>')
        for f in lignes:
            o.append('<tr>' + ''.join(
                f'<td class="{(cls_cellule or {}).get(k, "")}" data-k="{k}">{_cellule(f[k], k, lang)}</td>'
                for k, _ in colonnes) + '</tr>')
        o.append('</tbody></table></div>')
    return '\n'.join(o)


def html(svgs: dict) -> str:
    d = donnees()
    sombre = ''.join(f' {k}: {v};' for k, v in SOMBRE.items())
    titres = {l: f'{TXT["titre"][l]} — kstore vCenter Plugin' for l in LANGUES}
    o = ['<!DOCTYPE html>', '<html lang="fr">', '<head>', '<meta charset="utf-8">', f'<script>{JS_TETE}</script>',
         '<meta name="viewport" content="width=device-width, initial-scale=1">',
         f'<title>{escape(titres["fr"])}</title>', '<!-- Généré par tools/docs/schema-ports.py -->',
         '<style>' + CSS_PAGE.replace('__SOMBRE__', sombre) + '</style>', '</head>', '<body>',
         '<div class="topbar"><span class="produit">kstore vCenter Plugin</span><span class="sep"></span>'
         f'<span class="doc">{h2l(TXT["doc"])}</span><div class="reglages">'
         f'<div class="choix" role="group"><span class="choix-lib">{h2l(TXT["theme"])}</span>'
         f'<button class="chx" type="button" data-theme-choix="auto" aria-pressed="true">{h2l(TXT["auto"])}</button>'
         f'<button class="chx" type="button" data-theme-choix="light" aria-pressed="false">{h2l(TXT["clair"])}</button>'
         f'<button class="chx" type="button" data-theme-choix="dark" aria-pressed="false">{h2l(TXT["sombre"])}</button></div>'
         f'<div class="choix" role="group"><span class="choix-lib">{h2l(TXT["langue"])}</span>'
         '<button class="chx" type="button" data-lang-choix="fr" aria-pressed="true">FR</button>'
         '<button class="chx" type="button" data-lang-choix="en" aria-pressed="false">EN</button></div></div></div>',
         '<main>', f'<h1>{h2l(TXT["titre"])}</h1>', f'<p class="chapo">{h2l(TXT["chapo"])}</p>',
         f'<h2>{h2l(TXT["schemas"])}</h2>']
    for i, s in enumerate(d['schemas'], 1):
        o.append(f'<h3>{i}. {h2l(s["titre"])}</h3>')
        for lang in LANGUES:
            o.append(f'<div class="schema" data-l="{lang}">{_svg_inline(svgs[(s["fichier"], lang)])}</div>')
    o += [f'<h2>{h2l(TXT["tableau"])}</h2>', f'<p>{h2l(TXT["tableau_note"])}</p>',
          _table_html(COLONNES, d['flux'], {'ports': 'p', 'code': 'code'}),
          f'<h2>{h2l(TXT["ha"])}</h2>', f'<p>{h2l(TXT["ha_note"])}</p>',
          _table_html(COL_HA, FLUX_HA, {'ports': 'p', 'code': 'code'}),
          f'<h2>{h2l(TXT["appliance"])}</h2>', f'<p>{h2l(TXT["appliance_note"])}</p>', '<ul>']
    o += [f'<li>{h2l(r)}</li>' for r in PARE_FEU_APPLIANCE]
    o += ['</ul>', f'<h2>{h2l(TXT["annexe"])}</h2>', f'<p>{h2l(TXT["annexe_note"])}</p>',
          _table_html(COL_PF, d['pare_feu'], {'ports': 'p'}), f'<h3>{h2l(TXT["nft"])}</h3>',
          ''.join(f'<pre data-l="{l}">' + escape('\n'.join(nft_exemple(l))) + '</pre>' for l in LANGUES),
          f'<h3>{h2l(TXT["zones"])}</h3>',
          _table_html([('zone', TXT['zone']), ('exemple', TXT['exemple'])], d['zones'], {'exemple': 'code'}),
          f'<footer>{h2l(TXT["genere"])}</footer>', '</main>',
          '<script>' + JS_PAGE.replace('__TITRES__', json.dumps(titres, ensure_ascii=False)) + '</script>',
          '</body>', '</html>', '']
    return '\n'.join(o)


def _svg_inline(svg: str) -> str:
    return svg.replace(' xmlns="http://www.w3.org/2000/svg"', '', 1)


# =================================================================================================== contrôles
def controles(schemas) -> list[str]:
    E = []
    for s in schemas:
        E += s.controler()
    # chaque texte en français ET en anglais, différents sauf textes techniques
    def parcourir(o, ou):
        if isinstance(o, dict) and set(o) == {'fr', 'en'}:
            for l in LANGUES:
                if not str(o[l]).strip():
                    E.append(f'{ou} : texte {l} vide')
            _adresses(o, E, ou)
        elif isinstance(o, dict):
            for k, v in o.items():
                parcourir(v, f'{ou}.{k}')
        elif isinstance(o, list):
            for i, v in enumerate(o):
                parcourir(v, f'{ou}[{i}]')
    parcourir(donnees(), 'données')
    # flux : ports et protocole
    for f in FLUX + FLUX_HA:
        if f['proto'] not in ('TCP', 'UDP'):
            E.append(f'flux {f["id"]} : protocole {f["proto"]}')
        if not re.fullmatch(r'\d+(?:, \d+)*|\d+ → \d+', f['ports']):
            E.append(f'flux {f["id"]} : ports « {f["ports"]} »')
    ids = [f['id'] for f in FLUX + FLUX_HA]
    if len(ids) != len(set(ids)):
        E.append('identifiants de flux en double')
    # chaque port étiqueté sur un schéma figure dans le tableau (même protocole)
    connus = {(p.strip(), f['proto']) for f in FLUX + FLUX_HA for p in re.split(r'[,→]', f['ports'])}
    for s in schemas:
        for l in s.liens:
            for p in l['ports'].split(' · '):
                if (p, l['proto']) not in connus:
                    E.append(f'schéma {s.cle} : {p}/{l["proto"]} absent du tableau')
    # pare-feu de l'appliance : ports entrants TCP du tableau = ports acceptés par nftables.conf
    nft = (RACINE / 'appliance' / 'nftables.conf').read_text()
    acceptes = set(re.findall(r'tcp dport (\d+) accept', nft))
    entrants = {f['ports'] for f in FLUX if f['sens'] is ENTRANT and f['proto'] == 'TCP'}
    if acceptes != entrants:
        E.append(f'nftables.conf accepte TCP {sorted(acceptes)}, le tableau annonce {sorted(entrants)}')
    unit = (RACINE / 'appliance' / 'systemd' / 'kstore-vcenter.service').read_text()
    m = re.search(r'--port (\d+)', unit)
    if not m or {m.group(1)} != entrants:
        E.append('port d\'écoute du service kstore-vcenter différent du tableau')
    return E


def produire() -> tuple[dict, list[str]]:
    schemas = [f() for f in SCHEMAS]
    sorties: dict[Path, str] = {}
    svgs = {}
    for s in schemas:
        for lang in LANGUES:
            svgs[(f'schema-{s.cle}', lang)] = s.svg(lang)
            sorties[ASSETS / f'schema-{s.cle}-{lang}.svg'] = svgs[(f'schema-{s.cle}', lang)] + '\n'
    E = list(dict.fromkeys(controles(schemas)))
    sorties[ASSETS / 'ports.json'] = json.dumps(donnees(), ensure_ascii=False, indent=1) + '\n'
    sorties[MD] = md()
    sorties[HTML] = html(svgs)
    return sorties, E


def main():
    sorties, E = produire()
    if E:
        print('Contrôles en échec :\n  ' + '\n  '.join(E), file=sys.stderr)
        sys.exit(1)
    if '--controle' in sys.argv:
        print(f'contrôles : OK ({len(SCHEMAS)} schémas, {len(FLUX)} flux, {len(FLUX_HA)} flux HA)')
        return
    ASSETS.mkdir(parents=True, exist_ok=True)
    for p, c in sorties.items():
        p.write_text(c, encoding='utf-8')
        print(p.relative_to(RACINE))


if __name__ == '__main__':
    main()
