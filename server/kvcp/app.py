"""Serveur du plugin (HTTPS) : manifeste plugin.json, interface (iframe du vSphere Client), API du plugin, page
d'administration de l'appliance (enregistrement dans vCenter)."""
from __future__ import annotations

import json
import os
import re
import shutil
import time

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pyVmomi import vim, vmodl

from . import (EXTENSION_KEY, __version__, admin, config, deploy, esxcli, kstore, manifest, operations, ova, planif,
               bmc, physique, provision, qr, reseau, store, systemes, tlspin, vcops, vcsession)

app = FastAPI(title='kstore vCenter Plugin', version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
STATIC = os.path.join(os.path.dirname(__file__), 'static')
UI = os.path.join(STATIC, 'ui')
BASE = '/kvcp'

PRIV_SYSTEMES = 'KstoreVcenter.Systemes'
PRIV_PROVISION = 'KstoreVcenter.Provisionner'
PRIV_DEPLOYER = 'KstoreVcenter.Deployer'


@app.on_event('startup')
def _demarrage():
    operations.reprise_au_demarrage()
    planif.demarrer()


@app.middleware('http')
async def entetes(request: Request, call_next):
    resp = await call_next(request)
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Referrer-Policy'] = 'no-referrer'
    resp.headers['Strict-Transport-Security'] = 'max-age=31536000'
    if request.url.path.startswith(BASE + '/api') or request.url.path.startswith('/admin/api'):
        resp.headers['Cache-Control'] = 'no-store'
    return resp


# ----------------------------------------------------------------------------------------------- erreurs
@app.exception_handler(vcsession.ErreurSession)
async def _e1(_, e):
    return JSONResponse({'detail': e.detail}, e.statut)


@app.exception_handler(systemes.ErreurSysteme)
async def _e2(_, e):
    return JSONResponse({'detail': e.detail, **e.donnees}, e.statut)


@app.exception_handler(provision.Refus)
async def _e3(_, e):
    return JSONResponse({'detail': e.detail, **e.donnees}, e.statut)


@app.exception_handler(kstore.ErreurKstore)
async def _e4(_, e):
    return JSONResponse({'detail': f'kstore : {e.detail}'}, 502 if e.statut >= 500 else e.statut)


@app.exception_handler(vcops.ErreurVc)
async def _e5(_, e):
    return JSONResponse({'detail': str(e)}, 400)


@app.exception_handler(vmodl.MethodFault)
async def _e6(_, e):
    statut = 403 if isinstance(e, vim.fault.NoPermission) else 400
    return JSONResponse({'detail': f'vCenter : {e.msg or type(e).__name__}'}, statut)


@app.exception_handler(deploy.ErreurDeploiement)
async def _e7(_, e):
    return JSONResponse({'detail': str(e)}, 400)


@app.exception_handler(ova.ErreurOva)
async def _e8(_, e):
    return JSONResponse({'detail': str(e)}, 400)


@app.exception_handler(planif.ErreurPolitique)
async def _e9(_, e):
    return JSONResponse({'detail': e.detail}, 400)


@app.exception_handler(esxcli.ErreurEsxcli)
async def _e10(_, e):
    return JSONResponse({'detail': str(e)}, 400)


@app.exception_handler(bmc.ErreurBmc)
async def _e11(_, e):
    return JSONResponse({'detail': e.detail, 'message_id': e.message_id}, e.statut if 400 <= e.statut < 600 else 400)


@app.exception_handler(physique.ErreurPhysique)
async def _e12(_, e):
    return JSONResponse({'detail': str(e)}, 400)


@app.get(BASE + '/media/{jeton}.iso')
def media_iso(jeton: str):
    """ISO kstore d'un serveur physique en cours d'installation, lue par sa BMC (média virtuel). Pas de session
    vSphere (la BMC n'en a pas) : jeton aléatoire de 256 bits, propre à l'opération, révoqué à la fin ; requêtes Range
    servies par FileResponse."""
    if not re.fullmatch(r'[A-Za-z0-9_-]{40,64}', jeton):
        raise HTTPException(404)
    p = physique.media(jeton)
    if not p:
        raise HTTPException(404)
    return FileResponse(p, media_type='application/x-iso9660-image', filename='kstore.iso')


# ----------------------------------------------------------------------------------------------- manifeste, UI
@app.get(BASE + '/plugin.json')
def plugin_json():
    return JSONResponse(manifest.manifeste(), headers={'Cache-Control': 'no-cache'})


@app.get(BASE + '/ui/{chemin:path}')
def ui(chemin: str):
    p = os.path.realpath(os.path.join(UI, chemin or 'index.html'))
    if not p.startswith(os.path.realpath(UI) + os.sep) or not os.path.isfile(p):
        p = os.path.join(UI, 'index.html')
    if not os.path.isfile(p):
        raise HTTPException(404, 'interface non construite')
    h = {'Cache-Control': 'no-cache'} if p.endswith('.html') else {'Cache-Control': 'public, max-age=3600'}
    return FileResponse(p, headers=h)


@app.get(BASE + '/assets/{nom}')
def assets(nom: str):
    p = os.path.join(STATIC, 'assets', os.path.basename(nom))
    if not os.path.isfile(p):
        raise HTTPException(404)
    return FileResponse(p)


@app.get('/')
def racine():
    return RedirectResponse(BASE + '/ui/index.html#/appliance', 302)


@app.get('/health')
def sante():
    return {'ok': True, 'version': __version__}


# ----------------------------------------------------------------------------------------------- contexte vSphere
class Ctx:
    def __init__(self, si, utilisateur: str, guid: str):
        self.si, self.utilisateur, self.guid = si, utilisateur, guid

    @property
    def racine(self):
        return self.si.content.rootFolder

    def objet(self, urn: str):
        t, moid, g = vcops.analyser_urn(urn)
        if g.lower() != self.guid.lower():
            raise HTTPException(400, 'objet d\'un autre vCenter que celui de la session')
        return vcops.objet(self.si, urn)

    def exiger(self, entite, privs):
        vcsession.exiger(self.si, entite, privs)


def ctx(x_kvcp_session: str = Header(default=''), x_kvcp_vc: str = Header(default='')) -> Ctx:
    if not re.fullmatch(r'[0-9A-Fa-f-]{36}', x_kvcp_vc or ''):
        raise HTTPException(400, 'GUID du vCenter absent')
    si, nom = vcsession.session(x_kvcp_session, x_kvcp_vc)
    return Ctx(si, nom, x_kvcp_vc)


@app.get(BASE + '/api/contexte')
def contexte(c: Ctx = Depends(ctx)):
    privs = vcsession.privileges(c.si, c.racine, [PRIV_SYSTEMES, PRIV_PROVISION, PRIV_DEPLOYER])
    return {'utilisateur': c.utilisateur, 'vcenter': c.guid, 'version': __version__, 'privileges': privs,
            'vcenter_version': c.si.content.about.version}


# ----------------------------------------------------------------------------------------------- systèmes kstore
@app.get(BASE + '/api/systemes')
def systemes_liste(rafraichir: int = 0, c: Ctx = Depends(ctx)):
    if rafraichir:
        return [systemes.rafraichir(s['id'], c.utilisateur) for s in systemes.lister()]
    return systemes.lister()


@app.post(BASE + '/api/systemes/sonder')
def systemes_sonder(body: dict = Body(...), c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_SYSTEMES])
    return systemes.sonder(str(body.get('adresse', '')), int(body.get('port') or 443))


