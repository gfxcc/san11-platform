import { isPreview } from 'src/app/common/preview';
import { afterNextRender, Component, DestroyRef, ElementRef, EventEmitter, inject, Injector, Input, OnChanges, OnInit, Output } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute } from '@angular/router';
import { EMPTY, expand, reduce, Subscription } from 'rxjs';
import { LazyDialogService } from 'src/app/common/lazy-dialog.service';
import { Binary, ListBinariesRequest, Package } from "../../../../proto/san11-platform.pb";
import { NotificationService } from "../../../common/notification.service";
import { BinaryService } from "../../../service/binary-service";
import { San11PlatformServiceService } from "../../../service/san11-platform-service.service";
import { getCategoryId, getPackageUrl } from "../../../utils/package_util";
import { getAcceptFileType } from "../../../utils/resrouce_util";
import { Branch } from "./branch/branch.component";

@Component({
  providers: [LazyDialogService],
  selector: 'app-version-panel',
  templateUrl: './version-panel.component.html',
  styleUrls: ['./version-panel.component.css']
})
export class VersionPanelComponent implements OnInit, OnChanges {
  @Input() package: Package;
  @Output() downloadEvent = new EventEmitter();

  private readonly route = inject(ActivatedRoute);
  private readonly destroyRef = inject(DestroyRef);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private request?: Subscription;
  private loadedName?: string;
  private scrollPending = false;

  linkedBinary?: Binary;
  linkMissing = false;

  downloadProgressBar = false;
  downloadProgress: number;
  unit: string = "Mbps";
  speed: number = 0;

  branchs: Branch[];
  tabSelectedIndex = 0;

  constructor(
    private san11pkService: San11PlatformServiceService,
    private notificationService: NotificationService,
    private binaryService: BinaryService,
    private dialog: LazyDialogService,
  ) {
  }

  ngOnChanges(): void {
    // Angular can reuse the package detail component for a different package.
    if (this.package?.name && this.loadedName !== this.package.name) this.loadBinaries();
  }

  ngOnInit(): void {
    this.route.queryParamMap.pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() => this.selectVersion());
  }

  loadBinaries(): void {
    this.request?.unsubscribe();
    const parent = this.package.name;
    this.loadedName = parent;
    this.branchs = undefined;
    this.linkMissing = false;
    this.linkedBinary = undefined;
    const page = (pageToken = '') => this.binaryService.listBinaries(new ListBinariesRequest({ parent, pageToken }));
    this.request = page().pipe(
      expand(result => result.nextPageToken ? page(result.nextPageToken) : EMPTY),
      reduce((all, result) => all.concat(result.binaries), [] as Binary[]),
      takeUntilDestroyed(this.destroyRef)
    ).subscribe({
      next: binaries => {
        this.branchs = ConvertToBranchs(binaries, getCategoryId(parent));
        this.selectVersion();
      },
      error: error => this.notificationService.warn(`载入版本列表失败: ${error.statusMessage}`),
    });
  }

  private selectVersion(): void {
    if (!this.branchs) return;
    const ids = this.route.snapshot.queryParamMap.getAll('version');
    const target = ids.length === 1 && /^[1-9]\d*$/.test(ids[0])
      ? `${this.package.name}/binaries/${ids[0]}` : undefined;
    this.linkedBinary = undefined;
    this.tabSelectedIndex = Math.max(0, this.branchs.findIndex(branch => !branch.disabled));
    if (target) {
      for (const [index, branch] of this.branchs.entries()) {
        this.linkedBinary = branch.binaries.find(binary => binary.name === target);
        if (this.linkedBinary) {
          this.tabSelectedIndex = index;
          break;
        }
      }
    }
    this.linkMissing = ids.length > 0 && !this.linkedBinary;
    this.scrollPending = ids.length > 0;
    if (this.scrollPending) {
      afterNextRender(() => requestAnimationFrame(() => this.scrollToLinkedVersion()), { injector: this.injector });
    }
  }

  // Material mounts a different tab asynchronously. Also try once its animation finishes.
  scrollToLinkedVersion(): void {
    if (!this.scrollPending) return;
    const target = this.host.nativeElement.querySelector<HTMLElement>('.linked-version, .missing-version');
    if (!target?.getClientRects().length) return;
    this.scrollPending = false;
    target.scrollIntoView({ block: 'center', inline: 'nearest' });
  }

  // Create a new binary
  onUpdate() {
    const selectedTab = this.branchs[this.tabSelectedIndex];
    let latestVersions = {};
    this.branchs.forEach(branch => {
      latestVersions[branch.name] = branch.binaries.length > 0 ? branch.binaries[0].version : null;
    });
    const categoryId = getCategoryId(this.package.name).toString();
    this.dialog.open(
      () => import('../create-new-version/create-new-version.component').then(m => m.CreateNewVersionComponent),
      {
        disableClose: true,
        panelClass: 'app-responsive-dialog',
        data: {
          latestVersions: latestVersions,
          acceptFileType: getAcceptFileType(categoryId, selectedTab.name),
          parent: getPackageUrl(this.package),
          categoryId: categoryId,
          tag: selectedTab.name,
          tags: this.branchs.map(x => x.name),
        }
      },
      data => {
        if (data != null) this.loadBinaries();
      },
    );
  }

  get hasEditPermission() {
    return this.isAuthor;
  }

  get totalVersionCount(): number {
    return this.branchs?.reduce((total, branch) => total + branch.binaries.length, 0) || 0;
  }

  get availableBranchCount(): number {
    return this.branchs?.filter(branch => !branch.disabled).length || 0;
  }

  get versionHealthText(): string {
    if (this.totalVersionCount === 0) {
      return this.isAuthor ? '还没有可下载版本' : '作者暂未发布可下载版本';
    }

    return `${this.availableBranchCount} 个分支，${this.totalVersionCount} 个版本`;
  }

  get isAuthor() {
    return !isPreview && this.package.authorId === localStorage.getItem('userId');
  }

  updateDownloadProgress(event) {
    this.downloadProgressBar = true;
    this.downloadProgress = event.progress;
    this.speed = event.speed;
    this.unit = event.unit;

    if (event.progress === 100) {
      setTimeout(() => {
        this.downloadProgressBar = false;
      }, 5000);
    }
  }
}

// 
function ConvertToBranchs(binaries: Binary[], categoryId: number) {
  let branchs: Branch[];

  if (categoryId === 1) {
    branchs = [
      {
        name: 'SIRE 2',
        binaries: [],
        disabled: false,
      },
      {
        name: 'SIRE 1',
        binaries: [],
        disabled: false,
      },
    ]
  } else {
    let branchNames = new Set<string>();
    binaries.forEach(binary => {
      branchNames.add(binary.tag);
    });

    if (branchNames.size === 0) {
      branchs = [
        {
          name: '默认',
          binaries: [],
          disabled: false,
        }
      ];
    } else {
      branchs = Array.from(branchNames).map(name => {
        return { name: name, binaries: [], disabled: false };
      });
    }
  }

  // bucket binaries into each branchs  
  branchs.forEach(branch => {
    const selected = binaries.filter((binary: Binary) => binary.tag === branch.name);
    branch.binaries = selected;
    branch.disabled = selected.length === 0;
  });
  return branchs;
}
