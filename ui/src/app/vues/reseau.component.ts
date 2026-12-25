import { Component, Input, OnInit } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

/* Colonnes et cellules communes aux grilles en lecture et en sélection (Clarity exige qu'elles soient écrites dans
 * la grille elle-même : un ng-template projeté hors de clr-datagrid n'a pas les fournisseurs de la grille). */
const COL_LIAISON = `
  <clr-dg-column>{{ 'Hôte' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'VMkernel' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'Adresse' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'Groupe de ports' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'Cartes actives / en attente' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'Conformité VMware' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
  <clr-dg-placeholder>{{ 'Aucun VMkernel dans le sous-réseau des portails kstore (cible routée) ou adaptateur iSCSI logiciel absent : pas de liaison de ports (Broadcom KB 317719).' | t }}</clr-dg-placeholder>
`;
const CEL_LIAISON = `
  <clr-dg-cell><cds-icon shape="host"></cds-icon> {{ r.hote }}</clr-dg-cell>
  <clr-dg-cell class="kvcp-mono">{{ r.vmk }}</clr-dg-cell>
  <clr-dg-cell class="kvcp-mono">{{ r.ip }}</clr-dg-cell>
  <clr-dg-cell>{{ r.portgroup }}</clr-dg-cell>
  <clr-dg-cell class="kvcp-mono">{{ r.actifs.join(', ') || '—' }} / {{ r.attente.join(', ') || '—' }}{{ r.lacp ? ' (LACP)' : '' }}</clr-dg-cell>
  <clr-dg-cell>{{ (r.conforme ? 'Conforme' : 'Non conforme') | t }}{{ r.detail ? ' — ' + r.detail : '' }}</clr-dg-cell>
  <clr-dg-cell>
    <ng-container *ngIf="r.lie"><cds-icon shape="check-circle" status="success"></cds-icon> {{ 'Lié' | t }}</ng-container>
    <ng-container *ngIf="!r.lie && r.recommande"><cds-icon shape="exclamation-triangle" status="warning"></cds-icon> {{ 'Non lié (recommandé)' | t }}</ng-container>
    <ng-container *ngIf="!r.lie && !r.recommande">{{ 'Non lié' | t }}</ng-container>
    <ng-container *ngIf="r.lie && !r.recommande"> <cds-icon shape="exclamation-triangle" status="warning"></cds-icon> {{ 'non recommandé' | t }}</ng-container>
    <div class="kvcp-aide" *ngIf="r.motif">{{ motif(r.motif) }}</div>
  </clr-dg-cell>
`;
const COL_CHEMINS = `
  <clr-dg-column>{{ 'Hôte' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'LUN' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'Chemins (actifs)' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'Politique' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'IOPS par chemin' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
  <clr-dg-placeholder>{{ 'Aucun LUN kstore sur ces hôtes.' | t }}</clr-dg-placeholder>
`;
const CEL_CHEMINS = `
  <clr-dg-cell><cds-icon shape="host"></cds-icon> {{ r.hote }}</clr-dg-cell>
  <clr-dg-cell class="kvcp-mono">{{ r.naa }}</clr-dg-cell>
  <clr-dg-cell>{{ r.chemins }} ({{ r.actifs }})</clr-dg-cell>
  <clr-dg-cell class="kvcp-mono">{{ r.politique }}</clr-dg-cell>
  <clr-dg-cell>{{ r.iops ?? '—' }}</clr-dg-cell>
  <clr-dg-cell>
    <ng-container *ngIf="r.rr_conforme && r.iops_conforme"><cds-icon shape="check-circle" status="success"></cds-icon> {{ 'Conforme' | t }}</ng-container>
    <ng-container *ngIf="!r.rr_conforme || !r.iops_conforme"><cds-icon shape="exclamation-triangle" status="warning"></cds-icon> {{ (!r.rr_conforme ? 'Round Robin recommandé' : 'IOPS=1 recommandé') | t }}</ng-container>
  </clr-dg-cell>
`;

/** Bonnes pratiques réseau et chemins (dans Configurer > Bonnes pratiques hôte kstore) : liaison de ports iSCSI,
 *  MTU de bout en bout (VMkernel, vSwitch / vDS, kstore, vmkping sans fragmentation), politique de chemins des LUN
 *  kstore. En fenêtre modale (aperçu), les éléments non conformes sont cochés et rien n'est appliqué sans OK. */
