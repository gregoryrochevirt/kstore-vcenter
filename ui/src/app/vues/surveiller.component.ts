import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

/** Surveiller > kstore (cluster ou hôte) : correspondance datastore ↔ volume kstore et actions de provisionnement. */
@Component({
  selector: 'kvcp-surveiller',
  template: `
<div class="kvcp-vue">
  <h3>{{ 'Datastores kstore' | t }}</h3>
  <div class="alert alert-danger" role="alert" *ngIf="erreur">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ erreur }}</span>
    </div></div>
  </div>
  <div class="kvcp-actions">
    <button class="btn btn-sm btn-link" (click)="ouvrir('creer')"><cds-icon shape="plus"></cds-icon> {{ 'Nouveau datastore...' | t }}</button>
    <button class="btn btn-sm btn-link" (click)="ouvrir('agrandir')" [disabled]="!estKs()"><cds-icon shape="resize"></cds-icon> {{ 'Agrandir...' | t }}</button>
    <button class="btn btn-sm btn-link" (click)="ouvrir('presenter')" [disabled]="!estKs()"><cds-icon shape="host"></cds-icon> {{ 'Monter sur tous les hôtes...' | t }}</button>
    <button class="btn btn-sm btn-link" (click)="ouvrir('snapshot')" [disabled]="!estKs() || !sel.kstore.snapshots_possibles"><cds-icon shape="history"></cds-icon> {{ 'Snapshot...' | t }}</button>
    <button class="btn btn-sm btn-link" (click)="ouvrir('supprimer')" [disabled]="!estKs()"><cds-icon shape="trash"></cds-icon> {{ 'Supprimer...' | t }}</button>
    <button class="btn btn-sm btn-link" (click)="charger()" [disabled]="charge"><cds-icon shape="refresh"></cds-icon> {{ 'Actualiser' | t }}</button>
  </div>
  <clr-datagrid [(clrDgSingleSelected)]="sel" [clrDgLoading]="charge">
    <clr-dg-column [clrDgField]="'nom'">{{ 'Nom' | t }}</clr-dg-column>
    <clr-dg-column [clrDgField]="'type'">{{ 'Type' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Capacité' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Libre' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Système kstore' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Volume kstore' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Accès' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Hôtes' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Snapshots' | t }}</clr-dg-column>
    <clr-dg-placeholder>{{ 'Aucun datastore.' | t }}</clr-dg-placeholder>
    <clr-dg-row *clrDgItems="let d of filtre()" [clrDgItem]="d">
      <clr-dg-cell><cds-icon shape="storage"></cds-icon> {{ d.nom }}</clr-dg-cell>
      <clr-dg-cell>{{ d.type }}</clr-dg-cell>
      <clr-dg-cell>{{ d.capacite | octets }}</clr-dg-cell>
      <clr-dg-cell>{{ d.libre | octets }}</clr-dg-cell>
      <clr-dg-cell>{{ d.kstore?.nom_systeme || '—' }}</clr-dg-cell>
      <clr-dg-cell>{{ d.kstore?.volume || '—' }}</clr-dg-cell>
      <clr-dg-cell class="kvcp-mono">{{ acces(d) }}</clr-dg-cell>
      <clr-dg-cell>{{ d.hotes?.length }} / {{ v?.hotes?.length }}</clr-dg-cell>
      <clr-dg-cell>{{ d.kstore ? d.kstore.snapshots : '—' }}</clr-dg-cell>
    </clr-dg-row>
    <clr-dg-footer>
      <clr-checkbox-wrapper>
        <input type="checkbox" clrCheckbox [(ngModel)]="tous" name="tous" />
        <label>{{ 'Afficher aussi les datastores hors kstore' | t }}</label>
      </clr-checkbox-wrapper>
      &nbsp; {{ filtre().length }} {{ 'élément(s)' | t }}
    </clr-dg-footer>
  </clr-datagrid>

  <h3>{{ 'Hôtes' | t }}</h3>
  <clr-datagrid>
    <clr-dg-column>{{ 'Hôte' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Version' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Adaptateur iSCSI logiciel' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Adresses VMkernel' | t }}</clr-dg-column>
    <clr-dg-row *ngFor="let h of v?.hotes || []">
      <clr-dg-cell><cds-icon shape="host"></cds-icon> {{ h.nom }}</clr-dg-cell>
      <clr-dg-cell>{{ h.connexion === 'connected' ? ('Connecté' | t) : h.connexion }}{{ h.maintenance ? ' — ' + ('maintenance' | t) : '' }}</clr-dg-cell>
      <clr-dg-cell>{{ h.version }}</clr-dg-cell>
      <clr-dg-cell class="kvcp-mono">{{ h.iscsi ? h.iscsi.device + ' — ' + h.iscsi.iqn : ('non activé' | t) }}</clr-dg-cell>
      <clr-dg-cell>{{ vmk(h) }}</clr-dg-cell>
    </clr-dg-row>
    <clr-dg-footer>{{ v?.hotes?.length || 0 }} {{ 'élément(s)' | t }}</clr-dg-footer>
  </clr-datagrid>
</div>`,
})
export class SurveillerComponent implements OnInit {
  v: any = null;
  sel: any = null;
  charge = false;
  erreur = '';
  tous = false;

  constructor(private api: ApiService, private sdk: SdkService, private i18n: I18nService) {}

  ngOnInit() {
    this.sdk.surRafraichissement(() => this.charger());
    this.charger();
  }

  async charger() {
    this.charge = true;
    try {
      this.v = await this.api.get('/vue', { objet: this.sdk.objet() });
      if (this.sel) { this.sel = this.v.datastores.find((d: any) => d.id === this.sel.id) || null; }
      this.erreur = '';
    } catch (e: any) { this.erreur = e.message; }
    this.charge = false;
  }

  filtre(): any[] {
    return (this.v?.datastores || []).filter((d: any) => this.tous || d.kstore);
  }

  estKs(): boolean { return !!(this.sel && this.sel.kstore); }

  acces(d: any): string {
    if (!d.kstore) { return d.nfs ? d.nfs.serveur + ':' + d.nfs.chemin : (d.naa || []).join(', '); }
    return d.kstore.protocole === 'nfs' ? 'NFS ' + d.nfs?.serveur + ':' + d.kstore.nfs?.chemin
      : 'iSCSI ' + (d.kstore.iscsi?.naa || '');
  }

  vmk(h: any): string {
    return (h.vmk || []).map((k: any) => k.device + ' ' + k.ip + ' (' + k.portgroup + ')').join(', ');
  }

  ouvrir(action: string) {
    const T: any = {
      creer: ['Nouveau datastore kstore', 900, 640], agrandir: ['Agrandir le datastore kstore', 640, 420],
      presenter: ['Monter le datastore kstore sur les hôtes', 760, 460], snapshot: ['Prendre un snapshot kstore', 600, 380],
      supprimer: ['Supprimer le datastore kstore', 640, 460],
    };
    const [titre, l, h] = T[action];
    const objet = action === 'creer' ? this.sdk.objet() : this.sel.id;
    this.sdk.ouvrir('action/' + action, this.i18n.t(titre), l, h, objet, { cible: this.sdk.objet() },
      () => this.charger());
  }
}
