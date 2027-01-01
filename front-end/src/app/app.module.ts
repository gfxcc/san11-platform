import { isPreview } from './common/preview';
import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http';
import { NgModule } from '@angular/core';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { BrowserModule } from '@angular/platform-browser';
import { BrowserAnimationsModule } from '@angular/platform-browser/animations';
import { PreviewInterceptor } from './common/preview-interceptor';
import { GRPC_INTERCEPTORS, GrpcCoreModule } from '@ngx-grpc/core';
import { GrpcWebClientModule } from '@ngx-grpc/grpc-web-client';
import { RegisterComponent } from './account-management/register/register.component';
import { SigninComponent } from './account-management/signin/signin.component';
import { BasicInfoComponent } from './account-management/user-detail/basic-info/basic-info.component';
import { AngularMaterialModule } from './angular-material.module';
import { AppRoutingModule } from './app-routing.module';
import { AppComponent } from './app.component';
import { ConfirmDialogComponent } from './common/components/confirm-dialog/confirm-dialog.component';
import { LoadingComponent } from './common/components/loading/loading.component';
import { GlobalConstants } from './common/global-constants';
import { ForumModule } from './forum/forum.module';
import { PersonalModule } from './personal/personal.module';
import { SharedModule } from './shared/shared.module';

@NgModule({
  declarations: [
    AppComponent,
    SigninComponent,
    RegisterComponent,
    LoadingComponent,
    ConfirmDialogComponent,
    BasicInfoComponent,
  ],
  bootstrap: [AppComponent],
  imports: [
    GrpcCoreModule.forRoot(),
    GrpcWebClientModule.forRoot({
      settings: { host: GlobalConstants.san11ServerUrl },
    }),
    BrowserModule,
    BrowserAnimationsModule,
    AppRoutingModule,
    AngularMaterialModule,
    FormsModule,
    ReactiveFormsModule,
    SharedModule,
    ForumModule,
    PersonalModule,
  ],
  providers: [
    provideHttpClient(withInterceptorsFromDi()),
    ...(isPreview ? [{ provide: GRPC_INTERCEPTORS, useClass: PreviewInterceptor, multi: true }] : []),
  ],
})
export class AppModule { }
