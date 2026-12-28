import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { CKEditorModule } from '@ckeditor/ckeditor5-angular';
import { GalleryModule } from 'ng-gallery';
import { AngularMaterialModule } from '../angular-material.module';
import { TextDialogComponent } from '../common/components/text-dialog/text-dialog.component';
import { TextInputDialogComponent } from '../common/components/text-input-dialog/text-input-dialog.component';
import { SharedModule } from '../shared/shared.module';
import { PackageDetailComponent } from './package-detail/package-detail.component';
import { PackageResolverService } from './package-detail/package-resolver.service';
import { BranchComponent } from './version-management/version-panel/branch/branch.component';
import { VersionPanelComponent } from './version-management/version-panel/version-panel.component';

@NgModule({
  declarations: [
    PackageDetailComponent,
    VersionPanelComponent,
    BranchComponent,
    TextDialogComponent,
    TextInputDialogComponent,
  ],
  imports: [
    CommonModule,
    RouterModule.forChild([{
      path: '',
      component: PackageDetailComponent,
      resolve: { package: PackageResolverService },
    }]),
    AngularMaterialModule,
    FormsModule,
    ReactiveFormsModule,
    GalleryModule,
    CKEditorModule,
    SharedModule,
  ],
})
export class PackageModule { }
