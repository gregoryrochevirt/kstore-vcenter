import { Component, OnInit } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';
import { SdkService } from '../services/sdk.service';
import { Dialogue } from './base';

interface Noeud { nom_vm: string; hostname: string; hote: string; datastore: string; mgmt: string; stockage: string; replication: string; }
/** Serveur physique : BMC (enregistrée dans l'appliance, identifiants chiffrés), inventaire, disques, cartes (MAC). */
interface Serveur { bmc: string; adresse: string; port: number; utilisateur: string; mdp: string; empreinte: string; sujet: string;
  verifie: boolean; inv: any; sys: string; sysSaisi: string; donnees: string[]; donneesSaisies: string; redemarrer: boolean; cartes: string[]; }

/** Assistants « Déployer un kstore » et « Déployer un cluster kstore » : sur des VM (OVA kstore, dernière version
 *  publique ou fichier ; emplacement, réseaux) ou sur des serveurs physiques par leur BMC Dell iDRAC / HPE iLO
 *  (ISO kstore en média virtuel ; disques et cartes réseau lus dans l'inventaire Redfish) ; adresses, identité ;
 *  configuration par fichier de kstore, installation et premier démarrage sans intervention. */
@Component({
  selector: 'kvcp-deployer',
  template: `
<kvcp-wizard [titre]="(cluster ? 'Déployer un cluster kstore' : 'Déployer un kstore') | t" [pages]="pages" [courante]="page"
             (courante$)="page = $event" [valide]="valide()" [occupe]="occupe" [fini]="!!operation" [libelles]="libelles"
             (suivant)="page = page + 1" (terminer)="terminer()" (annuler)="sdk.fermer()" (fermer)="fermer()">
  <div class="alert alert-danger" role="alert" *ngIf="erreur">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ erreur }}</span>
    </div></div>
  </div>
  <ng-container *ngIf="!operation">
    <!-- 1. Source -->
    <ng-container *ngIf="page === 0">
      <clr-radio-container>
        <label>{{ 'Cible' | t }}</label>
        <clr-radio-wrapper>
          <input type="radio" clrRadio name="cible" value="vm" [(ngModel)]="cible" (change)="chargerVersion()" />
          <label>{{ cluster ? ('Machines virtuelles (OVA kstore)' | t) : ('Machine virtuelle (OVA kstore)' | t) }}</label>
        </clr-radio-wrapper>
        <clr-radio-wrapper>
          <input type="radio" clrRadio name="cible" value="physique" [(ngModel)]="cible" (change)="chargerVersion()" />
          <label>{{ cluster ? ('Serveurs physiques par leur BMC — Dell iDRAC, HPE iLO (ISO kstore)' | t) : ('Serveur physique par sa BMC — Dell iDRAC, HPE iLO (ISO kstore)' | t) }}</label>
        </clr-radio-wrapper>
      </clr-radio-container>
      <clr-radio-container>
        <label>{{ (physique ? 'ISO kstore' : 'OVA kstore') | t }}</label>
        <clr-radio-wrapper>
          <input type="radio" clrRadio name="src" value="github" [(ngModel)]="source" />
          <label>{{ 'Dernière version publique (GitHub)' | t }} <span *ngIf="derniere">— kstore {{ derniere.version }} ({{ derniere.taille | octets }})</span></label>
        </clr-radio-wrapper>
        <clr-radio-wrapper>
          <input type="radio" clrRadio name="src" value="fichier" [(ngModel)]="source" />
          <label>{{ (physique ? 'Fichier ISO déjà déposé dans l\\'appliance' : 'Fichier OVA déjà déposé dans l\\'appliance') | t }}</label>
        </clr-radio-wrapper>
        <clr-radio-wrapper>
          <input type="radio" clrRadio name="src" value="depot" [(ngModel)]="source" />
          <label>{{ (physique ? 'Déposer un fichier ISO' : 'Déposer un fichier OVA') | t }}</label>
        </clr-radio-wrapper>
      </clr-radio-container>
      <p *ngIf="source === 'github' && erreurVersion">{{ erreurVersion }}</p>
      <clr-select-container *ngIf="source === 'fichier'">
        <label>{{ 'Fichier' | t }}</label>
        <select clrSelect [(ngModel)]="fichier" name="fichier">
          <option *ngFor="let f of cache()" [value]="f.nom">{{ f.nom }} ({{ f.taille | octets }})</option>
        </select>
      </clr-select-container>
      <ng-container *ngIf="source === 'depot'">
        <form clrForm clrLayout="horizontal">
          <clr-input-container>
            <label>{{ 'Fichier' | t }}</label>
            <input clrInput type="file"  [accept]="physique ? '.iso' : '.ova'" (change)="aDeposer = $any($event.target).files[0]" name="f" />
          </clr-input-container>
        </form>
        <button class="btn btn-outline btn-sm" (click)="deposer()" [disabled]="!aDeposer || occupe">{{ 'Déposer' | t }}</button>
        <div class="progress-block kvcp-progress" *ngIf="depot !== null">
          <div class="progress"><progress max="100" [value]="depot"></progress></div><span>{{ depot }} %</span>
        </div>
        <p *ngIf="depose">{{ depose.nom }} — SHA-256 <span class="kvcp-mono">{{ depose.sha256 }}</span></p>
      </ng-container>
    </ng-container>

    <!-- 2. Cluster (mode cluster) -->
    <ng-container *ngIf="cluster && page === 1">
      <form clrForm clrLayout="horizontal" clrLabelSize="4">
        <clr-input-container>
          <label>{{ 'Nom du cluster kstore' | t }}</label>
          <input clrInput [(ngModel)]="cl.nom" name="clnom" required pattern="[a-z][a-z0-9-]{0,30}" />
          <clr-control-helper>{{ 'Minuscules, chiffres et tirets' | t }}</clr-control-helper>
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Adresse du cluster (IP flottante)' | t }}</label>
          <input clrInput [(ngModel)]="cl.vip" name="vip" required />
          <clr-control-helper>{{ 'Sur le réseau de stockage ; c\\'est l\\'adresse que montent les hôtes ESXi' | t }}</clr-control-helper>
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Longueur du préfixe' | t }}</label>
          <input clrInput type="number" [(ngModel)]="cl.prefixe" name="prefixe" min="8" max="30" />
        </clr-input-container>
        <clr-input-container *ngIf="!physique">
          <label>{{ 'Règle DRS d\\'anti-affinité' | t }}</label>
          <input clrInput [(ngModel)]="cl.regle" name="regle" [placeholder]="'kstore-' + (cl.nom || 'cluster') + '-separation'" />
          <clr-control-helper>{{ opts?.drs ? ('Créée dans le cluster {0} (DRS activé)' | t: opts.cluster) : ('DRS non activé : la règle n\\'est pas créée, placez les nœuds sur deux hôtes' | t) }}</clr-control-helper>
        </clr-input-container>
      </form>
    </ng-container>

    <!-- Serveurs physiques (BMC) -->
    <ng-container *ngIf="physique && page === pEmpl">
      <div *ngFor="let s of serveurs; let i = index">
        <h4>{{ cluster ? ('Serveur {0}' | t: (i === 0 ? 'A' : 'B')) : ('Serveur' | t) }}</h4>
        <form clrForm clrLayout="horizontal" clrLabelSize="4">
          <clr-select-container *ngIf="bmcs.length">
            <label>{{ 'BMC' | t }}</label>
            <select clrSelect [(ngModel)]="s.bmc" [name]="'bmc' + i" (change)="choisirBmc(s)">
              <option value="">{{ 'Nouvelle BMC...' | t }}</option>
              <option *ngFor="let b of bmcs" [value]="b.id">{{ b.adresse }} — {{ b.modele }} ({{ b.famille }})</option>
            </select>
          </clr-select-container>
          <ng-container *ngIf="!s.bmc">
            <clr-input-container>
              <label>{{ 'Adresse de la BMC (iDRAC / iLO)' | t }}</label>
              <input clrInput [(ngModel)]="s.adresse" [name]="'ba' + i" required (change)="s.empreinte = ''; s.verifie = false" />
            </clr-input-container>
            <clr-input-container>
              <label>{{ 'Port HTTPS' | t }}</label><input clrInput type="number" [(ngModel)]="s.port" [name]="'bp' + i" min="1" max="65535" />
            </clr-input-container>
            <clr-input-container>
              <label>{{ 'Utilisateur' | t }}</label><input clrInput [(ngModel)]="s.utilisateur" [name]="'bu' + i" required autocomplete="off" />
            </clr-input-container>
            <clr-password-container>
              <label>{{ 'Mot de passe' | t }}</label><input clrPassword [(ngModel)]="s.mdp" [name]="'bm' + i" required autocomplete="new-password" />
              <clr-control-helper>{{ 'Chiffré dans l\\'appliance ; jamais renvoyé au navigateur' | t }}</clr-control-helper>
            </clr-password-container>
          </ng-container>
        </form>
        <div class="kvcp-actions" *ngIf="s.bmc">
          <button class="btn btn-sm btn-link" (click)="retirerBmc(s)" [disabled]="occupe"><cds-icon shape="trash"></cds-icon> {{ 'Retirer cette BMC de l\\'appliance' | t }}</button>
        </div>
        <div class="kvcp-actions" *ngIf="!s.bmc">
          <button class="btn btn-sm btn-outline" (click)="lireCertificat(s)" [disabled]="!s.adresse || occupe">{{ 'Lire le certificat' | t }}</button>
        </div>
        <ng-container *ngIf="!s.bmc && s.empreinte">
          <div class="kvcp-nv">
            <span class="k">{{ 'Certificat' | t }}</span><span>{{ s.sujet }}</span>
            <span class="k">SHA-256</span><span class="kvcp-mono">{{ s.empreinte }}</span>
          </div>
          <clr-checkbox-wrapper>
            <input type="checkbox" clrCheckbox [(ngModel)]="s.verifie" [name]="'bv' + i" />
            <label>{{ 'Empreinte vérifiée (identique à celle affichée par la BMC) : l\\'épingler' | t }}</label>
          </clr-checkbox-wrapper>
          <div class="kvcp-actions">
            <button class="btn btn-sm btn-primary" (click)="enregistrerBmc(s)" [disabled]="!s.verifie || !s.utilisateur || !s.mdp || occupe">{{ 'Contrôler et enregistrer la BMC' | t }}</button>
          </div>
        </ng-container>
        <span class="spinner spinner-inline" *ngIf="occupe"></span>
        <ng-container *ngIf="s.inv">
          <div class="kvcp-nv">
            <span class="k">{{ 'Serveur' | t }}</span><span>{{ s.inv.fabricant }} {{ s.inv.modele }} — {{ 'n° de série' | t }} {{ s.inv.serie }}</span>
            <span class="k">{{ 'BMC' | t }}</span><span>{{ s.inv.bmc?.modele }} {{ s.inv.bmc?.firmware }} ({{ s.inv.famille }})</span>
            <span class="k">{{ 'Alimentation' | t }}</span><span>{{ s.inv.alimentation === 'On' ? ('Allumé' | t) : ('Éteint' | t) }}</span>
            <span class="k">{{ 'Média virtuel' | t }}</span>
            <span>
              <ng-container *ngIf="s.inv.media && s.inv.licence?.ok !== false"><cds-icon shape="check-circle" status="success"></cds-icon> {{ 'Lecteur CD virtuel disponible' | t }}</ng-container>
              <ng-container *ngIf="!s.inv.media"><cds-icon shape="error-standard" status="danger"></cds-icon> {{ 'Aucun lecteur CD virtuel' | t }}</ng-container>
              <ng-container *ngIf="s.inv.media && s.inv.licence?.ok === false"><cds-icon shape="error-standard" status="danger"></cds-icon> {{ 'Licence absente : iDRAC Enterprise / Datacenter ou iLO Advanced requis' | t }}</ng-container>
            </span>
            <span class="k">{{ 'Licence' | t }}</span><span>{{ s.inv.licence?.detail }}</span>
          </div>
          <form clrForm clrLayout="horizontal" clrLabelSize="4">
            <clr-select-container>
              <label>{{ 'Disque système' | t }}</label>
              <select clrSelect [(ngModel)]="s.sys" [name]="'ds' + i" (change)="retirerSys(s)">
                <option *ngFor="let d of s.inv.disques" [value]="d.byid" [disabled]="!d.byid">{{ libDisque(d) }}</option>
                <option value="">{{ 'Autre : chemin by-id saisi' | t }}</option>
              </select>
              <clr-control-helper>{{ 'kstore y est installé ; le disque est effacé' | t }}</clr-control-helper>
            </clr-select-container>
            <clr-input-container *ngIf="!s.sys">
              <label>{{ 'Chemin du disque système' | t }}</label>
              <input clrInput [(ngModel)]="s.sysSaisi" [name]="'dss' + i" placeholder="/dev/disk/by-id/wwn-0x6b8ca3a0..." />
              <clr-control-helper>{{ 'Volume RAID ou disque SATA dont la BMC ne publie pas l\\'identifiant vu par Linux' | t }}</clr-control-helper>
            </clr-input-container>
          </form>
          <h5>{{ cluster ? ('Disque de données répliqué' | t) : ('Disques de données' | t) }}</h5>
          <clr-checkbox-container>
            <clr-checkbox-wrapper *ngFor="let d of s.inv.disques; let j = index">
              <input type="checkbox" clrCheckbox [name]="'dd' + i + '-' + j" [checked]="s.donnees.includes(d.byid)"
                     [disabled]="!d.byid || d.byid === s.sys" (change)="basculerDonnee(s, d.byid, $any($event.target).checked)" />
              <label>{{ libDisque(d) }}</label>
            </clr-checkbox-wrapper>
          </clr-checkbox-container>
          <form clrForm clrLayout="horizontal" clrLabelSize="4">
            <clr-input-container>
              <label>{{ 'Autres disques de données (chemins by-id)' | t }}</label>
              <input clrInput [(ngModel)]="s.donneesSaisies" [name]="'dds' + i" placeholder="/dev/disk/by-id/..." />
              <clr-control-helper>{{ 'Séparés par des virgules' | t }}</clr-control-helper>
            </clr-input-container>
          </form>
          <p class="kvcp-aide">{{ cluster ? ('Un disque par serveur, répliqué entre les deux serveurs ; effacé.' | t) : ('Groupe de volumes « vsphere » et pool fin créés sur ces disques ; ils sont effacés.' | t) }}</p>
          <clr-checkbox-wrapper *ngIf="s.inv.alimentation === 'On'">
            <input type="checkbox" clrCheckbox [(ngModel)]="s.redemarrer" [name]="'br' + i" />
            <label>{{ 'Le serveur est allumé : le redémarrer pour l\\'installer (son système actuel sera remplacé)' | t }}</label>
          </clr-checkbox-wrapper>
        </ng-container>
      </div>
      <h4>{{ 'Appliance' | t }}</h4>
      <form clrForm clrLayout="horizontal" clrLabelSize="4">
        <clr-input-container>
          <label>{{ 'Adresse de l\\'appliance vue par les BMC' | t }}</label>
          <input clrInput [(ngModel)]="adresseAppliance" name="aapp" />
          <clr-control-helper>{{ 'L\\'ISO est servie en HTTPS par l\\'appliance ; laisser vide pour l\\'adresse d\\'enregistrement du plugin' | t }}</clr-control-helper>
        </clr-input-container>
      </form>
    </ng-container>

    <!-- Emplacement -->
    <ng-container *ngIf="!physique && page === pEmpl">
      <div *ngFor="let n of noeuds; let i = index">
        <h4 *ngIf="cluster">{{ 'Nœud {0}' | t: (i === 0 ? 'A' : 'B') }}</h4>
        <form clrForm clrLayout="horizontal" clrLabelSize="4">
          <clr-input-container>
            <label>{{ 'Nom de la VM' | t }}</label>
            <input clrInput [(ngModel)]="n.nom_vm" [name]="'vm' + i" required />
          </clr-input-container>
          <clr-select-container>
            <label>{{ 'Hôte' | t }}</label>
            <select clrSelect [(ngModel)]="n.hote" [name]="'h' + i" (change)="n.datastore = ''; n.mgmt = ''; n.stockage = ''; n.replication = ''">
              <option *ngFor="let h of opts?.hotes || []" [value]="h.id" [disabled]="h.maintenance">{{ h.nom }}{{ h.maintenance ? ' (maintenance)' : '' }}</option>
            </select>
          </clr-select-container>
          <clr-select-container>
            <label>{{ 'Datastore' | t }}</label>
            <select clrSelect [(ngModel)]="n.datastore" [name]="'d' + i">
              <option *ngFor="let d of hote(n)?.datastores || []" [value]="d.id">{{ d.nom }} — {{ d.libre | octets }} {{ 'libres' | t }}</option>
            </select>
          </clr-select-container>
        </form>
      </div>
      <h4>{{ 'Ressources' | t }}{{ cluster ? ' (' + ('par nœud' | t) + ')' : '' }}</h4>
      <form clrForm clrLayout="horizontal" clrLabelSize="4">
        <clr-input-container>
          <label>vCPU</label><input clrInput type="number" [(ngModel)]="cpu" name="cpu" min="2" max="64" />
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Mémoire (Gio)' | t }}</label><input clrInput type="number" [(ngModel)]="ram" name="ram" min="4" max="512" />
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Disque de données (Gio)' | t }}</label><input clrInput type="number" [(ngModel)]="disque" name="disque" min="10" />
          <clr-control-helper>{{ 'Disque fin ajouté à la VM ; le disque système de l\\'OVA est conservé' | t }}</clr-control-helper>
        </clr-input-container>
      </form>
    </ng-container>

    <!-- Réseau -->
    <ng-container *ngIf="page === pRes">
      <div *ngFor="let n of noeuds; let i = index">
        <h4 *ngIf="cluster">{{ 'Nœud {0}' | t: (i === 0 ? 'A' : 'B') }} — {{ physique ? serveurs[i].inv?.modele : hote(n)?.nom }}</h4>
        <form clrForm clrLayout="horizontal" clrLabelSize="4" *ngIf="physique">
          <clr-select-container>
            <label>{{ 'Carte de management' | t }}</label>
            <select clrSelect [(ngModel)]="serveurs[i].cartes[0]" [name]="'cm' + i">
              <option *ngFor="let c of serveurs[i].inv?.cartes || []" [value]="c.mac">{{ libCarte(c) }}</option>
            </select>
          </clr-select-container>
          <clr-input-container>
            <label>{{ 'Adresse de management (CIDR)' | t }}</label>
            <input clrInput [(ngModel)]="adr[i].mgmt" [name]="'pam' + i" placeholder="10.0.0.10/24" required />
          </clr-input-container>
          <clr-select-container>
            <label>{{ 'Carte de stockage' | t }}</label>
            <select clrSelect [(ngModel)]="serveurs[i].cartes[1]" [name]="'cs' + i">
              <option value="" *ngIf="!cluster">{{ 'Aucune (management seul)' | t }}</option>
              <option *ngFor="let c of serveurs[i].inv?.cartes || []" [value]="c.mac">{{ libCarte(c) }}</option>
            </select>
          </clr-select-container>
          <clr-input-container *ngIf="serveurs[i].cartes[1]">
            <label>{{ 'Adresse de stockage (CIDR)' | t }}</label>
            <input clrInput [(ngModel)]="adr[i].stockage" [name]="'pas' + i" placeholder="10.0.30.10/24" required />
          </clr-input-container>
          <ng-container *ngIf="cluster">
            <clr-select-container>
              <label>{{ 'Carte de réplication' | t }}</label>
              <select clrSelect [(ngModel)]="serveurs[i].cartes[2]" [name]="'cr' + i">
                <option *ngFor="let c of serveurs[i].inv?.cartes || []" [value]="c.mac">{{ libCarte(c) }}</option>
              </select>
            </clr-select-container>
            <clr-input-container>
              <label>{{ 'Adresse de réplication (CIDR)' | t }}</label>
              <input clrInput [(ngModel)]="adr[i].replication" [name]="'par' + i" placeholder="10.0.31.10/24" required />
            </clr-input-container>
          </ng-container>
        </form>
        <form clrForm clrLayout="horizontal" clrLabelSize="4" *ngIf="!physique">
          <clr-select-container>
            <label>{{ 'Réseau de management' | t }}</label>
            <select clrSelect [(ngModel)]="n.mgmt" [name]="'rm' + i">
              <option *ngFor="let r of hote(n)?.reseaux || []" [value]="r.id">{{ r.nom }}</option>
            </select>
          </clr-select-container>
          <clr-input-container>
            <label>{{ 'Adresse de management (CIDR)' | t }}</label>
            <input clrInput [(ngModel)]="adr[i].mgmt" [name]="'am' + i" placeholder="10.0.0.10/24" required />
          </clr-input-container>
          <clr-select-container>
            <label>{{ 'Réseau de stockage' | t }}</label>
            <select clrSelect [(ngModel)]="n.stockage" [name]="'rs' + i">
              <option value="" *ngIf="!cluster">{{ 'Aucun (management seul)' | t }}</option>
              <option *ngFor="let r of hote(n)?.reseaux || []" [value]="r.id">{{ r.nom }}</option>
            </select>
          </clr-select-container>
          <clr-input-container *ngIf="n.stockage">
            <label>{{ 'Adresse de stockage (CIDR)' | t }}</label>
            <input clrInput [(ngModel)]="adr[i].stockage" [name]="'as' + i" placeholder="10.0.30.10/24" required />
          </clr-input-container>
          <ng-container *ngIf="cluster">
            <clr-select-container>
              <label>{{ 'Réseau de réplication' | t }}</label>
              <select clrSelect [(ngModel)]="n.replication" [name]="'rr' + i">
                <option *ngFor="let r of hote(n)?.reseaux || []" [value]="r.id">{{ r.nom }}</option>
              </select>
            </clr-select-container>
            <clr-input-container>
              <label>{{ 'Adresse de réplication (CIDR)' | t }}</label>
              <input clrInput [(ngModel)]="adr[i].replication" [name]="'ar' + i" placeholder="10.0.31.10/24" required />
            </clr-input-container>
          </ng-container>
        </form>
      </div>
      <h4>{{ 'Commun' | t }}</h4>
      <form clrForm clrLayout="horizontal" clrLabelSize="4">
        <clr-input-container>
          <label>{{ 'Passerelle' | t }}</label><input clrInput [(ngModel)]="passerelle" name="gw" />
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Serveurs DNS' | t }}</label><input clrInput [(ngModel)]="dns" name="dns" />
          <clr-control-helper>{{ 'Séparés par des virgules' | t }}</clr-control-helper>
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Domaines de recherche' | t }}</label><input clrInput [(ngModel)]="recherche" name="search" />
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Serveurs NTP' | t }}</label><input clrInput [(ngModel)]="ntp" name="ntp" />
        </clr-input-container>
      </form>
    </ng-container>

    <!-- Identité -->
    <ng-container *ngIf="page === pId">
      <form clrForm clrLayout="horizontal" clrLabelSize="4">
        <clr-input-container *ngFor="let n of noeuds; let i = index">
          <label>{{ cluster ? ('Nom d\\'hôte du nœud {0}' | t: (i === 0 ? 'A' : 'B')) : ('Nom d\\'hôte' | t) }}</label>
          <input clrInput [(ngModel)]="n.hostname" [name]="'hn' + i" required pattern="[a-z][a-z0-9-]{0,14}" />
          <clr-control-helper>{{ 'Minuscules, chiffres et tirets, 15 caractères au plus' | t }}</clr-control-helper>
        </clr-input-container>
        <clr-input-container>
          <label>{{ 'Compte administrateur' | t }}</label><input clrInput value="kstore-admin" disabled name="adm" />
        </clr-input-container>
        <clr-password-container>
          <label>{{ 'Mot de passe' | t }}</label>
          <input clrPassword [(ngModel)]="mdp" name="mdp" required minlength="12" />
          <clr-control-helper>{{ '12 caractères minimum' | t }}</clr-control-helper>
        </clr-password-container>
        <clr-password-container>
          <label>{{ 'Confirmation' | t }}</label>
          <input clrPassword [(ngModel)]="mdp2" name="mdp2" required />
        </clr-password-container>
        <clr-input-container>
          <label>{{ 'Fuseau horaire' | t }}</label><input clrInput [(ngModel)]="fuseau" name="tz" />
        </clr-input-container>
        <clr-checkbox-container>
          <label>{{ 'Plugin' | t }}</label>
          <clr-checkbox-wrapper>
            <input type="checkbox" clrCheckbox [(ngModel)]="enregistrer" name="enr" />
            <label>{{ 'Ajouter le kstore au plugin une fois démarré (jeton d\\'API « vSphere » créé automatiquement)' | t }}</label>
          </clr-checkbox-wrapper>
        </clr-checkbox-container>
      </form>
      <p>{{ 'Un secret TOTP est généré pour le compte kstore-admin (double authentification obligatoire) ; il s\\'affiche à la fin du déploiement.' | t }}</p>
    </ng-container>

    <!-- Prêt -->
    <ng-container *ngIf="page === pages.length - 1">
      <div class="kvcp-nv">
        <span class="k">{{ (physique ? 'ISO' : 'OVA') | t }}</span><span>{{ libelleSource() }}</span>
        <ng-container *ngIf="cluster">
          <span class="k">{{ 'Cluster' | t }}</span><span>{{ cl.nom }} — {{ cl.vip }}/{{ cl.prefixe }}</span>
          <span class="k">{{ 'Règle DRS' | t }}</span><span>{{ !physique && opts?.drs ? (cl.regle || 'kstore-' + cl.nom + '-separation') : '—' }}</span>
        </ng-container>
        <ng-container *ngFor="let n of noeuds; let i = index">
          <ng-container *ngIf="!physique">
            <span class="k">{{ cluster ? ('Nœud {0}' | t: (i === 0 ? 'A' : 'B')) : ('VM' | t) }}</span>
            <span>{{ n.nom_vm }} ({{ n.hostname }}) — {{ hote(n)?.nom }} / {{ nomDs(n) }} — {{ adr[i].mgmt }}{{ adr[i].stockage ? ', ' + adr[i].stockage : '' }}{{ cluster ? ', ' + adr[i].replication : '' }}</span>
          </ng-container>
          <ng-container *ngIf="physique">
            <span class="k">{{ cluster ? ('Serveur {0}' | t: (i === 0 ? 'A' : 'B')) : ('Serveur' | t) }}</span>
            <span>{{ n.hostname }} — {{ serveurs[i].inv?.fabricant }} {{ serveurs[i].inv?.modele }} ({{ bmcDe(serveurs[i])?.adresse }}) — {{ adr[i].mgmt }}{{ adr[i].stockage ? ', ' + adr[i].stockage : '' }}{{ cluster ? ', ' + adr[i].replication : '' }}</span>
            <span class="k">{{ 'Disques' | t }}</span>
            <span class="kvcp-mono">{{ 'système' | t }} {{ disqueSys(serveurs[i]) }} ; {{ 'données' | t }} {{ disquesDonnees(serveurs[i]).join(', ') }}</span>
            <span class="k">{{ 'Démarrage' | t }}</span>
            <span>{{ serveurs[i].inv?.alimentation === 'On' ? ('redémarrage forcé sur le CD virtuel' | t) : ('mise sous tension sur le CD virtuel' | t) }}</span>
          </ng-container>
        </ng-container>
        <ng-container *ngIf="!physique">
          <span class="k">{{ 'Ressources' | t }}</span><span>{{ cpu }} vCPU, {{ ram }} Gio, {{ 'disque de données' | t }} {{ disque }} Gio</span>
        </ng-container>
        <span class="k">{{ 'Passerelle / DNS' | t }}</span><span>{{ passerelle || '—' }} / {{ dns || '—' }}</span>
      </div>
    </ng-container>
  </ng-container>

  <ng-container *ngIf="operation">
    <kvcp-operation [id]="operation" (fin)="finDeploiement($event)"></kvcp-operation>
    <ng-container *ngIf="acces">
      <h4>{{ 'Accès administrateur' | t }}</h4>
      <p>{{ 'Compte kstore-admin : enrôlez ce secret dans une application d\\'authentification (TOTP, SHA-1, 6 chiffres, 30 s). Il reste consultable par « Accès administrateur... » dans la liste des opérations.' | t }}</p>
      <div class="kvcp-nv">
        <span class="k">{{ 'Secret' | t }}</span><span class="kvcp-mono">{{ acces.totp }}</span>
        <span class="k">URI</span><span class="kvcp-mono">{{ acces.otpauth }}</span>
      </div>
    </ng-container>
  </ng-container>
</kvcp-wizard>`,
})
export class DeployerComponent extends Dialogue implements OnInit {
  cluster = false;
  cible: 'vm' | 'physique' = 'vm';
  serveurs: Serveur[] = [];
  bmcs: any[] = [];
  adresseAppliance = '';
  page = 0;
  opts: any = null;
  source = 'github';
  derniere: any = null;
  erreurVersion = '';
  fichier = '';
  aDeposer: File | null = null;
  depot: number | null = null;
  depose: any = null;
  cl = { nom: '', vip: '', prefixe: 24, regle: '' };
  noeuds: Noeud[] = [];
  adr = [{ mgmt: '', stockage: '', replication: '' }, { mgmt: '', stockage: '', replication: '' }];
  cpu = 4;
  ram = 8;
  disque = 100;
  passerelle = '';
  dns = '';
  recherche = '';
  ntp = '';
  mdp = '';
  mdp2 = '';
  fuseau = 'Europe/Paris';
  enregistrer = true;
  acces: any = null;

