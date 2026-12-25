# Ports et flux réseau — kstore vCenter Plugin

<!-- Généré par tools/docs/schema-ports.py : modifier le script, pas ce fichier. -->

Flux réseau du plugin selon le mode de déploiement, avec le port, le protocole (TCP ou UDP) et le sens de chaque connexion. Tous les flux sont relevés dans le code du plugin et de kstore. Les adresses des schémas sont des exemples (plages de documentation RFC 5737).

Page autonome (schémas, thème clair / sombre, français / anglais) : [ports.html](ports.html). La même page est affichée dans l'appliance : page d'administration, onglet **Ports** (visible aussi sans connexion).

## Schémas

### 1. Plugin et un système kstore

![Plugin et un système kstore](../ui/src/assets/ports/schema-1-fr.svg)

### 2. Plugin et un cluster HA kstore à deux nœuds avec témoin

![Plugin et un cluster HA kstore à deux nœuds avec témoin](../ui/src/assets/ports/schema-2-fr.svg)

### 3. Déploiement d'un kstore par le plugin : VM (OVA) et serveur physique (BMC)

![Déploiement d'un kstore par le plugin : VM (OVA) et serveur physique (BMC)](../ui/src/assets/ports/schema-3-fr.svg)

## Tableau des flux

Sens : vu de l'appliance (entrant, sortant) ; « hors appliance » : flux entre d'autres équipements, nécessaires au fonctionnement du plugin.

| Source | Destination | Port | Protocole | Sens (appliance) | Service | Obligatoire / optionnel | Chiffrement | Défaut, où le changer | Relevé dans |
|---|---|---|---|---|---|---|---|---|---|
| Navigateur de l'administrateur | Appliance | 443 | TCP | entrant | Page d'administration de l'appliance (https://`<appliance>`/, API /admin/api) : enregistrement dans vCenter, mise à jour par fichier .kvcp, journal d'audit, pages Ports et À propos | obligatoire | TLS, certificat de l'appliance | 443, fixe (service kstore-vcenter, pare-feu de l'appliance) | `appliance/systemd/kstore-vcenter.service`, `appliance/nftables.conf`, `server/kvcp/admin.py` |
| Navigateur (vSphere Client) | vCenter Server | 443 | TCP | hors appliance | Vues, actions et API du plugin, dépôt d'OVA / ISO : servis par le proxy du vSphere Client (le navigateur ne joint pas l'appliance) | obligatoire | TLS, certificat de vCenter | 443 (vCenter) | `ui/src/app/services/api.service.ts`, `server/kvcp/manifest.py` |
| vCenter Server | Appliance | 443 | TCP | entrant | Manifeste du plugin (/kvcp/plugin.json), puis vues et API du plugin relayées pour le vSphere Client | obligatoire | TLS, empreinte de l'appliance enregistrée dans l'extension | 443 : port publié (reglages.json, posé au premier démarrage) ; écoute fixe sur 443 | `server/kvcp/vcregister.py`, `server/kvcp/premier.py`, `appliance/systemd/kstore-vcenter.service` |
| Appliance | vCenter Server | 443 | TCP | sortant | SDK vSphere (/sdk) avec la session clonée de l'utilisateur (/api/ui/vcenter/session/clone-ticket), commandes esxcli des hôtes relayées par vCenter, import d'OVA, enregistrement de l'extension, lecture du certificat | obligatoire | TLS, certificat épinglé (SHA-256) | 443, fixe | `server/kvcp/vcsession.py`, `server/kvcp/esxcli.py`, `server/kvcp/vcregister.py`, `server/kvcp/admin.py` |
| Appliance | kstore (adresse de management de chaque nœud) | 443 | TCP | sortant | API de kstore (/api/v1/vsphere, jeton de rôle vsphere) : volumes, exports, LUN, snapshots, capacité ; configuration d'un kstore déployé par le plugin | obligatoire | TLS, certificat épinglé (SHA-256) | 443 (port de l'interface web de kstore) | `server/kvcp/kstore.py`, `server/kvcp/systemes.py`, `server/kvcp/deploy.py`, `server/kvcp/physique.py` |
| Hôtes ESXi (VMkernel de stockage) | kstore (adresse de stockage ou du cluster) | 111, 2049, 20048 | TCP | hors appliance | Datastores NFS 3 : rpcbind (111), nfsd (2049), mountd (20048) | datastores NFS | non chiffré | fixés par kstore | `server/kvcp/provision.py ; kstore : kstore/agent/network.py` |
| Hôtes ESXi (VMkernel de stockage) | kstore (adresse de stockage ou du cluster) | 111, 2049, 20048 | UDP | hors appliance | NFS 3 : mêmes services en UDP, ouverts par le pare-feu de kstore | datastores NFS | non chiffré | fixés par kstore | `kstore : kstore/agent/network.py` |
| Hôtes ESXi (adaptateur iSCSI logiciel) | kstore (adresse de stockage ou du cluster) | 3260 | TCP | hors appliance | Datastores VMFS sur iSCSI (portail donné par kstore) | datastores VMFS | non chiffré | 3260, portail publié par kstore | `server/kvcp/provision.py ; kstore : kstore/agent/network.py` |
| Hôtes ESXi | kstore | 4420 | TCP | hors appliance | NVMe/TCP de kstore : le plugin ne crée pas de datastore NVMe/TCP, port inutile pour le plugin | non utilisé par le plugin | non chiffré | fixé par kstore | `server/kvcp/provision.py ; kstore : kstore/agent/network.py` |
| Appliance | Hôte ESXi cible | 443 | TCP | sortant | Envoi des disques de l'OVA kstore au déploiement d'une VM (URL du bail HttpNfcLease donnée par vCenter) | déploiement en VM | TLS, empreinte de l'hôte donnée par vCenter | port de l'URL du bail (443) | `server/kvcp/ova.py` |
| Appliance | BMC (iDRAC / iLO) | 443 | TCP | sortant | Redfish : inventaire, contrôle préalable, média virtuel (InsertMedia / EjectMedia), démarrage unique sur le CD, alimentation | serveurs physiques | TLS, certificat épinglé (SHA-256) | 443 ; champ « Port HTTPS » de la BMC dans l'assistant | `server/kvcp/bmc.py`, `server/kvcp/physique.py` |
| BMC (iDRAC / iLO) | Appliance | 443 | TCP | entrant | Lecture de l'ISO kstore montée en média virtuel (/kvcp/media/`<jeton>`.iso, jeton de 256 bits révoqué à la fin de l'opération) | serveurs physiques | TLS, certificat de l'appliance | 443 : port publié (reglages.json) ; adresse de l'appliance vue par la BMC dans l'assistant | `server/kvcp/physique.py`, `server/kvcp/app.py` |
| Appliance | GitHub : api.github.com, github.com, release-assets.githubusercontent.com | 443 | TCP | sortant | Dernière version du plugin (.kvcp) et de kstore (OVA, ISO), SHA256SUMS ; les téléchargements de github.com sont redirigés vers release-assets.githubusercontent.com | facultatif (sinon fichier déposé) | TLS, autorités de certification du système | 443 | `server/kvcp/maj.py`, `server/kvcp/ova.py`, `server/kvcp/config.py` |
| Appliance | Serveur HTTPS indiqué dans l'assistant | 443 | TCP | sortant | Téléchargement d'une OVA kstore par URL https:// | facultatif | TLS, autorités de certification du système | 443 ou port écrit dans l'URL | `server/kvcp/ova.py`, `server/kvcp/deploy.py` |
| Appliance | Serveurs DNS | 53 | UDP | sortant | Résolution de noms (systemd-resolved) | si des noms sont utilisés (vCenter, GitHub, kstore) | non chiffré | serveurs : propriété OVF kvcp.dns ou DHCP | `server/kvcp/premier.py`, `appliance/configurer-systeme.sh` |
| Appliance | Serveurs DNS | 53 | TCP | sortant | Résolution de noms, réponses longues (systemd-resolved) | si des noms sont utilisés | non chiffré | serveurs : propriété OVF kvcp.dns ou DHCP | `server/kvcp/premier.py`, `appliance/configurer-systeme.sh` |
| Appliance | Serveurs NTP | 123 | UDP | sortant | Heure du système (systemd-timesyncd) : snapshots planifiés, validité des certificats | recommandé | non chiffré | serveurs : propriété OVF kvcp.ntp ou DHCP | `server/kvcp/premier.py`, `appliance/build-ova.sh` |
| Serveur DHCP | Appliance | 67 → 68 | UDP | entrant | Adresse de l'appliance par DHCP (réponse du serveur acceptée par le pare-feu) | propriété OVF kvcp.ip vide | non chiffré | — | `appliance/nftables.conf`, `server/kvcp/premier.py` |

