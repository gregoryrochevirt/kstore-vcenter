# Installation — kstore vCenter Plugin

Le plugin est livré **uniquement sous forme d'appliance virtuelle** : `kstore-vcenter-<version>.ova`, publiée avec
son fichier `SHA256SUMS` sur la page des versions du projet.

## 1. Prérequis

| Élément | Exigence |
|---|---|
| vCenter Server | 8.0 U3 (manifeste de remote plugin 1.2.0) |
| Ressources de l'appliance | 2 vCPU, 4 Go de mémoire, 24 Go de disque (provisionnement fin possible) ; matériel virtuel vmx-19, démarrage EFI, type invité Debian 11 64 bits (hôte ESXi 7.0 U2 ou suivant) |
| Réseau | Une adresse IP joignable **par vCenter** (le vSphere Client charge le plugin par le proxy de vCenter) et par les systèmes kstore gérés |
| Flux | navigateur / vCenter → appliance : TCP 443 ; appliance → vCenter : TCP 443 ; appliance → kstore : TCP 443 ; appliance → ESXi : TCP 443 (envoi des disques lors d'un déploiement) ; appliance → `api.github.com`, `github.com`, `release-assets.githubusercontent.com` : TCP 443 (facultatif : dernière version de kstore et du plugin) ; serveurs physiques : appliance → BMC (iDRAC / iLO) : TCP 443 (Redfish) et BMC → appliance : TCP 443 (lecture de l'ISO en média virtuel) ; ESXi → kstore : NFS 3 (111, 2049, 20048 en TCP et UDP), iSCSI TCP 3260 ; DNS 53, NTP UDP 123. Détail, schémas et règles de pare-feu : [ports.md](ports.md) |
| Compte d'enregistrement | Compte vCenter avec le rôle **Administrateur**, ou un rôle avec les privilèges *Extension > Enregistrer une extension*, *Mettre à jour une extension* et *Annuler l'enregistrement d'une extension* (`Extension.Register`, `Extension.Update`, `Extension.Unregister`), attribué **à la racine du vCenter** avec **Propager vers les enfants** |

## 2. Contrôler et déployer l'OVA

```
sha256sum -c SHA256SUMS --ignore-missing
```

L'OVA est **signée** (depuis la 1.1.4) : elle contient un manifeste `kstore-vcenter-<version>.mf` (SHA-256 de chaque
fichier) et un fichier `kstore-vcenter-<version>.cert` qui porte la signature RSA / SHA-256 de ce manifeste et le
certificat de l'éditeur (format OVF, DMTF DSP0243 § 5.1, celui produit par `ovftool --privateKey`). À l'étape
**Vérifier les informations** de *Déployer un modèle OVF*, le vSphere Client 8.0.3 affiche
« Éditeur : kstore vCenter Plugin (Certificat incorrect) » (en anglais *Publisher: kstore vCenter Plugin (Invalid
certificate)*) et deux avertissements, « Le certificat est auto-signé. » et « Le certificat n'est pas approuvé. ». Le
certificat de signature est en effet **autosigné** : c'est attendu, **Ignorer** sur chaque avertissement puis
**Suivant** poursuit le déploiement. Empreinte SHA-256 du certificat de signature, à comparer avec celle du fichier
`.cert` :
`85:0C:C8:43:94:AD:56:F8:7F:FF:70:8D:EB:82:45:F3:9F:08:B1:44:BB:E3:E7:16:02:A8:EC:DB:2A:73:E4:A6`.

Contrôle hors vSphere, sur l'OVA extraite (`tar xf kstore-vcenter-<version>.ova`) :

```
v=<version>
openssl x509 -in kstore-vcenter-$v.cert -noout -subject -enddate -fingerprint -sha256
openssl x509 -in kstore-vcenter-$v.cert -pubkey -noout > editeur.pub
head -1 kstore-vcenter-$v.cert | sed 's/^.*= //' | python3 -c 'import sys; sys.stdout.buffer.write(bytes.fromhex(sys.stdin.read().strip()))' > signature.bin
openssl dgst -sha256 -verify editeur.pub -signature signature.bin kstore-vcenter-$v.mf     # Verified OK
sha256sum kstore-vcenter-$v.ovf kstore-vcenter-$v-disk1.vmdk                               # = lignes du .mf
```

Dans le vSphere Client : clic droit sur un cluster ou un hôte > **Déployer un modèle OVF** > fichier
`kstore-vcenter-<version>.ova`. À l'étape **Personnaliser le modèle**, renseigner :