  constructor(api: ApiService, sdk: SdkService, i18n: I18nService, route: ActivatedRoute) {
    super(api, sdk, i18n);
    this.cluster = !!route.snapshot.data['cluster'];
    const vide = (): Noeud => ({ nom_vm: '', hostname: '', hote: '', datastore: '', mgmt: '', stockage: '', replication: '' });
    this.noeuds = this.cluster ? [vide(), vide()] : [vide()];
    const srv = (): Serveur => ({ bmc: '', adresse: '', port: 443, utilisateur: '', mdp: '', empreinte: '', sujet: '', verifie: false,
                                  inv: null, sys: '', sysSaisi: '', donnees: [], donneesSaisies: '', redemarrer: false, cartes: ['', '', ''] });
    this.serveurs = this.cluster ? [srv(), srv()] : [srv()];
  }

  get physique() { return this.cible === 'physique'; }

  get pEmpl() { return this.cluster ? 2 : 1; }
  get pRes() { return this.pEmpl + 1; }
  get pId() { return this.pRes + 1; }

  get pages(): string[] {
    const src = this.physique ? 'Cible et ISO' : 'Cible et OVA';
    const empl = this.physique ? (this.cluster ? 'Serveurs (BMC)' : 'Serveur (BMC)') : (this.cluster ? 'Emplacement des nœuds' : 'Emplacement');
    const p = this.cluster
      ? [src, 'Cluster', empl, 'Réseaux', 'Identité', 'Prêt à terminer']
      : [src, empl, 'Réseau', 'Identité', 'Prêt à terminer'];
    return p.map(x => this.i18n.t(x));
  }

