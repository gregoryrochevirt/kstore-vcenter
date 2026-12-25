import { Component, OnInit } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';
import { Dialogue } from './base';

/** Actions sur un datastore kstore : agrandir, snapshot, monter sur tous les hôtes du cluster, supprimer, restaurer. */
@Component({
  selector: 'kvcp-datastore-action',
  template: `
<div class="kvcp-modale">
  <div class="modal-body">
    <div class="alert alert-danger" role="alert" *ngIf="erreur">
      <div class="alert-items"><div class="alert-item static">
        <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
        <span class="alert-text">{{ erreur }}</span>
      </div></div>
    </div>
    <span class="spinner spinner-inline" *ngIf="!v && !erreur"></span>
    <ng-container *ngIf="v && !operation">
      <p *ngIf="!k">{{ 'Ce datastore n\\'est pas porté par un système kstore enregistré dans le plugin.' | t }}</p>
      <ng-container *ngIf="k">
        <div class="kvcp-nv">
          <span class="k">{{ 'Datastore' | t }}</span><span>{{ d.nom }}</span>
          <span class="k">{{ 'Volume kstore' | t }}</span><span>{{ k.volume }} — {{ k.nom_systeme }}</span>
          <span class="k">{{ 'Taille' | t }}</span><span>{{ k.taille_octets | octets }}</span>
        </div>
        <form clrForm clrLayout="horizontal" clrLabelSize="4" *ngIf="action === 'agrandir'">
          <clr-input-container>
            <label>{{ 'Nouvelle taille (Gio)' | t }}</label>
            <input clrInput type="number" [(ngModel)]="taille" name="taille" [min]="tailleMin + 1" />
            <clr-control-helper>{{ 'Supérieure à {0} Gio ; le volume kstore puis le datastore sont agrandis' | t: tailleMin }}</clr-control-helper>
          </clr-input-container>
        </form>
        <ng-container *ngIf="action === 'snapshot'">
          <p *ngIf="k.snapshots_possibles">{{ 'Un snapshot du volume kstore est pris immédiatement (cohérent au plan du stockage, pas des VM). Il est nommé par sa date.' | t }}</p>
          <p *ngIf="!k.snapshots_possibles">{{ 'Snapshots indisponibles : le volume n\\'est ni sur ZFS ni dans un pool LVM fin.' | t }}</p>
        </ng-container>
        <ng-container *ngIf="action === 'presenter'">
          <p>{{ 'Le datastore sera présenté aux hôtes de :' | t }}</p>
          <clr-select-container>
            <label>{{ 'Cluster' | t }}</label>
            <select clrSelect [(ngModel)]="cible" name="cible">
              <option *ngFor="let c of v.clusters" [value]="c.id">{{ c.nom }}</option>
            </select>
          </clr-select-container>
          <p>{{ 'Hôtes déjà montés : {0}' | t: d.hotes.join(', ') }}</p>
        </ng-container>
        <ng-container *ngIf="action === 'supprimer' || action === 'restaurer'">
          <div class="alert alert-danger" role="alert" *ngIf="bloque().length">
            <div class="alert-items"><div class="alert-item static">
              <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
              <span class="alert-text">{{ (action === 'supprimer' ? 'Suppression impossible : VM ou modèles présents sur le datastore : {0}' : 'Restauration impossible : VM allumées : {0}') | t: bloque().join(', ') }}</span>
            </div></div>
          </div>
          <div class="alert alert-warning" role="alert" *ngIf="!bloque().length">
            <div class="alert-items"><div class="alert-item static">
              <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-triangle"></cds-icon></div>
              <span class="alert-text">{{ (action === 'supprimer' ? 'Le datastore est démonté de tous les hôtes puis le volume kstore et ses snapshots sont détruits. Action irréversible.' : 'Le datastore revient à l\\'état du snapshot {0} : les données écrites depuis sont perdues.') | t: snapshot }}</span>
            </div></div>
          </div>
          <form clrForm clrLayout="horizontal" clrLabelSize="4" *ngIf="!bloque().length">
            <clr-input-container>
              <label>{{ 'Confirmez avec le nom du datastore' | t }}</label>
              <input clrInput [(ngModel)]="confirmer" name="confirmer" [placeholder]="d.nom" />
            </clr-input-container>
          </form>
        </ng-container>
      </ng-container>
    </ng-container>
    <kvcp-operation *ngIf="operation" [id]="operation" (fin)="finOperation()"></kvcp-operation>
  </div>
  <div class="modal-footer">
    <ng-container *ngIf="!operation">
      <button type="button" class="btn btn-outline" (click)="sdk.fermer()">{{ 'ANNULER' | t }}</button>
      <button type="button" class="btn" [class.btn-primary]="!danger()" [class.btn-danger]="danger()" (click)="valider()" [disabled]="occupe || !valide()">{{ bouton() | t }}</button>
    </ng-container>
    <button type="button" class="btn btn-primary" *ngIf="operation" [disabled]="!fini" (click)="fermer()">{{ 'FERMER' | t }}</button>
  </div>
</div>`,
})
export class DatastoreActionComponent extends Dialogue implements OnInit {
  action = '';
  v: any = null;
  d: any = null;
  k: any = null;
  taille = 0;
  tailleMin = 0;
  cible = '';
  confirmer = '';
  snapshot = '';

  constructor(api: ApiService, sdk: SdkService, i18n: I18nService, route: ActivatedRoute) {
    super(api, sdk, i18n);
    this.action = route.snapshot.data['action'];
    this.snapshot = sdk.donneesModale()?.snapshot || '';
  }

  async ngOnInit() {
    try {
      this.v = await this.api.get('/vue', { objet: this.sdk.objet() });
      this.d = this.v.datastores[0];
      this.k = this.d.kstore;
      if (this.k) {
        this.tailleMin = Math.ceil(this.k.taille_octets / 2 ** 30);
        this.taille = this.tailleMin + 100;
      }
      const c = this.sdk.donneesModale()?.cible;
      this.cible = (this.v.clusters.find((x: any) => x.id === c) || this.v.clusters[0] || {}).id || '';
    } catch (e: any) { this.erreur = e.message; }
  }

  bloque(): string[] { return this.action === 'supprimer' ? this.v.vms : this.v.vms_allumees; }

  danger(): boolean { return this.action === 'supprimer' || this.action === 'restaurer'; }

  bouton(): string {
    return ({ agrandir: 'AGRANDIR', snapshot: 'PRENDRE', presenter: 'MONTER', supprimer: 'SUPPRIMER', restaurer: 'RESTAURER' } as any)[this.action];
  }

  valide(): boolean {
    if (!this.k) { return false; }
    switch (this.action) {
      case 'agrandir': return this.taille > this.tailleMin;
      case 'snapshot': return this.k.snapshots_possibles;
      case 'presenter': return !!this.cible;
      default: return !this.bloque().length && this.confirmer === this.d.nom;
    }
  }

  valider() {
    const ds = this.sdk.objet();
    switch (this.action) {
      case 'agrandir': return this.lancer('/datastores/agrandir', { datastore: ds, taille_gio: this.taille });
      case 'snapshot': return this.lancer('/datastores/snapshots', { datastore: ds });
      case 'presenter': return this.lancer('/datastores/presenter', { datastore: ds, cible: this.cible });
      case 'supprimer': return this.lancer('/datastores/supprimer', { datastore: ds, confirmer: this.confirmer });
      default: return this.lancer('/datastores/snapshots/restaurer', { datastore: ds, snapshot: this.snapshot, confirmer: this.confirmer });
    }
  }
}
