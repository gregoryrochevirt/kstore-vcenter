import { Component, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';
import { Dialogue } from './base';

/** Assistant « Nouveau datastore kstore » (cluster ou hôte) : type, système et support, nom et taille, hôtes. */
@Component({
  selector: 'kvcp-creer',
  template: `
<kvcp-wizard [titre]="'Nouveau datastore kstore' | t" [pages]="pages" [courante]="page" (courante$)="page = $event"
             [valide]="valide()" [occupe]="occupe" [fini]="!!operation" [libelles]="libelles"
             (suivant)="page = page + 1" (terminer)="terminer()" (annuler)="sdk.fermer()" (fermer)="fermer()">
  <div class="alert alert-danger" role="alert" *ngIf="erreur">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ erreur }}</span>
    </div></div>
  </div>
  <ng-container *ngIf="!operation">
    <ng-container *ngIf="page === 0">
      <p>{{ 'Indiquez le type de datastore.' | t }}</p>
      <clr-radio-container>
        <clr-radio-wrapper>
          <input type="radio" clrRadio name="proto" value="nfs" [(ngModel)]="protocole" />
          <label>NFS 3</label>
        </clr-radio-wrapper>
        <clr-control-helper></clr-control-helper>
        <clr-radio-wrapper>
          <input type="radio" clrRadio name="proto" value="iscsi" [(ngModel)]="protocole" />
          <label>VMFS 6 (iSCSI)</label>
        </clr-radio-wrapper>
      </clr-radio-container>
      <p *ngIf="protocole === 'nfs'">{{ 'kstore crée un volume et son export NFS, limité aux adresses VMkernel des hôtes ; l\\'export est monté sur chaque hôte.' | t }}</p>
      <p *ngIf="protocole === 'iscsi'">{{ 'kstore crée un volume et une cible iSCSI réservée aux hôtes ; l\\'adaptateur iSCSI logiciel est activé, la cible ajoutée, les adaptateurs réanalysés et le LUN formaté en VMFS 6.' | t }}</p>
    </ng-container>

    <ng-container *ngIf="page === 1">
      <clr-datagrid [(clrDgSingleSelected)]="systeme" [clrDgLoading]="!systemes">
        <clr-dg-column>{{ 'Système kstore' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'Adresse' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'Version' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'Libre' | t }}</clr-dg-column>
        <clr-dg-placeholder>{{ 'Aucun système kstore : ajoutez-en un depuis le menu kstore.' | t }}</clr-dg-placeholder>
        <clr-dg-row *ngFor="let s of systemes || []" [clrDgItem]="s" [clrDgSelectable]="!s.erreur">
          <clr-dg-cell><cds-icon shape="storage"></cds-icon> {{ s.nom }}</clr-dg-cell>
          <clr-dg-cell>{{ s.adresse.split(',').join(', ') }}</clr-dg-cell>
          <clr-dg-cell>{{ s.version }}</clr-dg-cell>
          <clr-dg-cell>{{ s.erreur || (s.systeme?.capacite?.libre_octets | octets) }}</clr-dg-cell>
        </clr-dg-row>
      </clr-datagrid>
      <ng-container *ngIf="systeme">
        <h4>{{ 'Support' | t }}</h4>
        <clr-datagrid [(clrDgSingleSelected)]="support">
          <clr-dg-column>{{ 'Nom' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Type' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Capacité' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Libre' | t }}</clr-dg-column>
          <clr-dg-column>{{ 'Provisionnement fin' | t }}</clr-dg-column>
          <clr-dg-row *ngFor="let s of systeme.systeme?.supports || []" [clrDgItem]="s">
            <clr-dg-cell>{{ s.nom }}</clr-dg-cell>
            <clr-dg-cell>{{ s.type === 'zpool' ? 'ZFS' : 'LVM' }}</clr-dg-cell>
            <clr-dg-cell>{{ s.total_octets | octets }}</clr-dg-cell>
            <clr-dg-cell>{{ s.libre_octets | octets }}</clr-dg-cell>
            <clr-dg-cell>{{ s.type === 'zpool' || s.fin ? ('Oui' | t) : ('Non' | t) }}<span *ngIf="s.fin_libre_octets != null"> — {{ 'libre dans le pool fin : {0}' | t: (s.fin_libre_octets | octets) }}</span></clr-dg-cell>
          </clr-dg-row>
        </clr-datagrid>
      </ng-container>
    </ng-container>

    <ng-container *ngIf="page === 2">
      <form clrForm clrLayout="horizontal" clrLabelSize="4">
        <clr-input-container>
          <label>{{ 'Nom du datastore' | t }}</label>
          <input clrInput [(ngModel)]="nom" name="nom" required pattern="[a-z0-9][a-z0-9-]{0,27}" />
          <clr-control-helper>{{ 'Minuscules, chiffres et tirets, 28 caractères au plus ; volume kstore « vs-nom »' | t }}</clr-control-helper>
          <clr-control-error>{{ 'Nom invalide' | t }}</clr-control-error>
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Taille (Gio)' | t }}</label>
          <input clrInput type="number" min="1" [(ngModel)]="taille" name="taille" required />
          <clr-control-helper>{{ 'Libre sur le support : {0}' | t: ((fin && support?.fin_libre_octets != null ? support?.fin_libre_octets : support?.libre_octets) | octets) }}</clr-control-helper>
        </clr-input-container>
        <clr-checkbox-container>
          <label>{{ 'Provisionnement' | t }}</label>
          <clr-checkbox-wrapper>
            <input type="checkbox" clrCheckbox [(ngModel)]="fin" name="fin" [disabled]="support?.type !== 'zpool' && !support?.fin" />
            <label>{{ 'Fin (permet les snapshots kstore)' | t }}</label>
          </clr-checkbox-wrapper>
        </clr-checkbox-container>
        <clr-select-container *ngIf="protocole === 'nfs'">
          <label>{{ 'Adresse NFS du kstore' | t }}</label>
          <select clrSelect [(ngModel)]="serveur" name="serveur">
            <option value="">{{ 'Automatique (adresse de service)' | t }}</option>
            <option *ngFor="let a of systeme?.systeme?.adresses || []" [value]="a.adresse">{{ a.adresse }} ({{ a.role }})</option>
          </select>
        </clr-select-container>
      </form>
    </ng-container>

    <ng-container *ngIf="page === 3">
      <p>{{ 'Le datastore sera présenté à tous les hôtes connectés de {0}.' | t: (v?.objet?.nom || '') }}</p>
      <clr-datagrid [clrDgLoading]="!v">
        <clr-dg-column>{{ 'Hôte' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
        <clr-dg-column>{{ 'Adresses VMkernel' | t }}</clr-dg-column>
        <clr-dg-column *ngIf="protocole === 'iscsi'">{{ 'Adaptateur iSCSI logiciel' | t }}</clr-dg-column>
        <clr-dg-row *ngFor="let h of v?.hotes || []">
          <clr-dg-cell><cds-icon shape="host"></cds-icon> {{ h.nom }}</clr-dg-cell>
          <clr-dg-cell>{{ h.connexion === 'connected' ? ('Connecté' | t) : h.connexion }}{{ h.maintenance ? ' — ' + ('maintenance' | t) : '' }}</clr-dg-cell>
          <clr-dg-cell>{{ vmk(h) }}</clr-dg-cell>
          <clr-dg-cell *ngIf="protocole === 'iscsi'">{{ h.iscsi ? h.iscsi.iqn : ('sera activé' | t) }}</clr-dg-cell>
        </clr-dg-row>
      </clr-datagrid>
    </ng-container>

    <ng-container *ngIf="page === 4">
      <div class="kvcp-nv">
        <span class="k">{{ 'Type' | t }}</span><span>{{ protocole === 'nfs' ? 'NFS 3' : 'VMFS 6 (iSCSI)' }}</span>
        <span class="k">{{ 'Nom' | t }}</span><span>{{ nom }}</span>
        <span class="k">{{ 'Taille' | t }}</span><span>{{ taille }} Gio{{ fin ? ' — ' + ('fin' | t) : '' }}</span>
        <span class="k">{{ 'Système kstore' | t }}</span><span>{{ systeme?.nom }} ({{ (systeme?.adresse || '').split(',').join(', ') }})</span>
        <span class="k">{{ 'Support' | t }}</span><span>{{ support?.nom }}</span>
        <span class="k">{{ 'Hôtes' | t }}</span><span>{{ nomsHotes() }}</span>
      </div>
    </ng-container>
  </ng-container>
  <kvcp-operation *ngIf="operation" [id]="operation" (fin)="finOperation()"></kvcp-operation>
</kvcp-wizard>`,
})
export class CreerComponent extends Dialogue implements OnInit {
  page = 0;
  protocole = 'nfs';
  systemes: any[] | null = null;
  systeme: any = null;
  support: any = null;
  nom = '';
  taille = 100;
  fin = true;
  serveur = '';
  v: any = null;

  constructor(api: ApiService, sdk: SdkService, i18n: I18nService) { super(api, sdk, i18n); }

  get pages(): string[] {
    return ['Type', 'Système kstore et support', 'Nom et taille', 'Hôtes', 'Prêt à terminer'].map(p => this.i18n.t(p));
  }

  async ngOnInit() {
    try {
      const [s, v] = await Promise.all([this.api.get('/systemes', { rafraichir: 1 }), this.api.get('/vue', { objet: this.sdk.objet() })]);
      this.systemes = s;
      this.v = v;
      if (s.length === 1 && !s[0].erreur) { this.systeme = s[0]; }
    } catch (e: any) { this.erreur = e.message; this.systemes = []; }
  }

  valide(): boolean {
    switch (this.page) {
      case 1: return !!this.systeme && !!this.support;
      case 2: return /^[a-z0-9][a-z0-9-]{0,27}$/.test(this.nom) && this.taille >= 1;
      case 3: return (this.v?.hotes || []).some((h: any) => h.connexion === 'connected');
      default: return true;
    }
  }

  vmk(h: any): string { return (h.vmk || []).map((k: any) => k.device + ' ' + k.ip).join(', '); }

  nomsHotes(): string {
    return (this.v?.hotes || []).filter((h: any) => h.connexion === 'connected').map((h: any) => h.nom).join(', ');
  }

  terminer() {
    const fin = this.fin && (this.support?.type === 'zpool' || this.support?.fin);
    this.lancer('/datastores', {
      cible: this.sdk.objet(), systeme: this.systeme.id, nom: this.nom, protocole: this.protocole,
      taille_gio: this.taille, support: this.support.nom, fin, serveur: this.serveur || null,
    });
  }
}
