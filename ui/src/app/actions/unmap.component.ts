import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';
import { Dialogue } from './base';

/** Modifier la récupération d'espace d'un VMFS 6 (priorité, méthode : vitesse fixe ou plage dynamique), comme la
 *  fenêtre native « Modifier la récupération d'espace » ; « Récupérer maintenant » lance un UNMAP immédiat. */
@Component({
  selector: 'kvcp-unmap',
  template: `
<div class="kvcp-modale">
  <div class="modal-body">
    <div class="alert alert-danger" role="alert" *ngIf="erreur">
      <div class="alert-items"><div class="alert-item static">
        <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
        <span class="alert-text">{{ erreur }}</span>
      </div></div>
    </div>
    <span class="spinner spinner-inline" *ngIf="!u && !erreur"></span>
    <ng-container *ngIf="u && !operation">
      <ng-container *ngIf="mode === 'regler'">
        <p>{{ 'L\\'hôte ESXi rend au pool fin de kstore les blocs libérés du VMFS (UNMAP), en tâche de fond.' | t }}</p>
        <form clrForm clrLayout="horizontal" clrLabelSize="4">
          <clr-radio-container>
            <label>{{ 'Récupération automatique' | t }}</label>
            <clr-radio-wrapper>
              <input type="radio" clrRadio name="prio" value="low" [(ngModel)]="s.priorite" />
              <label>{{ 'Activée (priorité basse)' | t }}</label>
            </clr-radio-wrapper>
            <clr-radio-wrapper>
              <input type="radio" clrRadio name="prio" value="none" [(ngModel)]="s.priorite" />
              <label>{{ 'Désactivée' | t }}</label>
            </clr-radio-wrapper>
          </clr-radio-container>
          <clr-radio-container *ngIf="s.priorite === 'low'">
            <label>{{ 'Méthode' | t }}</label>
            <clr-radio-wrapper>
              <input type="radio" clrRadio name="meth" value="fixed" [(ngModel)]="s.methode" />
              <label>{{ 'Vitesse fixe' | t }}</label>
            </clr-radio-wrapper>
            <clr-radio-wrapper>
              <input type="radio" clrRadio name="meth" value="dynamic" [(ngModel)]="s.methode" />
              <label>{{ 'Plage dynamique' | t }}</label>
            </clr-radio-wrapper>
          </clr-radio-container>
          <clr-input-container *ngIf="s.priorite === 'low' && s.methode === 'fixed'">
            <label>{{ 'Vitesse (Mo/s)' | t }}</label>
            <input clrInput type="number" [min]="b.min" [max]="b.max" [(ngModel)]="s.fixe_mo" name="fixe" />
            <clr-control-helper>{{ '{0} à {1} Mo/s' | t: b.min : b.max }}</clr-control-helper>
          </clr-input-container>
          <ng-container *ngIf="s.priorite === 'low' && s.methode === 'dynamic'">
            <clr-input-container>
              <label>{{ 'Minimum (Mo/s)' | t }}</label>
              <input clrInput type="number" [min]="b.min" [max]="b.max" [(ngModel)]="s.dyn_min_mo" name="dmin" />
            </clr-input-container>
            <clr-input-container>
              <label>{{ 'Maximum (Mo/s)' | t }}</label>
              <input clrInput type="number" [min]="b.min" [max]="b.max" [(ngModel)]="s.dyn_max_mo" name="dmax" />
              <clr-control-helper>{{ '{0} à {1} Mo/s' | t: b.min : b.max }}</clr-control-helper>
            </clr-input-container>
          </ng-container>
        </form>
      </ng-container>
      <ng-container *ngIf="mode === 'maintenant'">
        <p>{{ 'Tout l\\'espace libre du datastore est rendu tout de suite au pool fin de kstore (UNMAP lancé par un hôte qui monte le datastore). L\\'opération peut charger le stockage quelques minutes.' | t }}</p>
      </ng-container>
    </ng-container>
    <kvcp-operation *ngIf="operation" [id]="operation" (fin)="finOperation()"></kvcp-operation>
  </div>
  <div class="modal-footer">
    <ng-container *ngIf="!operation">
      <button type="button" class="btn btn-outline" (click)="sdk.fermer()">{{ 'ANNULER' | t }}</button>
      <button type="button" class="btn btn-primary" (click)="valider()" [disabled]="occupe || !u || !valide()"><ng-container *ngIf="mode === 'maintenant'">{{ 'RÉCUPÉRER' | t }}</ng-container><ng-container *ngIf="mode !== 'maintenant'">{{ 'OK' | t }}</ng-container></button>
    </ng-container>
    <button type="button" class="btn btn-primary" *ngIf="operation" [disabled]="!fini" (click)="fermer()">{{ 'FERMER' | t }}</button>
  </div>
</div>`,
})
export class UnmapComponent extends Dialogue implements OnInit {
  mode = 'regler';
  u: any = null;
  b: any = { min: 100, max: 2000 };
  s: any = { priorite: 'low', methode: 'fixed', fixe_mo: 100, dyn_min_mo: 100, dyn_max_mo: 2000 };

  constructor(api: ApiService, sdk: SdkService, i18n: I18nService) {
    super(api, sdk, i18n);
    this.mode = sdk.donneesModale()?.mode || 'regler';
  }

  async ngOnInit() {
    try {
      const r = await this.api.get('/unmap', { datastore: this.sdk.objet() });
      this.u = r.unmap; this.b = r.bornes;
      if (!this.u) { this.erreur = this.i18n.t('Récupération d\'espace réservée aux datastores VMFS.'); return; }
      this.s = { priorite: this.u.priorite === 'none' ? 'none' : 'low', methode: this.u.methode || 'fixed',
                 fixe_mo: this.u.fixe_mo || 100, dyn_min_mo: this.u.dyn_min_mo || 100, dyn_max_mo: this.u.dyn_max_mo || 2000 };
    } catch (e: any) { this.erreur = e.message; }
  }

  valide(): boolean {
    if (this.mode !== 'regler') { return true; }
    const ok = (v: number) => v >= this.b.min && v <= this.b.max;
    if (this.s.priorite === 'none') { return true; }
    return this.s.methode === 'fixed' ? ok(this.s.fixe_mo) : ok(this.s.dyn_min_mo) && ok(this.s.dyn_max_mo) &&
      this.s.dyn_min_mo <= this.s.dyn_max_mo;
  }

  async valider() {
    if (this.mode === 'maintenant') { return this.lancer('/unmap/recuperer', { datastore: this.sdk.objet() }); }
    this.occupe = true; this.erreur = '';
    try {
      await this.api.put('/unmap', { datastore: this.sdk.objet(), ...this.s });
      this.sdk.fermer({ enregistre: true });
    } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
  }
}
