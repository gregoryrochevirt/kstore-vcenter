"""Serveurs physiques pilotés par leur BMC (Redfish) : Dell iDRAC 8 / 9, HPE iLO 5 / 6, et toute BMC Redfish standard.

Les chemins sont découverts par les liens Redfish (ServiceRoot → Systems / Managers → VirtualMedia), jamais écrits
en dur, avec deux dialectes pour ce que le standard ne couvre pas :
- licence du média virtuel — iDRAC : LicenseService/Licenses (DMTF) ou Managers/…/Oem/Dell/DellLicenses ; média
  virtuel inclus en Enterprise, Datacenter et Express for Blades (guide iDRAC 9 7.x, « Licensed features ») ; iLO :
  Managers/1 Oem.Hpe.License.LicenseString, média virtuel par URL réservé à iLO Advanced (et éditions supérieures) ;
- média virtuel — iDRAC 9 ≥ 6.00 : Systems/System.Embedded.1/VirtualMedia/{1,2} ; iDRAC 8, iDRAC 9 < 6.00 :
  Managers/iDRAC.Embedded.1/VirtualMedia/CD ; iLO : Managers/1/VirtualMedia/2 (MediaTypes CD/DVD). Action standard
  VirtualMedia.InsertMedia {Image, Inserted, WriteProtected}, réponse 204 ; EjectMedia {} ;
- démarrage unique : PATCH Systems/… Boot {BootSourceOverrideTarget: Cd, BootSourceOverrideEnabled: Once} ;
- alimentation : ComputerSystem.Reset, valeur choisie parmi ResetType@Redfish.AllowableValues.

TLS : empreinte SHA-256 du certificat de la BMC épinglée à l'enregistrement (certificat auto-signé usuel) ; toute
autre empreinte est refusée. Identifiants chiffrés au repos (crypto.chiffrer, AAD « bmc:<id> »).
Sources : github.com/dell/iDRAC-Redfish-Scripting (InsertEjectVirtualMediaREDFISH.py,
SetNextOneTimeBootDeviceREDFISH.py, IdracLicenseManagement*REDFISH.py), hewlettpackard.github.io/ilo-rest-api-docs
(iLO 5 / iLO 6), DMTF VirtualMedia.v1_6, ComputerSystem, Drive.Identifiers."""
from __future__ import annotations

import base64
import ipaddress
import json
import re
import secrets
import time

from . import crypto, store, tlspin

ADRESSE = re.compile(r'^[A-Za-z0-9.-]{1,253}$')
MAC = re.compile(r'^([0-9a-f]{2}:){5}[0-9a-f]{2}$')


class ErreurBmc(Exception):
    def __init__(self, detail: str, statut: int = 400, message_id: str = ''):
        super().__init__(detail)
        self.detail, self.statut, self.message_id = detail, statut, message_id


# ----------------------------------------------------------------------------------------------- client
class Redfish:
    def __init__(self, adresse: str, port: int, empreinte: str, utilisateur: str, mdp: str, timeout: float = 60):
        self.adresse, self.port, self.empreinte, self.timeout = adresse, port, empreinte, timeout
        self._auth = 'Basic ' + base64.b64encode(f'{utilisateur}:{mdp}'.encode()).decode()
        self._racine = None

    def requete(self, methode: str, chemin: str, corps=None) -> tuple[int, dict]:
        c = tlspin.ConnexionEpinglee(self.adresse, self.port, self.empreinte, timeout=self.timeout)
        try:
            b = json.dumps(corps).encode() if corps is not None else None
            h = {'Accept': 'application/json', 'Authorization': self._auth, 'OData-Version': '4.0'}
            if b is not None:
                h['Content-Type'] = 'application/json'
            c.request(methode, chemin, body=b, headers=h)
            r = c.getresponse()
            brut = r.read()
            try:
                j = json.loads(brut) if brut else {}
            except ValueError:
                j = {}
            return r.status, j
        finally:
            c.close()

    def get(self, chemin: str) -> dict:
        st, j = self.requete('GET', chemin)
        if st != 200:
            raise ErreurBmc(f'GET {chemin} : {message(j) or st}', st, message_id(j))
        return j

    def ecrire(self, methode: str, chemin: str, corps: dict) -> dict:
        st, j = self.requete(methode, chemin, corps)
        if st >= 300:
            raise ErreurBmc(f'{methode} {chemin} : {message(j) or st}', st, message_id(j))
        return j

    # --- découverte
    def racine(self) -> dict:
        if self._racine is None:
            self._racine = self.get('/redfish/v1')
        return self._racine

    def _membre(self, lien: str) -> str:
        m = self.get(lien).get('Members') or []
        if not m:
            raise ErreurBmc(f'{lien} : aucun membre')
        return m[0]['@odata.id']

    def systeme(self) -> str:
        return self._membre(self.racine()['Systems']['@odata.id'])

    def manager(self) -> str:
        return self._membre(self.racine()['Managers']['@odata.id'])


