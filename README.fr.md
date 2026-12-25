# kstore vCenter Plugin

Plugin du vSphere Client pour [kstore](https://github.com/gregoryrochevirt/kstore) : gestion des systèmes kstore,
provisionnement des datastores NFS et VMFS (iSCSI), snapshots immédiats et planifiés, récupération d'espace,
historique de capacité, bonnes pratiques des hôtes ESXi (réglages, réseau, chemins), et déploiement de kstore (nœud
seul ou cluster HA à deux nœuds) directement depuis vCenter.

Le plugin est livré sous la forme d'une **appliance virtuelle (OVA)**. Elle sert le *remote plugin* du vSphere Client
(vSphere Client SDK 8.0) et s'enregistre dans vCenter.

## Fonctions

| Où, dans le vSphere Client | Quoi |
|---|---|
| Menu ☰ > **kstore** (vue globale) | Systèmes kstore (ajout par adresse + jeton API, empreinte du certificat épinglée), état, capacité, alertes ; correspondance datastores ↔ volumes kstore ; opérations en cours et terminées ; historique de capacité (graphique, intervalle et rétention réglables) ; à propos du plugin |
| Cluster / hôte > **Résumé** | Carte kstore : datastores kstore de l'objet, capacité, alertes |
| Cluster / hôte > **Surveiller > kstore** | Datastores kstore, systèmes, hôtes et leur conformité |
| Cluster / hôte > **Configurer > Bonnes pratiques hôte kstore** | Contrôle des réglages NFS / iSCSI recommandés ; réseau et chemins : liaison de ports iSCSI, MTU de bout en bout (avec vmkping sans fragmentation), réseau dédié, Round Robin / IOPS=1 et règle SATP des LUN kstore |
| Cluster / hôte > **Actions > kstore** | Nouveau datastore kstore (NFS ou VMFS sur iSCSI) ; Déployer un kstore ; Déployer un cluster kstore (cluster) ; Appliquer les bonnes pratiques |
| Datastore > **Résumé / Surveiller > kstore** | Volume kstore du datastore, snapshots (prendre, restaurer, supprimer) ; politique de snapshots planifiés et historique de ses exécutions ; récupération d'espace (VMFS 6) ; graphique de capacité |
| VM > **Surveiller > kstore** | Pour chaque disque : datastore, volume kstore, export NFS ou LUN iSCSI, système et nœud actif, snapshots du datastore |
| Datastore > **Actions > kstore** | Agrandir ; Prendre un snapshot ; Monter sur tous les hôtes du cluster ; Supprimer |

- **NFS** : export kstore limité aux adresses VMkernel des hôtes, montage NFS 3 sur chaque hôte du cluster.
- **VMFS sur iSCSI** : LUN kstore, adaptateur iSCSI logiciel activé si besoin, cibles dynamiques, rescan, VMFS 6
  créé sur un hôte puis visible sur les autres.
- **Suppression** refusée tant qu'une VM ou un modèle se trouve sur le datastore ; restauration d'un snapshot
  refusée tant qu'une VM y est allumée ; confirmation par saisie du nom.
- **Déploiement** : OVA kstore de la dernière version publique (GitHub) ou fichier fourni, configuration complète
  (réseau, compte, stockage, HA) passée par le fichier de configuration de kstore (`guestinfo.kstore.config`),
  disques de données ajoutés, règle DRS d'anti-affinité pour séparer les deux nœuds d'un cluster HA, ajout
  automatique du système au plugin.
- **Serveurs physiques** : le même assistant installe kstore (nœud seul ou cluster HA) sur des serveurs Dell
  (iDRAC 9) ou HPE (iLO 5 / 6) par leur BMC Redfish : contrôle préalable (modèle, alimentation, lecteur CD
  virtuel, licence du média virtuel), choix du disque système, des disques de données et des cartes réseau (MAC)
  dans l'inventaire, ISO kstore avec le fichier de configuration montée en média virtuel, démarrage unique sur le
  CD, suivi, éjection et retour arrière ; identifiants des BMC chiffrés, empreinte de leur certificat épinglée.
- **Cluster HA kstore** : piloté par les adresses de management de ses deux nœuds (un jeton d'API par nœud), le
  nœud actif étant choisi à chaque opération ; les datastores sont montés par l'adresse du cluster et restent
  accessibles pendant une bascule. Le déploiement d'un cluster crée sur le disque répliqué le groupe LVM `vsphere`
  qui porte les datastores.
- **Snapshots planifiés** : une politique par datastore (toutes les N heures, chaque jour ou chaque semaine, à
  l'heure choisie dans le fuseau choisi ; rétention en nombre de snapshots), exécutée par l'appliance avec le jeton
  du système kstore ; seuls les snapshots pris par la politique sont soumis à la rétention ; chaque exécution est
  historisée.
- **Récupération d'espace** (VMFS 6) : priorité et méthode (vitesse fixe ou plage dynamique) de la récupération
  automatique, récupération immédiate (UNMAP) avec l'espace rendu au pool fin de kstore.
- **Historique de capacité** : relevé périodique par l'appliance (système, supports et pool fin, datastores) dans sa
  base locale.
- **Bonnes pratiques réseau** (Broadcom KB 317719 / 323117) : aperçu par hôte, puis application des seuls éléments
  cochés (liaison de ports seulement si plusieurs VMkernel dans le sous-réseau non routé du portail, une carte
  active chacun ; Round Robin et IOPS=1 des LUN kstore, règle SATP ciblée) ; MTU et réseau dédié contrôlés, jamais
  modifiés.
- **Interface** en français et en anglais (langue du vSphere Client), thèmes clair et sombre suivis en direct,
  composants Clarity de la version du vSphere Client. Page d'administration de l'appliance : thème du système par
  défaut, suivi en direct, sélecteurs Automatique / Clair / Sombre et Français / English gardés dans le navigateur ;
  thème posé avant le premier affichage (aucun flash).

## Compatibilité

| Élément | Version |
|---|---|
| vCenter Server | 8.0 U3 (testé : 8.0.3) ; manifeste de plugin 1.2.0 |
| ESXi | gérés par ce vCenter (testé : 8.0.3) |
| kstore | 1.7.2 ou suivante (jeton de rôle `vsphere`, API `/api/v1/vsphere`) ; le déploiement accepte aussi les OVA 1.7.0 et 1.7.1, à mettre à jour avant « Finaliser l'ajout » |
| Serveurs physiques | BMC Redfish avec média virtuel par URL : Dell iDRAC 9 (licence Enterprise ou Datacenter ; iDRAC 8 2.75 accepté mais non garanti : l'ISO est servie en HTTPS, que certains firmwares iDRAC 8 ne démarrent pas), HPE iLO 5 et iLO 6 (licence Advanced) ; ISO kstore 1.7.2 ou suivante (emplacement de configuration ; les ISO 1.7.1 et antérieures sont refusées) |

## Installation

Résumé — détail dans [docs/installation.md](docs/installation.md) :

1. Déployer `kstore-vcenter-<version>.ova` (vSphere Client > *Déployer un modèle OVF* ; OVA signée, certificat
   d'éditeur autosigné affiché « non approuvé », c'est attendu), renseigner le réseau, le mot de passe `admin` et, au
   choix, l'adresse du vCenter et un compte d'enregistrement (rôle Administrateur à la racine du vCenter, ou les
   privilèges `Extension.Register`, `Extension.Update`, `Extension.Unregister`).
2. Ouvrir `https://<appliance>/`, se connecter en `admin`. Avec le vCenter et le compte saisis au déploiement : la
   page affiche aussitôt le certificat du vCenter, « Faire confiance à ce certificat et enregistrer le plugin :
   Oui / Non » — Oui enregistre sans rien ressaisir (avec l'empreinte fournie au déploiement et identique,
   l'enregistrement est déjà fait). Sinon, onglet **vCenter** : lire le certificat du vCenter, vérifier l'empreinte,
   enregistrer.
3. Recharger le vSphere Client : menu ☰ > **kstore**.

Mise à jour : page d'administration, onglet **Mise à jour** (dernière version publiée, ou fichier `.kvcp`).

## Utilisation

Voir [docs/utilisation.md](docs/utilisation.md).

## Ports et flux réseau

Schémas de déploiement, tableau des flux (port, TCP / UDP, sens, chiffrement, défaut), pare-feu de l'appliance et
règles à ouvrir : [docs/ports.md](docs/ports.md), page autonome [docs/ports.html](docs/ports.html) (thème clair /
sombre, français / anglais), et onglet **Ports** de la page d'administration de l'appliance (visible aussi sans
connexion).

## Sécurité

- Authentification par la session de l'utilisateur du vSphere Client (*clone ticket*) : chaque action est exécutée
  dans vCenter **avec les droits de cet utilisateur** ; trois privilèges propres au plugin (groupe *kstore vCenter
  Plugin*) contrôlent l'ajout de systèmes, le provisionnement et le déploiement.
- Jetons d'API kstore, secrets de déploiement et mot de passe vCenter saisi au déploiement de l'OVA (le temps de la
  confirmation) chiffrés au repos (AES-256-GCM, clé locale 0600).
- OVA signée : manifeste SHA-256 signé (RSA / SHA-256) et certificat de l'éditeur dans le fichier `.cert` ; clé de
  signature hors dépôt (`appliance/creer-cle-signature.sh`).
- TLS vers kstore, vers vCenter et vers les BMC vérifié par empreinte SHA-256 épinglée à l'ajout ; identifiants des
  BMC chiffrés comme les jetons. L'ISO d'un serveur physique est servie à une adresse à jeton aléatoire (256 bits)
  révoquée à la fin de l'opération.
- Appliance : service web sans privilège (compte `kvcp`), pare-feu limité au port 443 (TCP), aucun serveur SSH, compte
  root verrouillé. Flux détaillés : [docs/ports.md](docs/ports.md).

## Construction

```
appliance/creer-cle-signature.sh     # une fois : clé de signature des OVA, ~/.local/share/kstore-vcenter-signing/
appliance/build-ova.sh <version>     # → dist/kstore-vcenter-<version>.ova (signée), .kvcp, SHA256SUMS
```

Sans droits root (mmdebstrap en mode *unshare*). Paquets nécessaires : `mmdebstrap uidmap e2fsprogs fdisk mtools
grub-efi-amd64-bin qemu-utils`, Node.js 20. Tests : `python3 -m pytest tests`.

## Auteurs

Gregory Roche et Claude Code. Page **À propos** dans la page d'administration de l'appliance et dans la vue globale
kstore du vSphere Client.

> L'intelligence artificielle est formidable, ne lui faites pas confiance.
>
> kstore-vcenter a été écrit avec l'aide d'une IA : malgré tous ses talents, elle se trompe parfois, exactement comme
> les humains. Vérifiez vos sauvegardes 😊

## Licence

AGPL-3.0-or-later — voir [LICENSE](LICENSE). Code source : https://github.com/gregoryrochevirt/kstore-vcenter