@app.post(BASE + '/api/systemes')
def systemes_ajout(body: dict = Body(...), c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_SYSTEMES])
    return systemes.ajouter(str(body.get('adresse', '')), int(body.get('port') or 443), str(body.get('jeton', '')),
                            str(body.get('empreinte', '')), c.utilisateur)


@app.post(BASE + '/api/systemes/{sid}/rafraichir')
def systemes_rafraichir(sid: str, c: Ctx = Depends(ctx)):
    return systemes.rafraichir(sid, c.utilisateur)


@app.put(BASE + '/api/systemes/{sid}/jeton')
def systemes_jeton(sid: str, body: dict = Body(...), c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_SYSTEMES])
    return systemes.changer_jeton(sid, str(body.get('jeton', '')), c.utilisateur)


@app.delete(BASE + '/api/systemes/{sid}')
def systemes_retrait(sid: str, c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_SYSTEMES])
    systemes.retirer(sid, c.utilisateur)
    return {'ok': True}


@app.get(BASE + '/api/systemes/{sid}/datastores')
def systemes_datastores(sid: str, c: Ctx = Depends(ctx)):
    return systemes.client(sid, c.utilisateur).datastores()


# ----------------------------------------------------------------------------------------------- vues contextuelles
def _datastores_de(o) -> list:
    if isinstance(o, vim.Datastore):
        return [o]
    if isinstance(o, (vim.ComputeResource, vim.HostSystem)):
        vus = {}
        for h in vcops.hotes_de(o):
            for d in h.datastore:
                vus[d._moId] = d
        return list(vus.values())
    if isinstance(o, vim.Datacenter):
        return list(o.datastore)
    raise HTTPException(400, 'objet non pris en charge')


