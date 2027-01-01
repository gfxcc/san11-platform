import { isPreview } from './common/preview';
import { NgModule } from '@angular/core';
import { RouterModule, Routes } from '@angular/router';
import { RegisterComponent } from './account-management/register/register.component';
import { SigninComponent } from './account-management/signin/signin.component';
import { DashboardComponent } from './shared/components/dashboards/dashboard/dashboard.component';
import { ThreadResolverService } from './shared/components/discussion/thread-detail/thread-resolver.service';
import { loadThreadDetail } from './shared/components/discussion/thread-detail/load-thread-detail';

const routes: Routes = [
  // A private static deployment supports catalog routes only. Keep sign-in,
  // uploads and any routes with side effects out of this build's navigation.
  ...(isPreview ? [{
    matcher: segments => {
      const path = segments.map(s => s.path).join('/');
      return !path || /^(packs|search|categories\/[1-4](\/packages\/[1-9]\d*)?)$/.test(path)
        ? null : { consumed: segments };
    },
    redirectTo: '/categories/1',
  } as Routes[number]] : []),
  { path: 'packs', loadComponent: () => import('./packs/packs.component').then(m => m.PacksComponent) },
  { path: '', redirectTo: '/categories/1', pathMatch: 'full' },

  { path: 'search', component: DashboardComponent },

  { path: 'signin', component: SigninComponent },
  { path: 'register', component: RegisterComponent },

  {
    path: 'createNew',
    loadComponent: () => import('./shared/components/create-new/create-new.component').then(m => m.CreateNewComponent),
  },
  { path: 'users', loadChildren: () => import('./user/user.module').then(m => m.UserModule) },
  { path: 'settings', loadChildren: () => import('./settings/settings.module').then(m => m.SettingsModule) },
  {
    path: 'categories/:categoryId/packages/:packageId',
    pathMatch: 'full',
    loadChildren: () => import('./package-management/package.module').then(m => m.PackageModule),
  },
  {
    path: 'categories/:categoryId/packages/:packageId/threads/:threadId',
    loadComponent: loadThreadDetail,
    resolve: { thread: ThreadResolverService },
    children: [
      {
        path: 'comments/:commentId',
        loadComponent: loadThreadDetail,
        resolve: { thread: ThreadResolverService },
        children: [
          {
            path: 'replies/:replyId',
            loadComponent: loadThreadDetail,
            resolve: { thread: ThreadResolverService },
          }
        ],
      },
    ],
  },
  {
    path: 'categories/:categoryId',
    component: DashboardComponent,
  },

  {
    path: 'admin-message-board',
    loadComponent: () => import('./website-management/admin-message-board/admin-message-board.component')
      .then(m => m.AdminMessageBoardComponent),
  },


  // deprecated links
  { path: 'sire-packages', redirectTo: '/categories/1' },
  { path: 'message-board', redirectTo: '/discussion' },
];

@NgModule({
  imports: [RouterModule.forRoot(routes, {
    useHash: isPreview,
    scrollPositionRestoration: 'enabled',
    anchorScrolling: 'enabled',
  })],
  exports: [RouterModule]
})
export class AppRoutingModule { }
