import { Component, Input } from '@angular/core';

/** « À propos » du plugin (page de l'appliance et vue globale kstore du vSphere Client) : nom, version, auteurs,
 *  licence, code source, avertissement sur l'IA (modèle : « À propos de kstore »). */
@Component({
  selector: 'kvcp-apropos',
  template: `
<div class="kvcp-apropos">
  <div class="kvcp-apropos-tete">
    <img src="../assets/kstore.svg" alt="" width="48" height="48" />
    <div>
      <div class="kvcp-apropos-nom">kstore vCenter Plugin</div>
      <div class="kvcp-apropos-ver">{{ 'Version {0}' | t:(version || '—') }}</div>
    </div>
  </div>
  <blockquote class="kvcp-apropos-slogan">
    <p>{{ 'L\\'intelligence artificielle est formidable, ne lui faites pas confiance.' | t }}</p>
    <p class="kvcp-apropos-slogan-2">{{ 'kstore-vcenter a été écrit avec l\\'aide d\\'une IA : malgré tous ses talents, elle se trompe parfois, exactement comme les humains. Vérifiez vos sauvegardes 😊' | t }}</p>
  </blockquote>
  <div class="kvcp-nv">
    <span class="k">{{ 'Auteurs' | t }}</span><span>{{ 'Gregory Roche et Claude Code' | t }}</span>
    <span class="k">{{ 'Licence' | t }}</span>
    <span><a [href]="depot + '/blob/main/LICENSE'" target="_blank" rel="noopener">AGPL-3.0-or-later</a></span>
    <span class="k">{{ 'Code source' | t }}</span>
    <span><a [href]="depot" target="_blank" rel="noopener">{{ depot }}</a></span>
  </div>
</div>`,
})
export class AproposComponent {
  @Input() version = '';
  readonly depot = 'https://github.com/gregoryrochevirt/kstore-vcenter';
}
