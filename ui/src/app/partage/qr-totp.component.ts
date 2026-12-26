import { AfterViewChecked, Component, ElementRef, Input, ViewChild } from '@angular/core';

/** Accès administrateur d'un kstore déployé (1.1.5) : QR code SVG généré par le serveur (GET
 *  /deploiement/<id>/acces, champ qr_svg), toujours affiché sur un cadre blanc (lisible en thème clair et sombre),
 *  secret en texte dessous pour une saisie manuelle, URI otpauth en dernier. */
@Component({
  selector: 'kvcp-qr-totp',
  template: `
<div class="kvcp-qr-totp" *ngIf="acces">
  <p>{{ 'Compte {0} : scannez ce QR code avec une application d\\'authentification (TOTP, SHA-1, 6 chiffres, 30 s).' | t: acces.utilisateur }}</p>
  <div class="kvcp-qr" #cadre role="img" [attr.aria-label]="'QR code du secret TOTP' | t"></div>
  <p class="kvcp-qr-aide" *ngIf="!acces.qr_svg">{{ 'QR code indisponible : saisissez le secret ci-dessous dans l\\'application.' | t }}</p>
  <div class="kvcp-nv">
    <span class="k">{{ 'Utilisateur' | t }}</span><span>{{ acces.utilisateur }}</span>
    <span class="k">{{ 'Secret' | t }}</span><span class="kvcp-mono kvcp-secret">{{ groupes(acces.totp) }}</span>
    <span class="k">URI</span><span class="kvcp-mono">{{ acces.otpauth }}</span>
  </div>
  <p class="kvcp-qr-aide">{{ 'Le secret est à saisir dans l\\'application si le QR code ne peut pas être scanné.' | t }}</p>
</div>`,
})
export class QrTotpComponent implements AfterViewChecked {
  @Input() acces: any = null;
  @ViewChild('cadre') cadre?: ElementRef<HTMLDivElement>;
  private pose = '';

  /** Secret par groupes de 4 (lecture plus sûre) ; l'URI garde le secret d'un seul tenant. */
  groupes(s: string): string { return (s || '').replace(/(.{4})(?=.)/g, '$1 '); }

  ngAfterViewChecked() {
    const svg = this.acces?.qr_svg || '';
    const el = this.cadre?.nativeElement;
    if (!el || svg === this.pose) return;
    this.pose = svg;
    el.replaceChildren();
    if (!svg) return;
    // SVG analysé (jamais injecté en HTML) : racine <svg> exigée, scripts et objets étrangers retirés
    const racine = new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement;
    if (!racine || racine.nodeName.toLowerCase() !== 'svg') return;
    racine.querySelectorAll('script, foreignObject').forEach((n) => n.remove());
    for (const a of Array.from(racine.attributes)) if (/^on/i.test(a.name)) racine.removeAttribute(a.name);
    racine.removeAttribute('width'); racine.removeAttribute('height');
    el.appendChild(document.importNode(racine, true));
  }
}