@Component({
  selector: 'kvcp-reseau',
  template: `
<h3 *ngIf="!modale">{{ 'Réseau et chemins de stockage' | t }}</h3>
<p *ngIf="!modale">{{ 'Liaison de ports iSCSI seulement avec plusieurs VMkernel dans le sous-réseau non routé du portail kstore, une carte active chacun ; MTU identique de bout en bout ; Round Robin avec IOPS=1 pour les LUN kstore.' | t }}</p>
<div class="alert alert-danger" role="alert" *ngIf="erreur">
  <div class="alert-items"><div class="alert-item static">
    <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
    <span class="alert-text">{{ erreur }}</span>
  </div></div>
</div>
<div class="kvcp-actions" *ngIf="!modale">
  <button class="btn btn-sm btn-link" (click)="appliquer()" [disabled]="charge || !aCorriger()"><cds-icon shape="check-circle"></cds-icon> {{ 'Appliquer les bonnes pratiques réseau...' | t }}</button>
  <button class="btn btn-sm btn-link" (click)="charger()" [disabled]="charge"><cds-icon shape="refresh"></cds-icon> {{ 'Actualiser' | t }}</button>
</div>
<span class="spinner spinner-inline" *ngIf="charge"></span>

<h4>{{ 'Liaison de ports iSCSI' | t }}</h4>
<clr-datagrid [(clrDgSelected)]="selLiaison" *ngIf="modale">
  ${COL_LIAISON}
  <clr-dg-row *clrDgItems="let r of liaison" [clrDgItem]="r" [clrDgSelectable]="r.recommande && !r.lie">
    ${CEL_LIAISON}
  </clr-dg-row>
  <clr-dg-footer>{{ liaison.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
</clr-datagrid>
<clr-datagrid *ngIf="!modale">
    ${COL_LIAISON}
    <clr-dg-row *clrDgItems="let r of liaison" [clrDgItem]="r">
      ${CEL_LIAISON}
    </clr-dg-row>
    <clr-dg-footer>{{ liaison.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
  </clr-datagrid>

<h4>{{ 'MTU de bout en bout' | t }}</h4>
<clr-datagrid>
  <clr-dg-column>{{ 'Hôte' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'VMkernel' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'MTU VMkernel' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'Commutateur' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'MTU kstore' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'vmkping -d' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'Réseau dédié' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
  <clr-dg-placeholder>{{ 'Aucun VMkernel de stockage kstore.' | t }}</clr-dg-placeholder>
  <clr-dg-row *clrDgItems="let r of mtu" [clrDgItem]="r">
    <clr-dg-cell><cds-icon shape="host"></cds-icon> {{ r.hote }}</clr-dg-cell>
    <clr-dg-cell class="kvcp-mono">{{ r.vmk }}</clr-dg-cell>
    <clr-dg-cell>{{ r.vmk_mtu }}</clr-dg-cell>
    <clr-dg-cell>{{ r.commutateur }} ({{ r.commutateur_mtu ?? '—' }})</clr-dg-cell>
    <clr-dg-cell>{{ r.kstore_mtu ?? '—' }}</clr-dg-cell>
    <clr-dg-cell>
      <ng-container *ngIf="!r.test">—</ng-container>
      <ng-container *ngIf="r.test">{{ '{0} octets : {1}/{2} reçus' | t: r.test.taille : (r.test.recus ?? 0) : (r.test.envoyes ?? 3) }}{{ r.test.erreur ? ' — ' + r.test.erreur : '' }}</ng-container>
    </clr-dg-cell>
    <clr-dg-cell>{{ r.dedie ? ('Oui' | t) : ('Non' | t) + ' (' + r.services.join(', ') + ')' }}</clr-dg-cell>
    <clr-dg-cell>
      <ng-container *ngIf="r.coherent"><cds-icon shape="check-circle" status="success"></cds-icon> {{ 'Conforme' | t }}</ng-container>
      <ng-container *ngIf="!r.coherent"><cds-icon shape="exclamation-triangle" status="warning"></cds-icon> {{ 'À corriger sur le réseau' | t }}</ng-container>
    </clr-dg-cell>
  </clr-dg-row>
  <clr-dg-footer>{{ mtu.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
</clr-datagrid>
<p class="kvcp-aide">{{ 'Le MTU est contrôlé, jamais modifié par le plugin : 9000 seulement si tout le chemin le porte (VMkernel, commutateurs virtuels et physiques, kstore ; vmkping -d -s 8972), sinon 1500. Réseau iSCSI dédié : VLAN ou segment propre, VMkernel sans autre service.' | t }}</p>

<h4>{{ 'Politique de chemins des LUN kstore' | t }}</h4>
<clr-datagrid [(clrDgSelected)]="selChemins" *ngIf="modale">
  ${COL_CHEMINS}
  <clr-dg-row *clrDgItems="let r of chemins" [clrDgItem]="r" [clrDgSelectable]="!r.rr_conforme || !r.iops_conforme">
    ${CEL_CHEMINS}
  </clr-dg-row>
  <clr-dg-footer>{{ chemins.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
</clr-datagrid>
<clr-datagrid *ngIf="!modale">
    ${COL_CHEMINS}
    <clr-dg-row *clrDgItems="let r of chemins" [clrDgItem]="r">
      ${CEL_CHEMINS}
    </clr-dg-row>
    <clr-dg-footer>{{ chemins.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
  </clr-datagrid>

<h4>{{ 'Règle SATP des LUN kstore' | t }}</h4>
<p class="kvcp-aide">{{ 'Règle de réclamation ciblée sur le fabricant et le modèle des LUN kstore (LIO-ORG / IBLOCK, VMW_SATP_ALUA) : Round Robin avec IOPS=1 pour les LUN présentés ensuite (Broadcom KB 323117) ; vérification : esxcli storage nmp device list.' | t }}</p>
<clr-datagrid [(clrDgSelected)]="selSatp" *ngIf="modale">
  <clr-dg-column>{{ 'Hôte' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
  <clr-dg-row *clrDgItems="let r of satp" [clrDgItem]="r" [clrDgSelectable]="r.present === false">
    <clr-dg-cell><cds-icon shape="host"></cds-icon> {{ r.hote }}</clr-dg-cell>
    <clr-dg-cell>{{ libSatp(r) }}</clr-dg-cell>
  </clr-dg-row>
  <clr-dg-footer>{{ satp.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
</clr-datagrid>
<clr-datagrid *ngIf="!modale">
  <clr-dg-column>{{ 'Hôte' | t }}</clr-dg-column>
  <clr-dg-column>{{ 'État' | t }}</clr-dg-column>
  <clr-dg-row *clrDgItems="let r of satp" [clrDgItem]="r">
    <clr-dg-cell><cds-icon shape="host"></cds-icon> {{ r.hote }}</clr-dg-cell>
    <clr-dg-cell>
      <cds-icon *ngIf="r.present" shape="check-circle" status="success"></cds-icon>
      <cds-icon *ngIf="r.present === false" shape="exclamation-triangle" status="warning"></cds-icon> {{ libSatp(r) }}
    </clr-dg-cell>
  </clr-dg-row>
  <clr-dg-footer>{{ satp.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
</clr-datagrid>`,
})
export class ReseauComponent implements OnInit {
  @Input() modale = false;
  liaison: any[] = [];
  mtu: any[] = [];
  chemins: any[] = [];
  selLiaison: any[] = [];
  selChemins: any[] = [];
  satp: any[] = [];
  selSatp: any[] = [];
  charge = false;
  erreur = '';

