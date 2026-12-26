# Journal des versions — kstore vCenter Plugin

## 1.1.5 — 2026-12-26

- **QR code de l'accès administrateur** : l'écran « Accès administrateur » (fin de l'assistant de déploiement et
  bouton **Accès administrateur...** de l'onglet Opérations) n'affichait que le secret TOTP et l'URI otpauth, sans QR
  code. Le serveur génère maintenant le QR code en SVG (`kvcp/qr.py`, champ `qr_svg` de
  `GET /api/deploiement/<id>/acces`), affiché sur un cadre blanc lisible en thème clair et sombre, avec le secret en
  texte dessous (groupes de 4 caractères) et l'URI ; textes en français et en anglais. Libellé de l'URI au format de
  kstore : `kstore (<nom de la VM>):kstore-admin`.
- Bibliothèque `qrcode` (BSD) du paquet Debian `python3-qrcode` copiée dans le paquet du serveur
  (`kvcp/_vendor/qrcode`, licence à côté) par `appliance/build-ova.sh` : une appliance mise à jour par le fichier
  `.kvcp` (qui n'installe pas de paquet Debian) affiche aussi le QR code. Contrôle à la construction (QR généré
  depuis le paquet assemblé).
- Fenêtre « Accès administrateur kstore » agrandie (640 × 680) pour le QR code.
- Tests : `tests/test_qr.py` (format de l'URI, secret refusé, SVG sans script). Captures sans vCenter :
  `tools/essais/capture_qr.py` (SDK du vSphere Client simulé, vrai code du serveur pour la réponse).

## 1.1.4 — 2026-12-25

- **Enregistrement préparé au déploiement de l'OVA, sans rien ressaisir** : l'adresse, le compte et le mot de passe
  vCenter saisis dans les propriétés de l'OVA (`kvcp.vcenter`, `kvcp.vcenter_user`, `kvcp.vcenter_password`) servent
  à l'enregistrement. Sans empreinte `kvcp.vcenter_thumbprint` (désormais facultative), le premier démarrage lit le
  certificat du vCenter et met l'enregistrement en attente ; dès la connexion à la page d'administration, une
  fenêtre affiche l'empreinte SHA-256 et le certificat du vCenter (sujet, émetteur, validité, noms) avec « Faire
  confiance à ce certificat et enregistrer le plugin : Oui / Non ». Oui : enregistrement direct ; Non : rien, valeurs
  conservées (bandeau et **Voir le certificat** dans l'onglet vCenter). Empreinte fournie et identique :
  enregistrement automatique ; fournie et différente : refus et même fenêtre, avec l'avertissement. Mot de passe
  conservé chiffré (AES-256-GCM) jusqu'à l'enregistrement, jamais en clair ni dans un journal.
- Correction : l'enregistrement automatique du premier démarrage (empreinte fournie) ne pouvait pas aboutir :
  l'appliance vérifiait son propre certificat par le réseau alors que son service web n'est lancé qu'après le
  premier démarrage. L'empreinte est maintenant prise dans le fichier du certificat.
- Adresse du vCenter (onglet vCenter et propriété `kvcp.vcenter`) : `https://hote`, `https://hote/`,
  `https://hote/ui` et `hote:443` acceptés, ramenés au nom DNS ou à l'IP et au port (validation stricte : nom DNS ou
  IP, port facultatif, rien d'autre) ; aide sous le champ : « Nom DNS ou IP du vCenter, ex. vcenter.exemple.local
  (https:// accepté) ».
- Compte vCenter sans les droits (`vim.fault.NoPermission`) : message clair avec le compte, le privilège refusé et
  la marche à suivre (rôle Administrateur, ou `Extension.Register`, `Extension.Update`, `Extension.Unregister`,
  à la racine du vCenter, propagés) au lieu de la trace pyVmomi brute ; erreurs de la page d'administration en
  français et en anglais.
- Ajout d'un système kstore : version lue sur `/api/health` avant l'API vSphere ; un kstore antérieur à 1.7.2 est
  refusé avec « kstore <version> trop ancien : le plugin exige kstore 1.7.2 ou suivante. Mettre à jour kstore (page
  Mises à jour) puis réessayer. » (auparavant : « kstore refuse le jeton ou n'a pas l'API vSphere (404 : Not
  Found) ») ; jeton refusé (401 / 403 : vérifier le jeton de rôle vsphere) et API absente (404) distingués, en
  français et en anglais.
- Formulaire **Ajouter un système kstore** : aide sous l'adresse (« Cluster HA : les adresses de management des deux
  nœuds, séparées par une virgule (ex. 192.0.2.11,192.0.2.12) ») et sous le jeton (« Cluster HA : un jeton par nœud,
  créé sur chaque nœud, séparés par une virgule et dans le même ordre que les adresses (ex. jeton-01a,jeton-01b) »),
  en français et en anglais. Nombre de jetons différent du nombre d'adresses, ou nœud de cluster HA ajouté seul :
  message avec le même exemple.
- **OVA signée** : manifeste `.mf` signé (RSA / SHA-256) et certificat de l'éditeur dans `kstore-vcenter-<v>.cert`
  (format OVF DSP0243, celui de `ovftool --privateKey`), placés après le descripteur dans l'archive. L'assistant
  *Déployer un modèle OVF* affiche « Éditeur : kstore vCenter Plugin (Certificat incorrect) » avec « Le certificat
  est auto-signé » et « Le certificat n'est pas approuvé » : attendu pour un certificat autosigné (Ignorer, puis
  Suivant). Clé hors dépôt, créée par `appliance/creer-cle-signature.sh`.
- Propriétés de l'OVA en français et en anglais (section `Strings` en-US du descripteur).

## 1.1.3 — 2026-12-25

- Interface en français : les textes internes des composants Clarity (libellés lus par les lecteurs d'écran,
  pagination et filtres des grilles, boutons d'affichage des mots de passe, fenêtres, assistants) étaient en anglais
  (« Show password », « Use left or right key to resize the column », « Select »…). Ils suivent maintenant la langue
  de l'interface, dans le vSphere Client comme sur la page d'administration de l'appliance.

## 1.1.2 — 2026-12-25

- **Page Ports** dans la page d'administration de l'appliance (onglet **Ports**, visible aussi sans connexion) :
  trois schémas (plugin et un kstore ; plugin et cluster HA kstore à deux nœuds avec témoin ; déploiement d'un kstore
  en VM par OVA et sur serveur physique par sa BMC), tableau des flux relevés dans le code (source, destination,
  port, TCP / UDP, sens, service, obligatoire ou optionnel, chiffrement, défaut et où le changer), flux internes d'un
  cluster HA kstore, pare-feu réel de l'appliance et règles de pare-feu prêtes à copier. Même contenu dans
  `docs/ports.md` et dans la page autonome `docs/ports.html` (thème Auto / Clair / Sombre, français / anglais, sans
  flash), produits par `tools/docs/schema-ports.py` avec contrôles automatiques des schémas (liens reliés, textes
  dans leurs boîtes, sans chevauchement, TCP et UDP distincts, adresses de documentation).
- **À propos** dans la page d'administration de l'appliance (aussi sans connexion) et dans la vue globale kstore du
  vSphere Client : nom et version du plugin, auteurs, licence AGPL-3.0-or-later, adresse du code source, avertissement
  sur l'IA.
- Manuel d'installation : domaine de téléchargement des versions GitHub corrigé
  (`release-assets.githubusercontent.com`) et flux ESXi → kstore, DNS et NTP ajoutés au tableau des prérequis.

## 1.1.1 — 2026-12-25

- Première version publiée (GitHub `gregoryrochevirt/kstore-vcenter` : OVA, fichier de mise à jour `.kvcp`,
  `SHA256SUMS`), sous licence AGPL-3.0-or-later.
- Exige **kstore 1.7.2** ou suivante pour les systèmes gérés (jeton de rôle `vsphere`, API `/api/v1/vsphere`) et pour
  l'installation sur serveurs physiques (ISO 1.7.2 ou suivante, avec l'emplacement de configuration). « Dernière
  version publique » de l'assistant de déploiement : OVA ou ISO de la dernière release de kstore.
- Exemples d'adresses neutres dans les assistants (ajout d'un système, adresses des nœuds) et dans les propriétés de
  déploiement de l'OVA.
- README en anglais (README.fr.md en français).
- Thème posé avant le premier affichage (`assets/theme-init.js`) : plus de flash clair à l'ouverture. Dans le vSphere
  Client, la vue reste masquée jusqu'à ce que le thème du client soit connu (3 s au plus). Page d'administration de
  l'appliance : thème du système suivi en direct, sélecteurs Automatique / Clair / Sombre et Français / English
  gardés dans le navigateur (`kvcp.theme`, `kvcp.lang`).
- OVA : image de démarrage GRUB réduite aux modules utiles (1,3 Mo au lieu de 11 Mo, sans traductions ni polices) :
  avec l'image complète construite par grub-efi-amd64-bin 2.12-9+deb13u4, l'appliance s'arrêtait sur l'invite
  `grub>` (« attempt to read or write outside of disk memdisk »).
- OVA : la copie du `resolv.conf` de la machine de construction, gardée par le paquet `systemd-resolved`
  (`/etc/.resolv.conf.systemd-resolved.bak`), est retirée du système de l'appliance.

## 1.1.0 — 2026-12-25 (non publiée)

- **Snapshots planifiés** : politique par datastore (toutes les N heures, chaque jour ou chaque semaine, fuseau
  horaire, rétention en nombre de snapshots), exécutée par l'appliance, modifiable dans **Surveiller > kstore** du
  datastore, avec **Exécuter maintenant** et l'historique des exécutions. Seuls les snapshots pris par la politique
  sont supprimés par la rétention.
- **Récupération d'espace** des datastores VMFS 6 : réglage de la récupération automatique (priorité, vitesse fixe
  ou plage dynamique) et **Récupérer l'espace maintenant** (UNMAP), avec l'espace rendu au pool fin de kstore.