  async ngOnInit() {
    try {
      this.opts = await this.api.get('/deploiement/options', { objet: this.sdk.objet() });
      const h = this.opts.hotes.filter((x: any) => !x.maintenance);
      this.noeuds.forEach((n, i) => { n.hote = (h[i] || h[0] || {}).id || ''; });
    } catch (e: any) { this.erreur = e.message; }
    await this.chargerVersion();
    try { this.bmcs = await this.api.get('/bmc'); } catch { this.bmcs = []; }
  }

  async chargerVersion() {
    this.derniere = null; this.erreurVersion = ''; this.fichier = ''; this.depose = null;
    try { this.derniere = await this.api.get('/deploiement/version', { iso: this.physique ? 1 : 0 }); } catch (e: any) { this.erreurVersion = e.message; }
  }

  cache(): any[] { return (this.opts?.cache || []).filter((f: any) => f.nom.endsWith(this.physique ? '.iso' : '.ova')); }

  bmcDe(s: Serveur): any { return this.bmcs.find(b => b.id === s.bmc); }

  libDisque(d: any): string {
    const t = d.taille ? ' — ' + new Intl.NumberFormat(this.i18n.langue, { maximumFractionDigits: 0 }).format(d.taille / 2 ** 30) + ' Gio' : '';
    return (d.controleur ? d.controleur + ' / ' : '') + (d.nom || d.id) + (d.modele ? ' (' + d.modele + ')' : '') + t +
      (d.byid ? ' — ' + d.byid.replace('/dev/disk/by-id/', '') : ' — ' + (d.remarque === 'raid' ? this.i18n.t('membre du volume {0}', d.volume) :
        d.remarque === 'sata' ? this.i18n.t('disque SATA : identifiant Linux à saisir') :
        d.remarque === 'sans_id' ? this.i18n.t('identifiant non publié par la BMC : à saisir') : this.i18n.t('sans identifiant NAA')));
  }