@app.get(BASE + '/api/vue')
def vue(objet: str, c: Ctx = Depends(ctx)):
    o = c.objet(objet)
    ds = provision.correspondance(c.si, c.guid, _datastores_de(o), c.utilisateur)
    out = {'objet': {'id': objet, 'nom': o.name, 'type': o._wsdlName}, 'datastores': ds,
           'systemes': systemes.lister()}
    if isinstance(o, (vim.ComputeResource, vim.HostSystem)):
        out['hotes'] = [vcops.infos_hote(h, c.guid) for h in vcops.hotes_de(o)]
    if isinstance(o, vim.Datastore):
        d = ds[0]
        out['vms'] = vcops.vms_sur(o)
        out['vms_allumees'] = provision.vms_allumees(o)
        if d['kstore']:
            k = systemes.client(d['kstore']['systeme'], c.utilisateur)
            out['snapshots'] = k.snapshots(d['kstore']['nom'])
        cl = {vcops.cluster_de(m.key) for m in o.host} - {None}
        out['clusters'] = [{'id': vcops.urn(x, c.guid), 'nom': x.name} for x in cl]
    return out


@app.get(BASE + '/api/datastores')
def datastores_tous(c: Ctx = Depends(ctx)):
    v = c.si.content.viewManager.CreateContainerView(c.racine, [vim.Datastore], True)
    try:
        liste = list(v.view)
    finally:
        v.Destroy()
    return [d for d in provision.correspondance(c.si, c.guid, liste, c.utilisateur) if d['kstore']]


# ----------------------------------------------------------------------------------------------- provisionnement
def _lancer(type_, objet, c: Ctx, fn):
    return {'operation': operations.lancer(type_, objet, c.utilisateur, c.guid, fn)}


@app.post(BASE + '/api/datastores')
def datastore_creer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    cible = c.objet(str(body.get('cible', '')))
    c.exiger(cible, [PRIV_PROVISION, 'Host.Config.Storage'])
    sid = str(body.get('systeme', ''))
    systemes.lire(sid)
    nom = str(body.get('nom', ''))
    return _lancer('datastore.creer', nom, c, lambda op: provision.creer(
        op, c.si, cible, sid, nom, str(body.get('protocole', '')), int(body.get('taille_gio') or 0),
        str(body.get('support', '')), bool(body.get('fin', True)), body.get('serveur') or None, c.utilisateur))


@app.post(BASE + '/api/datastores/agrandir')
def datastore_agrandir(body: dict = Body(...), c: Ctx = Depends(ctx)):
    ds = c.objet(str(body.get('datastore', '')))
    c.exiger(ds, [PRIV_PROVISION, 'Datastore.Config'])
    t = int(body.get('taille_gio') or 0)
    return _lancer('datastore.agrandir', ds.name, c, lambda op: provision.agrandir(op, c.si, c.guid, ds, t,
                                                                                    c.utilisateur))


@app.post(BASE + '/api/datastores/presenter')
def datastore_presenter(body: dict = Body(...), c: Ctx = Depends(ctx)):
    ds = c.objet(str(body.get('datastore', '')))
    cible = c.objet(str(body.get('cible', '')))
    c.exiger(cible, [PRIV_PROVISION, 'Host.Config.Storage'])
    return _lancer('datastore.presenter', ds.name, c, lambda op: provision.presenter(op, c.si, c.guid, ds, cible,
                                                                                      c.utilisateur))


@app.post(BASE + '/api/datastores/supprimer')
def datastore_supprimer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    ds = c.objet(str(body.get('datastore', '')))
    c.exiger(ds, [PRIV_PROVISION, 'Datastore.Delete'])
    vms = vcops.vms_sur(ds)
    if vms:     # refus immédiat, avant toute opération
        raise provision.Refus(409, f'{ds.name} contient {len(vms)} VM ou modèle(s) : suppression refusée',
                              {'vms': vms})
    conf = str(body.get('confirmer', ''))
    return _lancer('datastore.supprimer', ds.name, c, lambda op: provision.supprimer(op, c.si, c.guid, ds, conf,
                                                                                      c.utilisateur))


@app.get(BASE + '/api/datastores/snapshots')
def snapshots_liste(datastore: str, c: Ctx = Depends(ctx)):
    ds = c.objet(datastore)
    _, kd = provision.trouver(c.si, c.guid, ds, c.utilisateur)
    return systemes.client(kd['systeme'], c.utilisateur).snapshots(kd['nom'])


@app.post(BASE + '/api/datastores/snapshots')
def snapshots_prendre(body: dict = Body(...), c: Ctx = Depends(ctx)):
    ds = c.objet(str(body.get('datastore', '')))
    c.exiger(ds, [PRIV_PROVISION])
    _, kd = provision.trouver(c.si, c.guid, ds, c.utilisateur)
    k = systemes.client(kd['systeme'], c.utilisateur)
    nom = body.get('nom') or None
    if nom and not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{0,40}', nom):
        raise HTTPException(400, 'nom de snapshot : minuscules, chiffres, « _ », « . » et « - »')
    def prendre(op):
        op.etape(f'kstore : snapshot de {kd["volume"]}', 20)
        r = k.attendre(k.prendre_snapshot(kd['nom'], nom), op.log)
        if r.get('nom'):                          # création synchrone : snapshot rendu directement
            op.log(f'snapshot {r["nom"]} créé sur {kd["volume"]}')
        return r
    return _lancer('snapshot.prendre', ds.name, c, prendre)