- **Bonnes pratiques réseau** dans **Bonnes pratiques hôte kstore**, alignées sur Broadcom KB 317719 / 323117 et
  « Best Practices for Running VMware vSphere on iSCSI » : liaison de ports iSCSI seulement avec plusieurs VMkernel
  dans le sous-réseau non routé du portail, une carte active chacun, les autres inutilisées, jamais de LACP (sinon
  raison affichée et application refusée) ; contrôle du MTU de bout en bout (9000 seulement si tout le chemin le
  porte, vmkping -d -s 8972) et du réseau iSCSI dédié ; Round Robin et IOPS=1 pour les LUN kstore, règle SATP ciblée
  LIO-ORG / IBLOCK ; aperçu, puis application des seuls éléments confirmés.
- `LoginTimeout` de l'adaptateur iSCSI recommandé à 60 s (30 s avant) pour couvrir la bascule HA de kstore
  (environ 33 s) ; sources de chaque réglage dans le manuel.
- **Historique de capacité** dans la base de l'appliance (système, supports et pool fin, datastores), graphique dans
  la vue globale (onglet **Capacité**) et dans la vue du datastore ; intervalle et rétention réglables.
- **Onglet kstore des VM** : pour chaque disque, datastore, volume kstore, export ou LUN, système et nœud actif,
  snapshots du datastore.
