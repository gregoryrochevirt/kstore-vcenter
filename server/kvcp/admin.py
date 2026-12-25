"""Administration de l'appliance (hors vSphere Client) : compte local « admin », enregistrement / retrait du plugin
dans un ou plusieurs vCenter, état. Page /kvcp/ui/index.html#/appliance ; API /admin/api/*."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response

from . import __version__, config, crypto, store, tlspin, vcattente, vcregister

routeur = APIRouter(prefix='/admin/api')
FICHIER = os.path.join(config.ETC, 'admin.json')
COOKIE = 'kvcp_admin'
DUREE = 3600
_echecs: dict[str, list[float]] = {}


def hash_mdp(pw: str) -> str:
    sel = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=sel, n=2 ** 15, r=8, p=1, maxmem=64 << 20, dklen=32)
    return f'scrypt$15$8$1${base64.b64encode(sel).decode()}${base64.b64encode(h).decode()}'


def verifier_mdp(pw: str, stocke: str) -> bool:
    try:
        _, n, r, p, sel, h = stocke.split('$')
        calc = hashlib.scrypt(pw.encode(), salt=base64.b64decode(sel), n=2 ** int(n), r=int(r), p=int(p),
                              maxmem=64 << 20, dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


def definir_mdp(pw: str) -> None:
    if len(pw) < 12:
        raise ValueError('mot de passe : 12 caractères minimum')
    os.makedirs(config.ETC, exist_ok=True)
    tmp = FICHIER + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump({'utilisateur': 'admin', 'hash': hash_mdp(pw), 'change_le': time.time()}, f)
    os.replace(tmp, FICHIER)


def _compte() -> dict | None:
    try:
        with open(FICHIER) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _signer(d: dict) -> str:
    brut = base64.urlsafe_b64encode(json.dumps(d).encode()).decode()
    sig = hmac.new(crypto.cle(), b'admin-session|' + brut.encode(), hashlib.sha256).hexdigest()
    return f'{brut}.{sig}'


def _lire(v: str | None) -> dict | None:
    if not v or '.' not in v:
        return None
    brut, sig = v.rsplit('.', 1)
    if not hmac.compare_digest(hmac.new(crypto.cle(), b'admin-session|' + brut.encode(), hashlib.sha256).hexdigest(),
                               sig):
        return None
    d = json.loads(base64.urlsafe_b64decode(brut))
    return d if d.get('exp', 0) > time.time() else None


def session(request: Request) -> dict:
    d = _lire(request.cookies.get(COOKIE))
    if not d:
        raise HTTPException(401, 'connexion requise')
    if request.method not in ('GET', 'HEAD') and not hmac.compare_digest(request.headers.get('x-csrf-token', ''),
                                                                          d['csrf']):
        raise HTTPException(403, 'jeton CSRF invalide')
    return d


def _ip(request: Request) -> str:
    return request.client.host if request.client else '?'


@routeur.post('/login')
def login(request: Request, response: Response, body: dict = Body(...)):
    ip = _ip(request)
    vus = [t for t in _echecs.get(ip, []) if t > time.time() - 300]
    if len(vus) >= 5:
        raise HTTPException(429, 'trop d\'essais : réessayer dans 5 minutes')
    c = _compte()
    if not c or not verifier_mdp(str(body.get('mot_de_passe', '')), c['hash']):
        _echecs[ip] = vus + [time.time()]
        store.audit('admin', 'appliance.connexion', ip, 'refusé')
        raise HTTPException(401, 'mot de passe incorrect' if c else 'compte admin non initialisé (console : '
                                                                     'kstore-vcenter-ctl password)')
    d = {'u': 'admin', 'exp': time.time() + DUREE, 'csrf': secrets.token_urlsafe(18)}
    response.set_cookie(COOKIE, _signer(d), httponly=True, secure=True, samesite='strict', max_age=DUREE,
                        path='/admin/api')
    store.audit('admin', 'appliance.connexion', ip)
    return {'csrf': d['csrf']}


@routeur.post('/logout')
def logout(response: Response, s: dict = Depends(session)):
    response.delete_cookie(COOKIE, path='/admin/api')
    return {'ok': True}


@routeur.get('/session')
def lire_session(s: dict = Depends(session)):
    return {'utilisateur': s['u'], 'csrf': s['csrf']}


@routeur.get('/etat')
def etat(s: dict = Depends(session)):
    r = config.reglages()
    emp = None
    try:
        with open(config.TLS_CERT) as f:
            import ssl
            emp = tlspin.formater(hashlib.sha256(ssl.PEM_cert_to_DER_cert(f.read())).digest())
    except OSError:
        pass
    return {'version': __version__, 'adresse': r.get('adresse'), 'port': r.get('port'), 'empreinte': emp,
            'vcenters': store.q('SELECT guid, hote, nom, enregistre_le, version_plugin FROM vcenter'),
            'systemes': store.q('SELECT COUNT(*) AS n FROM systeme')[0]['n'],
            'audit': store.q('SELECT t, acteur, action, objet, resultat FROM audit ORDER BY t DESC LIMIT 50'),
            'attente': vcattente.lire()}


def _hote(body: dict) -> tuple[str, int]:
    """Adresse du vCenter saisie → (hôte, port) ; https://, chemin et :port acceptés (vcattente.normaliser_hote)."""
    try:
        return vcattente.normaliser_hote(str(body.get('hote', '')))
    except ValueError as e:
        raise HTTPException(400, {'code': 'vcenter.adresse', 'message': str(e)}) from None


