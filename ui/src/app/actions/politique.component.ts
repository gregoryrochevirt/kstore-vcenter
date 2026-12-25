import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';
import { Dialogue } from './base';

/** Modifier la politique de snapshots kstore d'un datastore : fréquence, heure, rétention (exécutée par l'appliance). */
@Component({
  selector: 'kvcp-politique',
  template: `
<div class="kvcp-modale">
  <div class="modal-body">
    <div class="alert alert-danger" role="alert" *ngIf="erreur">
      <div class="alert-items"><div class="alert-item static">
        <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
        <span class="alert-text">{{ erreur }}</span>
      </div></div>
    </div>
    <span class="spinner spinner-inline" *ngIf="!pret && !erreur"></span>
    <form clrForm clrLayout="horizontal" clrLabelSize="4" *ngIf="pret">
      <clr-toggle-container>
        <label>{{ 'Politique' | t }}</label>
        <clr-toggle-wrapper>
          <input type="checkbox" clrToggle [(ngModel)]="p.actif" name="actif" />
          <label>{{ (p.actif ? 'Activée' : 'Désactivée') | t }}</label>
        </clr-toggle-wrapper>
      </clr-toggle-container>
      <clr-select-container>
        <label>{{ 'Fréquence' | t }}</label>
        <select clrSelect [(ngModel)]="p.frequence" name="frequence">
          <option value="horaire">{{ 'Toutes les N heures' | t }}</option>
          <option value="quotidien">{{ 'Chaque jour' | t }}</option>
          <option value="hebdomadaire">{{ 'Chaque semaine' | t }}</option>
        </select>
      </clr-select-container>
      <clr-select-container *ngIf="p.frequence === 'horaire'">
        <label>{{ 'Intervalle' | t }}</label>
        <select clrSelect [(ngModel)]="p.intervalle" name="intervalle">
          <option *ngFor="let n of [1, 2, 3, 4, 6, 8, 12]" [ngValue]="n">{{ '{0} h' | t: n }}</option>
        </select>
        <clr-control-helper>{{ 'Heures alignées sur minuit (0 h, 4 h, 8 h… pour 4 h)' | t }}</clr-control-helper>
      </clr-select-container>
      <clr-select-container *ngIf="p.frequence === 'hebdomadaire'">
        <label>{{ 'Jour' | t }}</label>
        <select clrSelect [(ngModel)]="p.jour" name="jour">
          <option *ngFor="let j of jours; let i = index" [ngValue]="i">{{ j | t }}</option>
        </select>
      </clr-select-container>
      <clr-input-container>
        <label>{{ p.frequence === 'horaire' ? ('Minute (HH:MM, minute retenue)' | t) : ('Heure' | t) }}</label>
        <input clrInput type="time" [(ngModel)]="p.heure" name="heure" required />
      </clr-input-container>
      <clr-input-container>
        <label>{{ 'Fuseau horaire' | t }}</label>
        <input clrInput [(ngModel)]="p.fuseau" name="fuseau" required />
      </clr-input-container>
      <clr-input-container>
        <label>{{ 'Rétention (snapshots)' | t }}</label>
        <input clrInput type="number" min="1" max="512" [(ngModel)]="p.retention" name="retention" required />
        <clr-control-helper>{{ 'Au-delà, les plus anciens snapshots pris par cette politique sont supprimés ; les snapshots pris à la main ne sont jamais touchés.' | t }}</clr-control-helper>
      </clr-input-container>
    </form>
  </div>
  <div class="modal-footer">
    <button type="button" class="btn btn-outline" (click)="sdk.fermer()">{{ 'ANNULER' | t }}</button>
    <button type="button" class="btn btn-primary" (click)="enregistrer()" [disabled]="occupe || !valide()">{{ 'OK' | t }}</button>
  </div>
</div>`,
})
export class PolitiqueComponent extends Dialogue implements OnInit {
  pret = false;
  jours = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];
  p: any = { actif: true, frequence: 'quotidien', intervalle: 4, jour: 0, heure: '01:00', retention: 7,
             fuseau: 'Europe/Paris' };

  constructor(api: ApiService, sdk: SdkService, i18n: I18nService) { super(api, sdk, i18n); }

  async ngOnInit() {
    try {
      const r = await this.api.get('/politique', { datastore: this.sdk.objet() });
      if (r.politique) { this.p = { ...this.p, ...r.politique }; }
      this.pret = true;
    } catch (e: any) { this.erreur = e.message; }
  }

  valide(): boolean {
    return /^([01]\d|2[0-3]):[0-5]\d$/.test(this.p.heure || '') && this.p.retention >= 1 && this.p.retention <= 512 &&
      !!this.p.fuseau;
  }

  async enregistrer() {
    this.occupe = true; this.erreur = '';
    try {
      await this.api.put('/politique', { datastore: this.sdk.objet(), ...this.p });
      this.sdk.fermer({ enregistre: true });
    } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
  }
}