  constructor(private api: ApiService, private sdk: SdkService, private i18n: I18nService) {}

  ngOnInit() { this.charger(); }

  async charger() {
    this.charge = true;
    try {
      const r: any[] = await this.api.get('/reseau', { objet: this.sdk.objet(), ping: 1 });
      this.liaison = []; this.mtu = []; this.chemins = []; this.satp = [];
      for (const h of r) {
        h.liaison.forEach((x: any) => this.liaison.push({ ...x, hote: h.hote }));
        h.mtu.forEach((x: any) => this.mtu.push({ ...x, hote: h.hote }));
        h.chemins.forEach((x: any) => this.chemins.push({ ...x, hote: h.hote }));
        if (h.iscsi) { this.satp.push({ hote: h.hote, present: h.regle_satp }); }
      }
      this.selSatp = this.satp.filter(x => x.present === false);
      this.selLiaison = this.liaison.filter(x => x.recommande && !x.lie);
      this.selChemins = this.chemins.filter(x => !x.rr_conforme || !x.iops_conforme);
      this.erreur = '';
    } catch (e: any) { this.erreur = e.message; }
    this.charge = false;
  }

  aCorriger(): boolean {
    return this.liaison.some(x => x.recommande && !x.lie) || this.chemins.some(x => !x.rr_conforme || !x.iops_conforme) ||
      this.satp.some(x => x.present === false);
  }

  /** Choix confirmés, par hôte : {hote: {liaison: [vmk], rr: [naa], iops: [naa]}}. */
  choix(): any {
    const c: any = {};
    const h = (n: string) => c[n] = c[n] || { liaison: [], rr: [], iops: [], satp: false };
    this.selSatp.forEach(x => h(x.hote).satp = true);
    this.selLiaison.forEach(x => h(x.hote).liaison.push(x.vmk));
    this.selChemins.forEach(x => {
      if (!x.rr_conforme) { h(x.hote).rr.push(x.naa); }
      if (!x.iops_conforme) { h(x.hote).iops.push(x.naa); }
    });
    return c;
  }

  motif(m: string): string {
    return this.i18n.t(({
      routee: 'Portail kstore hors du sous-réseau des VMkernel (cible routée) : pas de liaison de ports.',
      un_seul_vmk: 'Un seul VMkernel dans le sous-réseau du portail : pas de multichemin à construire, liaison non recommandée.',
      lacp: 'Carte active agrégée (LACP) : interdit pour un VMkernel iSCSI.',
      teaming_actifs: 'Il faut une seule carte physique active pour un VMkernel lié.',
      teaming_attente: 'Les autres cartes doivent être « inutilisées », pas en attente.',
      esxi: 'ESXi déclare ce VMkernel non conforme à la liaison.',
    } as any)[m] || m) + ' (Broadcom KB 317719)';
  }

  libSatp(r: any): string {
    return r.present ? this.i18n.t('Présente (LIO-ORG / IBLOCK → Round Robin, IOPS=1)') :
      r.present === false ? this.i18n.t('Absente') : this.i18n.t('Non lue');
  }

  appliquer() {
    this.sdk.ouvrir('action/reseau', this.i18n.t('Appliquer les bonnes pratiques réseau kstore'), 1000, 680,
      this.sdk.objet(), null, () => this.charger());
  }
}