@app.post(BASE + '/api/datastores/snapshots/supprimer')
def snapshots_supprimer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    ds = c.objet(str(body.get('datastore', '')))
    c.exiger(ds, [PRIV_PROVISION])
    _, kd = provision.trouver(c.si, c.guid, ds, c.utilisateur)
    k = systemes.client(kd['systeme'], c.utilisateur)
    snap = str(body.get('snapshot', ''))
    def supprimer(op):
        op.etape(f'kstore : suppression du snapshot {snap} de {kd["volume"]}', 20)
        r = k.attendre(k.supprimer_snapshot(kd['nom'], snap), op.log)
        op.log(f'snapshot {snap} supprimé')
        return r
    return _lancer('snapshot.supprimer', f'{ds.name}@{snap}', c, supprimer)


@app.post(BASE + '/api/datastores/snapshots/restaurer')
def snapshots_restaurer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    ds = c.objet(str(body.get('datastore', '')))
    c.exiger(ds, [PRIV_PROVISION])
    on = provision.vms_allumees(ds)
    if on:
        raise provision.Refus(409, f'{len(on)} VM allumée(s) sur {ds.name} : les éteindre avant de restaurer',
                              {'vms': on})
    snap, conf = str(body.get('snapshot', '')), str(body.get('confirmer', ''))
    return _lancer('snapshot.restaurer', f'{ds.name}@{snap}', c,
                   lambda op: provision.restaurer(op, c.si, c.guid, ds, snap, conf, c.utilisateur))


# ----------------------------------------------------------------------------------------------- politiques de snapshots
def _ds_kstore(c: Ctx, urn: str):
    ds = c.objet(urn)
    if not isinstance(ds, vim.Datastore):
        raise HTTPException(400, 'datastore attendu')
    _, kd = provision.trouver(c.si, c.guid, ds, c.utilisateur)
    return ds, kd


@app.get(BASE + '/api/politique')
def politique_lire(datastore: str, c: Ctx = Depends(ctx)):
    ds, kd = _ds_kstore(c, datastore)
    p = planif.politique(kd['systeme'], kd['nom'])
    return {'politique': p, 'executions': planif.executions(p['id']) if p else [],
            'auto': sorted(planif.snapshots_auto(kd['systeme'], kd['nom'])),
            'snapshots_possibles': bool(kd.get('snapshots_possibles', True))}


@app.put(BASE + '/api/politique')
def politique_enregistrer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    ds, kd = _ds_kstore(c, str(body.get('datastore', '')))
    c.exiger(ds, [PRIV_PROVISION])
    if not kd.get('snapshots_possibles', True):
        raise HTTPException(422, f'{ds.name} : snapshots kstore impossibles (volume ni fin ni ZFS)')
    return planif.enregistrer(kd['systeme'], kd['nom'], ds.name, body, c.utilisateur)


@app.delete(BASE + '/api/politique')
def politique_supprimer(datastore: str, c: Ctx = Depends(ctx)):
    ds, kd = _ds_kstore(c, datastore)
    c.exiger(ds, [PRIV_PROVISION])
    planif.supprimer(kd['systeme'], kd['nom'], c.utilisateur)
    return {'ok': True}


@app.post(BASE + '/api/politique/executer')
def politique_executer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    """Exécution immédiate de la politique (snapshot + rétention), hors calendrier."""
    ds, kd = _ds_kstore(c, str(body.get('datastore', '')))
    c.exiger(ds, [PRIV_PROVISION])
    p = planif.politique(kd['systeme'], kd['nom'])
    if not p:
        raise HTTPException(404, f'{ds.name} : aucune politique de snapshots')
    store.audit(c.utilisateur, 'politique.executer', ds.name)
    return planif.executer(p)


# ----------------------------------------------------------------------------------------------- capacité
@app.get(BASE + '/api/capacite/reglages')
def capacite_reglages(c: Ctx = Depends(ctx)):
    return planif.reglages_capacite()


@app.put(BASE + '/api/capacite/reglages')
def capacite_regler(body: dict = Body(...), c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_SYSTEMES])
    return planif.regler_capacite(body, c.utilisateur)


@app.get(BASE + '/api/capacite/series')
def capacite_series(systeme: str, c: Ctx = Depends(ctx)):
    systemes.lire(systeme)
    return planif.series(systeme)


