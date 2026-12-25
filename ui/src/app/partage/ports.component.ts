import { Component, OnInit } from '@angular/core';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { I18nService } from '../services/i18n.service';

/** Page Ports de l'appliance : schémas de déploiement, tableau des flux (port, TCP / UDP, sens…), pare-feu de
 *  l'appliance et règles à ouvrir. Contenu généré par tools/docs/schema-ports.py (assets/ports/), le même que
 *  docs/ports.md et docs/ports.html ; textes français et anglais dans ports.json. */
@Component({
  selector: 'kvcp-ports',
  template: `
<div class="kvcp-ports">
  <div class="alert alert-danger" role="alert" *ngIf="erreur">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ 'Impossible de lire la description des ports.' | t }} {{ erreur }}</span>
    </div></div>
  </div>
  <div class="spinner spinner-inline" *ngIf="!d && !erreur"></div>
  <ng-container *ngIf="d">
    <h3 class="kvcp-ports-titre">{{ x(d.textes.titre) }}</h3>
    <p>{{ x(d.textes.chapo) }}</p>
    <h4>{{ x(d.textes.schemas) }}</h4>
    <div *ngFor="let s of d.schemas; let i = index" class="kvcp-ports-bloc">
      <h5>{{ i + 1 }}. {{ x(s.titre) }}</h5>
      <div class="kvcp-ports-schema" [innerHTML]="svgs[s.fichier]"></div>
    </div>

    <h4>{{ x(d.textes.tableau) }}</h4>
    <p>{{ x(d.textes.tableau_note) }}</p>
    <div class="kvcp-ports-tab">
      <table class="table table-compact kvcp-ports-table" data-table="flux">
        <thead><tr><th *ngFor="let c of d.colonnes" class="left">{{ x(c.titre) }}</th></tr></thead>
        <tbody>
          <tr *ngFor="let f of d.flux">
            <td *ngFor="let c of d.colonnes" class="left" [attr.data-k]="c.cle" [class.kvcp-mono]="c.cle === 'code'">
              <span *ngIf="c.cle === 'proto'; else texte" class="kvcp-proto" [class.udp]="f.proto === 'UDP'">{{ f.proto }}</span>
              <ng-template #texte><ng-container *ngIf="c.cle === 'code'; else brut"><div *ngFor="let l of lignes(f.code)">{{ l }}</div></ng-container></ng-template>
              <ng-template #brut>{{ x(f[c.cle]) }}</ng-template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <h4>{{ x(d.textes.ha) }}</h4>
    <p>{{ x(d.textes.ha_note) }}</p>
    <div class="kvcp-ports-tab">
      <table class="table table-compact kvcp-ports-table" data-table="ha">
        <thead><tr><th *ngFor="let c of d.colonnes_ha" class="left">{{ x(c.titre) }}</th></tr></thead>
        <tbody>
          <tr *ngFor="let f of d.flux_ha">
            <td *ngFor="let c of d.colonnes_ha" class="left" [attr.data-k]="c.cle" [class.kvcp-mono]="c.cle === 'code'">
              <span *ngIf="c.cle === 'proto'; else texteHa" class="kvcp-proto" [class.udp]="f.proto === 'UDP'">{{ f.proto }}</span>
              <ng-template #texteHa><ng-container *ngIf="c.cle === 'code'; else brutHa"><div *ngFor="let l of lignes(f.code)">{{ l }}</div></ng-container></ng-template>
              <ng-template #brutHa>{{ x(f[c.cle]) }}</ng-template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <h4>{{ x(d.textes.appliance) }}</h4>
    <p>{{ x(d.textes.appliance_note) }}</p>
    <ul class="list"><li *ngFor="let r of d.pare_feu_appliance">{{ x(r) }}</li></ul>

    <h4>{{ x(d.textes.annexe) }}</h4>
    <p>{{ x(d.textes.annexe_note) }}</p>
    <div class="kvcp-ports-tab">
      <table class="table table-compact kvcp-ports-table" data-table="pare-feu">
        <thead><tr><th *ngFor="let c of d.colonnes_pare_feu" class="left">{{ x(c.titre) }}</th></tr></thead>
        <tbody>
          <tr *ngFor="let r of d.pare_feu">
            <td class="left">{{ x(r.de) }}</td><td class="left">{{ x(r.vers) }}</td>
            <td class="left"><span class="kvcp-proto" [class.udp]="r.proto === 'UDP'" [class.icmp]="r.proto === 'ICMP'">{{ r.proto }}</span></td>
            <td class="left">{{ r.ports }}</td><td class="left">{{ x(r.objet) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <h5>{{ x(d.textes.nft) }}</h5>
    <pre class="kvcp-ports-nft">{{ x(d.nft) }}</pre>
    <h5>{{ x(d.textes.zones) }}</h5>
    <table class="table table-compact kvcp-ports-table kvcp-ports-zones">
      <thead><tr><th class="left">{{ x(d.textes.zone) }}</th><th class="left">{{ x(d.textes.exemple) }}</th></tr></thead>
      <tbody><tr *ngFor="let z of d.zones"><td class="left">{{ x(z.zone) }}</td><td class="left kvcp-mono">{{ z.exemple }}</td></tr></tbody>
    </table>
  </ng-container>
</div>`,
})
export class PortsComponent implements OnInit {
  d: any = null;
  svgs: { [fichier: string]: SafeHtml } = {};
  erreur = '';

  constructor(private i18n: I18nService, private san: DomSanitizer) {}

  /** Texte de ports.json dans la langue de l'interface. */
  x(v: any): string { return v && typeof v === 'object' ? (v[this.i18n.langue] ?? v.fr) : (v ?? ''); }

  /** Fichiers de la colonne « Relevé dans », un par ligne (comme docs/ports.html). */
  lignes(code: string): string[] { return (code || '').split(/, | ; /); }

  private url(c: string) { return new URL('assets/ports/' + c, document.baseURI).toString(); }

  async ngOnInit() {
    try {
      const r = await fetch(this.url('ports.json'), { cache: 'no-cache' });
      if (!r.ok) { throw new Error('HTTP ' + r.status); }
      const d = await r.json();
      const l = this.i18n.langue === 'fr' ? 'fr' : 'en';
      await Promise.all(d.schemas.map(async (s: any) => {
        const t = await (await fetch(this.url(s.fichier + '-' + l + '.svg'), { cache: 'no-cache' })).text();
        // SVG produit par tools/docs/schema-ports.py et servi par l'appliance (contenu statique du paquet)
        this.svgs[s.fichier] = this.san.bypassSecurityTrustHtml(t.slice(t.indexOf('<svg')));
      }));
      this.d = d;
    } catch (e: any) { this.erreur = e.message || String(e); }
  }
}
