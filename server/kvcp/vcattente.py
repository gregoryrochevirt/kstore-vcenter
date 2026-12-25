"""Enregistrement du plugin préparé au déploiement de l'OVA (propriétés kvcp.vcenter, kvcp.vcenter_user,
kvcp.vcenter_password, kvcp.vcenter_thumbprint) : rien n'est à ressaisir sur la page d'administration.

Premier démarrage (kvcp.premier, root) :
- empreinte fournie et identique au certificat présenté par vCenter : enregistrement direct ;
- empreinte absente, ou fournie et différente, ou vCenter injoignable, ou échec de l'enregistrement : enregistrement
  « en attente de confirmation ». Adresse, compte et certificat lu sont conservés dans la base de l'appliance, le
  mot de passe chiffré (AES-256-GCM, crypto) ; il n'apparaît jamais dans un journal ni dans une réponse de l'API.

Page d'administration : l'empreinte SHA-256 et le certificat (sujet, émetteur, validité) sont affichés dès la
connexion avec « Faire confiance à ce certificat et enregistrer le plugin : Oui / Non ». Oui → enregistrement avec les
valeurs conservées ; Non → rien, valeurs conservées."""
from __future__ import annotations

import datetime
import ipaddress
import re
import time
from urllib.parse import urlsplit

from . import crypto, store, tlspin

CLE = 'vcenter.attente'
_LABEL = r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
NOM_DNS = re.compile(rf'^{_LABEL}(\.{_LABEL})*$')


def normaliser_hote(saisie: str) -> tuple[str, int]:
    """Adresse du vCenter saisie (page d'administration ou propriété OVF kvcp.vcenter) → (hôte, port).

    Acceptés : « hote », « hote:443 », « https://hote », « https://hote/ », « https://hote/ui », « https://hote:443/ui »,
    « [2001:db8::1]:443 », une adresse IPv4 ou IPv6. Hôte = nom DNS ou adresse IP, port facultatif (1-65535,
    défaut 443). Refusés : autre schéma que https, identifiants (user@), requête, fragment, espaces."""
    s = (saisie or '').strip()
    if not s or any(c.isspace() for c in s):
        raise ValueError('adresse du vCenter attendue : nom DNS ou adresse IP')
    if '://' in s:
        u = urlsplit(s)
        if u.scheme.lower() != 'https':
            raise ValueError('adresse du vCenter : seul https:// est accepté')
        if u.query or u.fragment or '@' in u.netloc or not u.netloc:
            raise ValueError('adresse du vCenter : nom DNS ou adresse IP, port facultatif, rien d\'autre')
        s = u.netloc
    elif '/' in s or '@' in s or '?' in s or '#' in s:
        raise ValueError('adresse du vCenter : nom DNS ou adresse IP, port facultatif, rien d\'autre')
    port = 443
    if s.startswith('['):
        m = re.fullmatch(r'\[([0-9A-Fa-f:.]+)\](?::(\d{1,5}))?', s)
        if not m:
            raise ValueError('adresse IPv6 du vCenter invalide')
        hote, p = m.group(1), m.group(2)
        ipaddress.IPv6Address(hote)
    elif s.count(':') > 1:                     # IPv6 sans crochets ni port
        hote, p = s, None
        try:
            ipaddress.IPv6Address(hote)
        except ValueError:
            raise ValueError('adresse IPv6 du vCenter invalide') from None
    else:
        hote, _, p = s.partition(':')
        if _ and not p:
            raise ValueError('port du vCenter manquant après « : »')
        p = p or None
        hote = hote.lower().rstrip('.')
        try:
            ipaddress.IPv4Address(hote)
        except ValueError:
            if re.fullmatch(r'[0-9.]+', hote) or not NOM_DNS.fullmatch(hote) or len(hote) > 253:
                raise ValueError('adresse du vCenter : nom DNS ou adresse IP attendu') from None
    if p is not None:
        if not p.isdigit() or not 1 <= int(p) <= 65535:
            raise ValueError('port du vCenter invalide (1-65535)')
        port = int(p)
    return hote, port