def _http(e: Exception, compte: str = '') -> HTTPException:
    """Erreur vCenter → réponse HTTP avec un détail structuré {code, message, …} (traduit par l'interface)."""
    d = vcregister.detail_erreur(e, compte)
    statut = {'vcenter.droits': 403, 'vcenter.injoignable': 502, 'vcenter.empreinte': 409}.get(d['code'], 400)
    if isinstance(e, vcregister.ErreurEnregistrement) and str(e) == 'identifiants vCenter refusés':
        d['code'], statut = 'vcenter.identifiants', 401
    return HTTPException(statut, d)


@routeur.post('/vcenter/sonder')
def vcenter_sonder(body: dict = Body(...), s: dict = Depends(session)):
    hote, port = _hote(body)
    try:
        emp, pem = tlspin.lire_certificat(hote, port)
    except OSError as e:
        raise HTTPException(502, {'code': 'vcenter.injoignable', 'message': f'{hote}:{port} injoignable : {e}',
                                  'cible': f'{hote}:{port}', 'raison': str(e)}) from None
    return {'hote': hote, 'port': port, 'empreinte': emp, 'certificat': pem,
            'details': vcattente.details_certificat(pem)}


def _connecter(body: dict):
    hote, port = _hote(body)
    try:
        return vcregister.connecter(hote, str(body.get('utilisateur', '')), str(body.get('mot_de_passe', '')),
                                    str(body.get('empreinte', '')), port)
    except Exception as e:  # noqa: BLE001 — identifiants, droits, empreinte refusée, réseau
        raise _http(e, str(body.get('utilisateur', ''))) from None


# enregistrement préparé au déploiement de l'OVA (propriétés kvcp.vcenter*) : voir vcattente
@routeur.get('/vcenter/attente')
def attente_lire(s: dict = Depends(session)):
    return {'attente': vcattente.lire()}


@routeur.post('/vcenter/attente/relire')
def attente_relire(s: dict = Depends(session)):
    try:
        return {'attente': vcattente.relire()}
    except LookupError as e:
        raise HTTPException(404, {'code': 'vcenter.attente', 'message': str(e)}) from None


@routeur.post('/vcenter/attente/refuser')
def attente_refuser(s: dict = Depends(session)):
    try:
        return {'attente': vcattente.refuser('admin@appliance')}
    except LookupError as e:
        raise HTTPException(404, {'code': 'vcenter.attente', 'message': str(e)}) from None


@routeur.post('/vcenter/attente/confirmer')
def attente_confirmer(body: dict = Body(...), s: dict = Depends(session)):
    reg = config.reglages()
    adresse = str(reg.get('adresse') or '').strip()
    if not adresse:
        raise HTTPException(400, {'code': 'vcenter.erreur', 'message': 'adresse de l\'appliance vue par vCenter requise'})
    a = vcattente.lire()
    try:
        r = vcattente.confirmer(str(body.get('empreinte', '')), adresse, int(reg.get('port') or 443),
                                'admin@appliance')
    except LookupError as e:
        raise HTTPException(404, {'code': 'vcenter.attente', 'message': str(e)}) from None
    except Exception as e:  # noqa: BLE001
        raise _http(e, (a or {}).get('utilisateur', '')) from None
    return r


