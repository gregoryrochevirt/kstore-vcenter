import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

export const PERIODES = [{ v: 1, l: '24 dernières heures' }, { v: 7, l: '7 derniers jours' },
  { v: 30, l: '30 derniers jours' }, { v: 90, l: '90 derniers jours' }, { v: 365, l: '12 derniers mois' }];

/** Surveiller > kstore d'un datastore : volume kstore, accès, snapshots (prendre, restaurer, supprimer), politique de
 *  snapshots planifiés et ses exécutions, récupération d'espace (VMFS), historique de capacité. */
@Component({
  selector: 'kvcp-datastore',
  template: `
<div class="kvcp-vue">
  <div class="alert alert-danger" role="alert" *ngIf="erreur">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ erreur }}</span>
    </div></div>
  </div>
  <span class="spinner spinner-inline" *ngIf="!v && !erreur"></span>
  <ng-container *ngIf="v">
    <p *ngIf="!k">{{ 'Ce datastore n\\'est pas porté par un système kstore enregistré dans le plugin.' | t }}</p>
    <ng-container *ngIf="k">
      <h3>{{ 'Volume kstore' | t }}</h3>
      <div class="kvcp-nv">
        <span class="k">{{ 'Système kstore' | t }}</span><span>{{ k.nom_systeme }}</span>
        <span class="k">{{ 'Volume' | t }}</span><span>{{ k.volume }}</span>
        <span class="k">{{ 'Support' | t }}</span><span>{{ k.support }}{{ k.fin ? ' — ' + ('fin' | t) : '' }}</span>
        <span class="k">{{ 'Taille' | t }}</span><span>{{ k.taille_octets | octets }}</span>
        <span class="k">{{ 'Utilisé' | t }}</span><span>{{ k.utilise_octets | octets }}</span>
        <ng-container *ngIf="k.nfs">
          <span class="k">{{ 'Export NFS' | t }}</span><span class="kvcp-mono">{{ k.nfs.serveurs.join(', ') }}:{{ k.nfs.chemin }}</span>
          <span class="k">{{ 'Clients autorisés' | t }}</span><span class="kvcp-mono">{{ k.nfs.clients.join(', ') }}</span>
        </ng-container>
        <ng-container *ngIf="k.iscsi">
          <span class="k">{{ 'Cible iSCSI' | t }}</span><span class="kvcp-mono">{{ k.iscsi.iqn }}</span>
          <span class="k">{{ 'Identifiant du LUN' | t }}</span><span class="kvcp-mono">{{ k.iscsi.naa }} (LUN {{ k.iscsi.lun }})</span>
          <span class="k">{{ 'Portails' | t }}</span><span class="kvcp-mono">{{ k.iscsi.portails.join(', ') }}</span>
          <span class="k">{{ 'Initiateurs autorisés' | t }}</span><span class="kvcp-mono">{{ k.iscsi.initiateurs.join(', ') }}</span>
        </ng-container>
        <span class="k">{{ 'Hôtes montés' | t }}</span><span>{{ v.datastores[0].hotes.join(', ') }}</span>
        <span class="k">{{ 'VM' | t }}</span><span>{{ v.vms.length }} ({{ v.vms_allumees.length }} {{ 'allumée(s)' | t }})</span>
      </div>

      <h3>{{ 'Snapshots kstore' | t }}</h3>
      <p *ngIf="!k.snapshots_possibles">{{ 'Snapshots indisponibles : le volume n\\'est ni sur ZFS ni dans un pool LVM fin.' | t }}</p>
      <div class="kvcp-actions">
        <button class="btn btn-sm btn-link" (click)="prendre()" [disabled]="!k.snapshots_possibles"><cds-icon shape="plus"></cds-icon> {{ 'Prendre un snapshot...' | t }}</button>
        <button class="btn btn-sm btn-link" (click)="restaurer()" [disabled]="!sel"><cds-icon shape="history"></cds-icon> {{ 'Restaurer...' | t }}</button>
        <button class="btn btn-sm btn-link" (click)="supprimer()" [disabled]="!sel"><cds-icon shape="trash"></cds-icon> {{ 'Supprimer' | t }}</button>
        <button class="btn btn-sm btn-link" (click)="charger()"><cds-icon shape="refresh"></cds-icon> {{ 'Actualiser' | t }}</button>
      </div>
      <clr-datagrid [(clrDgSingleSelected)]="sel">
        <clr-dg-column [clrDgField]="'nom'">{{ 'Nom' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'Créé le' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'Taille' | t }}</clr-dg-column>
        <clr-dg-placeholder>{{ 'Aucun snapshot.' | t }}</clr-dg-placeholder>
        <clr-dg-row *clrDgItems="let s of snaps" [clrDgItem]="s">
          <clr-dg-cell><cds-icon shape="history"></cds-icon> {{ s.nom }}</clr-dg-cell>
          <clr-dg-cell>{{ s.date | date_vc }}</clr-dg-cell>
          <clr-dg-cell>{{ s.taille_octets | octets }}</clr-dg-cell>
        </clr-dg-row>
        <clr-dg-footer>{{ snaps.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
      </clr-datagrid>

      <h3>{{ 'Politique de snapshots' | t }}</h3>
      <div class="kvcp-actions">
        <button class="btn btn-sm btn-link" (click)="modifierPolitique()" [disabled]="!k.snapshots_possibles"><cds-icon shape="pencil"></cds-icon> {{ 'Modifier...' | t }}</button>
        <button class="btn btn-sm btn-link" (click)="executerPolitique()" [disabled]="!pol?.politique || occupe"><cds-icon shape="history"></cds-icon> {{ 'Exécuter maintenant' | t }}</button>
        <button class="btn btn-sm btn-link" (click)="supprimerPolitique()" [disabled]="!pol?.politique"><cds-icon shape="trash"></cds-icon> {{ 'Supprimer la politique' | t }}</button>
      </div>
      <p *ngIf="pol && !pol.politique">{{ 'Aucune politique : les snapshots ne sont pris qu\\'à la main.' | t }}</p>
      <div class="kvcp-nv" *ngIf="pol?.politique as p">
        <span class="k">{{ 'État' | t }}</span><span>{{ (p.actif ? 'Activée' : 'Désactivée') | t }}</span>
        <span class="k">{{ 'Planification' | t }}</span><span>{{ planification(p) }}</span>
        <span class="k">{{ 'Rétention' | t }}</span><span>{{ '{0} snapshot(s) pris par la politique' | t: p.retention }}</span>
        <span class="k">{{ 'Prochaine exécution' | t }}</span><span>{{ p.prochaine ? (p.prochaine * 1000 | date_vc) : '—' }}</span>
        <span class="k">{{ 'Snapshots de la politique' | t }}</span><span>{{ pol.auto.length }}</span>
        <span class="k">{{ 'Modifiée par' | t }}</span><span>{{ p.modifie_par }} — {{ p.modifie_le * 1000 | date_vc }}</span>
      </div>
      <h4 *ngIf="pol?.politique">{{ 'Historique des exécutions' | t }}</h4>
      <clr-datagrid *ngIf="pol?.politique">
        <clr-dg-column>{{ 'Début' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'Snapshot créé' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'Supprimés (rétention)' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'Erreur' | t }}</clr-dg-column>
        <clr-dg-placeholder>{{ 'Aucune exécution.' | t }}</clr-dg-placeholder>
        <clr-dg-row *clrDgItems="let e of pol.executions" [clrDgItem]="e">
          <clr-dg-cell>{{ e.t * 1000 | date_vc }}</clr-dg-cell>
          <clr-dg-cell><kvcp-etat [etat]="e.etat"></kvcp-etat></clr-dg-cell>
          <clr-dg-cell class="kvcp-mono">{{ e.snapshot || '—' }}</clr-dg-cell>
          <clr-dg-cell class="kvcp-mono">{{ e.supprimes.length ? e.supprimes.join(', ') : '—' }}</clr-dg-cell>
          <clr-dg-cell>{{ e.erreur || '' }}</clr-dg-cell>
        </clr-dg-row>
        <clr-dg-footer>{{ pol.executions.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
      </clr-datagrid>

      <ng-container *ngIf="unmap">
        <h3>{{ 'Récupération d\\'espace' | t }}</h3>
        <div class="kvcp-actions">
          <button class="btn btn-sm btn-link" (click)="modifierUnmap()" [disabled]="!unmap.possible"><cds-icon shape="pencil"></cds-icon> {{ 'Modifier...' | t }}</button>
          <button class="btn btn-sm btn-link" (click)="recuperer()"><cds-icon shape="resize"></cds-icon> {{ 'Récupérer l\\'espace maintenant...' | t }}</button>
        </div>
        <div class="kvcp-nv">
          <span class="k">{{ 'VMFS' | t }}</span><span>{{ unmap.version }}</span>
          <span class="k">{{ 'Récupération automatique' | t }}</span><span>{{ (unmap.priorite === 'none' ? 'Désactivée' : 'Activée (priorité basse)') | t }}</span>
          <span class="k">{{ 'Méthode' | t }}</span><span>{{ methodeUnmap() }}</span>
          <span class="k">{{ 'Granularité' | t }}</span><span>{{ unmap.granularite_octets | octets }}</span>
          <span class="k">{{ 'Espace utilisé côté kstore (pool fin)' | t }}</span><span>{{ k.utilise_octets | octets }} / {{ k.taille_octets | octets }}</span>
          <span class="k" *ngIf="derniereRecup">{{ 'Dernière récupération' | t }}</span>
          <span *ngIf="derniereRecup">{{ derniereRecup.fin_le * 1000 | date_vc }} — {{ derniereRecup.resultat?.recupere_octets | octets }} {{ 'rendus au pool fin' | t }}</span>
        </div>
      </ng-container>

      <h3>{{ 'Capacité kstore' | t }}</h3>
      <div class="kvcp-actions">
        <clr-select-container class="kvcp-inline">
          <label>{{ 'Période' | t }}</label>
          <select clrSelect [(ngModel)]="jours" (ngModelChange)="chargerCapacite()" name="jours">
            <option *ngFor="let j of periodes" [ngValue]="j.v">{{ j.l | t }}</option>
          </select>
        </clr-select-container>
      </div>
      <kvcp-graphique [points]="capa" [intervalle]="intervalle"></kvcp-graphique>
    </ng-container>
  </ng-container>
</div>`,
})
export class DatastoreComponent implements OnInit {
  v: any = null;
  k: any = null;
  snaps: any[] = [];
  sel: any = null;
  erreur = '';