| Propriété | Clé OVF | Remarque |
|---|---|---|
| Nom d'hôte | `kvcp.hostname` | FQDN conseillé ; figure dans le certificat |
| Adresse IPv4 / préfixe | `kvcp.ip` | ex. `10.0.10.20/24` ; vide = DHCP |
| Passerelle | `kvcp.gateway` | adresse statique uniquement |
| Serveurs DNS | `kvcp.dns` | séparés par des virgules |
| Domaine de recherche | `kvcp.domain` | |
| Serveurs NTP | `kvcp.ntp` | séparés par des virgules |
| Mot de passe du compte admin | `kvcp.admin_password` | 12 caractères minimum |
| vCenter | `kvcp.vcenter` | facultatif : nom DNS ou IP du vCenter, ex. `vcenter.exemple.local` ; `https://vcenter.exemple.local/`, `https://…/ui` et `:port` sont acceptés et ramenés au nom (ou à l'IP) et au port |
| Empreinte SHA-256 du certificat de vCenter | `kvcp.vcenter_thumbprint` | facultatif : fournie et identique, enregistrement automatique ; vide, confirmation sur la page d'administration (voir ci-dessous) |
| Compte vCenter | `kvcp.vcenter_user` | |
| Mot de passe du compte vCenter | `kvcp.vcenter_password` | voir la remarque ci-dessous |

Mettre la VM sous tension. Au premier démarrage, l'appliance applique le réseau, pose le mot de passe `admin`,
crée son certificat TLS (autosigné, au nom de son adresse et de son nom d'hôte), puis, si *vCenter*, *Compte
vCenter* et *Mot de passe du compte vCenter* sont renseignés, lit le certificat présenté par le vCenter :

| Empreinte `kvcp.vcenter_thumbprint` | Au premier démarrage | Sur la page d'administration |
|---|---|---|
| fournie et identique au certificat présenté | plugin enregistré | rien à faire |
| vide | enregistrement **en attente de confirmation** | dès la connexion : empreinte SHA-256 et certificat du vCenter (sujet, émetteur, validité, noms), « Faire confiance à ce certificat et enregistrer le plugin : **Oui** / **Non** » |
| fournie et différente | enregistrement **refusé**, mis en attente | même fenêtre, avec l'avertissement « l'empreinte fournie au déploiement ne correspond pas » |

**Oui** enregistre le plugin avec l'adresse, le compte et le mot de passe saisis au déploiement : **rien n'est à
ressaisir**. **Non** ne fait rien et garde ces valeurs (bandeau et bouton **Voir le certificat** dans l'onglet
**vCenter**). En attendant la confirmation, le mot de passe est conservé dans la base de l'appliance **chiffré**
(AES-256-GCM, clé locale de l'appliance), jamais écrit en clair ni dans un journal ; il est effacé dès que
l'enregistrement a réussi. Si le vCenter était injoignable au démarrage, ou si l'enregistrement a échoué (droits,
réseau), la même fenêtre affiche la raison ; **Relire le certificat** relit le certificat du vCenter.

> Les propriétés vApp restent lisibles par les administrateurs de la VM. Changer ensuite le mot de passe du compte
> utilisé, ou laisser ces propriétés vides et enregistrer depuis la page d'administration (étape 3).

Empreinte du certificat de vCenter, depuis un poste d'administration :

```
openssl s_client -connect <vcenter>:443 </dev/null 2>/dev/null | openssl x509 -noout -fingerprint -sha256
```

La console de la VM affiche l'adresse de la page d'administration.

## 3. Enregistrer le plugin dans vCenter

1. Ouvrir `https://<appliance>/` et se connecter avec le compte `admin`.
   Les sélecteurs de l'en-tête choisissent le thème (Automatique = thème du système, Clair, Sombre) et la langue
   (Français, English) ; le choix est gardé par le navigateur. Les liens **Ports et flux réseau** et **À propos**
   de la page de connexion s'ouvrent sans compte ; une fois connecté, ce sont les onglets **Ports** et **À propos**.
2. Onglet **vCenter** : saisir l'adresse du vCenter (nom DNS ou IP, ex. `vcenter.exemple.local` ; `https://…`,
   `https://…/ui` et `:port` acceptés), cliquer **Lire le certificat**, comparer l'empreinte affichée à celle relevée
   sur vCenter, cocher la case de confiance.
3. Saisir le compte d'enregistrement et son mot de passe (utilisés pour cette seule opération, jamais conservés),
   cliquer **Enregistrer**.
4. Recharger le vSphere Client (se déconnecter puis se reconnecter si besoin). L'entrée **kstore** apparaît dans le
   menu ☰ ; l'état du plugin est visible dans *Administration > Solutions > Plug-ins client*.

**Retirer** : même onglet, bouton **Retirer** ; le plugin disparaît du vSphere Client au rechargement.

Compte sans les droits nécessaires : vCenter répond *NoPermission* ; la page affiche le compte, le privilège refusé
par vCenter et la marche à suivre (rôle **Administrateur**, ou rôle avec `Extension.Register`, `Extension.Update` et
`Extension.Unregister`, attribué à la racine du vCenter — *Administration > Contrôle d'accès > Autorisations globales*
ou objet vCenter de l'inventaire, **Ajouter**, case **Propager vers les enfants**).

L'enregistrement déclare l'adresse et l'empreinte du certificat de l'appliance, et le certificat complet. Après un
changement d'adresse ou de certificat, enregistrer de nouveau.

## 4. Droits des utilisateurs

Chaque action du plugin s'exécute **dans la session vCenter de l'utilisateur** : il lui faut les privilèges vSphere
habituels de l'opération (configuration du stockage des hôtes, création de VM, configuration du cluster…) et l'un
des privilèges propres au plugin, à ajouter à un rôle (*Administration > Contrôle d'accès > Rôles*, groupe
*kstore vCenter Plugin*) :

| Privilège | Autorise |
|---|---|
| Gérer les systèmes kstore | ajouter, modifier, retirer un système kstore |
| Provisionner des datastores kstore | créer, agrandir, monter, supprimer un datastore, gérer ses snapshots et sa politique de snapshots, appliquer les bonnes pratiques |
| Déployer kstore | déployer un kstore ou un cluster HA |

La consultation (vues, cartes) ne demande que l'accès en lecture aux objets. Privilèges vSphere supplémentaires
de la 1.1.0 : récupération d'espace — *Banque de données > Configurer une banque de données* et *Hôte >
Configuration > Configuration du stockage* ; bonnes pratiques réseau — *Hôte > Configuration > Configuration du
stockage* et *Configuration réseau* ; réglages de l'historique de capacité — *Gérer les systèmes kstore*.

Les politiques de snapshots et les relevés de capacité sont exécutés par l'appliance elle-même avec le jeton
d'API du système kstore (chiffré au repos) : ils ne demandent aucune session vCenter.

## 5. Préparer un système kstore

Sur chaque système kstore (kstore 1.7.2 ou suivante ; à l'ajout, le plugin lit la version sur `/api/health` et
refuse un kstore plus ancien avec « kstore <version> trop ancien : le plugin exige kstore 1.7.2 ou suivante. Mettre
à jour kstore (page Mises à jour) puis réessayer. » ; un jeton refusé (401 / 403) et une API vSphere absente (404)
ont chacun leur message), dans son interface d'administration :
**Accès > Jetons d'API** > nouveau jeton de rôle **vsphere** (limité au stockage vSphere). Copier le jeton : il sert
à l'ajout dans le plugin. Les jetons sont propres à chaque nœud : pour un cluster HA, créer un jeton sur chacun des
deux nœuds.
Les systèmes déployés par l'assistant du plugin sont ajoutés automatiquement.

## 6. Mettre à jour l'appliance

Page d'administration, onglet **Mise à jour** :

- **Installer la dernière version** : l'appliance interroge la page des versions du projet, télécharge le fichier
  `kstore-vcenter-<version>.kvcp`, contrôle son empreinte avec le `SHA256SUMS` publié puis l'installe ;
- **Depuis un fichier** : déposer un fichier `.kvcp` et coller la ligne correspondante de `SHA256SUMS` (réseau sans accès Internet).

L'installation contrôle chaque fichier du paquet, conserve la version précédente, redémarre le service et revient
automatiquement à la version précédente si la nouvelle ne démarre pas. Les réglages, les systèmes et les jetons
sont conservés. Après une mise à jour qui change le manifeste, cliquer **Enregistrer** dans l'onglet **vCenter**.

## 7. Mot de passe admin oublié

Éteindre l'appliance, *Modifier les paramètres > Options vApp*, saisir une nouvelle valeur pour
**Mot de passe du compte admin**, redémarrer : la nouvelle valeur est appliquée au démarrage.

## 8. Sauvegarde

Les données de l'appliance (systèmes, jetons chiffrés, opérations, certificat) se trouvent sur son disque :
sauvegarder la VM (instantané de sauvegarde ou outil de sauvegarde de VM habituel).
