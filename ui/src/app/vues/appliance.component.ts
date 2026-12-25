import { Component, OnInit } from '@angular/core';
import { I18nService, texteErreur } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';

/** Page d'administration de l'appliance (navigateur, hors vSphere Client) : compte admin, enregistrement du plugin
 *  dans vCenter, certificat, mise à jour de l'appliance, journal d'audit, ports et flux réseau, à propos (ces deux
 *  dernières pages aussi sans connexion). */
@Component({
  selector: 'kvcp-appliance',
  template: `
<div class="main-container">
<header class="header header-6">
  <div class="branding"><a class="nav-link" href="#/appliance"><cds-icon shape="storage" size="md"></cds-icon><span class="title">kstore vCenter Plugin</span></a></div>
  <div class="header-actions">
    <div class="kvcp-prefs">
      <select [attr.aria-label]="'Thème' | t" [title]="'Thème' | t" [ngModel]="themePref" (ngModelChange)="choisirTheme($event)">
        <option value="auto">{{ 'Automatique' | t }}</option>
        <option value="light">{{ 'Clair' | t }}</option>
        <option value="dark">{{ 'Sombre' | t }}</option>
      </select>
      <select aria-label="Langue / Language" title="Langue / Language" [ngModel]="langue" (ngModelChange)="choisirLangue($event)">
        <option value="fr" lang="fr">Français</option>
        <option value="en" lang="en">English</option>
      </select>
    </div>
    <a class="nav-link nav-text" href="javascript:void(0)" (click)="deconnexion()" *ngIf="csrf">{{ 'Déconnexion' | t }}</a>
  </div>
</header>
<div class="content-container"><div class="content-area">
<div class="kvcp-vue">
  <div class="login-wrapper" *ngIf="!csrf && !libre">
    <form class="login" (ngSubmit)="connexion()">
      <section class="title">
        <h3 class="welcome">kstore vCenter Plugin</h3>
        {{ 'Administration de l\\'appliance' | t }}
      </section>
      <div class="login-group">
        <clr-input-container>
          <label class="clr-sr-only">{{ 'Utilisateur' | t }}</label>
          <input type="text" clrInput value="admin" disabled name="u" />
        </clr-input-container>
        <clr-password-container>
          <label class="clr-sr-only">{{ 'Mot de passe' | t }}</label>
          <input type="password" clrPassword [(ngModel)]="mdp" name="mdp" [placeholder]="'Mot de passe' | t" autofocus />
        </clr-password-container>
        <div class="error active" *ngIf="erreur">{{ erreur }}</div>
        <button type="submit" class="btn btn-primary" [disabled]="!mdp || occupe">{{ 'Connexion' | t }}</button>
        <div class="kvcp-liens-libres">
          <a href="javascript:void(0)" (click)="libre = 'ports'">{{ 'Ports et flux réseau' | t }}</a>
          <a href="javascript:void(0)" (click)="libre = 'apropos'">{{ 'À propos' | t }}</a>
        </div>
      </div>
    </form>
  </div>

  <ng-container *ngIf="!csrf && libre">
    <div class="kvcp-actions"><button class="btn btn-link" (click)="libre = ''">{{ '← Retour à la connexion' | t }}</button></div>
    <kvcp-ports *ngIf="libre === 'ports'"></kvcp-ports>
    <kvcp-apropos *ngIf="libre === 'apropos'" [version]="version"></kvcp-apropos>
  </ng-container>

  <ng-container *ngIf="csrf && e">
    <div class="alert alert-danger" role="alert" *ngIf="erreur">
      <div class="alert-items"><div class="alert-item static">
        <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
        <span class="alert-text">{{ erreur }}</span>
      </div></div>
    </div>
    <div class="alert alert-success" role="alert" *ngIf="info">
      <div class="alert-items"><div class="alert-item static">
        <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="check-circle"></cds-icon></div>
        <span class="alert-text">{{ info }}</span>
      </div></div>
    </div>
    <clr-modal [(clrModalOpen)]="modaleAttente" [clrModalClosable]="false" clrModalSize="lg" *ngIf="e.attente as a">
      <h3 class="modal-title">{{ 'Enregistrer le plugin dans vCenter' | t }}</h3>
      <div class="modal-body kvcp-attente">
        <p>{{ 'Valeurs saisies au déploiement de l\\'OVA : vCenter {0}, compte {1}. Le mot de passe est conservé chiffré dans l\\'appliance : rien à ressaisir.' | t: a.hote + (a.port !== 443 ? ':' + a.port : ''): a.utilisateur }}</p>
        <div class="alert alert-danger" role="alert" *ngIf="a.motif === 'differente'">
          <div class="alert-items"><div class="alert-item static">
            <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
            <span class="alert-text">{{ 'Enregistrement automatique refusé : l\\'empreinte fournie au déploiement ({0}) ne correspond pas au certificat présenté par vCenter. Vérifiez ce certificat avant de lui faire confiance.' | t: a.empreinte_fournie }}</span>
          </div></div>
        </div>
        <div class="alert alert-warning" role="alert" *ngIf="a.erreur">
          <div class="alert-items"><div class="alert-item static">
            <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-triangle"></cds-icon></div>
            <span class="alert-text">{{ texte(a.erreur) }}</span>
          </div></div>
        </div>
        <div class="alert alert-danger" role="alert" *ngIf="erreurAttente">
          <div class="alert-items"><div class="alert-item static">
            <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
            <span class="alert-text">{{ erreurAttente }}</span>
          </div></div>
        </div>
        <ng-container *ngIf="a.certificat as c; else sansCert">
          <h4>{{ 'Certificat présenté par {0}' | t: a.hote }}</h4>
          <div class="kvcp-nv">
            <span class="k">{{ 'Empreinte SHA-256' | t }}</span><span class="kvcp-mono kvcp-empreinte">{{ c.empreinte }}</span>
            <span class="k">{{ 'Sujet' | t }}</span><span class="kvcp-mono">{{ c.sujet }}</span>
            <span class="k">{{ 'Émetteur' | t }}</span><span class="kvcp-mono">{{ c.emetteur }}<span *ngIf="c.autosigne"> ({{ 'autosigné' | t }})</span></span>
            <span class="k">{{ 'Valide du' | t }}</span><span>{{ date(c.debut) }}</span>
            <span class="k">{{ 'Valide jusqu\\'au' | t }}</span><span>{{ date(c.fin) }} <span class="label label-danger" *ngIf="!c.valide">{{ 'hors validité' | t }}</span></span>
            <span class="k">{{ 'Noms' | t }}</span><span class="kvcp-mono">{{ c.noms.join(', ') || '—' }}</span>
          </div>
          <p class="kvcp-question"><b>{{ 'Faire confiance à ce certificat et enregistrer le plugin :' | t }}</b></p>
        </ng-container>
        <ng-template #sansCert><p>{{ 'Le certificat du vCenter n\\'a pas pu être lu.' | t }}</p></ng-template>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-link" (click)="relireAttente()" [disabled]="occupe">{{ 'Relire le certificat' | t }}</button>
        <button type="button" class="btn btn-outline" (click)="refuserAttente()" [disabled]="occupe">{{ 'Non' | t }}</button>
        <button type="button" class="btn btn-primary" (click)="confirmerAttente()" [disabled]="occupe || !a.certificat">{{ occupe ? ('Enregistrement…' | t) : ('Oui' | t) }}</button>
      </div>
    </clr-modal>
    <clr-tabs>
      <clr-tab>
        <button clrTabLink>{{ 'Appliance' | t }}</button>
        <clr-tab-content *clrIfActive="true">
          <div class="kvcp-nv">
            <span class="k">{{ 'Version' | t }}</span><span>{{ e.version }}</span>
            <span class="k">{{ 'Adresse publiée vers vCenter' | t }}</span><span>{{ e.adresse || '—' }}:{{ e.port }}</span>
            <span class="k">{{ 'Empreinte du certificat (SHA-256)' | t }}</span><span class="kvcp-mono">{{ e.empreinte }}</span>
            <span class="k">{{ 'Systèmes kstore' | t }}</span><span>{{ e.systemes }}</span>
          </div>
          <h4>{{ 'Mot de passe admin' | t }}</h4>
          <form clrForm clrLayout="horizontal" (ngSubmit)="changerMdp()">
            <clr-password-container>
              <label>{{ 'Mot de passe actuel' | t }}</label>
              <input clrPassword [(ngModel)]="m.actuel" name="actuel" />
            </clr-password-container>
            <clr-password-container>
              <label>{{ 'Nouveau mot de passe' | t }}</label>
              <input clrPassword [(ngModel)]="m.nouveau" name="nouveau" minlength="12" />
              <clr-control-helper>{{ '12 caractères minimum' | t }}</clr-control-helper>
            </clr-password-container>
            <button type="submit" class="btn btn-outline" [disabled]="occupe || (m.nouveau || '').length < 12">{{ 'Changer' | t }}</button>
          </form>
        </clr-tab-content>
      </clr-tab>
      <clr-tab>
        <button clrTabLink>vCenter</button>
        <clr-tab-content *clrIfActive>
          <div class="alert alert-info" role="alert" *ngIf="e.attente as a">
            <div class="alert-items"><div class="alert-item static">
              <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="info-circle"></cds-icon></div>
              <span class="alert-text">{{ 'Enregistrement préparé au déploiement de l\\'OVA, en attente de confirmation : vCenter {0}, compte {1}.' | t: a.hote: a.utilisateur }}</span>
              <div class="alert-actions"><button class="btn alert-action" (click)="modaleAttente = true; erreurAttente = ''">{{ 'Voir le certificat' | t }}</button></div>
            </div></div>
          </div>
          <clr-datagrid>
            <clr-dg-column>vCenter</clr-dg-column>
            <clr-dg-column>{{ 'Version' | t }}</clr-dg-column>
            <clr-dg-column>GUID</clr-dg-column>
            <clr-dg-column>{{ 'Enregistré le' | t }}</clr-dg-column>
            <clr-dg-column>{{ 'Version du plugin' | t }}</clr-dg-column>
            <clr-dg-placeholder>{{ 'Le plugin n\\'est enregistré dans aucun vCenter.' | t }}</clr-dg-placeholder>
            <clr-dg-row *ngFor="let v of e.vcenters">
              <clr-dg-cell>{{ v.hote }}</clr-dg-cell>
              <clr-dg-cell>{{ v.nom }}</clr-dg-cell>
              <clr-dg-cell class="kvcp-mono">{{ v.guid }}</clr-dg-cell>
              <clr-dg-cell>{{ date(v.enregistre_le) }}</clr-dg-cell>
              <clr-dg-cell>{{ v.version_plugin }}</clr-dg-cell>
            </clr-dg-row>
          </clr-datagrid>
          <h4>{{ 'Enregistrer ou retirer le plugin' | t }}</h4>
          <form clrForm clrLayout="horizontal">
            <clr-input-container>
              <label>{{ 'Adresse du vCenter' | t }}</label>
              <input clrInput [(ngModel)]="v.hote" name="hote" (change)="v.empreinte = ''; certVc = null" required />
              <clr-control-helper>{{ 'Nom DNS ou IP du vCenter, ex. vcenter.exemple.local (https:// accepté)' | t }}</clr-control-helper>
            </clr-input-container>
            <div class="clr-form-control clr-row" *ngIf="certVc">
              <label class="clr-control-label clr-col-12 clr-col-md-2">{{ 'Certificat du vCenter' | t }}</label>
              <div class="clr-control-container clr-col-md-10">
                <span class="kvcp-mono">{{ certVc.empreinte }}</span>
                <div class="kvcp-cert-details" *ngIf="certVc.details as c">{{ 'Sujet' | t }} : {{ c.sujet }} — {{ 'Émetteur' | t }} : {{ c.emetteur }} — {{ 'Valide jusqu\\'au' | t }} {{ date(c.fin) }}</div>
                <clr-checkbox-wrapper>
                  <input type="checkbox" clrCheckbox [(ngModel)]="confiance" name="confiance" />
                  <label>{{ 'J\\'ai vérifié cette empreinte : faire confiance à ce certificat' | t }}</label>
                </clr-checkbox-wrapper>
              </div>
            </div>
            <clr-input-container>
              <label>{{ 'Utilisateur vCenter' | t }}</label>
              <input clrInput [(ngModel)]="v.utilisateur" name="utilisateur" placeholder="administrator@vsphere.local" />
            </clr-input-container>
            <clr-password-container>
              <label>{{ 'Mot de passe' | t }}</label>
              <input clrPassword [(ngModel)]="v.mot_de_passe" name="mot_de_passe" />
            </clr-password-container>
            <clr-input-container>
              <label>{{ 'Adresse de l\\'appliance vue par vCenter' | t }}</label>
              <input clrInput [(ngModel)]="v.adresse" name="adresse" />
            </clr-input-container>
            <div class="kvcp-actions">
              <button type="button" class="btn btn-outline" (click)="sonder()" [disabled]="occupe || !v.hote">{{ 'Lire le certificat' | t }}</button>
              <button type="button" class="btn btn-primary" (click)="vc('enregistrer')" [disabled]="!pret()">{{ 'Enregistrer' | t }}</button>
              <button type="button" class="btn btn-outline" (click)="vc('etat')" [disabled]="!pret()">{{ 'État' | t }}</button>
              <button type="button" class="btn btn-danger-outline" (click)="vc('retirer')" [disabled]="!pret()">{{ 'Retirer' | t }}</button>
            </div>
          </form>
          <pre class="kvcp-journal" *ngIf="resultatVc">{{ resultatVc | json }}</pre>
        </clr-tab-content>
      </clr-tab>
      <clr-tab>
        <button clrTabLink>{{ 'Mise à jour' | t }}</button>
        <clr-tab-content *clrIfActive>
          <div class="kvcp-nv">
            <span class="k">{{ 'Version installée' | t }}</span><span>{{ e.version }}</span>
            <span class="k">{{ 'Dernière version publiée' | t }}</span>
            <span>{{ maj?.derniere?.version || '—' }} <span *ngIf="maj?.erreur">({{ maj.erreur }})</span></span>
          </div>
          <div class="kvcp-actions">
            <button class="btn btn-outline" (click)="verifierMaj()" [disabled]="occupe">{{ 'Rechercher une mise à jour' | t }}</button>
            <button class="btn btn-primary" (click)="majGithub()" [disabled]="occupe || !maj?.disponible">{{ 'Installer la dernière version' | t }}</button>
          </div>
          <h4>{{ 'Depuis un fichier' | t }}</h4>
          <p>{{ 'Fichier de mise à jour kstore-vcenter-VERSION.kvcp de la page des versions, contrôlé par son empreinte SHA-256.' | t }}</p>
          <form clrForm clrLayout="horizontal">
            <clr-input-container>
              <label>{{ 'Fichier' | t }}</label>
              <input clrInput type="file" accept=".kvcp" (change)="fichier = $any($event.target).files[0]" name="f" />
            </clr-input-container>
            <clr-input-container>
              <label>SHA-256</label>
              <input clrInput [(ngModel)]="sha" name="sha" size="70" />
              <clr-control-helper>{{ 'Ligne correspondante de SHA256SUMS' | t }}</clr-control-helper>
            </clr-input-container>
            <button type="button" class="btn btn-primary" (click)="majFichier()" [disabled]="occupe || !fichier || sha.length < 64">{{ 'Installer' | t }}</button>
          </form>
          <div class="progress-block kvcp-progress" *ngIf="occupe && progression !== null">
            <div class="progress"><progress max="100" [value]="progression"></progress></div><span>{{ progression }} %</span>
          </div>
          <pre class="kvcp-journal" *ngIf="journalMaj.length">{{ journalMaj.join('\\n') }}</pre>
        </clr-tab-content>
      </clr-tab>
      <clr-tab>
        <button clrTabLink>{{ 'Journal d\\'audit' | t }}</button>
        <clr-tab-content *clrIfActive>
          <clr-datagrid>
            <clr-dg-column>{{ 'Date' | t }}</clr-dg-column>
            <clr-dg-column>{{ 'Acteur' | t }}</clr-dg-column>
            <clr-dg-column>{{ 'Action' | t }}</clr-dg-column>
            <clr-dg-column>{{ 'Objet' | t }}</clr-dg-column>
            <clr-dg-column>{{ 'Résultat' | t }}</clr-dg-column>
            <clr-dg-row *clrDgItems="let a of e.audit">
              <clr-dg-cell>{{ date(a.t) }}</clr-dg-cell>
              <clr-dg-cell>{{ a.acteur }}</clr-dg-cell>
              <clr-dg-cell>{{ a.action }}</clr-dg-cell>
              <clr-dg-cell>{{ a.objet }}</clr-dg-cell>
              <clr-dg-cell>{{ a.resultat }}</clr-dg-cell>
            </clr-dg-row>
            <clr-dg-footer>{{ e.audit.length }} {{ 'élément(s)' | t }}</clr-dg-footer>
          </clr-datagrid>
        </clr-tab-content>
      </clr-tab>
      <clr-tab>
        <button clrTabLink>{{ 'Ports' | t }}</button>
        <clr-tab-content *clrIfActive><kvcp-ports></kvcp-ports></clr-tab-content>
      </clr-tab>
      <clr-tab>
        <button clrTabLink>{{ 'À propos' | t }}</button>
        <clr-tab-content *clrIfActive><kvcp-apropos [version]="e.version"></kvcp-apropos></clr-tab-content>
      </clr-tab>
    </clr-tabs>
  </ng-container>
</div>
</div></div>
</div>`,
})
export class ApplianceComponent implements OnInit {
  csrf = '';
  mdp = '';
  erreur = '';
  info = '';
  occupe = false;
  e: any = null;
  m: any = {};
  v: any = { hote: '', utilisateur: '', mot_de_passe: '', adresse: '', empreinte: '' };
  certVc: any = null;
  confiance = false;
  resultatVc: any = null;
  /** Fenêtre « Faire confiance à ce certificat et enregistrer le plugin : Oui / Non » (enregistrement préparé au
   *  déploiement de l'OVA, voir server/kvcp/vcattente.py), ouverte dès la connexion. */
  modaleAttente = false;
  erreurAttente = '';
  maj: any = null;
  fichier: File | null = null;
  sha = '';
  progression: number | null = null;
  journalMaj: string[] = [];