@app.get(BASE + '/api/capacite')
def capacite(systeme: str, type: str = 'systeme', cle: str = '', jours: float = 7, c: Ctx = Depends(ctx)):
    systemes.lire(systeme)
    if type not in ('systeme', 'support', 'datastore'):
        raise HTTPException(400, 'type : systeme, support ou datastore')
    jours = min(max(jours, 0.04), 1825)
    return planif.historique(systeme, type, cle, time.time() - jours * 86400)


@app.post(BASE + '/api/capacite/relever')
def capacite_relever(c: Ctx = Depends(ctx)):
    """Relevé immédiat (sans attendre l'intervalle)."""
    c.exiger(c.racine, [PRIV_SYSTEMES])
    return {'points': planif.relever()}


# ----------------------------------------------------------------------------------------------- récupération d'espace
@app.get(BASE + '/api/unmap')
def unmap_lire(datastore: str, c: Ctx = Depends(ctx)):
    ds = c.objet(datastore)
    return {'unmap': vcops.unmap_infos(ds), 'bornes': {'min': vcops.UNMAP_MIN, 'max': vcops.UNMAP_MAX}}


@app.put(BASE + '/api/unmap')
def unmap_regler(body: dict = Body(...), c: Ctx = Depends(ctx)):
    ds = c.objet(str(body.get('datastore', '')))
    c.exiger(ds, ['Datastore.Config'])
    h = vcops.hote_montant(ds)
    c.exiger(h, ['Host.Config.Storage'])
    v = vcops.regler_unmap(h, ds, body)
    store.audit(c.utilisateur, 'unmap.regler', ds.name, 'ok', v)
    return {'unmap': vcops.unmap_infos(ds)}


@app.post(BASE + '/api/unmap/recuperer')
def unmap_recuperer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    ds = c.objet(str(body.get('datastore', '')))
    h = vcops.hote_montant(ds)
    c.exiger(h, ['Host.Config.Storage'])
    if not vcops.unmap_infos(ds):
        raise HTTPException(400, f'{ds.name} : récupération d\'espace réservée aux datastores VMFS')
    try:
        _, kd = provision.trouver(c.si, c.guid, ds, c.utilisateur)
    except provision.Refus:
        kd = None

    def fn(op):
        k = systemes.client(kd['systeme'], c.utilisateur) if kd else None

        def utilise():
            if not k:
                return None
            d = next((x for x in k.datastores().get('datastores') or [] if x['nom'] == kd['nom']), None)
            return d.get('utilise_octets') if d else None
        avant = utilise()
        if avant is not None:
            op.log(f'kstore : {kd["volume"]} utilise {avant} octets dans le pool fin avant la récupération')
        op.etape(f'{h.name} : récupération de l\'espace libre de {ds.name} (UNMAP)', 20)
        t = vcops.recuperer_maintenant(h, ds)
        deploy._attendre_tache(t, f'UNMAP {ds.name}')
        op.etape('relevé de l\'espace côté kstore', 90)
        apres = None
        for _ in range(10):                  # le pool fin met à jour son occupation après les DISCARD
            time.sleep(3)
            apres = utilise()
            if avant is None or apres is None or apres < avant:
                break
        res = {'datastore': ds.name, 'hote': h.name, 'avant_octets': avant, 'apres_octets': apres,
               'recupere_octets': (avant - apres) if (avant is not None and apres is not None) else None}
        if res['recupere_octets'] is not None:
            op.log(f'kstore : {apres} octets utilisés après, {res["recupere_octets"]} octets rendus au pool fin')
        return res
    return _lancer('unmap.recuperer', ds.name, c, fn)


# ----------------------------------------------------------------------------------------------- bonnes pratiques réseau
def _kstore_reseau(c: Ctx) -> tuple[set, set, dict]:
    """LUN (naa), portails iSCSI et MTU par adresse des systèmes kstore enregistrés."""
    naa, portails, mtu = set(), set(), {}
    for s in systemes.lister():
        try:
            k = systemes.client(s['id'], c.utilisateur)
            for d in k.datastores().get('datastores') or []:
                if d.get('iscsi'):
                    naa.add(d['iscsi']['naa'])
                    portails.update(p.rsplit(':', 1)[0] for p in d['iscsi'].get('portails') or [])
            for a in k.systeme().get('adresses') or []:
                if a.get('mtu'):
                    mtu[a['adresse']] = a['mtu']
                if a.get('role') in ('ha', 'storage'):
                    portails.add(a['adresse'])
        except Exception:  # noqa: BLE001 — système injoignable : ignoré dans l'analyse
            continue
    return naa, portails, mtu


@app.get(BASE + '/api/reseau')
def reseau_analyser(objet: str, ping: int = 1, c: Ctx = Depends(ctx)):
    o = c.objet(objet)
    naa, portails, mtu = _kstore_reseau(c)
    return [reseau.analyser(c.si, c.guid, h, naa, portails, mtu, bool(ping))
            for h in vcops.hotes_de(o) if h.runtime.connectionState == 'connected']