  private byid(x: string): boolean { return /^\/dev\/disk\/by-id\/[A-Za-z0-9:._-]{1,200}$/.test(x); }

  disqueSys(s: Serveur): string { return s.sys || s.sysSaisi.trim(); }

  disquesDonnees(s: Serveur): string[] { return [...s.donnees, ...this.liste(s.donneesSaisies)]; }

  libCarte(c: any): string { return c.mac + ' — ' + (c.nom || c.id) + (c.lien ? ' (' + c.lien + ')' : ''); }

  retirerSys(s: Serveur) { s.donnees = s.donnees.filter(x => x !== s.sys); }

  basculerDonnee(s: Serveur, byid: string, coche: boolean) {
    if (this.cluster) { s.donnees = coche ? [byid] : []; return; }
    s.donnees = coche ? [...s.donnees.filter(x => x !== byid), byid] : s.donnees.filter(x => x !== byid);
  }

  async lireCertificat(s: Serveur) {
    this.occupe = true; this.erreur = '';
    try {
      const r = await this.api.get('/bmc/certificat', { adresse: s.adresse.trim(), port: s.port });
      s.empreinte = r.empreinte; s.sujet = r.sujet; s.verifie = false;
    } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
  }

  private appliquerInventaire(s: Serveur, inv: any) {
    s.inv = inv;
    const d = inv.disques.filter((x: any) => x.byid);
    s.sys = d.length ? d.slice().sort((a: any, b: any) => (a.taille || 0) - (b.taille || 0))[0].byid : '';
    s.donnees = d.filter((x: any) => x.byid !== s.sys).map((x: any) => x.byid).slice(0, this.cluster ? 1 : 32);
    const m = inv.cartes.map((c: any) => c.mac);
    s.cartes = [m[0] || '', m[1] || '', m[2] || ''];
    s.redemarrer = false;
  }

