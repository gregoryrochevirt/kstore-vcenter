"""OVA de kstore : obtention (release GitHub publique, URL HTTPS, fichier déposé) et import dans vCenter
(OvfManager.CreateImportSpec → ResourcePool.ImportVApp → HttpNfcLease, envoi des disques en streamOptimized)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import tarfile
import threading
import time
import urllib.parse
import urllib.request

from pyVmomi import vim

from . import config, tlspin

NOM_OVA = re.compile(r'^[A-Za-z0-9._-]{1,120}\.(?:ova|iso)$')     # dépôt : OVA (VM) et ISO (serveurs physiques)
_verrou = threading.Lock()


class ErreurOva(Exception):
    pass


def _https(url: str, timeout: float = 60):
    p = urllib.parse.urlparse(url)
    if p.scheme != 'https':
        raise ErreurOva('URL https:// attendue')
    req = urllib.request.Request(url, headers={'User-Agent': 'kstore-vcenter', 'Accept': '*/*'})
    return urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context())


def derniere_version(repo: str | None = None, extension: str = '.ova') -> dict:
    """Dernière release publique : version, URL de l'OVA (ou de l'ISO, extension='.iso'), URL de SHA256SUMS (API
    GitHub, TLS vérifié)."""
    repo = repo or config.GITHUB_REPO
    with _https(f'https://api.github.com/repos/{repo}/releases/latest', 30) as r:
        d = json.load(r)
    assets = {a['name']: a for a in d.get('assets', [])}
    ova = next((a for n, a in assets.items() if n.endswith(extension)), None)
    if not ova:
        raise ErreurOva(f'release {d.get("tag_name")} sans fichier {extension}')
    sums = assets.get('SHA256SUMS')
    return {'version': (d.get('tag_name') or '').lstrip('v'), 'publie_le': d.get('published_at'),
            'nom': ova['name'], 'taille': ova['size'], 'url': ova['browser_download_url'],
            'sha256sums': sums['browser_download_url'] if sums else None, 'notes': (d.get('body') or '')[:4000]}


def lister_cache() -> list[dict]:
    os.makedirs(config.OVA_CACHE, exist_ok=True)
    out = []
    for n in sorted(os.listdir(config.OVA_CACHE)):
        p = os.path.join(config.OVA_CACHE, n)
        if NOM_OVA.fullmatch(n) and os.path.isfile(p):
            out.append({'nom': n, 'taille': os.path.getsize(p), 'date': os.path.getmtime(p),
                        'sha256': _lire_sha(p)})
    return out


def _lire_sha(p: str) -> str | None:
    try:
        with open(p + '.sha256') as f:
            return f.read().split()[0]
    except OSError:
        return None


def chemin_cache(nom: str) -> str:
    if not NOM_OVA.fullmatch(nom or ''):
        raise ErreurOva('nom de fichier invalide (.ova ou .iso)')
    p = os.path.join(config.OVA_CACHE, nom)
    if not os.path.isfile(p):
        raise ErreurOva(f'{nom} absent du dépôt de l\'appliance')
    return p


def telecharger(url: str, sha256_attendu: str | None, journal, sums_url: str | None = None) -> str:
    """Télécharge l'OVA dans le cache (reprise du fichier s'il est déjà là et vérifié) ; contrôle SHA-256."""
    nom = os.path.basename(urllib.parse.urlparse(url).path)
    if not NOM_OVA.fullmatch(nom):
        raise ErreurOva(f'nom de fichier inattendu dans l\'URL : {nom}')
    if sums_url and not sha256_attendu:
        with _https(sums_url, 30) as r:
            for ligne in r.read().decode().splitlines():
                p = ligne.split()
                if len(p) == 2 and p[1].lstrip('*') == nom:
                    sha256_attendu = p[0].lower()
        if not sha256_attendu:
            raise ErreurOva(f'{nom} absent de SHA256SUMS')
    os.makedirs(config.OVA_CACHE, exist_ok=True)
    dest = os.path.join(config.OVA_CACHE, nom)
    with _verrou:
        if os.path.exists(dest) and sha256_attendu and _lire_sha(dest) == sha256_attendu:
            journal(f'{nom} déjà présent dans le dépôt de l\'appliance (SHA-256 vérifié)')
            return dest
        tmp = dest + '.part'
        h = hashlib.sha256()
        journal(f'téléchargement de {url}')
        with _https(url, 120) as r, open(tmp, 'wb') as f:
            total = int(r.headers.get('Content-Length') or 0)
            lu, dernier = 0, 0.0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                h.update(b)
                lu += len(b)
                if time.time() - dernier > 10:
                    journal(f'téléchargé {lu >> 20} Mio' + (f' sur {total >> 20} Mio' if total else ''))
                    dernier = time.time()
        vu = h.hexdigest()
        if sha256_attendu and vu != sha256_attendu.lower():
            os.unlink(tmp)
            raise ErreurOva(f'SHA-256 de {nom} incorrect : {vu} (attendu {sha256_attendu})')
        os.replace(tmp, dest)
        with open(dest + '.sha256', 'w') as f:
            f.write(f'{vu}  {nom}\n')
        journal(f'{nom} téléchargé ({lu >> 20} Mio), SHA-256 {vu}')
        return dest


def descripteur(chemin: str) -> tuple[str, list[tarfile.TarInfo]]:
    with tarfile.open(chemin, 'r') as t:
        membres = t.getmembers()
        ovf = next((m for m in membres if m.name.endswith('.ovf')), None)
        if not ovf:
            raise ErreurOva('OVA sans descripteur .ovf')
        return t.extractfile(ovf).read().decode('utf-8'), membres


def version_ova(desc: str) -> str | None:
    m = re.search(r'<VirtualSystem ovf:id="kstore-([0-9][0-9A-Za-z.+-]*)"', desc)
    return m[1] if m else None


def importer(si, chemin: str, nom_vm: str, pool, dossier, hote, datastore, reseau, journal,
             proprietes: dict | None = None):
    """Importe l'OVA ; renvoie la VM créée (éteinte). Le réseau « VM Network » de l'OVA est relié à `reseau`."""
    desc, membres = descripteur(chemin)
    om = si.content.ovfManager
    props_ovf = set(re.findall(r'ovf:key="([A-Za-z0-9._-]+)"', desc)) if 'ProductSection' in desc else set()
    params = vim.OvfManager.CreateImportSpecParams(
        entityName=nom_vm, diskProvisioning='thin',
        networkMapping=[vim.OvfManager.NetworkMapping(name=n, network=reseau)
                        for n in re.findall(r'<Network ovf:name="([^"]+)"', desc)],
        propertyMapping=[vim.KeyValue(key=k, value=v) for k, v in (proprietes or {}).items() if k in props_ovf])
    spec = om.CreateImportSpec(desc, pool, datastore, params)
    if spec.error:
        raise ErreurOva('OVF refusé par vCenter : ' + '; '.join(e.msg for e in spec.error))
    for w in spec.warning or []:
        journal('avertissement OVF : ' + w.msg)
    lease = pool.ImportVApp(spec.importSpec, dossier, hote)
    fin = time.time() + 300
    while lease.state == vim.HttpNfcLease.State.initializing and time.time() < fin:
        time.sleep(1)
    if lease.state == vim.HttpNfcLease.State.error:
        raise ErreurOva(f'import refusé : {lease.error.msg}')
    if lease.state != vim.HttpNfcLease.State.ready:
        raise ErreurOva('import : bail HttpNfcLease non prêt')
    try:
        fichiers = {f.deviceId: f for f in spec.fileItem}
        total = sum(m.size for m in membres if m.name.endswith('.vmdk')) or 1
        envoye = [0]
        avance = [time.time()]

        def progression(n):
            envoye[0] += n
            if time.time() - avance[0] > 10:
                pct = min(99, int(envoye[0] * 100 / total))
                lease.HttpNfcLeaseProgress(pct)
                journal(f'envoi des disques : {pct} %')
                avance[0] = time.time()

        with tarfile.open(chemin, 'r') as t:
            for du in lease.info.deviceUrl:
                fi = fichiers.get(du.importKey)
                if not fi:
                    continue
                m = next((x for x in membres if x.name == fi.path), None)
                if not m:
                    raise ErreurOva(f'{fi.path} absent de l\'OVA')
                url = du.url.replace('*', hote.name if hote else urllib.parse.urlparse(du.url).hostname)
                _envoyer(url, du.sslThumbprint, t.extractfile(m), m.size, progression)
        lease.HttpNfcLeaseProgress(100)
        lease.HttpNfcLeaseComplete()
    except Exception as e:
        try:
            lease.HttpNfcLeaseAbort(vim.fault.SystemError(reason=str(e)[:200]))
        except Exception:
            pass
        raise
    return lease.info.entity


def _envoyer(url: str, empreinte: str, flux, taille: int, progression) -> None:
    """POST du disque vers l'ESXi (URL du bail) ; certificat de l'hôte vérifié par l'empreinte fournie par vCenter."""
    p = urllib.parse.urlparse(url)
    c = tlspin.ConnexionEpinglee(p.hostname, p.port or 443, empreinte, timeout=600)
    try:
        c.putrequest('POST', p.path + (f'?{p.query}' if p.query else ''))
        c.putheader('Content-Type', 'application/x-vnd.vmware-streamVmdk')
        c.putheader('Content-Length', str(taille))
        c.putheader('Connection', 'close')
        c.endheaders()
        while True:
            b = flux.read(1 << 20)
            if not b:
                break
            c.send(b)
            progression(len(b))
        r = c.getresponse()
        r.read()
        if r.status not in (200, 201):
            raise ErreurOva(f'envoi du disque refusé par l\'hôte : HTTP {r.status}')
    finally:
        c.close()