- **Serveurs physiques** : « Déployer un kstore » et « Déployer un cluster kstore » installent kstore sur des
  serveurs Dell iDRAC 9 ou HPE iLO 5 / 6 par Redfish (média virtuel, démarrage unique sur le CD, mise sous
  tension, suivi, éjection, retour arrière) ; BMC enregistrées avec identifiants chiffrés et empreinte épinglée ;
  disques et cartes (MAC) choisis dans l'inventaire ; configuration écrite dans l'emplacement de configuration de
  l'ISO kstore (exige une ISO kstore qui en dispose).
- Dépôt de fichiers de l'appliance : ISO kstore acceptées en plus des OVA.
- Correction : la grille des réglages de **Bonnes pratiques hôte kstore** restait en chargement (colonnes projetées
  hors de la grille Clarity : erreur d'injection) ; défaut présent depuis la 1.0.8.
- La suppression d'un datastore par le plugin retire aussi sa politique de snapshots : un datastore recréé sous le
  même nom repart sans politique ni historique.
- Exige un kstore qui donne le MTU de ses adresses pour le contrôle MTU complet (`adresses[].mtu` de l'API vSphere de
  kstore) ; sans lui, le MTU de kstore est affiché « — » et le test vmkping reste fait.

## 1.0.9 — non publiée

- Suppression d'un datastore VMFS : l'état « détaché » du LUN est retiré de chaque hôte ; un LUN trouvé détaché à la
  création est rattaché (un datastore recréé sous le même nom échouait).

## 1.0.8 — non publiée

- Première version : appliance OVA, remote plugin du vSphere Client (vues, actions, FR/EN, thèmes clair et sombre),
  systèmes kstore et clusters HA, datastores NFS et VMFS iSCSI, snapshots, bonnes pratiques hôte, assistants de
  déploiement d'un kstore et d'un cluster HA.