def message(j: dict) -> str:
    e = (j or {}).get('error') or {}
    ext = e.get('@Message.ExtendedInfo') or []
    return '; '.join(x.get('Message', '') for x in ext if x.get('Message')) or e.get('message', '')


def message_id(j: dict) -> str:
    e = (j or {}).get('error') or {}
    ext = e.get('@Message.ExtendedInfo') or []
    return next((x.get('MessageId', '') for x in ext if x.get('MessageId')), e.get('code', ''))


# ----------------------------------------------------------------------------------------------- dialectes
def famille(racine: dict, sys_: dict, mgr: dict) -> str:
    """idrac | ilo | redfish (standard)."""
    texte = json.dumps([racine.get('Vendor'), racine.get('Oem', {}).keys() if isinstance(racine.get('Oem'), dict)
                        else None, sys_.get('Manufacturer'), mgr.get('Model'), mgr.get('@odata.id')], default=str)
    if 'iDRAC' in texte or 'Dell' in texte:
        return 'idrac'
    if 'iLO' in texte or 'Hpe' in texte or 'HPE' in texte or 'Hewlett' in texte:
        return 'ilo'
    return 'redfish'


def licence(r: Redfish, fam: str, mgr_chemin: str, mgr: dict) -> dict:
    """{ok: True | False | None, detail}. None : licence non lisible (le montage dira si elle manque)."""
    if fam == 'idrac':
        noms = []
        for chemin in ('/redfish/v1/LicenseService/Licenses', mgr_chemin + '/Oem/Dell/DellLicenses'):
            try:
                for m in r.get(chemin).get('Members') or []:
                    try:
                        l_ = r.get(m['@odata.id'])
                    except ErreurBmc:
                        l_ = {}
                    noms.append(' '.join(str(l_.get(k) or '') for k in ('Id', 'Name', 'Description',
                                                                         'LicenseDescription')) or m['@odata.id'])
                break
            except ErreurBmc:
                continue
        else:
            return {'ok': None, 'detail': 'licences iDRAC non lisibles'}
        txt = ' / '.join(noms)
        ok = bool(re.search(r'Enterprise|Datacenter|Express for Blades', txt, re.I))
        return {'ok': ok, 'detail': txt or 'aucune licence (iDRAC Basic ou Express)'}
    if fam == 'ilo':
        lic = ((mgr.get('Oem') or {}).get('Hpe') or {}).get('License') or {}
        s = lic.get('LicenseString') or ''
        if not s:
            return {'ok': None, 'detail': 'licence iLO non lisible'}
        return {'ok': bool(re.search(r'Advanced|Premium|Scale-Out|Moonshot|Essentials', s, re.I)) and
                'Standard' not in s, 'detail': s + (f' ({lic.get("LicenseType")})' if lic.get('LicenseType') else '')}
    return {'ok': None, 'detail': 'BMC Redfish standard : licence non contrôlée'}


