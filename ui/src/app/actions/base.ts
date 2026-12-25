import { ApiService } from '../services/api.service';
import { I18nService, texteErreur } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

/** Socle des dialogues : erreurs, opération lancée, fermeture par le SDK. */
export abstract class Dialogue {
  erreur = '';
  occupe = false;
  operation: string | null = null;
  fini = false;

  constructor(protected api: ApiService, public sdk: SdkService, public i18n: I18nService) {}

  get libelles() {
    const t = (s: string) => this.i18n.t(s);
    return { annuler: t('ANNULER'), retour: t('RETOUR'), suivant: t('SUIVANT'), terminer: t('TERMINER'), fermer: t('FERMER') };
  }

  async lancer(chemin: string, corps: any) {
    this.occupe = true;
    this.erreur = '';
    try {
      const r = await this.api.post(chemin, corps);
      this.operation = r.operation;
    } catch (e: any) {
      this.erreur = texteErreur(this.i18n, e.donnees, e.message);
      if (e.donnees?.vms?.length) { this.erreur += ' : ' + e.donnees.vms.join(', '); }
    }
    this.occupe = false;
  }

  finOperation() { this.fini = true; }

  fermer() { this.sdk.fermer(this.operation ? { operation: this.operation } : null); }
}