  async enregistrerBmc(s: Serveur) {
    this.occupe = true; this.erreur = '';
    try {
      const r = await this.api.post('/bmc', { adresse: s.adresse.trim(), port: s.port, utilisateur: s.utilisateur, mot_de_passe: s.mdp,
                                              empreinte: s.empreinte });
      s.mdp = '';
      this.bmcs = await this.api.get('/bmc');
      s.bmc = r.id;
      this.appliquerInventaire(s, r.inventaire);
    } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
  }

  async retirerBmc(s: Serveur) {
    this.occupe = true; this.erreur = '';
    try {
      await this.api.delete('/bmc/' + s.bmc);
      this.bmcs = await this.api.get('/bmc');
      s.bmc = ''; s.inv = null; s.empreinte = ''; s.verifie = false;
    } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
  }

  async choisirBmc(s: Serveur) {
    s.inv = null;
    if (!s.bmc) { return; }
    this.occupe = true; this.erreur = '';
    try { this.appliquerInventaire(s, (await this.api.get('/bmc/' + s.bmc)).inventaire); } catch (e: any) { this.erreur = e.message; }
    this.occupe = false;
  }

  hote(n: Noeud): any { return (this.opts?.hotes || []).find((h: any) => h.id === n.hote); }

  nomDs(n: Noeud): string { return (this.hote(n)?.datastores || []).find((d: any) => d.id === n.datastore)?.nom || ''; }

