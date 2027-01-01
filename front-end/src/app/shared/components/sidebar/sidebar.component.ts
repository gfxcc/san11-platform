import { isPreview } from 'src/app/common/preview';
import { Component, OnInit, ViewChild } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { NavigationEnd, Router } from '@angular/router';
import { catchError, filter, forkJoin, map, of } from 'rxjs';
import { onMobile } from 'src/app/utils/layout_util';
import { environment } from 'src/environments/environment';
import { CreateThreadRequest, ListPackagesRequest, ResourceState, Thread } from '../../../../proto/san11-platform.pb';
import { GlobalConstants } from '../../../common/global-constants';
import { NotificationService } from '../../../common/notification.service';
import { ComponentMessage, EventEmiterService } from '../../../service/event-emiter.service';
import { San11PlatformServiceService } from '../../../service/san11-platform-service.service';
import { isAdmin, loadUser, signedIn } from '../../../utils/user_util';
import { TextInputDialogComponent } from '../text-input-dialog/text-input-dialog.component';
import { SidenavService } from './sidenav.service';

@Component({
  selector: 'app-sidebar',
  templateUrl: './sidebar.component.html',
  styleUrls: ['./sidebar.component.css']
})
export class SidebarComponent implements OnInit {
  readonly preview = isPreview;
  @ViewChild('categoryNav') categoryNav;

  categories = GlobalConstants.categories;

  personalModules = [
    { value: '25', text: 'MOD 合集', link: ['/packs'], icon: 'playlist_add_check' },
    // { value: '21', text: '主页', link: ['/home'], icon: 'home' },
    // { value: '22', text: '订阅', link: ['/subscriptions'], icon: 'subscriptions' },
    { value: '23', text: '收藏', link: ['/collections'], icon: 'collections_bookmark' },
    { value: '24', text: '我的足迹', link: ['/history'], icon: 'history' },
  ].filter(item => !isPreview || item.value === '25');

  webModules = isPreview ? [] : [
    { value: '11', text: '讨论区', link: ['/discussion'], icon: 'forum' },
    { value: '12', text: '专栏文章', link: ['/articles'], icon: 'sticky_note_2' },
  ]

  adminModules = [
    {
      value: '1', text: '管理员', link: ['/admin-message-board'], icon: 'admin_panel_settings',
    }
  ]

  selectedCategory = undefined;
  pendingReviewCount = 0;
  showDevEnvironmentBadge = isPreview || !environment.production;
  devEnvironmentLabel = isPreview ? '内部测试 · 正式资源只读' : `DEV · ${environment.domain}`;
  private categoryRouteActive = false;

  constructor(
    private notificationService: NotificationService,
    private san11pkService: San11PlatformServiceService,
    private dialog: MatDialog,
    private router: Router,
    private _eventEmiter: EventEmiterService,
    private sidenavService: SidenavService,
  ) {
    const userId = loadUser().userId;
  }

  liveVersion = '';

