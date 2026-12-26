import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

/** Vue globale « kstore » (menu du vSphere Client) : systèmes kstore, datastores portés par kstore, opérations,
 *  capacité, à propos du plugin. */
@Component({
  selector: 'kvcp-global',
  template: `
<div class="kvcp-vue">
  <h2>kstore</h2>
  <div class="alert alert-danger" role="alert" *ngIf="erreur">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ erreur }}</span>
    </div></div>
  </div>
  <clr-tabs>
    <clr-tab>
      <button clrTabLink>{{ 'Systèmes' | t }}</button>
      <clr-tab-content *clrIfActive="true">
        <div class="kvcp-actions">
          <button class="btn btn-sm btn-link" (click)="ajouter()" [disabled]="!droits.systemes">
            <cds-icon shape="plus"></cds-icon> {{ 'Ajouter...' | t }}</button>
          <button class="btn btn-sm btn-link" (click)="charger(true)" [disabled]="charge">
            <cds-icon shape="refresh"></cds-icon> {{ 'Actualiser' | t }}</button>
          <button class="btn btn-sm btn-link" (click)="jeton()" [disabled]="!sel || !droits.systemes">
            <cds-icon shape="key"></cds-icon> {{ 'Changer le jeton...' | t }}</button>
          <button class="btn btn-sm btn-link" (click)="retirer()" [disabled]="!sel || !droits.systemes">
            <cds-icon shape="trash"></cds-icon> {{ 'Retirer' | t }}</button>
        </div>
        <clr-datagrid [(clrDgSingleSelected)]="sel" [clrDgLoading]="charge">
          <clr-dg-column [clrDgField]="'nom'">{{ 'Nom' | t }}</clr-dg-column>
          <clr-dg-column [clrDgField]="'adresse'">{{ 'Adresse' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Version' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Haute disponibilité' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Capacité' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Libre' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Alertes' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Vu le' | t }}</clr-dg-column>
          <clr-dg-placeholder>{{ 'Aucun système kstore. Ajoutez-en un par son adresse et un jeton d\\'API « vSphere ».' | t }}</clr-dg-placeholder>
          <clr-dg-row *clrDgItems="let s of systemes" [clrDgItem]="s">
            <clr-dg-cell><cds-icon shape="storage"></cds-icon> {{ s.nom }}</clr-dg-cell>
            <clr-dg-cell>{{ s.adresse.split(',').join(', ') }}</clr-dg-cell>
            <clr-dg-cell>
              <ng-container *ngIf="!s.erreur"><cds-icon shape="check-circle" status="success"></cds-icon> {{ 'Connecté' | t }}</ng-container>
              <ng-container *ngIf="s.erreur"><cds-icon shape="exclamation-circle" status="danger"></cds-icon> {{ s.erreur }}</ng-container>
            </clr-dg-cell>
            <clr-dg-cell>{{ s.version || '—' }}</clr-dg-cell>
            <clr-dg-cell>{{ ha(s) }}</clr-dg-cell>
            <clr-dg-cell>{{ s.systeme?.capacite?.total_octets | octets }}</clr-dg-cell>
            <clr-dg-cell>{{ s.systeme?.capacite?.libre_octets | octets }}</clr-dg-cell>
            <clr-dg-cell>
              <span *ngIf="alertes(s) as n; else zero" class="badge badge-danger">{{ n }}</span>
              <ng-template #zero>0</ng-template>
            </clr-dg-cell>
            <clr-dg-cell>{{ s.vu_le | date_vc }}</clr-dg-cell>
            <clr-dg-row-detail *clrIfExpanded>
              <div class="kvcp-nv">
                <span class="k">{{ 'Empreinte du certificat (SHA-256)' | t }}</span><span class="kvcp-mono">{{ s.empreinte }}</span>
                <span class="k">{{ 'Ajouté par' | t }}</span><span>{{ s.ajoute_par }} — {{ s.ajoute_le | date_vc }}</span>
                <span class="k">{{ 'VM' | t }}</span><span>{{ s.vm || '—' }}</span>
                <span class="k">{{ 'Adresses' | t }}</span>
                <span>{{ adresses(s) }}</span>
              </div>
              <div *ngFor="let a of s.systeme?.alertes || []" class="alert alert-sm"
                   [class.alert-danger]="a.niveau === 'critical'"
                   [class.alert-warning]="a.niveau !== 'critical'" role="alert">
                <div class="alert-items"><div class="alert-item static">
                  <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-triangle"></cds-icon></div>
                  <span class="alert-text">{{ i18n.langue === 'fr' ? a.message : (a.message_en || a.message) }}</span>
                </div></div>
              </div>
            </clr-dg-row-detail>
          </clr-dg-row>
          <clr-dg-footer>{{ systemes.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
        </clr-datagrid>
      </clr-tab-content>
    </clr-tab>
    <clr-tab>
      <button clrTabLink>{{ 'Datastores' | t }}</button>
      <clr-tab-content *clrIfActive>
        <div class="kvcp-actions">
          <button class="btn btn-sm btn-link" (click)="chargerDs()" [disabled]="chargeDs">
            <cds-icon shape="refresh"></cds-icon> {{ 'Actualiser' | t }}</button>
        </div>
        <clr-datagrid [clrDgLoading]="chargeDs">
          <clr-dg-column [clrDgField]="'nom'">{{ 'Datastore' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Type' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Capacité' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Libre' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Système kstore' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Volume kstore' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Hôtes' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'VM' | t }}</clr-dg-column>
          <clr-dg-placeholder>{{ 'Aucun datastore porté par un système kstore enregistré.' | t }}</clr-dg-placeholder>
          <clr-dg-row *clrDgItems="let d of datastores" [clrDgItem]="d">
            <clr-dg-cell><cds-icon shape="storage"></cds-icon> <a href="javascript:void(0)" (click)="ouvrirObjet(d.id)">{{ d.nom }}</a></clr-dg-cell>
            <clr-dg-cell>{{ d.type }}</clr-dg-cell>
            <clr-dg-cell>{{ d.capacite | octets }}</clr-dg-cell>
            <clr-dg-cell>{{ d.libre | octets }}</clr-dg-cell>
            <clr-dg-cell>{{ d.kstore?.nom_systeme }}</clr-dg-cell>
            <clr-dg-cell>{{ d.kstore?.volume }}</clr-dg-cell>
            <clr-dg-cell>{{ d.hotes?.length }}</clr-dg-cell>
            <clr-dg-cell>{{ d.vms }}</clr-dg-cell>
          </clr-dg-row>
          <clr-dg-footer>{{ datastores.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
        </clr-datagrid>
      </clr-tab-content>
    </clr-tab>
    <clr-tab>
      <button clrTabLink>{{ 'Opérations' | t }}</button>
      <clr-tab-content *clrIfActive>
        <div class="kvcp-actions">
          <button class="btn btn-sm btn-link" (click)="chargerOps()"><cds-icon shape="refresh"></cds-icon> {{ 'Actualiser' | t }}</button>
          <button class="btn btn-sm btn-link" (click)="voirOp()" [disabled]="!selOp"><cds-icon shape="history"></cds-icon> {{ 'Détails...' | t }}</button>
          <button class="btn btn-sm btn-link" (click)="finaliser()" [disabled]="!finalisable()"><cds-icon shape="plus"></cds-icon> {{ 'Finaliser l\\'ajout' | t }}</button>
          <button class="btn btn-sm btn-link" (click)="acces()" [disabled]="!secret()"><cds-icon shape="lock"></cds-icon> {{ 'Accès administrateur...' | t }}</button>
        </div>
        <clr-datagrid [(clrDgSingleSelected)]="selOp">
          <clr-dg-column>{{ 'Opération' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Objet' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Étape' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Initiateur' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Heure de début' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Heure de fin' | t }}</clr-dg-column>
          <clr-dg-row *clrDgItems="let o of ops" [clrDgItem]="o">
            <clr-dg-cell>{{ libelleType(o.type) }}</clr-dg-cell>
            <clr-dg-cell>{{ o.objet }}</clr-dg-cell>
            <clr-dg-cell><kvcp-etat [etat]="o.etat"></kvcp-etat></clr-dg-cell>
            <clr-dg-cell>{{ o.etat === 'en_cours' ? o.etape + ' (' + (o.progression || 0) + ' %)' : (o.erreur || o.etape) }}</clr-dg-cell>
            <clr-dg-cell>{{ o.acteur }}</clr-dg-cell>
            <clr-dg-cell>{{ o.cree_le | date_vc }}</clr-dg-cell>
            <clr-dg-cell>{{ o.fin_le | date_vc }}</clr-dg-cell>
          </clr-dg-row>
          <clr-dg-footer>{{ ops.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
        </clr-datagrid>
      </clr-tab-content>
    </clr-tab>
    <clr-tab>
      <button clrTabLink>{{ 'Capacité' | t }}</button>
      <clr-tab-content *clrIfActive>
        <kvcp-capacite></kvcp-capacite>
      </clr-tab-content>
    </clr-tab>
    <clr-tab>
      <button clrTabLink>{{ 'À propos' | t }}</button>
      <clr-tab-content *clrIfActive>
        <kvcp-apropos [version]="version"></kvcp-apropos>
      </clr-tab-content>
    </clr-tab>
  </clr-tabs>
</div>`,
})
export class GlobalComponent implements OnInit {
  systemes: any[] = [];
  datastores: any[] = [];
  ops: any[] = [];
  sel: any = null;
  selOp: any = null;
  charge = false;
  chargeDs = false;
  erreur = '';
  droits: any = {};
  version = '';

