import { Component, EventEmitter, Input, OnChanges, OnDestroy, Output } from '@angular/core';
import { ApiService } from '../services/api.service';
import { I18nService } from '../services/i18n.service';

/** Suivi d'une opération du serveur du plugin : étape, progression, journal, résultat (relu toutes les 2 s). */
@Component({
  selector: 'kvcp-operation',
  template: `
<ng-container *ngIf="op">
  <div class="alert alert-success" role="alert" *ngIf="op.etat === 'termine'">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="check-circle"></cds-icon></div>
      <span class="alert-text">{{ 'Opération terminée' | t }}</span>
    </div></div>
  </div>
  <div class="alert alert-danger" role="alert" *ngIf="op.etat === 'echec' || op.etat === 'interrompue'">
    <div class="alert-items"><div class="alert-item static">
      <div class="alert-icon-wrapper"><cds-icon class="alert-icon" shape="exclamation-circle"></cds-icon></div>
      <span class="alert-text">{{ op.erreur || ('Opération interrompue' | t) }}</span>
    </div></div>
  </div>
  <div class="kvcp-nv">
    <span class="k">{{ 'Opération' | t }}</span><span>{{ op.type }} — {{ op.objet }}</span>
    <span class="k">{{ 'Étape' | t }}</span><span>{{ op.etape }}</span>
    <span class="k">{{ 'Début' | t }}</span><span>{{ op.cree_le | date_vc }}</span>
  </div>
  <div class="kvcp-progress">
    <div class="progress-block">
      <div class="progress" [class.success]="op.etat === 'termine'" [class.danger]="op.etat === 'echec'"
           [class.loop]="op.etat === 'en_cours' && !op.progression">
        <progress max="100" [value]="op.progression || 0"></progress>
      </div>
      <span>{{ op.progression || 0 }} %</span>
    </div>
  </div>
  <clr-accordion>
    <clr-accordion-panel [(clrAccordionPanelOpen)]="ouvert">
      <clr-accordion-title>{{ 'Journal' | t }} ({{ op.journal?.length || 0 }})</clr-accordion-title>
      <clr-accordion-content>
        <div class="kvcp-journal"><div *ngFor="let l of op.journal">{{ l.t | date_vc }}  {{ l.m }}</div></div>
      </clr-accordion-content>
    </clr-accordion-panel>
  </clr-accordion>
</ng-container>
<span class="spinner spinner-inline" *ngIf="!op"></span>`,
})
export class OperationComponent implements OnChanges, OnDestroy {
  @Input() id: string | null = null;
  @Input() ouvert = true;
  @Output() fin = new EventEmitter<any>();
  op: any = null;
  private minuterie: any = null;

  constructor(private api: ApiService, public i18n: I18nService) {}

  ngOnChanges() {
    this.arreter();
    this.op = null;
    if (this.id) { this.lire(); }
  }

  private async lire() {
    try {
      this.op = await this.api.get('/operations/' + this.id);
    } catch (e: any) {
      this.op = { etat: 'echec', erreur: e.message, journal: [] };
    }
    if (this.op.etat === 'en_cours') {
      this.minuterie = setTimeout(() => this.lire(), 2000);
    } else {
      this.fin.emit(this.op);
    }
  }

  private arreter() {
    if (this.minuterie) { clearTimeout(this.minuterie); this.minuterie = null; }
  }

  ngOnDestroy() { this.arreter(); }
}

/** État d'une opération, comme la colonne « État » des tâches récentes du vSphere Client. */
@Component({
  selector: 'kvcp-etat',
  template: `
<ng-container [ngSwitch]="etat">
  <span *ngSwitchCase="'en_cours'"><span class="spinner spinner-inline"></span> {{ 'En cours' | t }}</span>
  <span *ngSwitchCase="'termine'"><cds-icon shape="check-circle" status="success"></cds-icon> {{ 'Terminé' | t }}</span>
  <span *ngSwitchCase="'echec'"><cds-icon shape="exclamation-circle" status="danger"></cds-icon> {{ 'Échec' | t }}</span>
  <span *ngSwitchDefault><cds-icon shape="exclamation-triangle" status="warning"></cds-icon> {{ 'Interrompue' | t }}</span>
</ng-container>`,
})
export class EtatComponent {
  @Input() etat = '';
}