@app.post(BASE + '/api/reseau')
def reseau_appliquer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    o = c.objet(str(body.get('objet', '')))
    choix = body.get('choix') or {}
    hotes = [h for h in vcops.hotes_de(o) if h.runtime.connectionState == 'connected' and h.name in choix]
    if not hotes:
        raise HTTPException(400, 'aucun élément confirmé')
    for h in hotes:
        c.exiger(h, ['Host.Config.Storage', 'Host.Config.Network'])
    naa, portails, _ = _kstore_reseau(c)

    def fn(op):
        out = {}
        for i, h in enumerate(hotes):
            op.etape(f'{h.name} : liaison de ports, politique de chemins, règle SATP', 100 * i // len(hotes))
            faits = reseau.appliquer(c.si, c.guid, h, choix[h.name] or {}, naa, portails)
            op.log(f'{h.name} : ' + (', '.join(faits) if faits else 'déjà conforme'))
            out[h.name] = faits
        return out
    return _lancer('reseau.appliquer', o.name, c, fn)


# ----------------------------------------------------------------------------------------------- vue VM
@app.get(BASE + '/api/vm')
def vue_vm(objet: str, c: Ctx = Depends(ctx)):
    vm = c.objet(objet)
    if not isinstance(vm, vim.VirtualMachine):
        raise HTTPException(400, 'machine virtuelle attendue')
    disques = vcops.disques_vm(vm)
    dss = {d['datastore']._moId: d['datastore'] for d in disques if d['datastore'] is not None}
    corr = {x['id']: x for x in provision.correspondance(c.si, c.guid, list(dss.values()), c.utilisateur)}
    infos_sys, snaps = {}, {}
    for x in corr.values():
        kd = x['kstore']
        if not kd:
            continue
        sid = kd['systeme']
        if sid not in infos_sys:
            try:
                k = systemes.client(sid, c.utilisateur)
                si_ = k.systeme()
                ha = si_.get('ha') or {}
                infos_sys[sid] = {'nom': kd['nom_systeme'], 'hostname': si_.get('hostname'),
                                  'version': si_.get('version'), 'ha': ha or None,
                                  'noeud_actif': (ha.get('noeud') if ha.get('role') == 'actif' else ha.get('pair'))
                                  if ha else si_.get('hostname'), 'adresse': k.adresse}
            except Exception as e:  # noqa: BLE001
                infos_sys[sid] = {'nom': kd['nom_systeme'], 'erreur': str(e)}
        try:
            snaps[x['id']] = systemes.client(sid, c.utilisateur).snapshots(kd['nom'])
        except Exception:  # noqa: BLE001
            snaps[x['id']] = None
    out = []
    for d in disques:
        ds = d.pop('datastore')
        x = corr.get(vcops.urn(ds, c.guid)) if ds is not None else None
        kd = x['kstore'] if x else None
        out.append({**d, 'datastore': {'id': x['id'], 'nom': x['nom'], 'type': x['type']} if x else None,
                    'kstore': {'systeme': infos_sys.get(kd['systeme']), 'volume': kd.get('volume'), 'nom': kd['nom'],
                               'protocole': kd.get('protocole'), 'nfs': kd.get('nfs'), 'iscsi': kd.get('iscsi'),
                               'snapshots': snaps.get(x['id'])} if kd else None})
    return {'vm': {'id': objet, 'nom': vm.name, 'etat': str(vm.runtime.powerState)}, 'disques': out}


# ----------------------------------------------------------------------------------------------- bonnes pratiques
@app.get(BASE + '/api/pratiques')
def pratiques(objet: str, c: Ctx = Depends(ctx)):
    o = c.objet(objet)
    return [{'hote': vcops.infos_hote(h, c.guid), 'reglages': vcops.analyser_pratiques(h)}
            for h in vcops.hotes_de(o) if h.runtime.connectionState == 'connected']


@app.post(BASE + '/api/pratiques')
def pratiques_appliquer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    o = c.objet(str(body.get('objet', '')))
    cles = [str(x) for x in body.get('cles') or []]
    hotes = [h for h in vcops.hotes_de(o) if h.runtime.connectionState == 'connected']
    for h in hotes:
        c.exiger(h, ['Host.Config.AdvancedConfig', 'Host.Config.Storage'])

    def fn(op):
        out = {}
        for i, h in enumerate(hotes):
            op.etape(f'{h.name} : réglages', 100 * i // max(1, len(hotes)))
            faits = vcops.appliquer_pratiques(h, cles)
            op.log(f'{h.name} : ' + (', '.join(faits) if faits else 'déjà conforme'))
            out[h.name] = faits
        return out
    return _lancer('pratiques.appliquer', o.name, c, fn)


# ----------------------------------------------------------------------------------------------- déploiement
@app.get(BASE + '/api/deploiement/options')
def deploiement_options(objet: str, c: Ctx = Depends(ctx)):
    o = c.objet(objet)
    hotes = []
    for h in vcops.hotes_de(o):
        if h.runtime.connectionState != 'connected':
            continue
        hotes.append({'id': vcops.urn(h, c.guid), 'nom': h.name, 'maintenance': bool(h.runtime.inMaintenanceMode),
                      'cluster': (vcops.cluster_de(h) or h.parent).name,
                      'datastores': [{'id': vcops.urn(d, c.guid), 'nom': d.name, 'libre': d.summary.freeSpace,
                                      'capacite': d.summary.capacity, 'type': d.summary.type}
                                     for d in h.datastore if d.summary.accessible],
                      'reseaux': [{'id': vcops.urn(n, c.guid), 'nom': n.name} for n in h.network
                                  if not isinstance(n, vim.dvs.DistributedVirtualPortgroup) or
                                  not getattr(n.config, 'uplink', False)]})
    cl = vcops.cluster_de(hotes and vcops.objet(c.si, hotes[0]['id'])) if hotes else None
    return {'hotes': hotes, 'cache': ova.lister_cache(),
            'drs': bool(cl and cl.configurationEx.drsConfig.enabled), 'cluster': cl.name if cl else None}


@app.get(BASE + '/api/deploiement/version')
def deploiement_version(iso: int = 0, c: Ctx = Depends(ctx)):
    try:
        return ova.derniere_version(extension='.iso' if iso else '.ova')
    except OSError as e:
        raise HTTPException(502, f'GitHub injoignable depuis l\'appliance : {e}') from None


@app.post(BASE + '/api/deploiement/un')
def deploiement_un(body: dict = Body(...), c: Ctx = Depends(ctx)):
    hote = c.objet(str((body.get('noeud') or {}).get('hote', '')))
    c.exiger(hote, [PRIV_DEPLOYER, 'VApp.Import'])
    return _lancer('deploiement.un', (body.get('noeud') or {}).get('nom_vm', ''), c,
                   lambda op: deploy.deployer_un(op, c.si, body, c.utilisateur))


@app.post(BASE + '/api/deploiement/cluster')
def deploiement_cluster(body: dict = Body(...), c: Ctx = Depends(ctx)):
    for n in body.get('noeuds') or []:
        c.exiger(c.objet(str(n.get('hote', ''))), [PRIV_DEPLOYER, 'VApp.Import'])
    if len(body.get('noeuds') or []) != 2:
        raise HTTPException(400, 'deux nœuds attendus')
    return _lancer('deploiement.cluster', (body.get('cluster') or {}).get('nom', ''), c,
                   lambda op: deploy.deployer_cluster(op, c.si, body, c.utilisateur))


@app.post(BASE + '/api/deploiement/{oid}/finaliser')
def deploiement_finaliser(oid: str, c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_SYSTEMES])
    return _lancer('deploiement.finaliser', oid, c, lambda op: deploy.finaliser_ajout(op, oid, c.utilisateur))


@app.get(BASE + '/api/deploiement/{oid}/acces')
def deploiement_acces(oid: str, c: Ctx = Depends(ctx)):
    """Secret TOTP du compte kstore-admin d'un kstore déployé (à enrôler dans une application d'authentification)."""
    c.exiger(c.racine, [PRIV_DEPLOYER])
    o = operations.lire(oid)
    if not o or not (o.get('resultat') or {}).get('secret'):
        raise HTTPException(404, 'déploiement inconnu')
    s = deploy.lire_secret_deploiement(oid, o['resultat']['secret'])
    store.audit(c.utilisateur, 'deploiement.acces', oid)
    # QR code SVG généré ici (1.1.5) : l'écran « Accès administrateur » le montre toujours, secret en texte dessous
    hote = str(o['resultat'].get('nom_vm') or o.get('objet') or '')
    uri = qr.otpauth(s['totp'], 'kstore-admin', hote)
    return {'utilisateur': 'kstore-admin', 'totp': s['totp'], 'otpauth': uri, 'qr_svg': qr.svg(uri)}


# ----------------------------------------------------------------------------------------------- serveurs physiques
@app.get(BASE + '/api/bmc')
def bmc_liste(c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_DEPLOYER])
    return bmc.lister()


