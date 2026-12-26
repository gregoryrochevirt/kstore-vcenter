# Utilisation — kstore vCenter Plugin

Le plugin s'utilise entièrement depuis le vSphere Client. Ses vues suivent la langue (français, anglais) et le
thème (clair, sombre) du vSphere Client. Chaque opération longue apparaît dans **kstore > Opérations** avec son
journal détaillé.

## 1. Vue globale kstore

Menu ☰ > **kstore**.

### Onglet Systèmes

- **Ajouter...** : adresse du kstore (adresse de management ; pour un cluster HA, les
  adresses de management des deux nœuds séparées par une virgule) et jeton d'API de rôle « vSphere (stockage) ». Les comptes et les jetons de kstore sont
  propres à chaque nœud : un cluster HA s'ajoute par les adresses de management de ses deux nœuds, avec un jeton créé
  sur chacun (séparés par une virgule, dans l'ordre des adresses). Exemple : adresse `192.0.2.11,192.0.2.12`, jeton
  `jeton-01a,jeton-01b` (jeton du nœud 01a d'abord). L'aide sous les champs **Adresse du kstore** et **Jeton d'API**
  le rappelle. Il faut autant de jetons que d'adresses (un pour une adresse, deux pour un cluster) : sinon l'ajout est
  refusé avec le nombre d'adresses et de jetons reçus et cet exemple. Ajouter un seul nœud d'un cluster est refusé
  (même exemple) : après une bascule, l'autre nœud refuserait le jeton. L'assistant affiche le certificat présenté par le kstore (sujet, noms,
  expiration, empreinte SHA-256) : vérifier l'empreinte avant de confirmer. Elle est épinglée : toute connexion
  ultérieure qui présente un autre certificat est refusée.
- Pour un **cluster HA**, les empreintes des deux nœuds sont enregistrées (le certificat est commun aux deux nœuds
  avec l'intégration vCenter de kstore). Enregistré par les adresses de ses nœuds, le cluster est piloté par le nœud
  actif (relu toutes les 30 s) ; si un nœud ne répond pas, l'appliance passe à l'autre.
- Chaque ligne indique l'état (connecté, injoignable, jeton refusé), la version, la capacité totale et libre, les
  alertes kstore et, pour un cluster, le rôle des nœuds et l'état de la réplication. Le détail d'une ligne liste
  les supports de stockage, les adresses et les alertes.
- **Actualiser**, **Changer le jeton...**, **Retirer** (le retrait ne touche ni le kstore ni les datastores).

### Onglet Datastores

Correspondance datastore vSphere ↔ volume kstore : nom, protocole, système, volume (`vs-<nom>`), taille, utilisation,
hôtes qui le montent, nombre de snapshots. Un clic sur un datastore ouvre sa vue **Surveiller > kstore**.

### Onglet Capacité

Historique relevé par l'appliance dans sa base locale : choix du système, de l'objet (système entier, support de
stockage, pool fin d'un groupe LVM, datastore) et de la période (24 heures à 12 mois). Le graphique trace l'espace
utilisé (surface) et la capacité (ligne pointillée) ; la légende donne les dernières valeurs et la variation sur la
période.

- **Relever maintenant** : relevé immédiat de tous les systèmes.
- **Intervalle (min)** : 5 à 1440 minutes entre deux relevés (15 par défaut).
- **Rétention (jours)** : 1 à 1825 jours (90 par défaut) ; les relevés plus anciens sont supprimés.

Un système injoignable n'a pas de point pour le relevé concerné. Retirer un système efface son historique.

### Onglet Opérations

Opérations du plugin (provisionnement, déploiement, bonnes pratiques) : initiateur, objet, heure de début et de fin,
état, progression ; **Détails...** affiche le journal. Pour un déploiement : **Accès administrateur...** (compte
kstore-admin du kstore déployé : QR code à scanner avec l'application d'authentification, secret TOTP en texte
dessous pour une saisie manuelle, URI otpauth ; même écran à la fin de l'assistant de déploiement) et **Finaliser l'ajout** (ajout au plugin d'un kstore déployé dont la
version ne connaissait pas encore le jeton « vSphere »).

## 2. Cluster et hôte

- **Résumé** : carte kstore (datastores kstore de l'objet, capacité, alertes des systèmes concernés).
- **Surveiller > kstore** : datastores kstore de l'objet, avec leurs actions ; hôtes et adresses VMkernel.
- **Configurer > Bonnes pratiques hôte kstore** : contrôle, hôte par hôte, des réglages recommandés pour NFS et
  iSCSI (valeur actuelle, valeur recommandée, source, redémarrage nécessaire ou non).
- **Actions > kstore** :
  - **Nouveau datastore kstore...** ;
  - **Déployer un kstore...** ;
  - **Déployer un cluster kstore...** (cluster vSphere uniquement) ;
  - **Appliquer les bonnes pratiques kstore...**.

## 3. Créer un datastore

**Actions > kstore > Nouveau datastore kstore...** sur un cluster (tous ses hôtes connectés hors maintenance) ou
sur un hôte.

1. **Type** : NFS ou VMFS (iSCSI).
2. **Système et support** : système kstore et support (groupe de volumes ou pool ZFS) avec leur espace libre ;
   provisionnement fin (obligatoire pour les snapshots kstore sur LVM : pool fin nécessaire).
3. **Nom et taille** : minuscules, chiffres et tirets, 28 caractères au plus ; le volume kstore s'appelle
   `vs-<nom>`.
4. **Hôtes** : hôtes concernés et leurs adresses VMkernel ; pour iSCSI, état de l'adaptateur iSCSI logiciel (activé
   au besoin).
5. **Prêt à terminer**.

NFS : volume et export créés sur kstore, accès limité aux adresses VMkernel des hôtes, export monté sur chaque hôte.
VMFS : volume et cible iSCSI créés sur kstore, initiateurs des hôtes autorisés, cible ajoutée sur chaque hôte,
réanalyse, LUN formaté en VMFS 6 sur un hôte puis visible par les autres. Un LUN que l'hôte présente comme
détaché (état « off », par exemple après la suppression d'un ancien datastore du même nom avec une version antérieure
à la 1.0.9) est rattaché automatiquement. En cas d'échec, les étapes déjà faites sont défaites.

## 4. Datastore

- **Résumé** : carte kstore (système, volume, taille, utilisation, snapshots).
- **Surveiller > kstore** : volume kstore (support, export NFS et clients autorisés, ou cible iSCSI, portails,
  identifiant du LUN et initiateurs), hôtes montés, VM ; **snapshots kstore** :
  - **Prendre un snapshot...** ;
  - **Restaurer...** : refusé tant qu'une VM du datastore est allumée ; confirmation par saisie du nom du
    datastore ; les accès du datastore sont retirés le temps de la restauration puis rendus, et les hôtes
    réanalysent le stockage. Sur un groupe LVM, la restauration fusionne le snapshot dans le volume
    (`lvconvert --merge`) : le snapshot restauré disparaît de la liste ;
  - **Supprimer**.
- **Politique de snapshots** (même vue) :
  - **Modifier...** : activée ou non ; fréquence (toutes les 1, 2, 3, 4, 6, 8 ou 12 heures, heures alignées sur
    minuit ; chaque jour ; chaque semaine, jour choisi) ; heure (pour la fréquence horaire, seule la minute compte) ;
    fuseau horaire (Europe/Paris par défaut) ; rétention de 1 à 512 snapshots ;
  - **Exécuter maintenant** : une exécution hors calendrier ;
  - **Supprimer la politique** : les snapshots déjà pris restent sur kstore.
  La politique est exécutée par l'appliance (vérification toutes les 30 s) avec le jeton du système kstore : un
  snapshot est pris, puis les plus anciens snapshots *pris par cette politique* au-delà de la rétention sont
  supprimés. Les snapshots pris à la main ou par kstore ne sont jamais supprimés. Après un arrêt de l'appliance, les
  échéances manquées ne sont pas rattrapées : la suivante est recalculée. **Historique des exécutions** : début,
  état, snapshot créé, snapshots supprimés par la rétention, erreur (200 dernières exécutions gardées). Supprimer le datastore par le plugin supprime aussi sa politique et son historique.
- **Récupération d'espace** (datastores VMFS) :
  - état : version du VMFS, récupération automatique activée ou non, méthode, granularité, espace utilisé côté
    kstore (pool fin), dernière récupération immédiate et espace rendu ;
  - **Modifier...** (VMFS 6) : récupération automatique activée (priorité basse) ou désactivée ; méthode vitesse
    fixe (100 à 2000 Mo/s) ou plage dynamique (minimum et maximum dans les mêmes bornes) ;
  - **Récupérer l'espace maintenant...** : UNMAP de tout l'espace libre du VMFS, lancé par un hôte connecté qui monte
    le datastore ; le journal de l'opération donne l'espace utilisé côté kstore avant et après, et l'espace rendu au
    pool fin.
- **Capacité kstore** : graphique de l'espace utilisé du volume kstore (relevés de l'appliance), période au choix.
- **Actions > kstore** :
  - **Agrandir le datastore kstore...** : volume kstore agrandi, puis NFS : capacité relue ; VMFS : LUN réanalysé
    et VMFS étendu ;
  - **Prendre un snapshot kstore...** ;
  - **Monter sur tous les hôtes du cluster...** : ajoute les hôtes manquants (clients NFS ou initiateurs iSCSI
    autorisés côté kstore, montage ou réanalyse côté hôte) ;
  - **Supprimer le datastore kstore...** : refusé tant qu'une VM ou un modèle s'y trouve ; confirmation par saisie
    du nom ; démontage ou suppression du VMFS, détachement du LUN, retrait de la cible, suppression du volume
    kstore, puis retrait de l'état « détaché » du LUN sur chaque hôte (rien ne reste dans la configuration ESXi).

## 5. Machine virtuelle

**Surveiller > kstore** d'une VM : un disque virtuel par ligne, avec sa taille, son datastore, le volume kstore qui
le porte, l'export NFS ou le LUN iSCSI, le système kstore et son nœud actif (cluster HA), le nombre de snapshots du
datastore. Le détail d'une ligne donne le fichier du disque, la cible iSCSI et les portails ou l'export NFS, l'état
de la haute disponibilité et la liste des snapshots du datastore. Un disque hors kstore est indiqué « hors kstore ».

## 6. Déployer un kstore

**Actions > kstore > Déployer un kstore...** sur un cluster ou un hôte.

1. **Source de l'OVA** : dernière version publique (GitHub, empreinte contrôlée avec le `SHA256SUMS` publié),
   fichier déjà déposé dans l'appliance, ou dépôt d'un fichier OVA.
2. **Emplacement** : nom de la VM, hôte, datastore ; vCPU, mémoire, taille du disque de données (disque fin ajouté
   à la VM ; le disque système de l'OVA est conservé).
3. **Réseau** : réseau et adresse de management (CIDR), réseau et adresse de stockage (facultatif), passerelle,
   DNS, domaines de recherche, NTP.
4. **Identité** : nom d'hôte (15 caractères au plus), mot de passe du compte administrateur `kstore-admin`, fuseau
   horaire, ajout automatique au plugin.
5. **Prêt à terminer**.

Le plugin importe l'OVA, ajoute le disque de données et les cartes réseau, écrit le fichier de configuration de
kstore dans la propriété `guestinfo.kstore.config` (secrets chiffrés par une phrase de passe à usage unique), démarre
la VM, attend kstore, efface le fichier de la VM, puis crée un jeton d'API « vSphere » et ajoute le système au
plugin. À la fin, l'assistant affiche l'accès administrateur : compte, mot de passe et **secret TOTP** à enregistrer
dans une application d'authentification (TOTP, SHA-1, 6 chiffres, 30 s). Il reste consultable par **Accès
administrateur...** dans la liste des opérations, y compris quand le déploiement a échoué après la création du
compte administrateur.

Si le kstore n'a pas pu être ajouté au plugin (version de kstore sans le rôle de jeton « vSphere », kstore
injoignable depuis l'appliance), la VM reste en place et l'opération l'indique dans son journal : **Finaliser
l'ajout** reprend l'ajout une fois la cause corrigée.

### Sur un serveur physique (BMC Dell iDRAC ou HPE iLO)

À la première page, **Cible : Serveur physique par sa BMC**. L'assistant installe alors kstore depuis l'**ISO** de
kstore (dernière version publique, fichier déposé dans l'appliance ou dépôt d'un fichier) montée en média virtuel
par l'API Redfish de la BMC, sans intervention sur la console.

1. **Cible et ISO**.
2. **Serveur (BMC)** : BMC déjà enregistrée, ou nouvelle BMC (adresse, port HTTPS, utilisateur, mot de passe).
   **Lire le certificat** affiche le sujet et l'empreinte SHA-256 du certificat de la BMC : comparez-la avec celle
   de l'interface de la BMC, cochez **Empreinte vérifiée** puis **Contrôler et enregistrer la BMC**. Le contrôle
   préalable affiche le modèle, le numéro de série, la BMC et son firmware, l'état d'alimentation, le lecteur CD
   virtuel et la licence (média virtuel : iDRAC Enterprise ou Datacenter, iLO Advanced ; une licence absente bloque
   l'assistant). Choisissez ensuite le **disque système** (kstore y est installé) et les **disques de données**
   (groupe LVM `vsphere` et pool fin) ; tous sont effacés. Un serveur allumé n'est installé que si la case
   **redémarrer le serveur** est cochée. **Adresse de l'appliance vue par les BMC** : adresse à laquelle la BMC
   télécharge l'ISO (par défaut l'adresse d'enregistrement du plugin).
3. **Réseau** : carte de management et carte de stockage choisies par leur **adresse MAC** (inventaire Redfish),
   adresses, passerelle, DNS, NTP.
4. **Identité**, puis **Prêt à terminer**.

Disques : le plugin propose le chemin `/dev/disk/by-id/wwn-0x…` que Linux donnera au disque, d'après l'identifiant
NAA publié par la BMC (disque en mode HBA / non-RAID, disque NVMe, volume RAID dont la BMC publie l'identifiant).
Il ne le propose pas pour un disque membre d'un volume RAID (Linux ne voit que le volume) ni pour un disque SATA
(le NAA publié par la BMC est l'adresse SAS du port du contrôleur) : saisissez alors le chemin by-id du volume ou du
disque (**Autre : chemin by-id saisi**, **Autres disques de données**).

Déroulé : contrôle préalable, copie de l'ISO dont l'emplacement de configuration reçoit le fichier de configuration
de kstore (cartes désignées par MAC, traduites en noms par l'installateur ; secrets chiffrés par une phrase de passe
à usage unique), ISO servie par l'appliance en HTTPS à une adresse à jeton aléatoire valable pendant l'opération,
**InsertMedia**, démarrage unique sur le CD virtuel (`BootSourceOverrideTarget = Cd`, `Once`), mise sous tension
(ou redémarrage forcé si coché), installation et premier démarrage (suivis jusqu'à la réponse HTTPS de kstore),
éjection du média, suppression de l'ISO personnalisée, puis jeton d'API « vSphere » et ajout au plugin comme pour
une VM. En cas d'échec avant la fin de l'installation, le média est éjecté, le démarrage unique annulé et l'ISO
supprimée ; le serveur n'est jamais éteint d'office.

Les identifiants des BMC sont chiffrés dans l'appliance (AES-256-GCM) et jamais renvoyés au navigateur ; l'empreinte
épinglée est exigée à chaque connexion.

## 7. Déployer un cluster kstore

**Actions > kstore > Déployer un cluster kstore...** sur un cluster vSphere.

1. **Source de l'OVA**.
2. **Cluster** : nom du cluster kstore, adresse du cluster (IP flottante sur le réseau de stockage, adresse que
   montent les hôtes ESXi), longueur du préfixe, nom de la règle DRS d'anti-affinité.
3. **Emplacement** : pour chaque nœud, nom de la VM, hôte, datastore ; ressources communes.
4. **Réseaux** : réseaux de management, de stockage et de réplication ; adresses de chaque nœud.
5. **Identité** : noms d'hôte des deux nœuds, mot de passe commun, fuseau horaire.
6. **Prêt à terminer**.

Le plugin importe les deux VM et crée d'abord la règle DRS d'anti-affinité (VM sur des hôtes différents) quand
les deux nœuds sont dans le même cluster vSphere. Le premier nœud crée le cluster (configuration HA du fichier
kstore), le second le rejoint avec le jeton d'appairage fourni par le premier ; le plugin attend que la réplication
soit à jour, crée sur le disque répliqué le groupe LVM `vsphere` avec un pool fin (90 % du disque, support des
datastores du cluster), puis crée un jeton d'API « vSphere » sur chaque nœud et ajoute le cluster au plugin par les adresses de management
des deux nœuds, avec leurs empreintes.

**Sur deux serveurs physiques** (cible **Serveurs physiques par leur BMC**) : même assistant, avec une page
**Serveurs (BMC)** par serveur (un disque de données répliqué par serveur) et les cartes de management, de stockage
et de réplication choisies par MAC. Le premier serveur est installé et crée le cluster, puis le second est installé
et le rejoint ; pas de règle DRS. La suite (réplication, groupe `vsphere`, ajout au plugin) est identique.

## 8. Bonnes pratiques hôte

**Actions > kstore > Appliquer les bonnes pratiques kstore...** : choix des réglages (NFS, iSCSI), aperçu hôte par
hôte, application. Les réglages qui exigent un redémarrage de l'hôte sont signalés ; le plugin ne redémarre jamais
un hôte.

| Réglage | Valeur | Protocole | Source |
|---|---|---|---|
| `Disk.PathEvalTime` | 30 | iSCSI | Broadcom KB 316417 |
| `NFS.MaxVolumes` | 256 (minimum) | NFS | VMware vSphere Configuration Maximums ; Dell PowerStore Host Configuration Guide |
| `Net.TcpipHeapSize` | 32 (minimum, redémarrage) | NFS | Broadcom KB 2239 ; Dell PowerStore Host Configuration Guide |
| `Net.TcpipHeapMax` | 512 (minimum, redémarrage) | NFS | Broadcom KB 2239 ; Dell PowerStore Host Configuration Guide |
| `NFS.HeartbeatFrequency` | 12 | NFS | Broadcom KB 2239 |
| `NFS.HeartbeatTimeout` | 5 | NFS | Broadcom KB 2239 |
| `NFS.HeartbeatMaxFailures` | 10 | NFS | Broadcom KB 2239 |
| Adaptateur iSCSI : `LoginTimeout` | 60 | iSCSI | [Best Practices for Running VMware vSphere on iSCSI](https://www.vmware.com/docs/best-practices-for-running-vmware-vsphere-on-iscsi) : réglage laissé au fournisseur du stockage. Valeur kstore : la bascule HA (adresse flottante reprise par le nœud survivant) dure environ 33 s, le délai doit la couvrir avec une marge ; même valeur que Dell PowerStore (Pure Storage : 30 s, trop court pour une bascule kstore) |
| Adaptateur iSCSI : `DelayedAck` | désactivé | iSCSI | [Best Practices for Running VMware vSphere on iSCSI](https://www.vmware.com/docs/best-practices-for-running-vmware-vsphere-on-iscsi) : réglage laissé au fournisseur ; recommandation kstore, comme Dell PowerStore et Pure Storage ; Broadcom KB 1002598 |

`LoginTimeout` à 60 s allonge aussi chaque tentative de connexion vers une cible iSCSI injoignable : retirer de
l'adaptateur les cibles statiques ou dynamiques qui ne répondent plus, sinon chaque réanalyse du stockage de l'hôte
attend jusqu'à 60 s par cible morte (mesuré : 6 min de réanalyse sur un hôte qui gardait 7 cibles éteintes).

### Réseau et chemins de stockage

Sous les réglages, la même vue **Configurer > Bonnes pratiques hôte kstore** analyse pour chaque hôte connecté :

| Contrôle | Recommandation | Application | Source |
|---|---|---|---|
| Liaison de ports iSCSI | Seulement si **plusieurs** VMkernel iSCSI et le portail kstore sont dans le **même sous-réseau, sans routage** ; chaque VMkernel lié a **une seule carte physique active**, les autres **inutilisées** (pas en attente) ; **jamais d'agrégation LACP** ; jamais le VMkernel de management. Cible routée (portail hors du sous-réseau des VMkernel) ou un seul VMkernel : pas de liaison, le plugin affiche la raison et refuse de l'appliquer | liaison des VMkernel cochés, refusée si une condition manque | [Broadcom KB 317719](https://knowledge.broadcom.com/external/article/317719) « Considerations for using software iSCSI port binding in ESXi » ; Broadcom KB 323116 ; [Best Practices for Running VMware vSphere on iSCSI](https://www.vmware.com/docs/best-practices-for-running-vmware-vsphere-on-iscsi) |
| MTU de bout en bout | 9000 seulement si **tout** le chemin le porte (VMkernel, vSwitch ou vDS, commutateurs physiques, interface kstore), sinon 1500 ; contrôle par `vmkping -I <vmk> -d -s <MTU − 28>` vers le portail kstore (8972 octets pour 9000, 3 paquets, sans fragmentation) | contrôle seul : le MTU n'est jamais modifié par le plugin | [Best Practices for Running VMware vSphere on iSCSI](https://www.vmware.com/docs/best-practices-for-running-vmware-vsphere-on-iscsi) |
| Réseau iSCSI dédié | VLAN ou segment propre au stockage ; le VMkernel iSCSI ne porte aucun autre service (management, vMotion, vSAN, réplication...) | contrôle seul (colonne **Réseau dédié**) | [Best Practices for Running VMware vSphere on iSCSI](https://www.vmware.com/docs/best-practices-for-running-vmware-vsphere-on-iscsi) |
| Politique de chemins | Round Robin (`VMW_PSP_RR`) avec IOPS=1 pour chaque LUN kstore présent | Round Robin, IOPS=1 par LUN | [Broadcom KB 323117](https://knowledge.broadcom.com/external/article/323117) « Adjusting Round Robin IOPS limit from default 1000 to 1 » ; Broadcom KB 445614 : IOPS=1 sur recommandation du fournisseur du stockage, faite ici par kstore pour ses LUN |
| Règle SATP des LUN kstore | Règle de réclamation **ciblée** sur le fabricant et le modèle des LUN kstore (`VMW_SATP_ALUA`, fabricant `LIO-ORG`, modèle `IBLOCK`, `VMW_PSP_RR`, option `iops=1`), jamais globale : les LUN kstore présentés ensuite sont réclamés directement en Round Robin, IOPS=1 | ajout de la règle (`esxcli storage nmp satp rule add`) ; vérification par `esxcli storage nmp device list` | Broadcom KB 323117 |

**Appliquer les bonnes pratiques réseau...** ouvre l'aperçu : les éléments non conformes sont cochés, rien n'est
modifié avant **APPLIQUER**. Lier un VMkernel réinitialise les sessions iSCSI de l'hôte : à faire hors charge. La règle
SATP ne s'applique qu'aux LUN réclamés après son ajout ; les LUN déjà présents sont réglés directement. Les commandes
esxcli (ping, IOPS, règle SATP) passent par vCenter, dans la session de l'utilisateur.

## 9. Droits

Voir [installation.md, section 4](installation.md#4-droits-des-utilisateurs). Une action refusée par vCenter est
affichée avec le privilège manquant.