  private cidr(s: string): boolean { return /^\d{1,3}(\.\d{1,3}){3}\/\d{1,2}$/.test((s || '').trim()); }
  private ip(s: string): boolean { return /^\d{1,3}(\.\d{1,3}){3}$/.test((s || '').trim()); }

  valide(): boolean {
    const p = this.page;
    if (p === 0) {
      return this.source === 'github' ? !!this.derniere : this.source === 'fichier' ? !!this.fichier : !!this.depose;
    }
    if (this.cluster && p === 1) { return /^[a-z][a-z0-9-]{0,30}$/.test(this.cl.nom) && this.ip(this.cl.vip); }
    if (p === this.pEmpl && this.physique) {
      const ok = this.serveurs.every(s => {
        const sys = this.disqueSys(s), dd = this.disquesDonnees(s);
        return s.bmc && s.inv && s.inv.media && s.inv.licence?.ok !== false && this.byid(sys) && dd.length >= 1 &&
          dd.every(x => this.byid(x) && x !== sys) && new Set(dd).size === dd.length && (!this.cluster || dd.length === 1) &&
          (s.inv.alimentation !== 'On' || s.redemarrer);
      });
      return ok && (!this.cluster || this.serveurs[0].bmc !== this.serveurs[1].bmc) &&
        (!this.adresseAppliance.trim() || /^[A-Za-z0-9.:-]{1,253}$/.test(this.adresseAppliance.trim()));
    }
    if (p === this.pEmpl) {
      const ok = this.noeuds.every(n => /^[A-Za-z0-9_.-]{1,80}$/.test(n.nom_vm) && n.hote && n.datastore);
      const distincts = !this.cluster || (this.noeuds[0].hote !== this.noeuds[1].hote && this.noeuds[0].nom_vm !== this.noeuds[1].nom_vm);
      return ok && distincts && this.cpu >= 2 && this.ram >= 4 && this.disque >= 10;
    }
    if (p === this.pRes && this.physique) {
      const n = this.cluster ? 3 : 2;
      return this.serveurs.every((s, i) => {
        const c = s.cartes.slice(0, n).filter(x => x);
        return s.cartes[0] && this.cidr(this.adr[i].mgmt) && new Set(c).size === c.length &&
          (!s.cartes[1] || this.cidr(this.adr[i].stockage)) && (!this.cluster || (s.cartes[1] && s.cartes[2] && this.cidr(this.adr[i].replication)));
      }) && (!this.passerelle || this.ip(this.passerelle));
    }
    if (p === this.pRes) {
      return this.noeuds.every((n, i) => n.mgmt && this.cidr(this.adr[i].mgmt) && (!n.stockage || this.cidr(this.adr[i].stockage)) &&
        (!this.cluster || (n.stockage && n.replication && this.cidr(this.adr[i].replication)))) &&
        (!this.passerelle || this.ip(this.passerelle));
    }
    if (p === this.pId) {
      const hn = this.noeuds.every(n => /^[a-z][a-z0-9-]{0,14}$/.test(n.hostname));
      return hn && (!this.cluster || this.noeuds[0].hostname !== this.noeuds[1].hostname) && this.mdp.length >= 12 && this.mdp === this.mdp2;
    }
    return true;
  }

