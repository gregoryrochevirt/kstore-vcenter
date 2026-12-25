import { Component, Input, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

/* Colonnes et cellules écrites dans chaque grille (un ng-template projeté hors de clr-datagrid n'a pas ses
 * fournisseurs : NullInjectorError et grille figée). */
const COLONNES = `
    <clr-dg-column [clrDgField]="'hote'">{{ 'Hôte' | t }}</clr-dg-column>
    <clr-dg-column [clrDgField]="'cle'">{{ 'Réglage' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Valeur actuelle' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Recommandé' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
    <clr-dg-column>{{ 'Description' | t }}</clr-dg-column>
`;
const CELLULES = `
    <clr-dg-cell><cds-icon shape="host"></cds-icon> {{ r.hote }}</clr-dg-cell>
    <clr-dg-cell class="kvcp-mono">{{ r.cle }}</clr-dg-cell>
    <clr-dg-cell>{{ r.applicable ? r.actuel : '—' }}</clr-dg-cell>
    <clr-dg-cell>{{ r.mode === 'min' ? '≥ ' : '' }}{{ r.valeur }}{{ r.redemarrage ? ' (' + ('redémarrage' | t) + ')' : '' }}</clr-dg-cell>
    <clr-dg-cell>
      <ng-container *ngIf="!r.applicable">{{ 'Sans objet' | t }}</ng-container>
      <ng-container *ngIf="r.applicable && r.conforme"><cds-icon shape="check-circle" status="success"></cds-icon> {{ 'Conforme' | t }}</ng-container>
      <ng-container *ngIf="r.applicable && !r.conforme"><cds-icon shape="exclamation-triangle" status="warning"></cds-icon> {{ 'Non conforme' | t }}</ng-container>
    </clr-dg-cell>
    <clr-dg-cell>{{ i18n.langue === 'fr' ? r.fr : r.en }} ({{ r.source }})</clr-dg-cell>
`;

/** Configurer > Bonnes pratiques hôte kstore : réglages NFS / iSCSI recommandés, état par hôte, application. */
@Component({
  selector: 'kvcp-pratiques',
  template: `
<div [class.kvcp-vue]="!modale">
  <h3 *ngIf="!modale">{{ 'Bonnes pratiques hôte kstore' | t }}</h3>
  <p *ngIf="!modale">{{ 'Réglages avancés recommandés pour les datastores NFS et iSCSI servis par kstore. Les réglages marqués « redémarrage » prennent effet au prochain redémarrage de l\\'hôte.' | t }}</p>
  <div class="alert alert-danger" role="alert" *ngIf="erreur">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ erreur }}</span>
    </div></div>
  </div>
  <div class="kvcp-actions" *ngIf="!modale">
    <button class="btn btn-sm btn-link" (click)="appliquer()" [disabled]="!aCorriger()"><cds-icon shape="check-circle"></cds-icon> {{ 'Appliquer les bonnes pratiques...' | t }}</button>
    <button class="btn btn-sm btn-link" (click)="charger()" [disabled]="charge"><cds-icon shape="refresh"></cds-icon> {{ 'Actualiser' | t }}</button>
  </div>
  <clr-datagrid [clrDgLoading]="charge" [(clrDgSelected)]="choisis" *ngIf="modale">
    ${COLONNES}
    <clr-dg-row *clrDgItems="let r of reglages" [clrDgItem]="r" [clrDgSelectable]="r.applicable && !r.conforme">
      ${CELLULES}
    </clr-dg-row>
    <clr-dg-footer>{{ reglages.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
  </clr-datagrid>
    <clr-datagrid [clrDgLoading]="charge" *ngIf="!modale">
      ${COLONNES}
      <clr-dg-row *clrDgItems="let r of reglages" [clrDgItem]="r">
        ${CELLULES}
      </clr-dg-row>
      <clr-dg-footer>{{ reglages.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
    </clr-datagrid>
  <kvcp-reseau *ngIf="!modale"></kvcp-reseau>
</div>`,
})
export class PratiquesComponent implements OnInit {
  @Input() modale = false;
  reglages: any[] = [];
  choisis: any[] = [];
  charge = false;
  erreur = '';

  constructor(private api: ApiService, private sdk: SdkService, public i18n: I18nService) {}

  ngOnInit() { this.charger(); }

  async charger() {
    this.charge = true;
    try {
      const r: any[] = await this.api.get('/pratiques', { objet: this.sdk.objet() });
      this.reglages = [];
      for (const h of r) {
        for (const g of h.reglages) { this.reglages.push({ ...g, hote: h.hote.nom }); }
      }
      this.choisis = this.reglages.filter(x => x.applicable && !x.conforme);
      this.erreur = '';
    } catch (e: any) { this.erreur = e.message; }
    this.charge = false;
  }

  aCorriger(): boolean { return this.reglages.some(r => r.applicable && !r.conforme); }

  appliquer() {
    this.sdk.ouvrir('action/pratiques', this.i18n.t('Appliquer les bonnes pratiques hôte kstore'), 1000, 640,
      this.sdk.objet(), null, () => this.charger());
  }
}
