import { Component, ViewChild } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';
import { PratiquesComponent } from '../vues/pratiques.component';
import { Dialogue } from './base';

/** Appliquer les bonnes pratiques hôte kstore : choix des réglages non conformes, application sur chaque hôte. */
@Component({
  selector: 'kvcp-pratiques-action',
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
      <p>{{ 'Les réglages cochés sont appliqués sur tous les hôtes connectés. Les réglages marqués « redémarrage » prennent effet au prochain redémarrage de l\\'hôte.' | t }}</p>
      <kvcp-pratiques [modale]="true"></kvcp-pratiques>
    </ng-container>
    <kvcp-operation *ngIf="operation" [id]="operation" (fin)="finOperation()"></kvcp-operation>
  </div>
  <div class="modal-footer">
    <ng-container *ngIf="!operation">
      <button type="button" class="btn btn-outline" (click)="sdk.fermer()">{{ 'ANNULER' | t }}</button>
      <button type="button" class="btn btn-primary" (click)="appliquer()" [disabled]="occupe || !p?.choisis?.length">{{ 'APPLIQUER' | t }}</button>
    </ng-container>
    <button type="button" class="btn btn-primary" *ngIf="operation" [disabled]="!fini" (click)="fermer()">{{ 'FERMER' | t }}</button>
  </div>
</div>`,
})
export class PratiquesActionComponent extends Dialogue {
  @ViewChild(PratiquesComponent) p?: PratiquesComponent;

  constructor(api: ApiService, sdk: SdkService, i18n: I18nService) { super(api, sdk, i18n); }

  appliquer() {
    const cles = Array.from(new Set((this.p?.choisis || []).map((r: any) => r.cle)));
    this.lancer('/pratiques', { objet: this.sdk.objet(), cles });
  }
}
