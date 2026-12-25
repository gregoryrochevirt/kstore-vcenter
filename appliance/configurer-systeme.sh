#!/bin/sh
# Configuration du système de l'appliance, exécutée dans l'image par build-ova.sh (mmdebstrap --customize-hook).
# Usage : configurer-systeme.sh <version> <uuid de la racine>
set -e
V="$1"; ROOTUUID="$2"
# fichiers copiés depuis l'hôte de construction : propriétaire root, lisibles par tous (le service tourne sous kvcp)
chown -R root:root /opt/kstore-vcenter /usr/lib/kstore-vcenter /etc/nftables.conf /etc/systemd/system/kstore-vcenter*
chmod -R u=rwX,go=rX /opt/kstore-vcenter /usr/lib/kstore-vcenter
chmod 644 /etc/nftables.conf /etc/systemd/system/kstore-vcenter*
ln -sfn "/opt/kstore-vcenter/versions/$V" /opt/kstore-vcenter/courant
useradd --system --home-dir /var/lib/kstore-vcenter --shell /usr/sbin/nologin kvcp
chown -R kvcp:kvcp /var/lib/kstore-vcenter /etc/kstore-vcenter
chmod 750 /etc/kstore-vcenter /var/lib/kstore-vcenter
chmod 755 /usr/lib/kstore-vcenter/kstore-vcenter-maj
systemctl enable kstore-vcenter.service kstore-vcenter-premier.service kstore-vcenter-maj.path \
  systemd-networkd.service systemd-resolved.service nftables.service open-vm-tools.service
# copie du resolv.conf de la machine de construction gardée par le paquet systemd-resolved : retirée (rien de
# l'environnement de construction dans l'appliance)
rm -f /etc/.resolv.conf.systemd-resolved.bak
ln -sf /run/systemd/resolve/stub-resolv.conf /etc/resolv.conf
echo kstore-vcenter > /etc/hostname
printf '127.0.0.1 localhost\n127.0.1.1 kstore-vcenter\n' > /etc/hosts
printf 'UUID=%s / ext4 errors=remount-ro 0 1\n' "$ROOTUUID" > /etc/fstab
echo Europe/Paris > /etc/timezone
ln -sf /usr/share/zoneinfo/Europe/Paris /etc/localtime
passwd -l root
printf '[Match]\nName=en*\n\n[Network]\nDHCP=ipv4\n' > /etc/systemd/network/10-kvcp.network
# console : adresse d'administration affichée par agetty (\4 = adresse IPv4)
printf '\nkstore vCenter Plugin %s\nAdministration : https://\\4/\n\n' "$V" > /etc/issue
rm -f /var/lib/dbus/machine-id
: > /etc/machine-id
apt-get clean
rm -rf /var/lib/apt/lists/*
