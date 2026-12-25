# kstore vCenter Plugin

vSphere Client plugin for [kstore](https://github.com/gregoryrochevirt/kstore): management of kstore systems,
provisioning of NFS and VMFS (iSCSI) datastores, immediate and scheduled snapshots, space reclamation, capacity
history, ESXi host best practices (settings, network, paths), and deployment of kstore (single node or two-node HA
cluster) straight from vCenter, as virtual machines or on physical servers through their BMC.

The plugin ships as a **virtual appliance (OVA)**. The appliance serves the vSphere Client *remote plugin*
(vSphere Client SDK 8.0) and registers itself in vCenter.

French version: [README.fr.md](README.fr.md). Detailed manuals (French): [installation](docs/installation.md),
[usage](docs/utilisation.md). Ports and network flows: [docs/ports.html](docs/ports.html) (English / French).

## Features

| Where, in the vSphere Client | What |
|---|---|
| Menu ☰ > **kstore** (global view) | kstore systems (added by address + API token, certificate fingerprint pinned), state, capacity, alerts; datastore ↔ kstore volume mapping; running and finished operations; capacity history (chart, adjustable interval and retention); about the plugin |
| Cluster / host > **Summary** | kstore card: kstore datastores of the object, capacity, alerts |
| Cluster / host > **Monitor > kstore** | kstore datastores, systems, hosts and their compliance |
| Cluster / host > **Configure > kstore host best practices** | Check of the recommended NFS / iSCSI settings; network and paths: iSCSI port binding, end-to-end MTU (with non-fragmenting vmkping), dedicated network, Round Robin / IOPS=1 and SATP rule for kstore LUNs |
| Cluster / host > **Actions > kstore** | New kstore datastore (NFS or VMFS on iSCSI); Deploy a kstore; Deploy a kstore cluster (cluster); Apply best practices |
| Datastore > **Summary / Monitor > kstore** | kstore volume of the datastore, snapshots (take, restore, delete); scheduled snapshot policy and run history; space reclamation (VMFS 6); capacity chart |
| VM > **Monitor > kstore** | For each disk: datastore, kstore volume, NFS export or iSCSI LUN, system and active node, datastore snapshots |
| Datastore > **Actions > kstore** | Grow; Take a snapshot; Mount on all hosts of the cluster; Delete |

- **NFS**: kstore export limited to the VMkernel addresses of the hosts, NFS 3 mount on each host of the cluster.
- **VMFS on iSCSI**: kstore LUN, software iSCSI adapter enabled if needed, dynamic targets, rescan, VMFS 6 created on
  one host and then visible on the others.
- **Deletion** is refused while a VM or template is on the datastore; restoring a snapshot is refused while a VM
  is powered on there; confirmation by typing the name.
- **Deployment**: kstore OVA of the latest public release (GitHub) or a supplied file, complete configuration
  (network, account, storage, HA) passed through the kstore configuration file (`guestinfo.kstore.config`), data
  disks added, DRS anti-affinity rule to keep the two nodes of an HA cluster apart, automatic addition of the
  system to the plugin.
- **Physical servers**: the same wizard installs kstore (single node or HA cluster) on Dell (iDRAC 9) or HPE
  (iLO 5 / 6) servers through their Redfish BMC: pre-check (model, power, virtual CD drive, virtual media license),
  choice of the system disk, data disks and network cards (MAC) from the inventory, kstore ISO carrying the
  configuration file mounted as virtual media, one-time boot from the CD, progress, eject and rollback; BMC
  credentials encrypted, BMC certificate fingerprint pinned.
- **kstore HA cluster**: driven through the management addresses of its two nodes (one API token per node), the
  active node being chosen for each operation; datastores are mounted through the cluster address and stay
  available during a failover. Deploying a cluster creates the `vsphere` LVM group on the replicated disk, which
  holds the datastores.
- **Scheduled snapshots**: one policy per datastore (every N hours, daily or weekly, at the chosen time in the chosen
  time zone; retention as a number of snapshots), run by the appliance with the token of the kstore system; only
  snapshots taken by the policy are subject to retention; each run is recorded.
- **Space reclamation** (VMFS 6): priority and method (fixed rate or dynamic range) of automatic reclamation,
  immediate reclamation (UNMAP) with the space returned to the kstore thin pool.
- **Capacity history**: periodic sampling by the appliance (system, backing stores and thin pool, datastores) in
  its local database.
- **Network best practices** (Broadcom KB 317719 / 323117): preview per host, then only the selected items are
  applied (port binding only with several VMkernel adapters in the non-routed subnet of the portal, one active
  uplink each; Round Robin and IOPS=1 for kstore LUNs, targeted SATP rule); MTU and dedicated network are checked,
  never changed.
- **Interface** in English and French (language of the vSphere Client), light and dark themes followed live,
  Clarity components of the vSphere Client version. Appliance administration page: system theme by default, followed
  live, Automatic / Light / Dark and Français / English selectors remembered by the browser; the theme is set before
  the first paint (no flash).

## Compatibility

| Item | Version |
|---|---|
| vCenter Server | 8.0 U3 (tested: 8.0.3); plugin manifest 1.2.0 |
| ESXi | managed by that vCenter (tested: 8.0.3) |
| kstore | 1.7.2 or later (`vsphere` token role, `/api/v1/vsphere` API); deployment also accepts the 1.7.0 and 1.7.1 OVAs, to be updated before "Complete Addition" |
| Physical servers | Redfish BMC with URL virtual media: Dell iDRAC 9 (Enterprise or Datacenter license; iDRAC 8 2.75 accepted but not guaranteed: the ISO is served over HTTPS, which some iDRAC 8 firmware cannot boot), HPE iLO 5 and iLO 6 (Advanced license); kstore ISO 1.7.2 or later (configuration slot; ISOs 1.7.1 and earlier are refused) |

## Installation

Summary — details in [docs/installation.md](docs/installation.md) (French):

1. Download `kstore-vcenter-<version>.ova` and `SHA256SUMS` from the
   [latest release](https://github.com/gregoryrochevirt/kstore-vcenter/releases/latest) and check them
   (`sha256sum -c SHA256SUMS --ignore-missing`).
2. Deploy the OVA (vSphere Client > *Deploy OVF Template*; the OVA is signed, its publisher certificate is
   self-signed and shown as not trusted, which is expected), fill in the network, the `admin` password and,
   optionally, the vCenter address and a registration account (Administrator role on the vCenter root, or the
   `Extension.Register`, `Extension.Update`, `Extension.Unregister` privileges).
3. Open `https://<appliance>/`, sign in as `admin`. With the vCenter and account entered at deployment, the page
   immediately shows the vCenter certificate and asks "Trust this certificate and register the plug-in: Yes / No";
   Yes registers with nothing to type again (if the thumbprint provided at deployment matches, registration is
   already done). Otherwise, **vCenter** tab: read the vCenter certificate, check its fingerprint, register.
4. Reload the vSphere Client: menu ☰ > **kstore**.

On each kstore system, create an API token with the **vsphere** role (*Access & security > API tokens*; one per node
for an HA cluster) and add the system in the plugin. HA cluster: the management addresses of both nodes separated
by a comma (e.g. `192.0.2.11,192.0.2.12`) and one token per node in the same order (e.g. `token-01a,token-01b`).
Systems deployed by the plugin wizards are added automatically.

Update: administration page, **Update** tab (latest published version, or a `.kvcp` file with its `SHA256SUMS`
line for networks without Internet access).

## Ports and network flows

Deployment diagrams (single kstore, two-node HA cluster with witness, deployment of a kstore as a VM or on a physical
server through its BMC), flow table (port, TCP / UDP, direction, encryption, default and where to change it), the
appliance firewall and ready-to-use firewall rules: [docs/ports.html](docs/ports.html) (standalone page, light / dark
theme, English / French; French Markdown: [docs/ports.md](docs/ports.md)). The same page is shown in the appliance
administration page, **Ports** tab (also available without signing in).

Summary: vSphere Client → vCenter 443/TCP; vCenter → appliance 443/TCP (manifest, plugin views and API);
appliance → vCenter 443/TCP; appliance → kstore 443/TCP; ESXi → kstore NFS 3 (111, 2049, 20048 TCP/UDP) and iSCSI
3260/TCP; optional: appliance → ESXi 443/TCP (VM deployment), appliance ↔ BMC 443/TCP both ways (physical servers),
appliance → GitHub 443/TCP, DNS 53, NTP 123/UDP. The appliance only accepts 443/TCP inbound (plus ping and DHCP
replies); it has no SSH server.

## Security

- Authentication through the session of the vSphere Client user (*clone ticket*): every action runs in vCenter
  **with that user's privileges**; three plugin privileges (group *kstore vCenter Plugin*) control adding systems,
  provisioning and deployment.
- kstore API tokens, deployment secrets and the vCenter password entered at OVA deployment (until confirmation)
  encrypted at rest (AES-256-GCM, local key 0600).
- Signed OVA: SHA-256 manifest signed (RSA / SHA-256) with the publisher certificate in the `.cert` file; signing key
  kept outside the repository (`appliance/creer-cle-signature.sh`).
- TLS to kstore, vCenter and the BMCs is verified against a SHA-256 fingerprint pinned when the object is added;
  BMC credentials are encrypted like the tokens. The ISO of a physical server is served at an address carrying a
  random token (256 bits) that is revoked at the end of the operation.
- Appliance: unprivileged web service (`kvcp` account), firewall limited to port 443 (TCP), no SSH server, root
  account locked.

## Build

```
appliance/creer-cle-signature.sh     # once: OVA signing key, ~/.local/share/kstore-vcenter-signing/
appliance/build-ova.sh <version>     # → dist/kstore-vcenter-<version>.ova (signed), .kvcp, SHA256SUMS
```

No root needed (mmdebstrap in *unshare* mode). Required packages: `mmdebstrap uidmap e2fsprogs fdisk mtools
grub-efi-amd64-bin qemu-utils`, Node.js 20. Tests: `python3 -m pytest tests`.

## Authors

Gregory Roche and Claude Code. **About** page in the appliance administration page and in the kstore global view of
the vSphere Client.

> Artificial intelligence is amazing — don't trust it.
>
> kstore-vcenter was written with the help of an AI: for all its talents, it sometimes gets things wrong, exactly like
> humans do. Check your backups 😊

## License

AGPL-3.0-or-later — see [LICENSE](LICENSE). Source code: https://github.com/gregoryrochevirt/kstore-vcenter.
Changes: [CHANGELOG.md](CHANGELOG.md) (French).