## Flux internes d'un cluster HA kstore

Réglés et ouverts par kstore ; le plugin crée les clusters en mode actif / passif (sans témoin). Le témoin sert au mode actif / actif, configuré dans kstore.

| Source | Destination | Port | Protocole | Service | Réglage | Relevé dans |
|---|---|---|---|---|---|---|
| Nœud kstore | Nœud pair | 7789 | TCP | Réplication des données (DRBD), réseau de réplication | port_drbd de la configuration HA de kstore | `kstore : kstore/configfile.py`, `kstore/agent/ha.py` |
| Nœud kstore | Nœud pair | 7795 | UDP | Surveillance mutuelle (démon kstore-ha), réplication et management | port_ha de la configuration HA de kstore | `kstore : kstore/configfile.py`, `kstore/had.py` |
| Nœud kstore | Témoin | 7796 | UDP | Témoin du mode actif / actif de kstore (réseau de management) | port_temoin de la configuration HA de kstore | `kstore : kstore/had.py`, `kstore/agent/ha.py` |

## Pare-feu de l'appliance

Fichier appliance/nftables.conf, chargé au démarrage (nftables.service).

- Entrée : politique « drop » (tout ce qui n'est pas listé est rejeté sans réponse)
- Connexions établies et associées acceptées ; paquets invalides rejetés ; boucle locale acceptée
- TCP 443 accepté (plugin, page d'administration, ISO des serveurs physiques)
- ICMP echo-request, destination-unreachable, time-exceeded et ICMPv6 acceptés
- UDP du port 67 vers le port 68 accepté (réponses DHCP)
- Transfert : politique « drop » ; sortie : aucune restriction
- Aucun serveur SSH : le paquet n'est pas installé, le port 22 est fermé (administration par la page web et la console de la VM)

## Annexe : règles de pare-feu à ouvrir

Entre les zones, sur les pare-feu du réseau. Adresses d'exemple à remplacer par les vôtres.

| Source | Destination | Protocole | Ports | Objet |
|---|---|---|---|---|
| postes du vSphere Client | vCenter Server | TCP | 443 | vSphere Client et plugin |
| vCenter Server | appliance du plugin | TCP | 443 | manifeste, vues et API du plugin |
| appliance du plugin | vCenter Server | TCP | 443 | SDK vSphere, sessions, esxcli, enregistrement |
| poste d'administration | appliance du plugin | TCP | 443 | page d'administration |
| appliance du plugin | kstore, adresses de management | TCP | 443 | API de kstore (chaque nœud d'un cluster) |
| ESXi, VMkernel de stockage | kstore, adresse de stockage ou du cluster | TCP | 111, 2049, 20048 | datastores NFS 3 |
| ESXi, VMkernel de stockage | kstore, adresse de stockage ou du cluster | UDP | 111, 2049, 20048 | datastores NFS 3 |
| ESXi, VMkernel de stockage | kstore, adresse de stockage ou du cluster | TCP | 3260 | datastores VMFS sur iSCSI |
| ESXi, VMkernel de stockage | kstore, adresse de stockage ou du cluster | ICMP | echo | contrôle du MTU (vmkping -d) |
| appliance du plugin | ESXi, adresse de management | TCP | 443 | déploiement en VM : disques de l'OVA |
| appliance du plugin | BMC des serveurs physiques | TCP | 443 | serveurs physiques : Redfish |
| BMC des serveurs physiques | appliance du plugin | TCP | 443 | serveurs physiques : ISO en média virtuel |
| appliance du plugin | Internet (GitHub) | TCP | 443 | facultatif : versions publiées |
| appliance du plugin | serveurs DNS | UDP | 53 | résolution de noms |
| appliance du plugin | serveurs DNS | TCP | 53 | résolution de noms |
| appliance du plugin | serveurs NTP | UDP | 123 | heure |
| kstore, réseau de réplication | kstore, réseau de réplication | TCP | 7789 | cluster HA : réplication (réglé dans kstore) |
| kstore, réseau de réplication | kstore, réseau de réplication | UDP | 7795 | cluster HA : surveillance mutuelle (réglé dans kstore) |
| kstore, adresses de management | témoin | UDP | 7796 | cluster actif / actif : témoin (réglé dans kstore) |

### Règles nftables d'exemple (pare-feu Linux placé entre les zones)

```
table inet kstore_vcenter {
  chain forward {
    type filter hook forward priority 0; policy drop;
    ct state established,related accept
    ip saddr { 198.51.100.0/24 } ip daddr { 192.0.2.10 } tcp dport { 443 } accept    # vSphere Client et plugin
    ip saddr { 192.0.2.10 } ip daddr { 192.0.2.40 } tcp dport { 443 } accept    # manifeste, vues et API du plugin
    ip saddr { 192.0.2.40 } ip daddr { 192.0.2.10 } tcp dport { 443 } accept    # SDK vSphere, sessions, esxcli, enregistrement
    ip saddr { 198.51.100.10 } ip daddr { 192.0.2.40 } tcp dport { 443 } accept    # page d'administration
    ip saddr { 192.0.2.40 } ip daddr { 192.0.2.21, 192.0.2.22 } tcp dport { 443 } accept    # API de kstore (chaque nœud d'un cluster)
    ip saddr { 203.0.113.31, 203.0.113.32 } ip daddr { 203.0.113.20 } tcp dport { 111, 2049, 20048 } accept    # datastores NFS 3
    ip saddr { 203.0.113.31, 203.0.113.32 } ip daddr { 203.0.113.20 } udp dport { 111, 2049, 20048 } accept    # datastores NFS 3
    ip saddr { 203.0.113.31, 203.0.113.32 } ip daddr { 203.0.113.20 } tcp dport { 3260 } accept    # datastores VMFS sur iSCSI
    ip saddr { 203.0.113.31, 203.0.113.32 } ip daddr { 203.0.113.20 } icmp type echo-request accept    # contrôle du MTU (vmkping -d)
    ip saddr { 192.0.2.40 } ip daddr { 192.0.2.31, 192.0.2.32 } tcp dport { 443 } accept    # déploiement en VM : disques de l'OVA
    ip saddr { 192.0.2.40 } ip daddr { 192.0.2.51, 192.0.2.52 } tcp dport { 443 } accept    # serveurs physiques : Redfish
    ip saddr { 192.0.2.51, 192.0.2.52 } ip daddr { 192.0.2.40 } tcp dport { 443 } accept    # serveurs physiques : ISO en média virtuel
    ip saddr { 192.0.2.40 } tcp dport { 443 } accept    # facultatif : versions publiées
    ip saddr { 192.0.2.40 } ip daddr { 192.0.2.53 } udp dport { 53 } accept    # résolution de noms
    ip saddr { 192.0.2.40 } ip daddr { 192.0.2.53 } tcp dport { 53 } accept    # résolution de noms
    ip saddr { 192.0.2.40 } ip daddr { 192.0.2.123 } udp dport { 123 } accept    # heure
    ip saddr { 203.0.113.128/30 } ip daddr { 203.0.113.128/30 } tcp dport { 7789 } accept    # cluster HA : réplication (réglé dans kstore)
    ip saddr { 203.0.113.128/30 } ip daddr { 203.0.113.128/30 } udp dport { 7795 } accept    # cluster HA : surveillance mutuelle (réglé dans kstore)
    ip saddr { 192.0.2.21, 192.0.2.22 } ip daddr { 192.0.2.25 } udp dport { 7796 } accept    # cluster actif / actif : témoin (réglé dans kstore)
  }
}
```

### Adresses d'exemple des zones

| Zone | Exemple |
|---|---|
| postes du vSphere Client | `198.51.100.0/24` |
| poste d'administration | `198.51.100.10` |
| vCenter Server | `192.0.2.10` |
| appliance du plugin | `192.0.2.40` |
| kstore, adresses de management | `192.0.2.21, 192.0.2.22` |
| kstore, adresse de stockage ou du cluster | `203.0.113.20` |
| kstore, réseau de réplication | `203.0.113.128/30` |
| ESXi, VMkernel de stockage | `203.0.113.31, 203.0.113.32` |
| ESXi, adresse de management | `192.0.2.31, 192.0.2.32` |
| BMC des serveurs physiques | `192.0.2.51, 192.0.2.52` |
| Internet (GitHub) | `internet` |
| serveurs DNS | `192.0.2.53` |
| serveurs NTP | `192.0.2.123` |
| témoin | `192.0.2.25` |
