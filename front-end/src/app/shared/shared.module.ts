import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { SkeletonModule } from 'primeng/skeleton';
import { AngularMaterialModule } from '../angular-material.module';
import { RouterModule } from '@angular/router';
import { AutoReviewBadgeComponent } from '../common/components/auto-review-badge/auto-review-badge.component';
import { DashboardComponent } from './components/dashboards/dashboard/dashboard.component';
import { DiscussionComponent } from './components/discussion/discussion.component';
import { ThreadCardComponent } from './components/discussion/thread-card/thread-card.component';
import { FeedbackCardComponent } from './components/feedback-card/feedback-card.component';
import { HeaderComponent } from './components/header/header.component';
import { NotificationCardComponent } from './components/notification-card/notification-card.component';
import { DeleteDialog, PackageCardComponent } from './components/package-card/package-card.component';
import { PanelHeadingComponent } from './components/panel-heading/panel-heading.component';
import { SidebarComponent } from './components/sidebar/sidebar.component';
import { TextInputDialogComponent } from './components/text-input-dialog/text-input-dialog.component';
import { UserCardComponent } from './components/user-card/user-card.component';
import { UserInfoWithSubButtonComponent } from './components/user-info-with-sub-button/user-info-with-sub-button.component';
import { FullUrlPipe } from './pipes/full-url.pipe';

@NgModule({
  declarations: [SidebarComponent,
    HeaderComponent,
    UserCardComponent,
    TextInputDialogComponent,
    DiscussionComponent,
    ThreadCardComponent,
    UserInfoWithSubButtonComponent,
    FullUrlPipe,
    NotificationCardComponent,
    DashboardComponent,
    PackageCardComponent,
    PanelHeadingComponent,
    AutoReviewBadgeComponent,
    DeleteDialog,
    FeedbackCardComponent,
  ],
  imports: [
    CommonModule,
    RouterModule,
    ReactiveFormsModule,
    AngularMaterialModule,
    FormsModule,
    SkeletonModule,
  ],
  exports: [
    SidebarComponent,
    HeaderComponent,
    DiscussionComponent,
    UserInfoWithSubButtonComponent,
    DashboardComponent,
    PackageCardComponent,
    PanelHeadingComponent,
    AutoReviewBadgeComponent,
    UserCardComponent,
    DeleteDialog,
    FeedbackCardComponent,
    // Pipes
    FullUrlPipe,
  ],
})
export class SharedModule { }