def details_certificat(pem: str) -> dict:
    """Empreinte SHA-256, sujet, émetteur, validité et noms alternatifs d'un certificat PEM."""
    import hashlib
    import ssl
    from cryptography import x509
    c = x509.load_pem_x509_certificate(pem.encode())
    try:
        noms = [str(n.value) for n in c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value]
    except x509.ExtensionNotFound:
        noms = []
    debut = getattr(c, 'not_valid_before_utc', None) or c.not_valid_before.replace(tzinfo=datetime.timezone.utc)
    fin = getattr(c, 'not_valid_after_utc', None) or c.not_valid_after.replace(tzinfo=datetime.timezone.utc)
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    return {'empreinte': tlspin.formater(hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).digest()),
            'sujet': c.subject.rfc4514_string(), 'emetteur': c.issuer.rfc4514_string(), 'noms': noms,
            'debut': debut.timestamp(), 'fin': fin.timestamp(), 'valide': debut <= maintenant <= fin,
            'autosigne': c.subject == c.issuer}


def _aad(hote: str, port: int, utilisateur: str) -> str:
    return f'vcenter-attente:{hote}:{port}:{utilisateur}'


def _brut() -> dict | None:
    return store.reglage(CLE)


def lire() -> dict | None:
    """Enregistrement en attente, sans le mot de passe (pour l'API et l'affichage)."""
    a = _brut()
    if not a:
        return None
    r = {k: v for k, v in a.items() if k not in ('mdp', 'pem')}
    r['certificat'] = details_certificat(a['pem']) if a.get('pem') else None
    return r


def mot_de_passe(a: dict) -> str:
    return crypto.dechiffrer(a['mdp'], _aad(a['hote'], a['port'], a['utilisateur']))


def preparer(hote: str, port: int, utilisateur: str, mdp: str, motif: str, empreinte_fournie: str = '',
             pem: str | None = None, erreur: dict | None = None) -> dict:
    """Conserve l'enregistrement en attente (mot de passe chiffré). Un « Non » déjà donné pour le même vCenter, le
    même compte et le même certificat est gardé (l'écran n'est pas réimposé à chaque démarrage)."""
    ancien = _brut() or {}
    emp_vue = details_certificat(pem)['empreinte'] if pem else None
    meme = (ancien.get('hote'), ancien.get('port'), ancien.get('utilisateur'), ancien.get('empreinte')) == \
        (hote, port, utilisateur, emp_vue)
    a = {'hote': hote, 'port': port, 'utilisateur': utilisateur,
         'mdp': crypto.chiffrer(mdp, _aad(hote, port, utilisateur)),
         'motif': motif, 'empreinte': emp_vue, 'empreinte_fournie': empreinte_fournie or None, 'pem': pem,
         'erreur': erreur, 'cree_le': ancien.get('cree_le') if meme else time.time(),
         'decision': ancien.get('decision') if meme else None, 'decision_le': ancien.get('decision_le') if meme else None}
    store.regler(CLE, a)
    return a


def effacer() -> None:
    store.x('DELETE FROM reglage WHERE cle=?', (CLE,))


def relire(lire_cert=tlspin.lire_certificat) -> dict:
    """Relit le certificat présenté par le vCenter en attente (vCenter injoignable au démarrage, certificat changé)."""
    a = _brut()
    if not a:
        raise LookupError('aucun enregistrement en attente')
    try:
        _emp, pem = lire_cert(a['hote'], a['port'])
    except OSError as e:
        a['erreur'] = {'code': 'vcenter.injoignable', 'message': f'{a["hote"]}:{a["port"]} injoignable : {e}',
                      'cible': f'{a["hote"]}:{a["port"]}', 'raison': str(e)}
        store.regler(CLE, a)
        return lire()
    vu = details_certificat(pem)['empreinte']
    if vu != a.get('empreinte'):
        a['decision'] = None
    a.update(pem=pem, empreinte=vu, erreur=None)
    if a.get('motif') == 'injoignable':
        a['motif'] = 'absente' if not a.get('empreinte_fournie') else (
            'differente' if a['empreinte_fournie'] != vu else 'correcte')
    store.regler(CLE, a)
    return lire()


def refuser(acteur: str) -> dict:
    a = _brut()
    if not a:
        raise LookupError('aucun enregistrement en attente')
    a.update(decision='non', decision_le=time.time())
    store.regler(CLE, a)
    store.audit(acteur, 'vcenter.attente.refus', f'{a["hote"]}:{a["port"]}', 'ok',
                {'empreinte': a.get('empreinte')})
    return lire()


