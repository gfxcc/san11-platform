import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { SkeletonModule } from 'primeng/skeleton';
import { SharedModule } from '../shared/shared.module';
import { ArticleCardComponent } from './article/article-card/article-card.component';
import { ArticleListComponent } from './article/article-list/article-list.component';
import { ForumRoutingModule } from './forum-routing.module';
import { GeneralDiscussionComponent } from './general-discussion/general-discussion.component';

@NgModule({
  declarations: [ArticleListComponent, ArticleCardComponent, GeneralDiscussionComponent],
  imports: [
    CommonModule,
    ForumRoutingModule,
    MatIconModule,
    MatButtonModule,
    SharedModule,
    SkeletonModule,
  ],
})
export class ForumModule { }
