import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';
import { Dialogue } from './base';

/** Détail d'une opération (journal) ou accès administrateur d'un kstore déployé (secret TOTP). */
@Component({
  selector: 'kvcp-operation-modale',
  template: `
<div class="kvcp-modale">
  <div class="modal-body">
    <div class="alert alert-danger" role="alert" *ngIf="erreur">
      <div class="alert-items"><div class="alert-item static">
        <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
        <span class="alert-text">{{ erreur }}</span>
      </div></div>
    </div>
    <kvcp-operation *ngIf="!acces" [id]="operation"></kvcp-operation>
    <ng-container *ngIf="acces">
      <p>{{ 'Compte kstore-admin : enrôlez ce secret dans une application d\\'authentification (TOTP, SHA-1, 6 chiffres, 30 s).' | t }}</p>
      <div class="kvcp-nv" *ngIf="a">
        <span class="k">{{ 'Utilisateur' | t }}</span><span>{{ a.utilisateur }}</span>
        <span class="k">{{ 'Secret' | t }}</span><span class="kvcp-mono">{{ a.totp }}</span>
        <span class="k">URI</span><span class="kvcp-mono">{{ a.otpauth }}</span>
      </div>
    </ng-container>
  </div>
  <div class="modal-footer">
    <button type="button" class="btn btn-primary" (click)="sdk.fermer()">{{ 'FERMER' | t }}</button>
  </div>
</div>`,
})
export class OperationModaleComponent extends Dialogue implements OnInit {
  acces = false;
  a: any = null;

  constructor(api: ApiService, sdk: SdkService, i18n: I18nService) {
    super(api, sdk, i18n);
    const d = sdk.donneesModale() || {};
    this.operation = d.operation || null;
    this.acces = !!d.acces;
  }

  async ngOnInit() {
    if (this.acces) {
      try { this.a = await this.api.get('/deploiement/' + this.operation + '/acces'); } catch (e: any) { this.erreur = e.message; }
    }
  }
}
