import { Injectable, Pipe, PipeTransform } from '@angular/core';
import { SdkService } from './sdk.service';
import { ClrCommonStringsService } from '@clr/angular';
import { EN } from './i18n-en';
import { CLARITY_FR } from './i18n-clarity-fr';

/** Textes de l'interface : rédigés en français, traduits en anglais (i18n-en.ts) selon la langue du vSphere
 *  Client. Paramètres {0}, {1}… */
@Injectable({ providedIn: 'root' })
export class I18nService {
  readonly langue: string;
  constructor(sdk: SdkService, clarity: ClrCommonStringsService) {
    this.langue = sdk.langue();
    document.documentElement.lang = this.langue;
    // textes internes des composants Clarity (anglais par défaut)
    if (this.langue === 'fr') { clarity.localize(CLARITY_FR); }
  }

  t(fr: string, ...p: any[]): string {
    let s = this.langue === 'fr' ? fr : (EN[fr] ?? fr);
    p.forEach((v, i) => s = s.split('{' + i + '}').join(String(v)));
    return s;
  }
}

@Pipe({ name: 't' })
export class TPipe implements PipeTransform {
  constructor(private i: I18nService) {}
  transform(fr: string, ...p: any[]): string { return this.i.t(fr, ...p); }
}

@Pipe({ name: 'octets' })
export class OctetsPipe implements PipeTransform {
  constructor(private i: I18nService) {}
  transform(v: number | null | undefined, dec = 2): string {
    if (v === null || v === undefined || isNaN(v)) { return '—'; }
    const u = this.i.langue === 'fr' ? ['o', 'Ko', 'Mo', 'Go', 'To', 'Po'] : ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
    let i = 0; let x = v;
    while (x >= 1024 && i < u.length - 1) { x /= 1024; i++; }
    return x.toLocaleString(this.i.langue === 'fr' ? 'fr-FR' : 'en-US', { maximumFractionDigits: i ? dec : 0 }) +
      ' ' + u[i];
  }
}

@Pipe({ name: 'date_vc' })
export class DateVcPipe implements PipeTransform {
  constructor(private sdk: SdkService) {}
  transform(v: number | string | null | undefined): string {
    if (v === null || v === undefined || v === '') { return '—'; }
    const ms = typeof v === 'number' ? (v < 1e11 ? v * 1000 : v) : Date.parse(v);
    return isNaN(ms) ? String(v) : this.sdk.formaterDate(ms);
  }
}

/** Erreurs structurées renvoyées par l'appliance ({ code, … }) → texte dans la langue de l'interface ; sans code
 *  connu : message du serveur, sinon `defaut`. */
export function texteErreur(i18n: I18nService, d: any, defaut: string): string {
  if (!d || typeof d !== 'object') { return defaut; }
  const liste = (x: any) => (Array.isArray(x) ? x : []).join(', ');
  switch (d.code) {
    case 'kstore.version':
      return i18n.t('kstore {0} trop ancien : le plugin exige kstore {1} ou suivante. Mettre à jour kstore (page Mises à jour) puis réessayer.', d.version, d.minimum);
    case 'kstore.jeton':
      return i18n.t('kstore refuse le jeton ({0}) : vérifier qu\'il s\'agit d\'un jeton d\'API de rôle vsphere, valide, créé sur ce nœud.', d.statut);
    case 'kstore.api_absente':
      return i18n.t('kstore {0} n\'a pas l\'API vSphere (404) : le plugin exige kstore 1.7.2 ou suivante.', d.version);
    case 'kstore.jetons_nombre':
      return i18n.t('{0} adresse(s) et {1} jeton(s) : il faut un jeton par adresse. Cluster HA : les adresses de management des deux nœuds (ex. 192.0.2.11,192.0.2.12) et un jeton par nœud, créé sur chaque nœud, séparés par une virgule et dans le même ordre que les adresses (ex. jeton-01a,jeton-01b).', d.adresses, d.jetons);
    case 'kstore.jeton_invalide':
      return i18n.t('Jeton d\'API kstore invalide.');
    case 'kstore.noeud_ha':
      return i18n.t('{0} est un nœud du cluster HA {1} : ajouter le cluster par les adresses de management de ses deux nœuds (ex. 192.0.2.11,192.0.2.12), avec un jeton par nœud dans le même ordre (ex. jeton-01a,jeton-01b) ; un jeton kstore ne vaut que sur son nœud.', d.adresse, d.cluster);
    case 'vcenter.droits':
      return i18n.t('Le compte vCenter « {0} » n\'a pas le privilège {1}. Il lui faut le rôle Administrateur, ou un rôle avec les privilèges {2}, attribué à la racine du vCenter avec « Propager vers les enfants ».',
        d.compte || '?', liste(d.privileges) || '?', liste(d.requis));
    case 'vcenter.identifiants':
      return i18n.t('Identifiants vCenter refusés.');
    case 'vcenter.injoignable':
      return i18n.t('{0} injoignable : {1}', d.cible || 'vCenter', d.raison || '');
    case 'vcenter.empreinte':
      return i18n.t('Le certificat présenté par vCenter a changé ({0}) : relire le certificat.', d.empreinte || '?');
    case 'vcenter.adresse':
      return i18n.t('Adresse du vCenter invalide : nom DNS ou IP, port facultatif (https:// accepté).');
  }
  return d.message || (typeof d.detail === 'string' ? d.detail : '') || defaut;
}
