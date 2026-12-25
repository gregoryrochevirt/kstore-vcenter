"""Mise à jour de l'appliance par fichier « kstore-vcenter-<version>.kvcp » (release GitHub ou fichier déposé).

Le fichier est une archive tar.gz : kvcp/ (le paquet Python, interface comprise, avec kvcp/VERSION) et SHA256SUMS
(empreintes de chaque fichier de kvcp/). Le service web (compte non privilégié « kvcp ») contrôle l'empreinte du
fichier puis le dépose avec une demande dans config.MAJ ; l'unité kstore-vcenter-maj.path déclenche
kstore-vcenter-maj.service (root, appliance/kstore-vcenter-maj) qui vérifie de nouveau, installe la version dans
/opt/kstore-vcenter/versions/<v>, bascule le lien « courant » et redémarre le service ; en cas d'échec au démarrage,
le lien revient à la version précédente."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import tarfile
import time

from . import __version__, config, ova

NOM = re.compile(r'^kstore-vcenter-(\d+\.\d+\.\d+(?:\.\d+)?)\.kvcp$')
TAILLE_MAX = 200 << 20


class ErreurMaj(Exception):
    pass


def _cle(v: str) -> tuple:
    return tuple(int(x) for x in v.split('.'))


def derniere() -> dict:
    """Dernière release publique du plugin et son fichier .kvcp (API GitHub, TLS vérifié)."""
    with ova._https(f'https://api.github.com/repos/{config.KVCP_REPO}/releases/latest', 30) as r:
        d = json.load(r)
    assets = {a['name']: a for a in d.get('assets', [])}
    f = next((a for n, a in assets.items() if NOM.fullmatch(n)), None)
    if not f:
        raise ErreurMaj(f'release {d.get("tag_name")} sans fichier .kvcp')
    sums = assets.get('SHA256SUMS')
    if not sums:
        raise ErreurMaj(f'release {d.get("tag_name")} sans SHA256SUMS')
    return {'version': NOM.fullmatch(f['name']).group(1), 'nom': f['name'], 'taille': f['size'],
            'url': f['browser_download_url'], 'sha256sums': sums['browser_download_url'],
            'publie_le': d.get('published_at'), 'notes': (d.get('body') or '')[:4000]}


def etat() -> dict:
    out = {'version': __version__, 'derniere': None, 'disponible': False, 'erreur': None, 'demande': None}
    try:
        out['derniere'] = derniere()
        out['disponible'] = _cle(out['derniere']['version']) > _cle(__version__)
    except Exception as e:  # noqa: BLE001 — GitHub injoignable (réseau isolé) : affiché tel quel
        out['erreur'] = str(e)
    try:
        with open(os.path.join(config.MAJ, 'resultat.json')) as f:
            out['demande'] = json.load(f)
    except (OSError, ValueError):
        pass
    return out


def controler(donnees: bytes, nom: str) -> str:
    """Contrôle le contenu d'un .kvcp (structure, empreintes internes, version) ; renvoie la version."""
    m = NOM.fullmatch(nom)
    if not m:
        raise ErreurMaj('nom attendu : kstore-vcenter-<version>.kvcp')
    try:
        t = tarfile.open(fileobj=io.BytesIO(donnees), mode='r:gz')
    except tarfile.TarError as e:
        raise ErreurMaj(f'archive illisible : {e}') from None
    with t:
        membres = {x.name: x for x in t.getmembers()}
        for n, x in membres.items():
            if n.startswith('/') or '..' in n.split('/') or not (n == 'SHA256SUMS' or n == 'kvcp' or
                                                                n.startswith('kvcp/')):
                raise ErreurMaj(f'chemin interdit dans l\'archive : {n}')
            if not (x.isfile() or x.isdir()):
                raise ErreurMaj(f'type de fichier interdit dans l\'archive : {n}')
        if 'SHA256SUMS' not in membres or 'kvcp/VERSION' not in membres or 'kvcp/app.py' not in membres:
            raise ErreurMaj('archive incomplète (SHA256SUMS, kvcp/VERSION, kvcp/app.py attendus)')
        sums = {}
        for ligne in t.extractfile('SHA256SUMS').read().decode().splitlines():
            p = ligne.split(None, 1)
            if len(p) == 2:
                sums[p[1].strip()] = p[0].lower()
        fichiers = [n for n, x in membres.items() if x.isfile() and n != 'SHA256SUMS']
        if set(fichiers) != set(sums):
            raise ErreurMaj('SHA256SUMS ne couvre pas exactement les fichiers de l\'archive')
        for n in fichiers:
            if hashlib.sha256(t.extractfile(n).read()).hexdigest() != sums[n]:
                raise ErreurMaj(f'empreinte incorrecte : {n}')
        v = t.extractfile('kvcp/VERSION').read().decode().strip()
    if v != m.group(1):
        raise ErreurMaj(f'version du nom ({m.group(1)}) différente du contenu ({v})')
    return v


def deposer(donnees: bytes, nom: str, sha256: str, acteur: str) -> dict:
    """Fichier contrôlé : SHA-256 attendu, contenu, version supérieure ou égale ; dépôt + demande d'installation."""
    if len(donnees) > TAILLE_MAX:
        raise ErreurMaj('fichier trop gros')
    vu = hashlib.sha256(donnees).hexdigest()
    if not re.fullmatch(r'[0-9a-f]{64}', (sha256 or '').lower()) or vu != sha256.lower():
        raise ErreurMaj(f'SHA-256 du fichier : {vu}, différent de celui attendu')
    v = controler(donnees, nom)
    if _cle(v) < _cle(__version__):
        raise ErreurMaj(f'version {v} antérieure à la version installée {__version__}')
    os.makedirs(config.MAJ, exist_ok=True)
    chemin = os.path.join(config.MAJ, nom)
    with open(chemin + '.part', 'wb') as f:
        f.write(donnees)
    os.replace(chemin + '.part', chemin)
    demande = {'fichier': nom, 'sha256': vu, 'version': v, 'acteur': acteur, 'le': time.time()}
    with open(os.path.join(config.MAJ, 'demande.json.part'), 'w') as f:
        json.dump(demande, f)
    # la présence de demande.json déclenche kstore-vcenter-maj.path
    os.replace(os.path.join(config.MAJ, 'demande.json.part'), os.path.join(config.MAJ, 'demande.json'))
    return demande


def depuis_github(acteur: str, journal) -> dict:
    d = derniere()
    if _cle(d['version']) <= _cle(__version__):
        raise ErreurMaj(f'version {__version__} déjà à jour (dernière publiée : {d["version"]})')
    with ova._https(d['sha256sums'], 30) as r:
        attendu = next((l.split()[0] for l in r.read().decode().splitlines()
                        if len(l.split()) == 2 and l.split()[1].lstrip('*') == d['nom']), None)
    if not attendu:
        raise ErreurMaj(f'{d["nom"]} absent de SHA256SUMS')
    journal(f'téléchargement de {d["url"]}')
    with ova._https(d['url'], 120) as r:
        donnees = r.read(TAILLE_MAX + 1)
    journal(f'{d["nom"]} : {len(donnees) >> 10} Kio')
    return deposer(donnees, d['nom'], attendu, acteur)
