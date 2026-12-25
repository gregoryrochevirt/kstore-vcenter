"""Sessions vCenter au nom de l'utilisateur du vSphere Client (clone ticket, SDK vSphere Client 8.0 / 9.0).

1. l'interface du plugin lit son jeton de session (htmlClientSdk.app.getSessionInfo) et le GUID du vCenter de
   l'objet (suffixe de l'identifiant de contexte) et les envoie au serveur du plugin (en-têtes X-Kvcp-Session et
   X-Kvcp-Vc) ;
2. le serveur demande un ticket : POST https://<vcenter>/api/ui/vcenter/session/clone-ticket, en-tête
   vmware-api-session-id, corps {"vc_guid": …} → 201 {"session_clone_ticket"} ;
3. il ouvre une session SOAP (SessionManager.CloneSession) : les opérations vCenter s'exécutent avec les droits de
   l'utilisateur connecté.
Le vCenter n'est joint que s'il est enregistré dans l'appliance (GUID connu, empreinte TLS épinglée)."""
from __future__ import annotations

import hashlib
import json
import threading
import time

from pyVmomi import vim, SoapStubAdapter

from . import store, tlspin

DUREE = 600      # une session clonée sert 10 min au plus, puis un nouveau ticket est demandé
_cache: dict[str, tuple[float, object, str]] = {}
_verrou = threading.Lock()


class ErreurSession(Exception):
    def __init__(self, statut: int, detail: str):
        super().__init__(detail)
        self.statut, self.detail = statut, detail


def vcenter(guid: str) -> dict:
    r = store.q('SELECT * FROM vcenter WHERE lower(guid)=lower(?)', (guid,))
    if not r:
        raise ErreurSession(403, f'vCenter {guid} non enregistré dans l\'appliance')
    return r[0]


def ticket(vc: dict, jeton: str) -> str:
    c = tlspin.ConnexionEpinglee(vc['hote'], vc['port'], vc['empreinte'], timeout=20)
    try:
        c.request('POST', '/api/ui/vcenter/session/clone-ticket', body=json.dumps({'vc_guid': vc['guid']}),
                  headers={'Content-Type': 'application/json', 'Accept': 'application/json',
                           'vmware-api-session-id': jeton})
        r = c.getresponse()
        brut = r.read()
    finally:
        c.close()
    if r.status not in (200, 201):
        raise ErreurSession(401 if r.status == 401 else 403,
                            f'clone-ticket refusé par vCenter ({r.status}) : {brut[:200].decode(errors="replace")}')
    return json.loads(brut)['session_clone_ticket']


def ouvrir(vc: dict, tk: str):
    stub = SoapStubAdapter(host=vc['hote'], port=vc['port'], version='vim.version.v8_0_3_0',
                           sslContext=tlspin.contexte_sans_ca(),
                           thumbprint=vc['empreinte'].replace(':', '').lower())
    si = vim.ServiceInstance('ServiceInstance', stub)
    si.content.sessionManager.CloneSession(tk)
    return si


def session(jeton: str, guid: str):
    """ServiceInstance pyVmomi au nom de l'utilisateur ; (si, nom d'utilisateur)."""
    if not jeton:
        raise ErreurSession(401, 'session vSphere Client absente')
    cle = hashlib.sha256(f'{guid.lower()}|{jeton}'.encode()).hexdigest()
    with _verrou:
        e = _cache.get(cle)
        if e and e[0] > time.time():
            try:
                if e[1].content.sessionManager.currentSession:
                    return e[1], e[2]
            except Exception:
                pass
            _cache.pop(cle, None)
    vc = vcenter(guid)
    si = ouvrir(vc, ticket(vc, jeton))
    nom = si.content.sessionManager.currentSession.userName
    with _verrou:
        for k in [k for k, v in _cache.items() if v[0] < time.time()]:
            _cache.pop(k, None)
        _cache[cle] = (time.time() + DUREE, si, nom)
    return si, nom


def privileges(si, entite, privs: list[str]) -> dict[str, bool]:
    """Privilèges de la session courante (utilisateur du vSphere Client) sur une entité."""
    am = si.content.authorizationManager
    sk = si.content.sessionManager.currentSession.key
    r = am.HasPrivilegeOnEntity(entite, sk, privs)
    return dict(zip(privs, r))


def exiger(si, entite, privs: list[str]) -> None:
    manque = [p for p, ok in privileges(si, entite, privs).items() if not ok]
    if manque:
        raise ErreurSession(403, 'privilèges vCenter manquants sur ' + entite.name + ' : ' + ', '.join(manque))
