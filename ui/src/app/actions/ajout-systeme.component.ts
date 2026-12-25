import { Component } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService, texteErreur } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';
import { Dialogue } from './base';

/** Ajouter un système kstore (adresse, certificat épinglé après confirmation, jeton d'API « vsphere »), ou changer
 *  son jeton. */
@Component({
  selector: 'kvcp-ajout-systeme',
  template: `
<div class="kvcp-modale">
  <div class="modal-body">
    <div class="alert alert-danger" role="alert" *ngIf="erreur">
      <div class="alert-items"><div class="alert-item static">
        <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
        <span class="alert-text">{{ erreur }}</span>
      </div></div>
    </div>
    <form clrForm clrLayout="horizontal" clrLabelSize="4">
      <ng-container *ngIf="!modif">
        <p>{{ 'Le jeton d\\'API se crée dans kstore : Accès et sécurité > Jetons d\\'API, rôle « vSphere (stockage) ».' | t }}</p>
        <clr-input-container>
          <label>{{ 'Adresse du kstore' | t }}</label>
          <input clrInput [(ngModel)]="adresse" name="adresse" required (input)="cert = null" placeholder="10.0.0.10" />
          <clr-control-helper>{{ 'Adresse IP ou nom DNS du kstore.' | t }}<br />{{ 'Cluster HA : les adresses de management des deux nœuds, séparées par une virgule (ex. 192.0.2.11,192.0.2.12)' | t }}</clr-control-helper>
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Port' | t }}</label>
          <input clrInput type="number" [(ngModel)]="port" name="port" (input)="cert = null" />
        </clr-input-container>
        <div class="clr-form-control clr-row" *ngIf="cert">
          <label class="clr-control-label clr-col-12 clr-col-md-4">{{ 'Certificat présenté' | t }}</label>
          <div class="clr-control-container clr-col-md-8">
            <div *ngFor="let c of cert.certificats || [cert]" class="kvcp-cert">
              <div *ngIf="(cert.certificats || []).length > 1"><strong>{{ c.adresse }}</strong></div>
              <div class="kvcp-mono">{{ c.empreinte }}</div>
              <div>{{ c.sujet }}</div>
            </div>
            <clr-checkbox-wrapper>
              <input type="checkbox" clrCheckbox [(ngModel)]="confiance" name="confiance" />
              <label>{{ 'Cette empreinte est celle du kstore (page Accès et sécurité > Certificat) : la mémoriser' | t }}</label>
            </clr-checkbox-wrapper>
          </div>
        </div>
      </ng-container>
      <p *ngIf="modif">{{ 'Nouveau jeton d\\'API pour {0}.' | t: modif.nom }}</p>
      <clr-password-container *ngIf="modif || cert">
        <label>{{ 'Jeton d\\'API' | t }}</label>
        <input clrPassword [(ngModel)]="jeton" name="jeton" required placeholder="ks_..." />
        <clr-control-helper>{{ 'Cluster HA : un jeton par nœud, créé sur chaque nœud, séparés par une virgule et dans le même ordre que les adresses (ex. jeton-01a,jeton-01b)' | t }}</clr-control-helper>
      </clr-password-container>
    </form>
  </div>
  <div class="modal-footer">
    <button type="button" class="btn btn-outline" (click)="sdk.fermer()">{{ 'ANNULER' | t }}</button>
    <button type="button" class="btn btn-primary" *ngIf="!modif && !cert" (click)="sonder()" [disabled]="occupe || !adresse">{{ 'SUIVANT' | t }}</button>
    <button type="button" class="btn btn-primary" *ngIf="modif || cert" (click)="valider()" [disabled]="occupe || !jeton || (!modif && !confiance)">{{ 'OK' | t }}</button>
  </div>
</div>`,
})
export class AjoutSystemeComponent extends Dialogue {
  adresse = '';
  port = 443;
  jeton = '';
  cert: any = null;
  confiance = false;
  modif: any = null;

  constructor(api: ApiService, sdk: SdkService, i18n: I18nService) {
    super(api, sdk, i18n);
    const d = sdk.donneesModale();
    if (d && d.jeton) { this.modif = { id: d.jeton, nom: d.nom }; }
  }

  async sonder() {
    this.occupe = true; this.erreur = '';
    try { this.cert = await this.api.post('/systemes/sonder', { adresse: this.adresse, port: this.port }); this.confiance = false; }
    catch (e: any) { this.erreur = texteErreur(this.i18n, e.donnees, e.message); }
    this.occupe = false;
  }

  async valider() {
    this.occupe = true; this.erreur = '';
    try {
      if (this.modif) {
        await this.api.put('/systemes/' + this.modif.id + '/jeton', { jeton: this.jeton });
      } else {
        await this.api.post('/systemes', { adresse: this.adresse, port: this.port, jeton: this.jeton, empreinte: this.cert.empreinte });
      }
      this.sdk.fermer({ ok: true });
    } catch (e: any) { this.erreur = texteErreur(this.i18n, e.donnees, e.message); }
    this.occupe = false;
  }
}
