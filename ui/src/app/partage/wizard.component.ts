import { Component, EventEmitter, Input, Output } from '@angular/core';

/** Assistant à étapes dans la fenêtre modale du vSphere Client : même structure et mêmes classes que clr-wizard
 *  (Clarity 15), sans la fenêtre modale de Clarity (le cadre, le titre et la fermeture sont ceux du vSphere Client). */
@Component({
  selector: 'kvcp-wizard',
  template: `
<div class="clr-wizard wizard-lg kvcp-wizard">
  <div class="modal-content-wrapper">
    <div class="modal-nav clr-wizard-stepnav-wrapper" role="region">
      <!-- titre de l'assistant : affiché par l'en-tête de la fenêtre modale du vSphere Client -->
      <div class="clr-sr-only" role="heading" aria-level="1">{{ titre }}</div>
      <div class="clr-wizard-stepnav">
        <div class="clr-wizard-stepnav-list">
          <div *ngFor="let p of pages; let i = index" class="clr-wizard-stepnav-item clr-nav-link nav-item"
               [class.active]="i === courante" [class.complete]="i < courante" [class.disabled]="!navigable(i)"
               [class.no-click]="!navigable(i)" [attr.aria-current]="i === courante ? 'step' : null">
            <button type="button" class="btn btn-link clr-wizard-stepnav-link" (click)="aller(i)"
                    [attr.disabled]="navigable(i) ? null : ''">
              <span class="clr-wizard-stepnav-link-suffix">{{ i + 1 }}</span>
              <span class="clr-wizard-stepnav-link-title">{{ p }}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
    <div class="modal-content">
      <div class="modal-header--accessible">
        <div class="modal-title-wrapper">
          <div class="modal-title" role="heading" aria-level="2">
            <span class="modal-title-text">{{ pages[courante] }}</span>
          </div>
        </div>
      </div>
      <div class="modal-body-wrapper">
        <div class="modal-body">
          <main class="clr-wizard-content"><ng-content></ng-content></main>
        </div>
      </div>
      <div class="modal-footer clr-wizard-footer">
        <div class="clr-wizard-footer-buttons">
          <div class="clr-wizard-footer-buttons-wrapper">
            <ng-container *ngIf="!fini">
              <div class="clr-wizard-btn-wrapper">
                <button type="button" class="btn clr-wizard-btn btn-link clr-wizard-btn--tertiary"
                        [disabled]="occupe" (click)="annuler.emit()">{{ libelles.annuler }}</button>
              </div>
              <div class="clr-wizard-btn-wrapper" *ngIf="courante > 0">
                <button type="button" class="btn clr-wizard-btn btn-outline clr-wizard-btn--secondary"
                        [disabled]="occupe" (click)="aller(courante - 1)">{{ libelles.retour }}</button>
              </div>
              <div class="clr-wizard-btn-wrapper" *ngIf="courante < pages.length - 1">
                <button type="button" class="btn clr-wizard-btn btn-primary clr-wizard-btn--primary"
                        [disabled]="!valide || occupe" (click)="suivant.emit(courante)">{{ libelles.suivant }}</button>
              </div>
              <div class="clr-wizard-btn-wrapper" *ngIf="courante === pages.length - 1">
                <button type="button" class="btn clr-wizard-btn btn-success clr-wizard-btn--primary"
                        [disabled]="!valide || occupe" (click)="terminer.emit()">{{ libelles.terminer }}</button>
              </div>
            </ng-container>
            <div class="clr-wizard-btn-wrapper" *ngIf="fini">
              <button type="button" class="btn clr-wizard-btn btn-primary clr-wizard-btn--primary"
                      (click)="fermer.emit()">{{ libelles.fermer }}</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>`,
})
export class WizardComponent {
  @Input() titre = '';
  @Input() pages: string[] = [];
  @Input() courante = 0;
  @Input() valide = true;
  @Input() occupe = false;
  @Input() fini = false;
  @Input() libelles = { annuler: 'CANCEL', retour: 'BACK', suivant: 'NEXT', terminer: 'FINISH', fermer: 'CLOSE' };
  @Output() courante$ = new EventEmitter<number>();
  @Output() suivant = new EventEmitter<number>();
  @Output() terminer = new EventEmitter<void>();
  @Output() annuler = new EventEmitter<void>();
  @Output() fermer = new EventEmitter<void>();
  private atteinte = 0;

  navigable(i: number): boolean {
    this.atteinte = Math.max(this.atteinte, this.courante);
    return !this.fini && !this.occupe && i <= this.atteinte && i !== this.courante;
  }

  aller(i: number) {
    if (i < this.courante || i <= this.atteinte) { this.courante$.emit(i); }
  }
}
