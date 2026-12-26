import { NgModule } from '@angular/core';
import { BrowserModule } from '@angular/platform-browser';
import { BrowserAnimationsModule } from '@angular/platform-browser/animations';
import { HttpClientModule } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { RouterModule, Routes } from '@angular/router';
import { ClarityModule } from '@clr/angular';
import '@cds/core/icon/register.js';
import { ClarityIcons, loadCoreIconSet, loadEssentialIconSet, storageIcon, hostIcon, clusterIcon, refreshIcon,
  plusIcon, trashIcon, pencilIcon, historyIcon, downloadIcon, uploadIcon, checkCircleIcon, exclamationTriangleIcon,
  exclamationCircleIcon, infoCircleIcon, copyIcon, resizeIcon, applicationsIcon, networkGlobeIcon, keyIcon,
  lockIcon, shieldCheckIcon, terminalIcon, timesIcon, vmIcon, lineChartIcon } from '@cds/core/icon';

import { RacineComponent } from './racine.component';
import { TPipe, OctetsPipe, DateVcPipe } from './services/i18n.service';
import { OperationComponent, EtatComponent } from './partage/operation.component';
import { WizardComponent } from './partage/wizard.component';
import { GlobalComponent } from './vues/global.component';
import { CarteComponent } from './vues/carte.component';
import { SurveillerComponent } from './vues/surveiller.component';
import { PratiquesComponent } from './vues/pratiques.component';
import { DsCarteComponent } from './vues/ds-carte.component';
import { DatastoreComponent } from './vues/datastore.component';
import { ApplianceComponent } from './vues/appliance.component';
import { AjoutSystemeComponent } from './actions/ajout-systeme.component';
import { CreerComponent } from './actions/creer.component';
import { DeployerComponent } from './actions/deployer.component';
import { PratiquesActionComponent } from './actions/pratiques-action.component';
import { DatastoreActionComponent } from './actions/datastore-action.component';
import { OperationModaleComponent } from './actions/operation-modale.component';
import { GraphiqueComponent } from './partage/graphique.component';
import { CapaciteComponent } from './vues/capacite.component';
import { VmComponent } from './vues/vm.component';
import { ReseauComponent } from './vues/reseau.component';
import { PolitiqueComponent } from './actions/politique.component';
import { UnmapComponent } from './actions/unmap.component';
import { ReseauActionComponent } from './actions/reseau-action.component';
import { PortsComponent } from './partage/ports.component';
import { AproposComponent } from './partage/apropos.component';
import { QrTotpComponent } from './partage/qr-totp.component';

loadCoreIconSet();
loadEssentialIconSet();
ClarityIcons.addIcons(storageIcon, hostIcon, clusterIcon, refreshIcon, plusIcon, trashIcon, pencilIcon, historyIcon,
  downloadIcon, uploadIcon, checkCircleIcon, exclamationTriangleIcon, exclamationCircleIcon, infoCircleIcon, copyIcon,
  resizeIcon, applicationsIcon, networkGlobeIcon, keyIcon, lockIcon, shieldCheckIcon, terminalIcon, timesIcon, vmIcon,
  lineChartIcon);

const routes: Routes = [
  { path: 'global', component: GlobalComponent },
  { path: 'carte', component: CarteComponent },
  { path: 'surveiller', component: SurveillerComponent },
  { path: 'pratiques', component: PratiquesComponent },
  { path: 'ds-carte', component: DsCarteComponent },
  { path: 'datastore', component: DatastoreComponent },
  { path: 'appliance', component: ApplianceComponent },
  { path: 'vm', component: VmComponent },
  { path: 'action/politique', component: PolitiqueComponent },
  { path: 'action/unmap', component: UnmapComponent },
  { path: 'action/reseau', component: ReseauActionComponent },
  { path: 'action/systeme', component: AjoutSystemeComponent },
  { path: 'action/creer', component: CreerComponent },
  { path: 'action/deployer', component: DeployerComponent, data: { cluster: false } },
  { path: 'action/cluster', component: DeployerComponent, data: { cluster: true } },
  { path: 'action/pratiques', component: PratiquesActionComponent },
  { path: 'action/agrandir', component: DatastoreActionComponent, data: { action: 'agrandir' } },
  { path: 'action/snapshot', component: DatastoreActionComponent, data: { action: 'snapshot' } },
  { path: 'action/presenter', component: DatastoreActionComponent, data: { action: 'presenter' } },
  { path: 'action/supprimer', component: DatastoreActionComponent, data: { action: 'supprimer' } },
  { path: 'action/restaurer', component: DatastoreActionComponent, data: { action: 'restaurer' } },
  { path: 'action/operation', component: OperationModaleComponent },
  { path: '**', redirectTo: 'global' },
];

@NgModule({
  declarations: [RacineComponent, TPipe, OctetsPipe, DateVcPipe, OperationComponent, EtatComponent, WizardComponent,
    GlobalComponent, CarteComponent, SurveillerComponent, PratiquesComponent, DsCarteComponent,
    DatastoreComponent, ApplianceComponent, AjoutSystemeComponent, CreerComponent, DeployerComponent,
    PratiquesActionComponent, DatastoreActionComponent, OperationModaleComponent, GraphiqueComponent,
    CapaciteComponent, VmComponent, ReseauComponent, PolitiqueComponent, UnmapComponent, ReseauActionComponent,
    PortsComponent, AproposComponent, QrTotpComponent],
  imports: [BrowserModule, BrowserAnimationsModule, HttpClientModule, FormsModule, ClarityModule,
    RouterModule.forRoot(routes, { useHash: true })],
  bootstrap: [RacineComponent],
})
export class AppModule {}
