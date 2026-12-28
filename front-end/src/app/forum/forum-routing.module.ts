import { NgModule } from '@angular/core';
import { RouterModule, Routes } from '@angular/router';
import { loadThreadDetail } from '../shared/components/discussion/thread-detail/load-thread-detail';
import { ThreadResolverService } from '../shared/components/discussion/thread-detail/thread-resolver.service';
import { ArticleResolverService } from './article/article-detail/article-resolver.service';
import { ArticleListComponent } from './article/article-list/article-list.component';
import { GeneralDiscussionComponent } from './general-discussion/general-discussion.component';

const routes: Routes = [
  {
    path: 'discussion',
    component: GeneralDiscussionComponent,
  },
  {
    path: 'discussion/create',
    loadComponent: () => import('../shared/components/discussion/create-thread/create-thread.component')
      .then(m => m.CreateThreadComponent),
  },
  {
    path: 'discussion/threads/:threadId',
    loadComponent: loadThreadDetail,
    resolve: { thread: ThreadResolverService },
  },
  {
    path: 'discussion/threads/:threadId/comments/:commentId',
    loadComponent: loadThreadDetail,
    resolve: { thread: ThreadResolverService },
  },
  {
    path: 'discussion/threads/:threadId/comments/:commentId/replies/:replyId',
    loadComponent: loadThreadDetail,
    resolve: { thread: ThreadResolverService },
  },
  {
    path: 'articles',
    component: ArticleListComponent,
  },
  {
    path: 'articles/:articleId',
    loadComponent: () => import('./article/article-detail/article-detail.component').then(m => m.ArticleDetailComponent),
    resolve: { article: ArticleResolverService },
  }
];

@NgModule({
  imports: [RouterModule.forChild(routes)],
  exports: [RouterModule]
})
export class ForumRoutingModule { }