def media_cd(r: Redfish, sys_chemin: str, sys_: dict, mgr_chemin: str, mgr: dict) -> str | None:
    """Chemin du lecteur CD/DVD virtuel : sous le système d'abord (iDRAC 9 ≥ 6.00, DMTF récent), sinon sous le
    manager (iDRAC 8, iDRAC 9 < 6.00, iLO)."""
    for o in (sys_, mgr):
        lien = (o.get('VirtualMedia') or {}).get('@odata.id')
        if not lien:
            continue
        try:
            for m in r.get(lien).get('Members') or []:
                v = r.get(m['@odata.id'])
                if any(t in ('CD', 'DVD') for t in v.get('MediaTypes') or []):
                    return m['@odata.id']
        except ErreurBmc:
            continue
    return None


def _byid(identifiants: list, serie: str, modele: str) -> str | None:
    """Chemin /dev/disk/by-id/ stable vu par Linux : NAA → wwn-0x<naa> (disque SAS, volume RAID, disque virtuel)."""
    for i in identifiants or []:
        if (i.get('DurableNameFormat') or '').upper() in ('NAA', 'FC_WWN') and i.get('DurableName'):
            h = re.sub(r'[^0-9a-fA-F]', '', i['DurableName']).lower()
            if re.fullmatch(r'[0-9a-f]{16}|[0-9a-f]{32}', h):
                return '/dev/disk/by-id/wwn-0x' + h
        if (i.get('DurableNameFormat') or '').upper() == 'EUI' and i.get('DurableName'):
            h = re.sub(r'[^0-9a-fA-F]', '', i['DurableName']).lower()
            if re.fullmatch(r'[0-9a-f]{16}|[0-9a-f]{32}', h):
                return '/dev/disk/by-id/nvme-eui.' + h
    return None


def disques(r: Redfish, sys_: dict) -> list[dict]:
    """Disques physiques et volumes des contrôleurs (Storage DMTF)."""
    out = []
    lien = (sys_.get('Storage') or {}).get('@odata.id')
    if not lien:
        return out
    for ctl in r.get(lien).get('Members') or []:
        c = r.get(ctl['@odata.id'])
        for d in c.get('Drives') or []:
            try:
                x = r.get(d['@odata.id'])
            except ErreurBmc:
                continue
            # identifiant vu par Linux seulement pour un disque présenté tel quel (HBA, non-RAID, NVMe, disque virtuel) :
            # membre d'un volume RAID, Linux ne voit que le volume ; disque SATA, le NAA Redfish est l'adresse SAS du
            # port du contrôleur (relevé sur iDRAC 7 / PERC H710P : 4433221104000000), pas le WWN du disque
            vols = (x.get('Links') or {}).get('Volumes') or []
            proto = (x.get('Protocol') or '').upper()
            byid = None if vols or proto == 'SATA' else _byid(x.get('Identifiers'), x.get('SerialNumber') or '',
                                                              x.get('Model') or '')
            remarque = 'raid' if vols else ('sata' if proto == 'SATA' and not byid else '')
            volume = vols[0]['@odata.id'].rsplit('/', 1)[-1].split(':')[0] if vols else None
            out.append({'id': x.get('Id') or d['@odata.id'].rsplit('/', 1)[-1], 'type': 'disque',
                        'nom': x.get('Name') or '', 'controleur': c.get('Name') or c.get('Id') or '',
                        'taille': x.get('CapacityBytes'), 'modele': (x.get('Model') or '').strip(),
                        'serie': (x.get('SerialNumber') or '').strip(), 'media': x.get('MediaType'),
                        'byid': byid, 'remarque': remarque, 'volume': volume})
        vl = (c.get('Volumes') or {}).get('@odata.id')
        if vl:
            try:
                vols = r.get(vl).get('Members') or []
            except ErreurBmc:
                vols = []
            for v in vols:
                try:
                    x = r.get(v['@odata.id'])
                except ErreurBmc:
                    continue
                out.append({'id': x.get('Id') or v['@odata.id'].rsplit('/', 1)[-1], 'type': 'volume',
                            'nom': x.get('Name') or '', 'controleur': c.get('Name') or c.get('Id') or '',
                            'taille': x.get('CapacityBytes'), 'modele': x.get('RAIDType') or x.get('VolumeType') or '',
                            'serie': '', 'media': None, 'byid': _byid(x.get('Identifiers'), '', ''),
                            'remarque': '' if x.get('Identifiers') else 'sans_id', 'volume': None})
    return out


