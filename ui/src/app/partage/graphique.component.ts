import { Component, Input, OnChanges } from '@angular/core';
import { I18nService, OctetsPipe } from '../services/i18n.service';

/** Graphique de capacité (SVG, sans bibliothèque) : surface « utilisé » et ligne « total » au fil du temps.
 *  Couleurs par variables CSS (styles.scss), suivant le thème clair / sombre du vSphere Client. */
@Component({
  selector: 'kvcp-graphique',
  template: `
<div class="kvcp-graph">
  <p class="kvcp-graph-vide" *ngIf="pts.length < 2">{{ 'Pas encore assez de relevés pour tracer la courbe (un relevé toutes les {0} min).' | t: intervalle }}</p>
  <svg *ngIf="pts.length >= 2" [attr.viewBox]="'0 0 ' + L + ' ' + H" preserveAspectRatio="none" role="img"
       [attr.aria-label]="'Capacité' | t">
    <g class="kvcp-graph-grille">
      <line *ngFor="let g of grilleY" [attr.x1]="G" [attr.x2]="L - 8" [attr.y1]="g.y" [attr.y2]="g.y"></line>
    </g>
    <g class="kvcp-graph-axe">
      <text *ngFor="let g of grilleY" [attr.x]="G - 6" [attr.y]="g.y + 4" text-anchor="end">{{ g.libelle }}</text>
      <text *ngFor="let g of grilleX" [attr.x]="g.x" [attr.y]="H - 6" text-anchor="middle">{{ g.libelle }}</text>
    </g>
    <path class="kvcp-graph-surface" [attr.d]="surface"></path>
    <path class="kvcp-graph-utilise" [attr.d]="ligneU"></path>
    <path class="kvcp-graph-total" [attr.d]="ligneT"></path>
  </svg>
  <div class="kvcp-graph-legende" *ngIf="pts.length >= 2">
    <span><i class="u"></i>{{ 'Utilisé' | t }} : {{ dernier?.utilise | octets }}</span>
    <span><i class="t"></i>{{ 'Capacité' | t }} : {{ dernier?.total | octets }}</span>
    <span>{{ 'Variation sur la période' | t }} : {{ variation >= 0 ? '+' : '−' }}{{ abs(variation) | octets }}</span>
  </div>
</div>`,
})
export class GraphiqueComponent implements OnChanges {
  @Input() points: { t: number; total: number | null; utilise: number | null }[] = [];
  @Input() intervalle = 15;
  readonly L = 800; readonly H = 220; readonly G = 70; readonly B = 26;
  pts: any[] = [];
  surface = ''; ligneU = ''; ligneT = '';
  grilleY: { y: number; libelle: string }[] = [];
  grilleX: { x: number; libelle: string }[] = [];
  dernier: any = null;
  variation = 0;
  private oct: OctetsPipe;

  constructor(private i18n: I18nService) { this.oct = new OctetsPipe(i18n); }

  abs(v: number) { return Math.abs(v); }

  ngOnChanges() {
    this.pts = (this.points || []).filter(p => p.utilise !== null && p.utilise !== undefined);
    if (this.pts.length < 2) { return; }
    const t0 = this.pts[0].t, t1 = this.pts[this.pts.length - 1].t;
    const max = Math.max(...this.pts.map(p => Math.max(p.total || 0, p.utilise || 0))) * 1.05 || 1;
    const x = (t: number) => this.G + (this.L - 8 - this.G) * (t - t0) / Math.max(1, t1 - t0);
    const y = (v: number) => (this.H - this.B) - (this.H - this.B - 10) * v / max;
    const chemin = (k: string) => this.pts.map((p, i) => (i ? 'L' : 'M') + x(p.t).toFixed(1) + ' ' + y(p[k] || 0).toFixed(1)).join(' ');
    this.ligneU = chemin('utilise');
    this.ligneT = chemin('total');
    this.surface = this.ligneU + ` L${x(t1).toFixed(1)} ${y(0)} L${x(t0).toFixed(1)} ${y(0)} Z`;
    this.grilleY = [0, 0.25, 0.5, 0.75, 1].map(f => ({ y: y(max * f), libelle: this.oct.transform(max * f, 1) }));
    const loc = this.i18n.langue === 'fr' ? 'fr-FR' : 'en-US';
    const court = (t1 - t0) < 2 * 86400;
    this.grilleX = [0, 0.25, 0.5, 0.75, 1].map(f => {
      const t = t0 + (t1 - t0) * f;
      const d = new Date(t * 1000);
      return { x: x(t), libelle: court ? d.toLocaleTimeString(loc, { hour: '2-digit', minute: '2-digit' })
        : d.toLocaleDateString(loc, { day: '2-digit', month: '2-digit' }) };
    });
    this.dernier = this.pts[this.pts.length - 1];
    this.variation = (this.dernier.utilise || 0) - (this.pts[0].utilise || 0);
  }
}