  themePref = 'auto';
  langue = 'fr';
  /** Page ouverte sans connexion : '' (connexion), 'ports' ou 'apropos'. */
  libre = '';
  version = '';

  constructor(private i18n: I18nService, private sdk: SdkService) {
    this.themePref = sdk.themePref();
    this.langue = i18n.langue;
  }

  choisirTheme(p: string) { this.themePref = p; this.sdk.choisirTheme(p); }
  choisirLangue(l: string) { if (l !== this.langue) { this.sdk.choisirLangue(l); } }

  private url(c: string) { return new URL('../../admin/api' + c, document.baseURI).toString(); }

  private async appel(methode: string, c: string, corps?: any): Promise<any> {
    const r = await fetch(this.url(c), {
      method: methode, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': this.csrf },
      body: corps === undefined ? undefined : JSON.stringify(corps),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) {
      const d = j.detail && typeof j.detail === 'object' ? j.detail : j;
      const err: any = new Error(texteErreur(this.i18n, d, (typeof j.detail === 'string' && j.detail) || ('HTTP ' + r.status)));
      err.donnees = d;
      throw err;
    }
    return j;
  }

  private async faire(fn: () => Promise<any>) {
    this.occupe = true; this.erreur = ''; this.info = '';
    try { await fn(); } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
  }

  async ngOnInit() {
    fetch(new URL('../../health', document.baseURI).toString()).then(r => r.json())
      .then(j => this.version = j.version || '').catch(() => { /* version affichée « — » */ });
    try { this.csrf = (await this.appel('GET', '/session')).csrf; await this.charger(true); } catch { this.csrf = ''; }
  }

  async charger(ouvrirAttente = false) {
    this.e = await this.appel('GET', '/etat');
    if (!this.v.adresse) { this.v.adresse = this.e.adresse || location.hostname; }
    if (ouvrirAttente && this.e.attente && this.e.attente.decision !== 'non') { this.modaleAttente = true; }
    if (!this.e.attente) { this.modaleAttente = false; }
  }

  texte(d: any): string { return texteErreur(this.i18n, d, d?.message || ''); }

  private async attente(fn: () => Promise<any>) {
    this.occupe = true; this.erreurAttente = '';
    try { await fn(); } catch (e: any) { this.erreurAttente = e.message; await this.charger().catch(() => {}); }
    this.occupe = false;
  }

  confirmerAttente() {
    this.attente(async () => {
      const a = this.e.attente;
      this.resultatVc = await this.appel('POST', '/vcenter/attente/confirmer', { empreinte: a.certificat.empreinte });
      this.modaleAttente = false;
      await this.charger();
      this.info = this.i18n.t('Plugin {0} dans {1} : recharger le vSphere Client (menu ☰ > kstore).',
        this.i18n.t(this.resultatVc.action === 'mis à jour' ? 'mis à jour' : 'enregistré'), a.hote);
    });
  }

  refuserAttente() {
    this.attente(async () => {
      await this.appel('POST', '/vcenter/attente/refuser', {});
      this.modaleAttente = false;
      await this.charger();
    });
  }

  relireAttente() {
    this.attente(async () => { await this.appel('POST', '/vcenter/attente/relire', {}); await this.charger(); });
  }

  connexion() {
    this.faire(async () => {
      this.csrf = (await this.appel('POST', '/login', { mot_de_passe: this.mdp })).csrf;
      this.mdp = '';
      await this.charger(true);
    });
  }

  deconnexion() { this.faire(async () => { await this.appel('POST', '/logout', {}); this.csrf = ''; this.e = null; }); }

  changerMdp() {
    this.faire(async () => {
      await this.appel('POST', '/mot-de-passe', this.m);
      this.m = {};
      this.info = this.i18n.t('Mot de passe changé');
    });
  }

  sonder() {
    this.faire(async () => { this.certVc = await this.appel('POST', '/vcenter/sonder', { hote: this.v.hote }); this.confiance = false; });
  }

  pret(): boolean {
    return !this.occupe && !!this.certVc && this.confiance && !!this.v.utilisateur && !!this.v.mot_de_passe;
  }

  vc(action: string) {
    this.faire(async () => {
      this.resultatVc = await this.appel('POST', '/vcenter/' + action, { ...this.v, empreinte: this.certVc.empreinte });
      await this.charger();
      if (action !== 'etat') { this.info = this.i18n.t('Opération réussie'); }
    });
  }

  verifierMaj() { this.faire(async () => { this.maj = await this.appel('GET', '/maj'); }); }

  majGithub() {
    this.faire(async () => {
      const r = await this.appel('POST', '/maj/github', {});
      this.journalMaj = r.journal || [];
      this.info = this.i18n.t('Mise à jour installée : le service redémarre, recharger la page dans quelques secondes.');
    });
  }

  majFichier() {
    const f = this.fichier as File;
    this.faire(() => new Promise<void>((res, rej) => {
      const x = new XMLHttpRequest();
      x.open('POST', this.url('/maj/fichier?nom=' + encodeURIComponent(f.name) + '&sha256=' + encodeURIComponent(this.sha.trim().split(/\s+/)[0])));
      x.setRequestHeader('X-CSRF-Token', this.csrf);
      x.setRequestHeader('Content-Type', 'application/octet-stream');
      x.upload.onprogress = ev => { if (ev.lengthComputable) { this.progression = Math.round(ev.loaded * 100 / ev.total); } };
      x.onload = () => {
        this.progression = null;
        let j: any = {};
        try { j = JSON.parse(x.responseText); } catch { }
        if (x.status < 300) {
          this.journalMaj = j.journal || [];
          this.info = this.i18n.t('Mise à jour installée : le service redémarre, recharger la page dans quelques secondes.');
          res();
        } else { rej(new Error(j.detail || ('HTTP ' + x.status))); }
      };
      x.onerror = () => { this.progression = null; rej(new Error('réseau')); };
      x.send(f);
    }));
  }

  date(t: number): string { return t ? new Date(t * 1000).toLocaleString(this.i18n.langue === 'fr' ? 'fr-FR' : 'en-US') : '—'; }
}