@routeur.post('/vcenter/enregistrer')
def vcenter_enregistrer(body: dict = Body(...), s: dict = Depends(session)):
    adresse = str(body.get('adresse') or config.reglages().get('adresse') or '').strip()
    port = int(body.get('port') or config.reglages().get('port') or 8443)
    if not adresse:
        raise HTTPException(400, 'adresse de l\'appliance vue par vCenter requise')
    hote, port_vc = _hote(body)
    si = _connecter(body)
    try:
        r = vcregister.enregistrer(si, adresse, port, 'admin@appliance', hote, str(body.get('empreinte', '')),
                                   port_vc=port_vc, compte=str(body.get('utilisateur', '')))
    except Exception as e:  # noqa: BLE001
        raise _http(e, str(body.get('utilisateur', ''))) from None
    finally:
        from pyVim.connect import Disconnect
        Disconnect(si)
    reg = config.reglages()
    reg.update({'adresse': adresse, 'port': port})
    config.ecrire_reglages(reg)
    return r


@routeur.post('/vcenter/retirer')
def vcenter_retirer(body: dict = Body(...), s: dict = Depends(session)):
    si = _connecter(body)
    try:
        return vcregister.desenregistrer(si, 'admin@appliance')
    except Exception as e:  # noqa: BLE001
        raise _http(e, str(body.get('utilisateur', ''))) from None
    finally:
        from pyVim.connect import Disconnect
        Disconnect(si)


@routeur.post('/vcenter/etat')
def vcenter_etat(body: dict = Body(...), s: dict = Depends(session)):
    si = _connecter(body)
    try:
        return vcregister.etat(si)
    finally:
        from pyVim.connect import Disconnect
        Disconnect(si)


@routeur.post('/mot-de-passe')
def changer_mdp(request: Request, body: dict = Body(...), s: dict = Depends(session)):
    c = _compte()
    if not c or not verifier_mdp(str(body.get('actuel', '')), c['hash']):
        store.audit('admin', 'appliance.mot_de_passe', _ip(request), 'refusé')
        raise HTTPException(403, 'mot de passe actuel incorrect')
    try:
        definir_mdp(str(body.get('nouveau', '')))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    store.audit('admin', 'appliance.mot_de_passe', _ip(request))
    return {'ok': True}


# ----------------------------------------------------------------------------------------------- mise à jour
@routeur.get('/maj')
def maj_etat(s: dict = Depends(session)):
    from . import maj
    return maj.etat()


@routeur.post('/maj/fichier')
async def maj_fichier(request: Request, nom: str, sha256: str, s: dict = Depends(session)):
    from . import maj
    donnees = bytearray()
    async for b in request.stream():
        donnees += b
        if len(donnees) > maj.TAILLE_MAX:
            raise HTTPException(413, 'fichier trop gros')
    try:
        d = maj.deposer(bytes(donnees), nom, sha256, 'admin@appliance')
    except maj.ErreurMaj as e:
        store.audit('admin', 'appliance.maj', nom, 'refusé', {'erreur': str(e)})
        raise HTTPException(400, str(e)) from None
    store.audit('admin', 'appliance.maj', nom, 'ok', {'version': d['version'], 'sha256': d['sha256']})
    return {'demande': d, 'journal': [f'{nom} contrôlé (SHA-256 {d["sha256"]}), installation de {d["version"]} '
                                      'demandée ; le service redémarre']}


@routeur.post('/maj/github')
def maj_github(s: dict = Depends(session)):
    from . import maj
    journal = []
    try:
        d = maj.depuis_github('admin@appliance', journal.append)
    except (maj.ErreurMaj, OSError) as e:
        store.audit('admin', 'appliance.maj', 'github', 'refusé', {'erreur': str(e)})
        raise HTTPException(400, str(e)) from None
    store.audit('admin', 'appliance.maj', d['fichier'], 'ok', {'version': d['version']})
    journal.append(f'installation de {d["version"]} demandée ; le service redémarre')
    return {'demande': d, 'journal': journal}