  async deposer() {
    this.occupe = true; this.erreur = ''; this.depot = 0;
    try {
      this.depose = await this.api.televerser(this.aDeposer!.name, this.aDeposer!, p => this.depot = p);
    } catch (e: any) { this.erreur = e.message; }
    this.depot = null; this.occupe = false;
  }

  libelleSource(): string {
    if (this.source === 'github') { return 'kstore ' + (this.derniere?.version || '') + ' — GitHub'; }
    return this.source === 'fichier' ? this.fichier : (this.depose?.nom || '');
  }

  private liste(s: string): string[] { return (s || '').split(/[\s,;]+/).map(x => x.trim()).filter(x => x); }

  private src(): any {
    if (this.source === 'github') { return { type: 'github' }; }
    return { type: 'fichier', nom: this.source === 'fichier' ? this.fichier : this.depose.nom };
  }

  private mgmt(i: number): any {
    return { adresse: this.adr[i].mgmt.trim(), passerelle: this.passerelle.trim() || null, dns: this.liste(this.dns),
             recherche: this.liste(this.recherche) };
  }

  private noeud(n: Noeud): any {
    const reseaux = [n.mgmt];
    if (n.stockage) { reseaux.push(n.stockage); }
    if (this.cluster) { reseaux.push(n.replication); }
    return { nom_vm: n.nom_vm.trim(), hote: n.hote, datastore: n.datastore, reseaux, cpu: this.cpu, ram_gio: this.ram,
             disque_gio: this.disque };
  }

