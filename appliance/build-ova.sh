#!/usr/bin/env bash
# Construit l'OVA de l'appliance « kstore vCenter Plugin » (seul livrable) et le fichier de mise à jour .kvcp.
#
# Système : Debian 13 « trixie » par mmdebstrap en mode unshare (sans root), noyau linux-image-amd64, open-vm-tools,
# Python 3 et les paquets Debian du serveur (fastapi, uvicorn, pyvmomi, cryptography, yaml), nftables,
# systemd-networkd. Disque GPT : ESP (GRUB EFI autonome) + racine ext4 remplie par « mke2fs -d <archive> » ; image
# convertie en VMDK streamOptimized ; OVF avec propriétés de déploiement (ProductSection, transport guestInfo).
#
# Usage : appliance/build-ova.sh <version>        (ex. 1.0.0) → dist/kstore-vcenter-<v>.ova, .kvcp, SHA256SUMS
#         KVCP_SEUL=1 appliance/build-ova.sh <v>   → fichier de mise à jour .kvcp seul
# OVA signée si la clé de signature existe (voir plus bas, appliance/creer-cle-signature.sh).
# Paquets hôtes : mmdebstrap uidmap e2fsprogs (libarchive) fdisk mtools grub-efi-amd64-bin qemu-utils, Node.js 20
set -euo pipefail
umask 022
export PATH="$PATH:/usr/sbin:/sbin"          # sfdisk, mke2fs (hors PATH des comptes non root)
V="${1:?version attendue (ex. 1.0.0)}"
[[ "$V" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "version x.y.z attendue" >&2; exit 2; }
ICI="$(cd "$(dirname "$0")" && pwd)"
RACINE="$(cd "$ICI/.." && pwd)"
DIST="$RACINE/dist"
# mmdebstrap --mode=unshare : le répertoire de travail doit être traversable par les identifiants délégués
W="${KVCP_BUILD_DIR:-/var/tmp/kvcp-build}/$V"
DISQUE_GIO=24
ESP_MIO=128
mkdir -p "$DIST" "$W"
chmod 755 "$(dirname "$W")" "$W"
rm -rf "$W/stage" "$W"/*.img "$W"/*.vmdk "$W"/ova
mkdir -p "$W/stage" "$W/ova"

echo "== interface (Angular / Clarity)"
( cd "$RACINE/ui" && npx ng build >/dev/null )
python3 "$RACINE/tools/i18n_extraire.py" >/dev/null

echo "== paquet du serveur"
cp -r "$RACINE/server/kvcp" "$W/stage/kvcp"
# QR code de l'accès administrateur (1.1.5) : bibliothèque « qrcode » (BSD, pure Python) du paquet Debian
# python3-qrcode copiée dans le paquet du serveur (kvcp/_vendor), pour qu'une appliance mise à jour par .kvcp l'ait
# aussi (le .kvcp n'installe pas de paquet Debian) ; licence copiée à côté.
rm -rf "$W/qrcode-deb" && mkdir -p "$W/qrcode-deb" "$W/stage/kvcp/_vendor"
( cd "$W/qrcode-deb" && apt-get download python3-qrcode >/dev/null && dpkg-deb -x python3-qrcode_*.deb x )
cp -r "$W/qrcode-deb/x/usr/lib/python3/dist-packages/qrcode" "$W/stage/kvcp/_vendor/qrcode"
cp "$W/qrcode-deb/x/usr/share/doc/python3-qrcode/copyright" "$W/stage/kvcp/_vendor/qrcode.LICENSE"
rm -rf "$W/stage/kvcp/_vendor/qrcode/tests" "$W/stage/kvcp/_vendor/qrcode/console_scripts.py"
python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); from kvcp import qr; \
  assert qr.svg(qr.otpauth("A" * 32, "kstore-admin")).startswith("<svg")' "$W/stage"
find "$W/stage" -name __pycache__ -prune -exec rm -rf {} +
chmod -R u=rwX,go=rX "$W/stage"
echo "$V" > "$W/stage/kvcp/VERSION"
( cd "$W/stage" && find kvcp -type f | sort | xargs sha256sum > SHA256SUMS )
KVCP="kstore-vcenter-$V.kvcp"
tar -C "$W/stage" --owner=0 --group=0 --sort=name -czf "$DIST/$KVCP" SHA256SUMS kvcp
chmod 644 "$DIST/$KVCP"
if [ "${KVCP_SEUL:-0}" = 1 ]; then          # fichier de mise à jour seul (sans OVA)
  ( cd "$DIST" && sha256sum "$KVCP" )
  exit 0
fi

echo "== système (mmdebstrap)"
ROOTUUID="$(cat /proc/sys/kernel/random/uuid)"
PAQUETS=linux-image-amd64,systemd-sysv,systemd-resolved,udev,dbus,open-vm-tools,python3-fastapi,python3-uvicorn,\
python3-pyvmomi,python3-cryptography,python3-yaml,ca-certificates,nftables,iproute2,iputils-ping,less,nano,\
e2fsprogs,initramfs-tools,zstd,passwd,systemd-timesyncd,sqlite3
TMPDIR="$W" mmdebstrap --mode=unshare --variant=apt --components=main --include="$PAQUETS" \
  --customize-hook="mkdir -p \"\$1/opt/kstore-vcenter/versions/$V\" \"\$1/usr/lib/kstore-vcenter\" \"\$1/etc/kstore-vcenter\" \"\$1/var/lib/kstore-vcenter\"" \
  --customize-hook="copy-in $W/stage/kvcp /opt/kstore-vcenter/versions/$V" \
  --customize-hook="copy-in $ICI/kstore-vcenter-maj /usr/lib/kstore-vcenter" \
  --customize-hook="copy-in $ICI/systemd/kstore-vcenter.service $ICI/systemd/kstore-vcenter-premier.service $ICI/systemd/kstore-vcenter-maj.path $ICI/systemd/kstore-vcenter-maj.service /etc/systemd/system" \
  --customize-hook="copy-in $ICI/nftables.conf /etc" \
  --customize-hook="copy-in $ICI/configurer-systeme.sh /tmp" \
  --customize-hook="chroot \"\$1\" sh /tmp/configurer-systeme.sh $V $ROOTUUID" \
  --customize-hook='rm -f "$1/tmp/configurer-systeme.sh"' \
  trixie "$W/rootfs.tar" http://deb.debian.org/debian

echo "== disque"
TOTAL=$((DISQUE_GIO * 1024))
ROOT_MIO=$((TOTAL - ESP_MIO - 2))
truncate -s 0 "$W/disque.img"; truncate -s "${TOTAL}M" "$W/disque.img"
sfdisk -q "$W/disque.img" <<SF
label: gpt
start=1MiB, size=${ESP_MIO}MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name=ESP
start=$((ESP_MIO + 1))MiB, size=${ROOT_MIO}MiB, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name=racine
SF
cat > "$W/grub.cfg" <<GC
set timeout=2
search --no-floppy --fs-uuid --set=root $ROOTUUID
menuentry "kstore vCenter Plugin $V" {
  linux /vmlinuz root=UUID=$ROOTUUID ro quiet
  initrd /initrd.img
}
GC
# image GRUB réduite aux modules utiles, sans traductions, polices ni thèmes : avec tout le contenu par défaut
# (grub-efi-amd64-bin 2.12-9+deb13u4), le micrologiciel EFI de VMware lisait le memdisk de travers (« attempt to read
# or write outside of disk memdisk ») et l'appliance s'arrêtait sur l'invite grub>.
MODS="part_gpt ext2 fat search search_fs_uuid linux normal configfile echo test gzio efi_gop all_video"
grub-mkstandalone -O x86_64-efi -o "$W/BOOTX64.EFI" --modules="$MODS" --install-modules="$MODS" \
  --locales= --fonts= --themes= "boot/grub/grub.cfg=$W/grub.cfg"
ls -l "$W/BOOTX64.EFI"
truncate -s "${ESP_MIO}M" "$W/esp.img"
mformat -i "$W/esp.img" -F -v ESP ::
mmd -i "$W/esp.img" ::/EFI ::/EFI/BOOT
mcopy -i "$W/esp.img" "$W/BOOTX64.EFI" ::/EFI/BOOT/BOOTX64.EFI
mke2fs -q -t ext4 -L kvcp-racine -U "$ROOTUUID" -d "$W/rootfs.tar" "$W/racine.img" "${ROOT_MIO}M"
dd if="$W/esp.img" of="$W/disque.img" bs=1M seek=1 conv=notrunc,sparse status=none
dd if="$W/racine.img" of="$W/disque.img" bs=1M seek=$((ESP_MIO + 1)) conv=notrunc,sparse status=none
VMDK="kstore-vcenter-$V-disk1.vmdk"
qemu-img convert -O vmdk -o subformat=streamOptimized "$W/disque.img" "$W/ova/$VMDK"

echo "== OVF / OVA"
python3 "$ICI/ovf.py" --version "$V" --vmdk "$W/ova/$VMDK" --capacite $((TOTAL * 1024 * 1024)) \
  --sortie "$W/ova/kstore-vcenter-$V.ovf"
( cd "$W/ova" && for f in "kstore-vcenter-$V.ovf" "$VMDK"; do
    echo "SHA256($f)= $(sha256sum "$f" | cut -d' ' -f1)"; done > "kstore-vcenter-$V.mf" )
# Signature du paquet OVF (DMTF DSP0243 § 5.1 : manifeste signé, fichier .cert = ligne
# « SHA256(<nom>.mf)= <signature hex> » puis le certificat X.509 en PEM ; même format que « ovftool --privateKey »).
# Clé et certificat hors dépôt : $KVCP_SIGNATURE (défaut ~/.local/share/kstore-vcenter-signing/), créés par
# appliance/creer-cle-signature.sh. Sans eux : OVA non signée (avertissement), sauf KVCP_SIGNATURE_EXIGEE=1 (arrêt).
SIG="${KVCP_SIGNATURE:-$HOME/.local/share/kstore-vcenter-signing}"
FICHIERS=("kstore-vcenter-$V.ovf" "kstore-vcenter-$V.mf")
if [ -r "$SIG/signature.key" ] && [ -r "$SIG/signature.crt" ]; then
  MF="kstore-vcenter-$V.mf"
  SIGNE="$(openssl dgst -sha256 -sign "$SIG/signature.key" "$W/ova/$MF" | od -An -v -tx1 | tr -d ' \n')"
  { echo "SHA256($MF)= $SIGNE"; openssl x509 -in "$SIG/signature.crt" -outform PEM; } > "$W/ova/kstore-vcenter-$V.cert"
  # contrôle : signature vérifiée avec la clé publique du certificat inclus
  openssl x509 -in "$W/ova/kstore-vcenter-$V.cert" -pubkey -noout > "$W/sig.pub"
  python3 -c 'import sys; sys.stdout.buffer.write(bytes.fromhex(open(sys.argv[1]).readline().split("= ")[1].strip()))' \
    "$W/ova/kstore-vcenter-$V.cert" > "$W/sig.bin"
  openssl dgst -sha256 -verify "$W/sig.pub" -signature "$W/sig.bin" "$W/ova/$MF"
  rm -f "$W/sig.pub" "$W/sig.bin"
  openssl x509 -in "$SIG/signature.crt" -noout -subject -issuer -enddate -fingerprint -sha256
  FICHIERS+=("kstore-vcenter-$V.cert")
elif [ "${KVCP_SIGNATURE_EXIGEE:-0}" = 1 ]; then
  echo "clé de signature absente ($SIG/signature.key, signature.crt)" >&2; exit 3
else
  echo "AVERTISSEMENT : clé de signature absente ($SIG) : OVA non signée" >&2
fi
OVA="kstore-vcenter-$V.ova"
# ordre DSP0243 : descripteur, manifeste, certificat, puis les fichiers dans l'ordre de References
tar -C "$W/ova" --owner=0 --group=0 --format=ustar -cf "$DIST/$OVA" "${FICHIERS[@]}" "$VMDK"
( cd "$DIST" && sha256sum "$OVA" "$KVCP" > SHA256SUMS )
chmod 644 "$DIST/$OVA" "$DIST/$KVCP" "$DIST/SHA256SUMS"
rm -f "$W/disque.img" "$W/racine.img" "$W/esp.img"
ls -l "$DIST/$OVA" "$DIST/$KVCP"
cat "$DIST/SHA256SUMS"