def cartes(r: Redfish, sys_: dict) -> list[dict]:
    out = []
    lien = (sys_.get('EthernetInterfaces') or {}).get('@odata.id')
    if not lien:
        return out
    for m in r.get(lien).get('Members') or []:
        try:
            x = r.get(m['@odata.id'])
        except ErreurBmc:
            continue
        mac = (x.get('PermanentMACAddress') or x.get('MACAddress') or '').lower()
        if MAC.fullmatch(mac):
            out.append({'id': x.get('Id') or m['@odata.id'].rsplit('/', 1)[-1], 'mac': mac,
                        'nom': x.get('Name') or '', 'lien': x.get('LinkStatus'), 'vitesse': x.get('SpeedMbps')})
    return out


def inventaire(r: Redfish) -> dict:
    racine = r.racine()
    sc, mc = r.systeme(), r.manager()
    s, m = r.get(sc), r.get(mc)
    fam = famille(racine, s, m)
    reset = (s.get('Actions') or {}).get('#ComputerSystem.Reset') or {}
    return {'famille': fam, 'fabricant': s.get('Manufacturer'), 'modele': s.get('Model'),
            'serie': s.get('SerialNumber'), 'alimentation': s.get('PowerState'),
            'bmc': {'modele': m.get('Model'), 'firmware': m.get('FirmwareVersion')},
            'systeme': sc, 'manager': mc, 'media': media_cd(r, sc, s, mc, m),
            'reset': reset.get('target'), 'reset_valeurs': reset.get('ResetType@Redfish.AllowableValues') or [],
            'licence': licence(r, fam, mc, m), 'disques': disques(r, s), 'cartes': cartes(r, s)}


# ----------------------------------------------------------------------------------------------- gestes
def inserer(r: Redfish, media: str, url: str) -> None:
    v = r.get(media)
    if v.get('Inserted'):
        ejecter(r, media)
    cible = ((v.get('Actions') or {}).get('#VirtualMedia.InsertMedia') or {}).get('target') or \
        media + '/Actions/VirtualMedia.InsertMedia'
    corps = {'Image': url, 'Inserted': True, 'WriteProtected': True}
    try:
        r.ecrire('POST', cible, corps)
    except ErreurBmc as e:
        if 'LIC' in e.message_id or 'LicenseKeyRequired' in e.message_id:
            raise ErreurBmc(f'licence du média virtuel absente ({e.message_id}) : iDRAC Enterprise / Datacenter ou '
                            f'iLO Advanced requis', 400, e.message_id) from None
        raise
    v = r.get(media)
    if not v.get('Inserted'):
        raise ErreurBmc(f'média virtuel non inséré après InsertMedia ({media})')


def ejecter(r: Redfish, media: str) -> None:
    v = r.get(media)
    if not v.get('Inserted'):
        return
    cible = ((v.get('Actions') or {}).get('#VirtualMedia.EjectMedia') or {}).get('target') or \
        media + '/Actions/VirtualMedia.EjectMedia'
    r.ecrire('POST', cible, {})


def demarrage_unique_cd(r: Redfish, systeme: str) -> None:
    r.ecrire('PATCH', systeme, {'Boot': {'BootSourceOverrideTarget': 'Cd', 'BootSourceOverrideEnabled': 'Once'}})


def annuler_demarrage(r: Redfish, systeme: str) -> None:
    r.ecrire('PATCH', systeme, {'Boot': {'BootSourceOverrideEnabled': 'Disabled', 'BootSourceOverrideTarget': 'None'}})