  constructor(private api: ApiService, private sdk: SdkService, public i18n: I18nService) {}

  async ngOnInit() {
    this.sdk.surRafraichissement(() => this.charger(false));
    try {
      const c = await this.api.get('/contexte');
      this.version = c.version || '';
      this.droits = { systemes: c.privileges['KstoreVcenter.Systemes'], deployer: c.privileges['KstoreVcenter.Deployer'] };
    } catch (e: any) { this.erreur = e.message; }
    this.charger(false);
    this.chargerDs();
    this.chargerOps();
  }

  async charger(rafraichir: boolean) {
    this.charge = true;
    try {
      this.systemes = await this.api.get('/systemes', { rafraichir: rafraichir ? 1 : 0 });
      this.erreur = '';
    } catch (e: any) { this.erreur = e.message; }
    this.charge = false;
  }

  async chargerDs() {
    this.chargeDs = true;
    try { this.datastores = await this.api.get('/datastores'); } catch (e: any) { this.erreur = e.message; }
    this.chargeDs = false;
  }

  async chargerOps() {
    try { this.ops = await this.api.get('/operations'); } catch (e: any) { this.erreur = e.message; }
  }

  ha(s: any): string {
    const h = s.systeme?.ha;
    if (!h) { return this.i18n.t('Non'); }
    return h.cluster + ' — ' + this.i18n.t(h.role === 'actif' ? 'actif' : 'passif') +
      (h.pair_vivant === false ? ' — ' + this.i18n.t('pair injoignable') : ' — ' + h.replication);
  }