@app.get(BASE + '/api/bmc/certificat')
def bmc_certificat(adresse: str, port: int = 443, c: Ctx = Depends(ctx)):
    """Certificat présenté par la BMC (empreinte SHA-256 à comparer à celle affichée par l'iDRAC / l'iLO)."""
    c.exiger(c.racine, [PRIV_DEPLOYER])
    a = bmc.valider_adresse(adresse)
    try:
        emp, pem = tlspin.lire_certificat(a, int(port))
    except OSError as e:
        raise HTTPException(502, f'{a}:{port} injoignable : {e}') from None
    return {'empreinte': emp, 'sujet': tlspin.decrire(pem)}


@app.post(BASE + '/api/bmc')
def bmc_enregistrer(body: dict = Body(...), c: Ctx = Depends(ctx)):
    """Enregistre une BMC (identifiants chiffrés, empreinte épinglée) et rend son inventaire."""
    c.exiger(c.racine, [PRIV_DEPLOYER])
    return bmc.enregistrer(str(body.get('adresse', '')), int(body.get('port') or 443), str(body.get('utilisateur', '')),
                           str(body.get('mot_de_passe', '')), str(body.get('empreinte', '')), c.utilisateur)


@app.get(BASE + '/api/bmc/{bid}')
def bmc_inventaire(bid: str, c: Ctx = Depends(ctx)):
    """Contrôle préalable : modèle, alimentation, lecteur CD virtuel, licence, disques, cartes."""
    c.exiger(c.racine, [PRIV_DEPLOYER])
    try:
        return {**bmc.publier(bmc.lire(bid)), 'inventaire': bmc.inventaire(bmc.client(bid, 30))}
    except OSError as e:
        raise HTTPException(502, f'BMC injoignable : {e}') from None


