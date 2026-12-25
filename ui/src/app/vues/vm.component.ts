import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

/** Surveiller > kstore d'une VM : pour chaque disque, datastore → volume kstore, export NFS ou LUN iSCSI, système et
 *  nœud actif, snapshots kstore du datastore. */
@Component({
  selector: 'kvcp-vm',
  template: `
<div class="kvcp-vue">
  <h3>{{ 'Stockage kstore de la VM' | t }}</h3>
  <div class="alert alert-danger" role="alert" *ngIf="erreur">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ erreur }}</span>
    </div></div>
  </div>
  <div class="kvcp-actions">
    <button class="btn btn-sm btn-link" (click)="charger()" [disabled]="charge"><cds-icon shape="refresh"></cds-icon> {{ 'Actualiser' | t }}</button>
  </div>
  <clr-datagrid [clrDgLoading]="charge">
    <clr-dg-column>{{ 'Disque' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Taille' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Datastore' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Volume kstore' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Export / LUN' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Système kstore' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Nœud actif' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Snapshots' | t }}</clr-dg-column>
    <clr-dg-placeholder>{{ 'Aucun disque virtuel.' | t }}</clr-dg-placeholder>
    <clr-dg-row *clrDgItems="let d of disques" [clrDgItem]="d">
      <clr-dg-cell>{{ d.libelle }}</clr-dg-cell>
      <clr-dg-cell>{{ d.taille_octets | octets }}{{ d.fin ? ' (' + ('fin' | t) + ')' : '' }}</clr-dg-cell>
      <clr-dg-cell><cds-icon shape="storage"></cds-icon> {{ d.datastore?.nom || '—' }}</clr-dg-cell>
      <clr-dg-cell>{{ d.kstore?.volume || ('hors kstore' | t) }}</clr-dg-cell>
      <clr-dg-cell class="kvcp-mono">{{ acces(d) }}</clr-dg-cell>
      <clr-dg-cell>{{ d.kstore?.systeme?.nom || '—' }}</clr-dg-cell>
      <clr-dg-cell>{{ noeud(d) }}</clr-dg-cell>
      <clr-dg-cell>{{ d.kstore ? (d.kstore.snapshots ? d.kstore.snapshots.length : '—') : '—' }}</clr-dg-cell>
      <clr-dg-row-detail *clrIfExpanded>
        <div class="kvcp-nv">
          <span class="k">{{ 'Fichier' | t }}</span><span class="kvcp-mono">{{ d.fichier }}</span>
          <ng-container *ngIf="d.kstore">
            <span class="k">{{ 'Protocole' | t }}</span><span>{{ d.kstore.protocole === 'nfs' ? 'NFS' : 'iSCSI' }}</span>
            <ng-container *ngIf="d.kstore.iscsi">
              <span class="k">{{ 'Cible iSCSI' | t }}</span><span class="kvcp-mono">{{ d.kstore.iscsi.iqn }}</span>
              <span class="k">{{ 'Identifiant du LUN' | t }}</span><span class="kvcp-mono">{{ d.kstore.iscsi.naa }} (LUN {{ d.kstore.iscsi.lun }})</span>
              <span class="k">{{ 'Portails' | t }}</span><span class="kvcp-mono">{{ d.kstore.iscsi.portails.join(', ') }}</span>
            </ng-container>
            <ng-container *ngIf="d.kstore.nfs">
              <span class="k">{{ 'Export NFS' | t }}</span><span class="kvcp-mono">{{ d.kstore.nfs.serveurs.join(', ') }}:{{ d.kstore.nfs.chemin }}</span>
            </ng-container>
            <span class="k">{{ 'Système kstore' | t }}</span>
            <span>{{ d.kstore.systeme?.nom }} — {{ d.kstore.systeme?.hostname }} {{ d.kstore.systeme?.version }}{{ d.kstore.systeme?.erreur ? ' — ' + d.kstore.systeme.erreur : '' }}</span>
            <ng-container *ngIf="d.kstore.systeme?.ha">
              <span class="k">{{ 'Haute disponibilité' | t }}</span>
              <span>{{ d.kstore.systeme.ha.cluster }} — {{ 'actif' | t }} : {{ noeud(d) }} — {{ d.kstore.systeme.ha.replication }}</span>
            </ng-container>
            <span class="k">{{ 'Snapshots du datastore' | t }}</span>
            <span>
              <ng-container *ngIf="!d.kstore.snapshots?.length">{{ 'Aucun snapshot.' | t }}</ng-container>
              <span class="kvcp-mono" *ngFor="let s of d.kstore.snapshots; let last = last">{{ s.nom }} ({{ s.date | date_vc }}){{ last ? '' : ', ' }}</span>
            </span>
          </ng-container>
        </div>
      </clr-dg-row-detail>
    </clr-dg-row>
    <clr-dg-footer>{{ disques.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
  </clr-datagrid>
</div>`,
})
export class VmComponent implements OnInit {
  disques: any[] = [];
  charge = false;
  erreur = '';

  constructor(private api: ApiService, private sdk: SdkService, private i18n: I18nService) {}

  ngOnInit() {
    this.sdk.surRafraichissement(() => this.charger());
    this.charger();
  }

  async charger() {
    this.charge = true;
    try {
      const r = await this.api.get('/vm', { objet: this.sdk.objet() });
      this.disques = r.disques;
      this.erreur = '';
    } catch (e: any) { this.erreur = e.message; }
    this.charge = false;
  }

  acces(d: any): string {
    const k = d.kstore;
    if (!k) { return '—'; }
    if (k.iscsi) { return `${k.iscsi.naa} (LUN ${k.iscsi.lun})`; }
    if (k.nfs) { return `${k.nfs.serveurs[0]}:${k.nfs.chemin}`; }
    return '—';
  }

  noeud(d: any): string {
    const s = d.kstore?.systeme;
    if (!s) { return '—'; }
    return s.noeud_actif || s.hostname || '—';
  }
}