  ngOnInit(): void {
    if (isPreview) {
      fetch('/review.json', { cache: 'no-store', credentials: 'same-origin' })
        .then(response => response.json())
        .then(info => {
          if (/^[a-f0-9]{40}$/.test(info.sha)) this.devEnvironmentLabel = '只读内测 · ' + info.sha.slice(0, 8);
        })
        .catch(() => {});
    } else if (location.origin === 'https://san11pk.org') {
      fetch('/version.json', { cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer' })
        .then(response => response.json())
        .then(info => {
          if (/^[a-f0-9]{40}$/.test(info.sha)) this.liveVersion = info.sha.slice(0, 8);
        })
        .catch(() => {}); // Version details are optional during a rollout.
    }
    this.syncSelectionFromUrl();
    this.subscribeToGlobalMessages();

    if (this.isAdmin()) {
      this.loadPendingReviewCount();
    }

    this.router.events
      .pipe(filter(event => event instanceof NavigationEnd))
      .subscribe(() => {
        this.syncSelectionFromUrl();

        if (!this.categoryRouteActive) {
          if (this.isAdmin()) {
            this.loadPendingReviewCount();
          }
          return;
        }

        if (this.isAdmin()) {
          this.loadPendingReviewCount();
        }
      });
  }

  loadPendingReviewCount(): void {
    forkJoin(GlobalConstants.categories.map(category =>
      this.san11pkService.listPackages(new ListPackagesRequest({
        parent: `categories/${category.value}`,
      })).pipe(
        map(response => response.packages.filter(item => item.state === ResourceState.UNDER_REVIEW).length),
        catchError(() => of(0)),
      )
    )).subscribe(counts => {
      this.pendingReviewCount = counts.reduce((total, count) => total + count, 0);
    });
  }

  onClickSidenav(item) {
    if (onMobile()) {
      this.sidenavService.close();
    }
    this.router.navigate(item.link);
  }

  onCategoryLabelClick(category) {
    this.selectedCategory = category.value;
    this.categoryRouteActive = category.link?.[0] === '/categories';

    if (onMobile()) {
      this.sidenavService.close();
    }
    this.router.navigate(category.link);

  }

  onClickCreateTool() {
    if (!signedIn()) {
      this.notificationService.warn('上传工具需要登录');
    } else {
      this.navigateToCreate();
      this.categoryNav.deselectAll();
    }
  }

  navigateToCreate() {
    const parent = this.router.url.substr(1);
    const patterns = parent.split('/');
    console.log(patterns);
    switch (patterns[0]) {
      case 'discussion':
        this.triggerCreateThreadWorkflow(parent);
        // this.router.navigate(['discussion', 'create'], { queryParams: { parent: parent } });
        break;
      case 'articles':
        this.router.navigate(['createNew'], { queryParams: { selected: '11' } });
        break;
      default:
        this.router.navigate(['createNew'], { queryParams: { selected: patterns[patterns.length - 1] } });
    }
  }

  triggerCreateThreadWorkflow(parent: string) {
    this.dialog.open(TextInputDialogComponent, {
      data: {
        title: '新帖子',
        inputTitle: '标题',
        preSetText: ''
      }
    }).afterClosed().subscribe(
      data => {
        if (data) {
          const subject = data.data;
          this.createThread(parent, subject);
        }
      }
    );
  }

  createThread(parent: string, subject: string) {
    this.san11pkService.createThread(new CreateThreadRequest({
      parent: parent,
      thread: new Thread({
        subject: subject,
      })
    })).subscribe(
      (resp: Thread) => {
        this.router.navigate([resp.name])
      },
      error => {
        this.notificationService.warn(`创建失败: ${error.statusMessage}.`)
      }
    );
  }

  // To receive global messages
  private subscribeToGlobalMessages(): void {
    this._eventEmiter.dataStr.subscribe((data: ComponentMessage) => {

      if (data.categoryId != undefined) {
        setTimeout(() => {
          if (this.selectedCategory === data.categoryId) {
            return;
          }
          this.selectedCategory = data.categoryId;
        });
      }

      if (data.refreshPendingReviewCount && this.isAdmin()) {
        this.loadPendingReviewCount();
      }
    });
  }

  // utilities wrapper
  isAdmin() {
    return isAdmin()
  }

  isAdminModuleActive(adminModule): boolean {
    return this.router.url.split('?')[0] === adminModule.link[0];
  }

  private syncSelectionFromUrl() {
    const url = this.router.url.split(/[?#]/)[0];
    const categoryMatch = url.match(/^\/categories\/([^/]+)/);

    if (categoryMatch) {
      this.selectedCategory = decodeURIComponent(categoryMatch[1]);
      this.categoryRouteActive = true;
      return;
    }

    const activeWebModule = [...this.webModules, ...this.personalModules].find(module => module.link[0] === url);
    if (activeWebModule) {
      this.selectedCategory = activeWebModule.value;
      this.categoryRouteActive = false;
      return;
    }

    this.selectedCategory = undefined;
    this.categoryRouteActive = false;
  }
}
