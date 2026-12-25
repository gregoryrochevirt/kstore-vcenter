#!/usr/bin/env bash
# Crée la clé et le certificat de signature de l'OVA (manifeste signé, fichier .cert, voir build-ova.sh).
#
# Certificat autosigné « kstore vCenter Plugin » (RSA 3072, SHA-256, usage signature de code, 10 ans). Le vSphere
# Client l'affiche à l'étape « Vérifier les détails » de « Déployer un modèle OVF » comme éditeur avec la mention
# « certificat non approuvé » : c'est attendu, il n'est signé par aucune autorité connue de vCenter. Un certificat de
# signature de code délivré par une autorité publique (même dossier, mêmes noms de fichiers) supprime cette mention.
#
# Usage : appliance/creer-cle-signature.sh [dossier]   (défaut : ~/.local/share/kstore-vcenter-signing, hors dépôt)
# Fichiers : signature.key (0600, jamais committée ni publiée), signature.crt. Refuse d'écraser une clé existante.
set -euo pipefail
D="${1:-${KVCP_SIGNATURE:-$HOME/.local/share/kstore-vcenter-signing}}"
RACINE="$(cd "$(dirname "$0")/.." && pwd)"
case "$(realpath -m "$D")/" in "$RACINE"/*) echo "refus : la clé ne doit pas être dans le dépôt ($D)" >&2; exit 2;; esac
[ -e "$D/signature.key" ] && { echo "$D/signature.key existe déjà : rien n'est écrasé" >&2; exit 1; }
umask 077
mkdir -p "$D"
chmod 700 "$D"
openssl req -x509 -newkey rsa:3072 -sha256 -nodes -days 3650 \
  -keyout "$D/signature.key" -out "$D/signature.crt" \
  -subj "/CN=kstore vCenter Plugin/O=kstore/OU=Signature des OVA" \
  -addext "keyUsage=critical,digitalSignature" -addext "extendedKeyUsage=codeSigning" \
  -addext "basicConstraints=critical,CA:FALSE"
chmod 600 "$D/signature.key"
chmod 644 "$D/signature.crt"
openssl x509 -in "$D/signature.crt" -noout -subject -issuer -enddate -fingerprint -sha256