  pol: any = null;
  unmap: any = null;
  derniereRecup: any = null;
  capa: any[] = [];
  jours = 7;
  intervalle = 15;
  occupe = false;
  periodes = PERIODES;

  constructor(private api: ApiService, private sdk: SdkService, private i18n: I18nService) {}

  ngOnInit() {
    this.sdk.surRafraichissement(() => this.charger());
    this.charger();
  }

  async chargerAnnexes() {
    if (!this.k) { return; }
    const ds = this.sdk.objet();
    const [pol, um, ops, reg] = await Promise.all([
      this.api.get('/politique', { datastore: ds }).catch(() => null),
      this.api.get('/unmap', { datastore: ds }).catch(() => null),
      this.api.get('/operations').catch(() => []),
      this.api.get('/capacite/reglages').catch(() => null)]);
    this.pol = pol;
    this.unmap = um?.unmap || null;
    this.derniereRecup = (ops as any[]).find(o => o.type === 'unmap.recuperer' && o.objet === this.v.datastores[0].nom &&
      o.etat === 'termine') || null;
    if (reg) { this.intervalle = reg['capacite.intervalle_min']; }
    await this.chargerCapacite();
  }

  async chargerCapacite() {
    if (!this.k) { return; }
    try {
      this.capa = await this.api.get('/capacite', { systeme: this.k.systeme, type: 'datastore', cle: this.k.nom,
                                                    jours: this.jours });
    } catch { this.capa = []; }
  }

