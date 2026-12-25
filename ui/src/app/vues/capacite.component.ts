import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { PERIODES } from './datastore.component';

/** Vue globale > Capacité : historique relevé par l'appliance (système, supports et pool fin, datastores), réglage de
 *  l'intervalle de relevé et de la rétention. */
@Component({
  selector: 'kvcp-capacite',
  template: `
<div class="alert alert-danger" role="alert" *ngIf="erreur">
  <div class="alert-items"><div class="alert-item static">
    <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
    <span class="alert-text">{{ erreur }}</span>
  </div></div>
</div>
<form clrForm clrLayout="horizontal" clrLabelSize="2">
  <clr-select-container>
    <label>{{ 'Système kstore' | t }}</label>
    <select clrSelect [(ngModel)]="systeme" (ngModelChange)="chargerSeries()" name="sys">
      <option *ngFor="let s of systemes" [value]="s.id">{{ s.nom }}</option>
    </select>
  </clr-select-container>
  <clr-select-container>
    <label>{{ 'Objet' | t }}</label>
    <select clrSelect [(ngModel)]="serie" (ngModelChange)="charger()" name="serie">
      <option *ngFor="let s of series" [value]="s.type + '|' + s.cle">{{ libelle(s) }}</option>
    </select>
  </clr-select-container>
  <clr-select-container>
    <label>{{ 'Période' | t }}</label>
    <select clrSelect [(ngModel)]="jours" (ngModelChange)="charger()" name="jours">
      <option *ngFor="let j of periodes" [ngValue]="j.v">{{ j.l | t }}</option>
    </select>
  </clr-select-container>
</form>
<kvcp-graphique [points]="points" [intervalle]="reglages['capacite.intervalle_min']"></kvcp-graphique>

<h4>{{ 'Relevés' | t }}</h4>
<div class="kvcp-actions">
  <button class="btn btn-sm btn-link" (click)="relever()" [disabled]="occupe"><cds-icon shape="refresh"></cds-icon> {{ 'Relever maintenant' | t }}</button>
</div>
<form clrForm clrLayout="horizontal" clrLabelSize="2">
  <clr-input-container>
    <label>{{ 'Intervalle (min)' | t }}</label>
    <input clrInput type="number" min="5" max="1440" [(ngModel)]="saisie['capacite.intervalle_min']" name="int" />
    <clr-control-helper>{{ '5 à 1440 minutes' | t }}</clr-control-helper>
  </clr-input-container>
  <clr-input-container>
    <label>{{ 'Rétention (jours)' | t }}</label>
    <input clrInput type="number" min="1" max="1825" [(ngModel)]="saisie['capacite.retention_jours']" name="ret" />
    <clr-control-helper>{{ '1 à 1825 jours ; les relevés plus anciens sont supprimés' | t }}</clr-control-helper>
  </clr-input-container>
  <button type="button" class="btn btn-sm btn-primary" (click)="enregistrer()" [disabled]="occupe">{{ 'ENREGISTRER' | t }}</button>
  <span class="kvcp-ok" *ngIf="enregistre"><cds-icon shape="check-circle" status="success"></cds-icon> {{ 'Réglages enregistrés' | t }}</span>
</form>`,
})
export class CapaciteComponent implements OnInit {
  systemes: any[] = [];
  systeme = '';
  series: any[] = [];
  serie = 'systeme|';
  jours = 7;
  points: any[] = [];
  reglages: any = { 'capacite.intervalle_min': 15, 'capacite.retention_jours': 90 };
  saisie: any = {};
  periodes = PERIODES;
  occupe = false;
  enregistre = false;
  erreur = '';

  constructor(private api: ApiService, private i18n: I18nService) {}

  async ngOnInit() {
    try {
      this.systemes = await this.api.get('/systemes');
      this.reglages = await this.api.get('/capacite/reglages');
      this.saisie = { ...this.reglages };
      this.systeme = this.systemes[0]?.id || '';
      await this.chargerSeries();
    } catch (e: any) { this.erreur = e.message; }
  }

  libelle(s: any): string {
    if (s.type === 'systeme') { return this.i18n.t('Système (capacité totale)'); }
    return (s.type === 'support' ? this.i18n.t('Support') : this.i18n.t('Datastore')) + ' ' + s.cle;
  }

  async chargerSeries() {
    if (!this.systeme) { return; }
    this.series = await this.api.get('/capacite/series', { systeme: this.systeme });
    if (!this.series.some(s => s.type + '|' + s.cle === this.serie)) { this.serie = 'systeme|'; }
    await this.charger();
  }

  async charger() {
    if (!this.systeme) { return; }
    const [type, ...cle] = this.serie.split('|');
    try {
      this.points = await this.api.get('/capacite', { systeme: this.systeme, type, cle: cle.join('|'), jours: this.jours });
      this.erreur = '';
    } catch (e: any) { this.erreur = e.message; }
  }

  async relever() {
    this.occupe = true;
    try { await this.api.post('/capacite/relever', {}); await this.chargerSeries(); } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
  }

  async enregistrer() {
    this.occupe = true; this.enregistre = false;
    try {
      this.reglages = await this.api.put('/capacite/reglages', this.saisie);
      this.saisie = { ...this.reglages };
      this.enregistre = true; this.erreur = '';
    } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
  }
}
