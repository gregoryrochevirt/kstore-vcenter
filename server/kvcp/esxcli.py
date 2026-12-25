"""Commandes esxcli d'un hôte ESXi, exécutées au travers de vCenter avec la session de l'utilisateur.

Mécanisme de govc (« govc host.esxcli », govmomi cli/esx) : HostSystem.RetrieveManagedMethodExecuter rend un objet
ReflectManagedMethodExecuter dont la méthode ExecuteSoap appelle « vim.EsxCLI.<espace>.<commande> » sur l'objet
« ha-cli-handler-<espace> », version « urn:vim25/5.0 » ; chaque argument est encodé « <nom>valeur</nom> ». Ces deux
méthodes ne sont pas décrites dans pyVmomi : l'appel SOAP est écrit ici, sur la connexion TLS épinglée du vCenter,
avec le cookie de la session clonée de l'utilisateur (aucun autre compte, droits de l'utilisateur appliqués)."""
from __future__ import annotations

import html
import xml.etree.ElementTree as ET

from . import tlspin, vcsession

NS = {'s': 'http://schemas.xmlsoap.org/soap/envelope/', 'v': 'urn:vim25', 'r': 'urn:reflect'}
XSI = '{http://www.w3.org/2001/XMLSchema-instance}type'


class ErreurEsxcli(Exception):
    pass


def _enveloppe(corps: str) -> bytes:
    return ('<?xml version="1.0" encoding="UTF-8"?><soapenv:Envelope '
            'xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:xsi='
            '"http://www.w3.org/2001/XMLSchema-instance"><soapenv:Body>' + corps +
            '</soapenv:Body></soapenv:Envelope>').encode()


def _soap(si, guid: str, corps: str) -> ET.Element:
    vc = vcsession.vcenter(guid)
    c = tlspin.ConnexionEpinglee(vc['hote'], vc['port'], vc['empreinte'], timeout=60)
    try:
        c.request('POST', '/sdk', body=_enveloppe(corps),
                  headers={'Content-Type': 'text/xml; charset=utf-8', 'SOAPAction': '"urn:vim25/8.0.3.0"',
                           'Cookie': si._stub.cookie})
        r = c.getresponse()
        brut = r.read()
    finally:
        c.close()
    try:
        x = ET.fromstring(brut)
    except ET.ParseError:
        raise ErreurEsxcli(f'réponse SOAP illisible ({r.status})') from None
    f = x.find('.//s:Fault', NS)
    if f is not None:
        raise ErreurEsxcli((f.findtext('faultstring') or 'erreur SOAP').strip())
    return x


def arguments(**kw) -> str:
    """Arguments ExecuteSoap : un élément par argument, valeur « <nom>v</nom> » (listes : un élément par valeur).
    Ordre des paramètres déclarés par la commande (alphabétique dans CLIInfo), sinon « parameter was not correct »."""
    out = []
    for nom, v in sorted(kw.items()):
        if v is None:
            continue
        vals = v if isinstance(v, (list, tuple)) else [v]
        enc = ''.join(f'<{nom}>{html.escape(str(x).lower() if isinstance(x, bool) else str(x))}</{nom}>'
                      for x in vals)
        out.append(f'<argument><name>{nom}</name><val>{html.escape(enc)}</val></argument>')
    return ''.join(out)


def _valeur(e: ET.Element):
    """Décode le résultat esxcli en dict / list / str : « ArrayOf… » (xsi:type) → liste, DataObject → dict, élément
    répété → liste, feuille → texte."""
    enfants = list(e)
    if (e.get(XSI) or '').startswith('ArrayOf'):
        return [_valeur(c) for c in enfants]
    if not enfants:
        return (e.text or '').strip()
    out = {}
    for c in enfants:
        k = c.tag.split('}')[-1]
        v = _valeur(c)
        if k in out:
            out[k] = out[k] if isinstance(out[k], list) else [out[k]]
            out[k].append(v)
        else:
            out[k] = v
    return out


def message_faute(fault: ET.Element) -> str:
    """Message d'une faute esxcli : <errMsg> du LocalizedMethodFault encodé dans le texte de la faute."""
    brut = ''.join(fault.itertext())
    try:
        x = ET.fromstring(brut[brut.index('<obj'):]) if '<obj' in brut else None
    except ET.ParseError:
        x = None
    if x is not None:
        msgs = [t.text.strip() for t in x.iter() if t.tag.split('}')[-1] == 'errMsg' and t.text and t.text.strip()]
        if msgs:
            return ' ; '.join(msgs)[:500]
    return ' '.join(brut.split())[:500]


def premier(r):
    """Premier objet d'une réponse esxcli (liste d'un seul DataObject le plus souvent)."""
    if isinstance(r, list):
        return r[0] if r else {}
    return r if isinstance(r, dict) else {}


def executer(si, guid: str, hote, commande: list[str], **kw):
    """esxcli <commande...> --arg=valeur sur l'hôte (objet pyVmomi). Rend la réponse décodée."""
    if len(commande) < 2:
        raise ErreurEsxcli('commande esxcli incomplète')
    x = _soap(si, guid, f'<RetrieveManagedMethodExecuter xmlns="urn:vim25"><_this type="HostSystem">'
                        f'{hote._moId}</_this></RetrieveManagedMethodExecuter>')
    mme = x.find('.//v:returnval', NS)
    if mme is None or not (mme.text or '').strip():
        raise ErreurEsxcli('exécuteur esxcli indisponible sur ' + hote.name)
    moid = 'ha-cli-handler-' + '-'.join(commande[:-1])
    methode = 'vim.EsxCLI.' + '.'.join(commande)
    x = _soap(si, guid, f'<ExecuteSoap xmlns="urn:vim25"><_this type="ReflectManagedMethodExecuter">'
                        f'{html.escape(mme.text.strip())}</_this><moid>{moid}</moid><version>urn:vim25/5.0'
                        f'</version><method>{methode}</method>{arguments(**kw)}</ExecuteSoap>')
    rv = x.find('.//v:returnval', NS)
    if rv is None:
        return None
    fault = rv.find('r:fault', NS)
    if fault is not None:
        raise ErreurEsxcli(f'esxcli {" ".join(commande)} : {message_faute(fault)}')
    rep = rv.findtext('r:response', default='', namespaces=NS)
    if not rep.strip():
        return None
    try:
        r = ET.fromstring(rep)
    except ET.ParseError:
        return rep.strip()
    return _valeur(r)
