import { Component, ViewChild } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';
import { ReseauComponent } from '../vues/reseau.component';
import { Dialogue } from './base';

/** Appliquer les bonnes pratiques réseau kstore : aperçu par hôte, éléments cochés appliqués après OK seulement. */
@Component({
  selector: 'kvcp-reseau-action',
  template: `
<div class="kvcp-modale">
  <div class="modal-body">
    <div class="alert alert-danger" role="alert" *ngIf="erreur">
      <div class="alert-items"><div class="alert-item static">
        <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
        <span class="alert-text">{{ erreur }}</span>
      </div></div>
    </div>
    <ng-container *ngIf="!operation">
      <div class="alert alert-warning" role="alert">
        <div class="alert-items"><div class="alert-item static">
          <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-triangle"></cds-icon></div>
          <span class="alert-text">{{ 'Lier un VMkernel à l\\'adaptateur iSCSI réinitialise les sessions iSCSI de l\\'hôte : à faire hors charge. Seuls les éléments cochés sont appliqués.' | t }}</span>
        </div></div>
      </div>
      <kvcp-reseau [modale]="true"></kvcp-reseau>
    </ng-container>
    <kvcp-operation *ngIf="operation" [id]="operation" (fin)="finOperation()"></kvcp-operation>
  </div>
  <div class="modal-footer">
    <ng-container *ngIf="!operation">
      <button type="button" class="btn btn-outline" (click)="sdk.fermer()">{{ 'ANNULER' | t }}</button>
      <button type="button" class="btn btn-primary" (click)="appliquer()" [disabled]="occupe || !n()">{{ 'APPLIQUER' | t }}</button>
    </ng-container>
    <button type="button" class="btn btn-primary" *ngIf="operation" [disabled]="!fini" (click)="fermer()">{{ 'FERMER' | t }}</button>
  </div>
</div>`,
})
export class ReseauActionComponent extends Dialogue {
  @ViewChild(ReseauComponent) r?: ReseauComponent;

  constructor(api: ApiService, sdk: SdkService, i18n: I18nService) { super(api, sdk, i18n); }

  n(): number { return (this.r?.selLiaison?.length || 0) + (this.r?.selChemins?.length || 0) +
    (this.r?.selSatp?.length || 0); }

  appliquer() { this.lancer('/reseau', { objet: this.sdk.objet(), choix: this.r?.choix() || {} }); }
}
