import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

/** Carte « kstore » du résumé d'un datastore : système et volume kstore qui le portent. */
@Component({
  selector: 'kvcp-ds-carte',
  template: `
<div class="kvcp-carte">
  <span class="spinner spinner-inline" *ngIf="!v && !erreur"></span>
  <div class="alert alert-danger alert-sm" role="alert" *ngIf="erreur">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ erreur }}</span>
    </div></div>
  </div>
  <ng-container *ngIf="v">
    <p *ngIf="!d?.kstore">{{ 'Ce datastore n\\'est pas porté par un système kstore enregistré dans le plugin.' | t }}</p>
    <div class="kvcp-nv" *ngIf="d?.kstore as k">
      <span class="k">{{ 'Système kstore' | t }}</span><span>{{ k.nom_systeme }}</span>
      <span class="k">{{ 'Volume' | t }}</span><span>{{ k.volume }} ({{ k.support }})</span>
      <span class="k">{{ 'Protocole' | t }}</span><span>{{ k.protocole === 'nfs' ? 'NFS 3' : 'iSCSI / VMFS' }}</span>
      <span class="k">{{ 'Taille du volume' | t }}</span><span>{{ k.taille_octets | octets }}{{ k.fin ? ' — ' + ('fin' | t) : '' }}</span>
      <span class="k">{{ 'Snapshots kstore' | t }}</span><span>{{ k.snapshots }}</span>
      <span class="k">{{ 'Hôtes montés' | t }}</span><span>{{ d.hotes.length }}</span>
    </div>
  </ng-container>
  <div class="kvcp-actions" *ngIf="d?.kstore">
    <button class="btn btn-sm btn-link" (click)="ouvrir('snapshot')" [disabled]="!d.kstore.snapshots_possibles">{{ 'Prendre un snapshot...' | t }}</button>
    <button class="btn btn-sm btn-link" (click)="ouvrir('agrandir')">{{ 'Agrandir...' | t }}</button>
    <button class="btn btn-sm btn-link" (click)="voir()">{{ 'Afficher les détails' | t }}</button>
  </div>
</div>`,
})
export class DsCarteComponent implements OnInit {
  v: any = null;
  d: any = null;
  erreur = '';

  constructor(private api: ApiService, private sdk: SdkService, private i18n: I18nService) {}

  ngOnInit() {
    this.sdk.surRafraichissement(() => this.charger());
    this.charger();
  }

  async charger() {
    try {
      this.v = await this.api.get('/vue', { objet: this.sdk.objet() });
      this.d = this.v.datastores[0];
      this.erreur = '';
    } catch (e: any) { this.erreur = e.message; }
  }

  ouvrir(a: string) {
    const T: any = { snapshot: ['Prendre un snapshot kstore', 600, 380], agrandir: ['Agrandir le datastore kstore', 640, 420] };
    this.sdk.ouvrir('action/' + a, this.i18n.t(T[a][0]), T[a][1], T[a][2], this.sdk.objet(), null, () => this.charger());
  }

  voir() { this.sdk.naviguer('kvcp.ds.surveiller', this.sdk.objet()); }
}