  private serveur(s: Serveur, n: number): any {
    return { bmc: s.bmc, disque_systeme: this.disqueSys(s), disques_donnees: this.disquesDonnees(s), cartes: s.cartes.slice(0, n).filter(x => x),
             redemarrer: s.redemarrer };
  }

  terminer() {
    const commun = { source: this.src(), mot_de_passe: this.mdp, fuseau: this.fuseau.trim(), ntp: this.liste(this.ntp),
                     enregistrer: this.enregistrer };
    if (this.physique) {
      const app = this.adresseAppliance.trim() || null;
      if (!this.cluster) {
        const s = this.serveurs[0];
        this.lancer('/deploiement/physique/un', { ...commun, adresse_appliance: app, hostname: this.noeuds[0].hostname,
          serveur: this.serveur(s, s.cartes[1] ? 2 : 1), mgmt: this.mgmt(0),
          interfaces: s.cartes[1] ? [{ adresse: this.adr[0].stockage.trim(), role: 'storage' }] : [] });
      } else {
        this.lancer('/deploiement/physique/cluster', { ...commun, adresse_appliance: app,
          serveurs: this.serveurs.map(s => this.serveur(s, 3)),
          cluster: { nom: this.cl.nom, vip: this.cl.vip.trim(), prefixe: this.cl.prefixe },
          noms: this.noeuds.map(n => n.hostname), mgmt: [this.mgmt(0), this.mgmt(1)],
          stockage: this.adr.map(a => a.stockage.trim()), replication: this.adr.map(a => a.replication.trim()) });
      }
      this.mdp = this.mdp2 = '';
      return;
    }
    if (!this.cluster) {
      const n = this.noeuds[0];
      this.lancer('/deploiement/un', { ...commun, noeud: this.noeud(n), hostname: n.hostname, mgmt: this.mgmt(0),
        interfaces: n.stockage ? [{ adresse: this.adr[0].stockage.trim(), role: 'storage' }] : [] });
    } else {
      this.lancer('/deploiement/cluster', { ...commun, noeuds: this.noeuds.map(n => this.noeud(n)),
        cluster: { nom: this.cl.nom, vip: this.cl.vip.trim(), prefixe: this.cl.prefixe }, regle_drs: this.cl.regle || null,
        noms: this.noeuds.map(n => n.hostname), mgmt: [this.mgmt(0), this.mgmt(1)],
        stockage: this.adr.map(a => a.stockage.trim()), replication: this.adr.map(a => a.replication.trim()) });
    }
    this.mdp = this.mdp2 = '';
  }

  async finDeploiement(op: any) {
    this.finOperation();
    if (op.etat === 'termine') {
      try { this.acces = await this.api.get('/deploiement/' + this.operation + '/acces'); } catch (e: any) { this.erreur = e.message; }
    }
  }
}
