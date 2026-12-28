import { CommonModule } from '@angular/common';
import { NgModule } from '@angular/core';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { CKEditorModule } from '@ckeditor/ckeditor5-angular';
import { SkeletonModule } from 'primeng/skeleton';
import { AngularMaterialModule } from '../angular-material.module';
import { CommentBoardComponent } from './components/comment-board/comment-board.component';
import { CommentCardComponent } from './components/comment-card/comment-card.component';
import { ReplyCardComponent } from './components/comment-card/reply-card/reply-card.component';
import { MessageBoardComponent } from './components/dashboards/message-board/message-board.component';
import { SharedModule } from './shared.module';

// Only article and thread detail pages need a comment editor.
@NgModule({
  declarations: [CommentBoardComponent, CommentCardComponent, ReplyCardComponent, MessageBoardComponent],
  imports: [
    CommonModule,
    RouterModule,
    AngularMaterialModule,
    FormsModule,
    ReactiveFormsModule,
    CKEditorModule,
    SharedModule,
    SkeletonModule,
  ],
  exports: [CommentBoardComponent],
})
export class CommentsModule { }