  planification(p: any): string {
    const t = (s: string, ...a: any[]) => this.i18n.t(s, ...a);
    const jours = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];
    if (p.frequence === 'horaire') { return t('Toutes les {0} h, à la minute {1} ({2})', p.intervalle, p.heure.slice(3), p.fuseau); }
    if (p.frequence === 'quotidien') { return t('Chaque jour à {0} ({1})', p.heure, p.fuseau); }
    return t('Chaque {0} à {1} ({2})', t(jours[p.jour]), p.heure, p.fuseau);
  }

  methodeUnmap(): string {
    const u = this.unmap;
    if (u.methode === 'dynamic') { return this.i18n.t('Plage dynamique {0} à {1} Mo/s', u.dyn_min_mo, u.dyn_max_mo); }
    if (!u.methode || !u.fixe_mo) { return this.i18n.t('Priorité (réglage par défaut d\'ESXi)'); }
    return this.i18n.t('Vitesse fixe {0} Mo/s', u.fixe_mo);
  }

  modifierPolitique() {
    this.sdk.ouvrir('action/politique', this.i18n.t('Politique de snapshots kstore'), 640, 520, this.sdk.objet(), null,
      () => this.charger());
  }

  async executerPolitique() {
    this.occupe = true;
    try { await this.api.post('/politique/executer', { datastore: this.sdk.objet() }); } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
    this.charger();
  }

  supprimerPolitique() {
    this.sdk.sdk.modal.openConfirmationModal({
      title: this.i18n.t('Supprimer la politique'),
      content: this.i18n.t('Supprimer la politique de snapshots de {0} ? Les snapshots déjà pris sont conservés.', this.v.datastores[0].nom),
      buttons: [{ label: this.i18n.t('Annuler'), type: 'SECONDARY', callback: () => {} },
                { label: this.i18n.t('Supprimer'), type: 'PRIMARY', style: 'DANGER', callback: async () => {
                  try { await this.api.delete('/politique?datastore=' + encodeURIComponent(this.sdk.objet() || '')); this.charger(); }
                  catch (e: any) { this.erreur = e.message; }
                } }],
    });
  }

  modifierUnmap() {
    this.sdk.ouvrir('action/unmap', this.i18n.t('Modifier la récupération d\'espace'), 640, 480, this.sdk.objet(),
      { mode: 'regler' }, () => this.charger());
  }

  recuperer() {
    this.sdk.ouvrir('action/unmap', this.i18n.t('Récupérer l\'espace maintenant'), 760, 520, this.sdk.objet(),
      { mode: 'maintenant' }, () => this.charger());
  }

  async charger() {
    try {
      this.v = await this.api.get('/vue', { objet: this.sdk.objet() });
      this.k = this.v.datastores[0]?.kstore || null;
      const s = this.v.snapshots;
      this.snaps = Array.isArray(s) ? s : (s?.snapshots || []);
      this.sel = null;
      this.erreur = '';
      await this.chargerAnnexes();
    } catch (e: any) { this.erreur = e.message; }
  }

  prendre() {
    this.sdk.ouvrir('action/snapshot', this.i18n.t('Prendre un snapshot kstore'), 600, 380, this.sdk.objet(), null,
      () => this.charger());
  }

  restaurer() {
    this.sdk.ouvrir('action/restaurer', this.i18n.t('Restaurer un snapshot kstore'), 640, 460, this.sdk.objet(),
      { snapshot: this.sel.nom }, () => this.charger());
  }

  supprimer() {
    const s = this.sel;
    this.sdk.sdk.modal.openConfirmationModal({
      title: this.i18n.t('Supprimer le snapshot'),
      content: this.i18n.t('Supprimer le snapshot {0} du volume {1} ?', s.nom, this.k.volume),
      buttons: [{ label: this.i18n.t('Annuler'), type: 'SECONDARY', callback: () => {} },
                { label: this.i18n.t('Supprimer'), type: 'PRIMARY', style: 'DANGER', callback: async () => {
                  try {
                    const r = await this.api.post('/datastores/snapshots/supprimer', { datastore: this.sdk.objet(), snapshot: s.nom });
                    this.sdk.ouvrir('action/operation', this.i18n.t('Opération kstore'), 760, 520, null,
                      { operation: r.operation }, () => this.charger());
                  } catch (e: any) { this.erreur = e.message; }
                } }],
    });
  }
}