  alertes(s: any): number { return (s.systeme?.alertes || []).length; }

  adresses(s: any): string {
    return (s.systeme?.adresses || []).map((a: any) => a.adresse + (a.role ? ' (' + a.role + ')' : '')).join(', ') || '—';
  }

  ajouter() {
    this.sdk.ouvrir('action/systeme', this.i18n.t('Ajouter un système kstore'), 720, 560, null, null,
      () => this.charger(false));
  }

  jeton() {
    this.sdk.ouvrir('action/systeme', this.i18n.t('Changer le jeton d\'API'), 720, 420, null, { jeton: this.sel.id, nom: this.sel.nom },
      () => this.charger(false));
  }

  retirer() {
    const s = this.sel;
    this.sdk.sdk.modal.openConfirmationModal({
      title: this.i18n.t('Retirer le système kstore'),
      content: this.i18n.t('Retirer {0} du plugin ? Ses datastores restent montés ; le jeton d\'API est effacé de l\'appliance.', s.nom),
      buttons: [{ label: this.i18n.t('Annuler'), type: 'SECONDARY', callback: () => {} },
                { label: this.i18n.t('Retirer'), type: 'PRIMARY', style: 'DANGER',
                  callback: async () => { try { await this.api.delete('/systemes/' + s.id); this.sel = null; }
                                          catch (e: any) { this.erreur = e.message; } this.charger(false); } }],
    });
  }

  ouvrirObjet(id: string) {
    this.sdk.sdk.app.navigateTo({ objectId: id });
  }

  libelleType(t: string): string {
    const L: any = {
      'datastore.creer': 'Création de datastore', 'datastore.agrandir': 'Agrandissement de datastore',
      'datastore.presenter': 'Montage sur les hôtes', 'datastore.supprimer': 'Suppression de datastore',
      'snapshot.prendre': 'Snapshot kstore', 'snapshot.supprimer': 'Suppression de snapshot',
      'snapshot.restaurer': 'Restauration de snapshot', 'pratiques.appliquer': 'Bonnes pratiques hôte',
      'deploiement.un': 'Déploiement de kstore', 'deploiement.cluster': 'Déploiement de cluster kstore',
      'deploiement.finaliser': 'Ajout d\'un kstore déployé',
    };
    return this.i18n.t(L[t] || t);
  }

  finalisable(): boolean {
    const o = this.selOp;
    // déploiement terminé, ou en échec après la mise en place du kstore (résultat conservé), mais pas encore ajouté
    return !!o && this.droits.systemes && (o.etat === 'termine' || o.etat === 'echec') && o.type.startsWith('deploiement.') &&
      o.type !== 'deploiement.finaliser' && !!o.resultat && o.resultat.enregistre === false &&
      !!(o.resultat.adresse || o.resultat.adresses);
  }

  secret(): boolean {
    const o = this.selOp;
    // aussi après un échec : le kstore peut être en place (compte administrateur créé) même si la suite a échoué
    return !!o && this.droits.deployer && o.type.startsWith('deploiement.') && o.type !== 'deploiement.finaliser' &&
      o.etat !== 'en_cours' && !!o.acces_admin;
  }

  async finaliser() {
    try {
      const r = await this.api.post('/deploiement/' + this.selOp.id + '/finaliser');
      this.ouvrirOp(r.operation);
    } catch (e: any) { this.erreur = e.message; }
  }

  voirOp() { this.ouvrirOp(this.selOp.id); }

  ouvrirOp(id: string) {
    this.sdk.ouvrir('action/operation', this.i18n.t('Opération kstore'), 760, 560, null, { operation: id },
      () => { this.chargerOps(); this.charger(false); });
  }

  acces() {
    this.sdk.ouvrir('action/operation', this.i18n.t('Accès administrateur kstore'), 640, 680, null,
      { operation: this.selOp.id, acces: true }, () => {});
  }
}