def enregistrer_avec(hote: str, port: int, utilisateur: str, mdp: str, empreinte_vc: str, adresse: str,
                     port_app: int, acteur: str, connecter=None, enregistrer=None, lire_service: bool = True) -> dict:
    """Connexion épinglée sur empreinte_vc puis enregistrement (fonctions injectables pour les tests)."""
    from . import vcregister
    connecter = connecter or vcregister.connecter
    enregistrer = enregistrer or vcregister.enregistrer
    si = connecter(hote, utilisateur, mdp, empreinte_vc, port)
    try:
        return enregistrer(si, adresse, port_app, acteur, hote, empreinte_vc, port_vc=port, compte=utilisateur,
                          lire_service=lire_service)
    finally:
        try:
            from pyVim.connect import Disconnect
            Disconnect(si)
        except Exception:  # noqa: BLE001 — session déjà fermée ou objet de test
            pass


def confirmer(empreinte: str, adresse: str, port_app: int, acteur: str, connecter=None, enregistrer=None) -> dict:
    """« Oui » : l'empreinte confirmée doit être celle affichée ; la connexion est épinglée sur elle."""
    from . import vcregister
    a = _brut()
    if not a:
        raise LookupError('aucun enregistrement en attente')
    if not a.get('empreinte'):
        raise vcregister.ErreurEnregistrement('certificat du vCenter non lu : le relire d\'abord')
    if tlspin.normaliser(empreinte or '0' * 64) != a['empreinte']:
        raise vcregister.ErreurEnregistrement('l\'empreinte confirmée n\'est pas celle du certificat affiché : '
                                              'relire le certificat')
    try:
        r = enregistrer_avec(a['hote'], a['port'], a['utilisateur'], mot_de_passe(a), a['empreinte'], adresse,
                             port_app, acteur, connecter, enregistrer)
    except Exception as e:  # noqa: BLE001 — l'erreur est conservée et affichée, les valeurs restent
        a['erreur'] = vcregister.detail_erreur(e, a['utilisateur'])
        store.regler(CLE, a)
        raise
    store.audit(acteur, 'vcenter.attente.confirmation', f'{a["hote"]}:{a["port"]}', 'ok',
                {'empreinte': a['empreinte']})
    effacer()
    return r


def premier_demarrage(vc: str, utilisateur: str, mdp: str, empreinte_fournie: str, adresse: str, port_app: int,
                      journal=print, lire_cert=tlspin.lire_certificat, connecter=None, enregistrer=None) -> str:
    """Propriétés OVF → 'enregistre' (empreinte fournie et identique, enregistrement réussi) ou 'attente'."""
    from . import vcregister
    hote, port = normaliser_hote(vc)
    try:
        _emp, pem = lire_cert(hote, port)
    except OSError as e:
        preparer(hote, port, utilisateur, mdp, 'injoignable', empreinte_fournie,
                 erreur={'code': 'vcenter.injoignable', 'message': f'{hote}:{port} injoignable : {e}',
                         'cible': f'{hote}:{port}', 'raison': str(e)})
        journal(f'{hote}:{port} injoignable ({e}) : enregistrement en attente de confirmation')
        return 'attente'
    vu = details_certificat(pem)['empreinte']
    try:
        fournie = tlspin.normaliser(empreinte_fournie) if empreinte_fournie else ''
    except ValueError:
        fournie = empreinte_fournie.strip()
    if not fournie:
        preparer(hote, port, utilisateur, mdp, 'absente', pem=pem)
        journal(f'empreinte de {hote} non fournie (certificat présenté : {vu}) : enregistrement en attente de '
                'confirmation sur la page d\'administration')
        return 'attente'
    if fournie != vu:
        preparer(hote, port, utilisateur, mdp, 'differente', fournie, pem=pem)
        journal(f'empreinte du certificat de {hote} ({vu}) différente de kvcp.vcenter_thumbprint ({fournie}) : '
                'enregistrement refusé, confirmation demandée sur la page d\'administration')
        store.audit('premier-demarrage', 'vcenter.enregistrer', hote, 'refusé',
                    {'empreinte_vue': vu, 'empreinte_fournie': fournie})
        return 'attente'
    try:
        r = enregistrer_avec(hote, port, utilisateur, mdp, vu, adresse, port_app, 'premier-demarrage',
                             connecter, enregistrer, lire_service=False)
    except Exception as e:  # noqa: BLE001 — l'appliance démarre quand même ; valeurs gardées pour « Oui »
        d = vcregister.detail_erreur(e, utilisateur)
        preparer(hote, port, utilisateur, mdp, 'echec', fournie, pem=pem, erreur=d)
        journal(f'enregistrement dans {hote} impossible : {d["message"]}')
        store.audit('premier-demarrage', 'vcenter.enregistrer', hote, 'echec', {'erreur': d['message'][:500]})
        return 'attente'
    effacer()
    journal(f'plugin {r["action"]} dans {hote}')
    return 'enregistre'
