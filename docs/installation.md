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
| Compte d'enregistrement | Compte vCenter avec le privilège *Extension > Enregistrer une extension* (et *Mettre à jour*, *Annuler l'enregistrement*) |

## 2. Contrôler et déployer l'OVA

```
sha256sum -c SHA256SUMS --ignore-missing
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
| vCenter | `kvcp.vcenter` | facultatif : enregistrement au premier démarrage |
| Empreinte SHA-256 du certificat de vCenter | `kvcp.vcenter_thumbprint` | obligatoire pour l'enregistrement au premier démarrage |
| Compte vCenter | `kvcp.vcenter_user` | |
| Mot de passe du compte vCenter | `kvcp.vcenter_password` | voir la remarque ci-dessous |

Mettre la VM sous tension. Au premier démarrage, l'appliance applique le réseau, pose le mot de passe `admin`,
crée son certificat TLS (autosigné, au nom de son adresse et de son nom d'hôte) et, si les quatre propriétés
*vCenter* sont renseignées **et** que l'empreinte présentée par vCenter correspond, enregistre le plugin.

> Les propriétés vApp restent lisibles par les administrateurs de la VM. Préférer l'enregistrement depuis la page
> d'administration (étape 3), ou modifier ensuite le mot de passe du compte utilisé.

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
2. Onglet **vCenter** : saisir l'adresse du vCenter, cliquer **Lire le certificat**, comparer l'empreinte affichée
   à celle relevée sur vCenter, cocher la case de confiance.
3. Saisir le compte d'enregistrement et son mot de passe (utilisés pour cette seule opération, jamais conservés),
   cliquer **Enregistrer**.
4. Recharger le vSphere Client (se déconnecter puis se reconnecter si besoin). L'entrée **kstore** apparaît dans le
   menu ☰ ; l'état du plugin est visible dans *Administration > Solutions > Plug-ins client*.

**Retirer** : même onglet, bouton **Retirer** ; le plugin disparaît du vSphere Client au rechargement.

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

Sur chaque système kstore (kstore 1.7.2 ou suivante), dans son interface d'administration :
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
