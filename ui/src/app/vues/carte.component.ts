import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

/** Carte « kstore » du résumé d'un cluster ou d'un hôte : datastores kstore, capacité, état des systèmes. */
@Component({
  selector: 'kvcp-carte',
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
    <div class="kvcp-nv">
      <span class="k">{{ 'Datastores kstore' | t }}</span><span>{{ ks.length }} / {{ v.datastores.length }}</span>
      <span class="k">{{ 'Capacité' | t }}</span><span>{{ capacite | octets }}</span>
      <span class="k">{{ 'Libre' | t }}</span><span>{{ libre | octets }}</span>
      <span class="k">{{ 'Systèmes kstore' | t }}</span>
      <span>
        <ng-container *ngFor="let s of v.systemes; let last = last">
          <cds-icon [attr.shape]="s.erreur ? 'exclamation-circle' : 'check-circle'"
                    [attr.status]="s.erreur ? 'danger' : 'success'"></cds-icon> {{ s.nom }}<span *ngIf="!last">, </span>
        </ng-container>
        <span *ngIf="!v.systemes.length">{{ 'aucun' | t }}</span>
      </span>
      <span class="k">{{ 'Hôtes avec iSCSI logiciel' | t }}</span><span>{{ iscsi }} / {{ v.hotes?.length || 0 }}</span>
    </div>
    <div class="progress-block kvcp-progress" *ngIf="capacite">
      <div class="progress"><progress max="100" [value]="utilise"></progress></div>
      <span>{{ utilise }} %</span>
    </div>
  </ng-container>
  <div class="kvcp-actions">
    <button class="btn btn-sm btn-link" (click)="nouveau()">{{ 'Nouveau datastore...' | t }}</button>
    <button class="btn btn-sm btn-link" (click)="voir()">{{ 'Afficher les datastores kstore' | t }}</button>
  </div>
</div>`,
})
export class CarteComponent implements OnInit {
  v: any = null;
  erreur = '';
  ks: any[] = [];
  capacite = 0;
  libre = 0;
  utilise = 0;
  iscsi = 0;

  constructor(private api: ApiService, private sdk: SdkService, private i18n: I18nService) {}

  ngOnInit() {
    this.sdk.surRafraichissement(() => this.charger());
    this.charger();
  }

  async charger() {
    try {
      this.v = await this.api.get('/vue', { objet: this.sdk.objet() });
      this.ks = this.v.datastores.filter((d: any) => d.kstore);
      this.capacite = this.ks.reduce((a: number, d: any) => a + (d.capacite || 0), 0);
      this.libre = this.ks.reduce((a: number, d: any) => a + (d.libre || 0), 0);
      this.utilise = this.capacite ? Math.round(100 * (this.capacite - this.libre) / this.capacite) : 0;
      this.iscsi = (this.v.hotes || []).filter((h: any) => h.iscsi).length;
      this.erreur = '';
    } catch (e: any) { this.erreur = e.message; }
  }

  nouveau() {
    this.sdk.ouvrir('action/creer', this.i18n.t('Nouveau datastore kstore'), 900, 640, this.sdk.objet(), null,
      () => this.charger());
  }

  voir() {
    const t = (this.v?.objet?.type || '') === 'HostSystem' ? 'kvcp.h.surveiller' : 'kvcp.cl.surveiller';
    this.sdk.naviguer(t, this.sdk.objet());
  }
}