@app.delete(BASE + '/api/bmc/{bid}')
def bmc_retirer(bid: str, c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_DEPLOYER])
    bmc.retirer(bid, c.utilisateur)
    return {'ok': True}


@app.post(BASE + '/api/deploiement/physique/un')
def deploiement_physique_un(body: dict = Body(...), c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_DEPLOYER])
    bmc.lire(str((body.get('serveur') or {}).get('bmc', '')))
    return _lancer('deploiement.physique', body.get('hostname', ''), c,
                   lambda op: physique.deployer_un(op, body, c.utilisateur))


@app.post(BASE + '/api/deploiement/physique/cluster')
def deploiement_physique_cluster(body: dict = Body(...), c: Ctx = Depends(ctx)):
    c.exiger(c.racine, [PRIV_DEPLOYER])
    if len(body.get('serveurs') or []) != 2:
        raise HTTPException(400, 'deux serveurs attendus')
    for s_ in body['serveurs']:
        bmc.lire(str(s_.get('bmc', '')))
    return _lancer('deploiement.physique.cluster', (body.get('cluster') or {}).get('nom', ''), c,
                   lambda op: physique.deployer_cluster(op, body, c.utilisateur))


@app.post(BASE + '/api/ova')
async def ova_televerser(request: Request, nom: str, c: Ctx = Depends(ctx)):
    """Dépôt d'une OVA dans l'appliance (corps brut, flux) ; SHA-256 calculé et affiché."""
    c.exiger(c.racine, [PRIV_DEPLOYER])
    if not ova.NOM_OVA.fullmatch(nom):
        raise HTTPException(400, 'nom de fichier .ova ou .iso attendu')
    import hashlib
    os.makedirs(config.OVA_CACHE, exist_ok=True)
    dest = os.path.join(config.OVA_CACHE, nom)
    tmp = dest + '.part'
    h = hashlib.sha256()
    n = 0
    with open(tmp, 'wb') as f:
        async for b in request.stream():
            f.write(b)
            h.update(b)
            n += len(b)
    if nom.endswith('.iso'):
        with open(tmp, 'rb') as f:
            f.seek(0x8001)
            iso_ok = f.read(5) == b'CD001'
        if not iso_ok:
            os.unlink(tmp)
            raise HTTPException(400, 'fichier ISO illisible (ISO 9660 attendue)')
    else:
        try:
            ova.descripteur(tmp)
        except Exception:
            os.unlink(tmp)
            raise HTTPException(400, 'fichier OVA illisible (archive tar avec un .ovf attendue)') from None
    os.replace(tmp, dest)
    with open(dest + '.sha256', 'w') as f:
        f.write(f'{h.hexdigest()}  {nom}\n')
    store.audit(c.utilisateur, 'ova.depot', nom, 'ok', {'sha256': h.hexdigest(), 'taille': n})
    return {'nom': nom, 'taille': n, 'sha256': h.hexdigest()}


# ----------------------------------------------------------------------------------------------- opérations
@app.get(BASE + '/api/operations')
def operations_liste(c: Ctx = Depends(ctx)):
    return operations.lister()


@app.get(BASE + '/api/operations/{oid}')
def operation(oid: str, c: Ctx = Depends(ctx)):
    o = operations.lire(oid)
    if not o:
        raise HTTPException(404, 'opération inconnue')
    if o.get('resultat'):
        o['resultat'] = {k: v for k, v in o['resultat'].items() if k != 'secret'}
    return o


# ----------------------------------------------------------------------------------------------- appliance
app.include_router(admin.routeur)
