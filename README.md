# kstore vCenter Plugin

vSphere Client plugin for [kstore](https://github.com/gregoryrochevirt/kstore): management of kstore systems,
provisioning of NFS and VMFS (iSCSI) datastores, immediate and scheduled snapshots, space reclamation, capacity
history, ESXi host best practices (settings, network, paths), and deployment of kstore (single node or two-node HA
cluster) straight from vCenter, as virtual machines or on physical servers through their BMC.

The plugin ships as a **virtual appliance (OVA)**. The appliance serves the vSphere Client *remote plugin*
(vSphere Client SDK 8.0) and registers itself in vCenter.

French version: [README.fr.md](README.fr.md). Detailed manuals (French): [installation](docs/installation.md),
[usage](docs/utilisation.md).

## Features

| Where, in the vSphere Client | What |
|---|---|
| Menu ☰ > **kstore** (global view) | kstore systems (added by address + API token, certificate fingerprint pinned), state, capacity, alerts; datastore ↔ kstore volume mapping; running and finished operations; capacity history (chart, adjustable interval and retention) |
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
2. Deploy the OVA (vSphere Client > *Deploy OVF Template*), fill in the network, the `admin` password and,
   optionally, the vCenter address and a registration account.
3. Open `https://<appliance>/`, sign in as `admin`, **vCenter** tab: read the vCenter certificate, check its
   fingerprint, register.
4. Reload the vSphere Client: menu ☰ > **kstore**.

On each kstore system, create an API token with the **vsphere** role (*Access & security > API tokens*; one per node
for an HA cluster) and add the system in the plugin. Systems deployed by the plugin wizards are added automatically.

Update: administration page, **Update** tab (latest published version, or a `.kvcp` file with its `SHA256SUMS`
line for networks without Internet access).

## Security

- Authentication through the session of the vSphere Client user (*clone ticket*): every action runs in vCenter
  **with that user's privileges**; three plugin privileges (group *kstore vCenter Plugin*) control adding systems,
  provisioning and deployment.
- kstore API tokens and deployment secrets encrypted at rest (AES-256-GCM, local key 0600).
- TLS to kstore, vCenter and the BMCs is verified against a SHA-256 fingerprint pinned when the object is added;
  BMC credentials are encrypted like the tokens. The ISO of a physical server is served at an address carrying a
  random token (256 bits) that is revoked at the end of the operation.
- Appliance: unprivileged web service (`kvcp` account), firewall limited to port 443, root account locked.

## Build

```
appliance/build-ova.sh <version>     # → dist/kstore-vcenter-<version>.ova, .kvcp, SHA256SUMS
```

No root needed (mmdebstrap in *unshare* mode). Required packages: `mmdebstrap uidmap e2fsprogs fdisk mtools
grub-efi-amd64-bin qemu-utils`, Node.js 20. Tests: `python3 -m pytest tests`.

## License

AGPL-3.0-or-later — see [LICENSE](LICENSE). Changes: [CHANGELOG.md](CHANGELOG.md) (French).