def alimenter(r: Redfish, inv: dict, redemarrer: bool) -> str:
    """Démarre le serveur (On) ; s'il est allumé, redémarrage forcé seulement si demandé. Rend le geste fait."""
    vals = inv.get('reset_valeurs') or ['On', 'ForceRestart']
    cible = inv.get('reset') or inv['systeme'] + '/Actions/ComputerSystem.Reset'
    etat = r.get(inv['systeme']).get('PowerState')
    if etat == 'On':
        if not redemarrer:
            raise ErreurBmc('serveur allumé : cocher « redémarrer le serveur » pour l\'installer')
        t = next((x for x in ('ForceRestart', 'PowerCycle', 'GracefulRestart') if x in vals), None)
        if not t:
            raise ErreurBmc(f'aucun redémarrage possible ({", ".join(vals)})')
    else:
        t = next((x for x in ('On', 'ForceOn', 'PushPowerButton') if x in vals), None)
        if not t:
            raise ErreurBmc(f'aucune mise sous tension possible ({", ".join(vals)})')
    r.ecrire('POST', cible, {'ResetType': t})
    return t


# ----------------------------------------------------------------------------------------------- BMC enregistrées
def valider_adresse(a: str) -> str:
    a = (a or '').strip()
    try:
        ipaddress.ip_address(a)
    except ValueError:
        if not ADRESSE.fullmatch(a):
            raise ErreurBmc('adresse de BMC invalide') from None
    return a


def enregistrer(adresse: str, port: int, utilisateur: str, mdp: str, empreinte: str, acteur: str) -> dict:
    adresse = valider_adresse(adresse)
    if not 1 <= int(port) <= 65535:
        raise ErreurBmc('port invalide')
    if not utilisateur or len(utilisateur) > 64 or not mdp or len(mdp) > 256:
        raise ErreurBmc('identifiants de la BMC requis')
    empreinte = tlspin.normaliser(empreinte)
    r = Redfish(adresse, int(port), empreinte, utilisateur, mdp, timeout=30)
    try:
        inv = inventaire(r)
    except OSError as e:
        raise ErreurBmc(f'{adresse} injoignable : {e}', 502) from None
    if inv is None:
        raise ErreurBmc('inventaire vide')
    ex = store.q('SELECT id FROM bmc WHERE adresse=? AND port=?', (adresse, int(port)))
    bid = ex[0]['id'] if ex else secrets.token_hex(8)
    blob = crypto.chiffrer(json.dumps({'utilisateur': utilisateur, 'mdp': mdp}), f'bmc:{bid}')
    store.x('INSERT INTO bmc(id, adresse, port, empreinte, identifiants, famille, modele, serie, cree_par, cree_le) '
            'VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET empreinte=excluded.empreinte, '
            'identifiants=excluded.identifiants, famille=excluded.famille, modele=excluded.modele, serie=excluded.serie',
            (bid, adresse, int(port), empreinte, blob, inv['famille'], inv['modele'] or '', inv['serie'] or '',
             acteur, time.time()))
    store.audit(acteur, 'bmc.enregistrer', f'{adresse}:{port}', detail={'famille': inv['famille'],
                                                                       'modele': inv['modele']})
    return {**publier(lire(bid)), 'inventaire': inv}


def publier(b: dict) -> dict:
    return {k: b[k] for k in ('id', 'adresse', 'port', 'empreinte', 'famille', 'modele', 'serie', 'cree_par',
                              'cree_le')}


def lire(bid: str) -> dict:
    r = store.q('SELECT * FROM bmc WHERE id=?', (bid,))
    if not r:
        raise ErreurBmc('BMC inconnue', 404)
    return r[0]


def lister() -> list[dict]:
    return [publier(b) for b in store.q('SELECT * FROM bmc ORDER BY adresse')]


def client(bid: str, timeout: float = 60) -> Redfish:
    b = lire(bid)
    ids = json.loads(crypto.dechiffrer(b['identifiants'], f'bmc:{bid}'))
    return Redfish(b['adresse'], b['port'], b['empreinte'], ids['utilisateur'], ids['mdp'], timeout)


def retirer(bid: str, acteur: str) -> None:
    b = lire(bid)
    store.x('DELETE FROM bmc WHERE id=?', (bid,))
    store.audit(acteur, 'bmc.retirer', f'{b["adresse"]}:{b["port"]}')
