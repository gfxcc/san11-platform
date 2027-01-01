import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { ActivatedRoute, convertToParamMap } from '@angular/router';
import { BehaviorSubject, of } from 'rxjs';
import { InteractionService } from 'src/app/common/interaction.service';
import { LazyDialogService } from 'src/app/common/lazy-dialog.service';
import { NotificationService } from 'src/app/common/notification.service';
import { PackService } from 'src/app/packs/pack.service';
import { BinaryService } from 'src/app/service/binary-service';
import { DownloadService } from 'src/app/service/download.service';
import { San11PlatformServiceService } from 'src/app/service/san11-platform-service.service';
import { versionLink } from 'src/app/utils/version-link';
import { Binary, Package } from 'src/proto/san11-platform.pb';
import { BranchComponent } from './branch/branch.component';
import { VersionPanelComponent } from './version-panel.component';

describe('version sharing', () => {
  const name = 'categories/1/packages/12';
  const binaries = Array.from({ length: 9 }, (_, i) => new Binary({
    name: name + '/binaries/' + (i + 1),
    tag: i < 2 ? 'SIRE 2' : 'SIRE 1',
  }));
  const downloadBinary = jasmine.createSpy('downloadBinary');
  let query: BehaviorSubject<ReturnType<typeof convertToParamMap>>;

  beforeEach(() => {
    query = new BehaviorSubject(convertToParamMap({ version: '9' }));
    downloadBinary.calls.reset();
    TestBed.configureTestingModule({
      declarations: [VersionPanelComponent, BranchComponent],
      providers: [
        { provide: ActivatedRoute, useValue: {
          queryParamMap: query, get snapshot() { return { queryParamMap: query.value }; }
        } },
        { provide: BinaryService, useValue: {
          listBinaries: ({ pageToken }) => of(pageToken
            ? { binaries: binaries.slice(3) }
            : { binaries: binaries.slice(0, 3), nextPageToken: 'next' }),
        } },
        { provide: San11PlatformServiceService, useValue: { downloadBinary } },
        ...[NotificationService, PackService, DownloadService, InteractionService, MatDialog]
          .map(provide => ({ provide, useValue: {} })),
      ],
    }).overrideComponent(VersionPanelComponent, {
      set: { template: '', providers: [{ provide: LazyDialogService, useValue: {} }] },
    }).overrideComponent(BranchComponent, { set: { template: '' } });
  });

  function mountPanel() {
    const fixture = TestBed.createComponent(VersionPanelComponent);
    fixture.componentRef.setInput('package', new Package({ name }));
    fixture.detectChanges();
    return fixture.componentInstance;
  }

  it('links only to the package and binary on the current origin', () => {
    expect(versionLink(name, binaries[8].name)).toBe(window.location.origin + '/' + name + '?version=9');
    expect(() => versionLink('categories/1/packages/13', binaries[8].name)).toThrow();
    expect(() => versionLink(name, binaries[8].name + '?sid=example')).toThrow();
  });

  it('selects the exact branch and history page, including older server pages', () => {
    const panel = mountPanel();
    expect(panel.tabSelectedIndex).toBe(1);
    expect(panel.linkedBinary).toBe(binaries[8]);
    const fixture = TestBed.createComponent(BranchComponent);
    fixture.componentRef.setInput('branch', panel.branchs[1]);
    fixture.componentRef.setInput('linkedBinary', panel.linkedBinary);
    fixture.detectChanges();
    expect(fixture.componentInstance.pageIndex).toBe(1);
    expect(fixture.componentInstance.visibleBinaries).toEqual([binaries[8]]);
    query.next(convertToParamMap({ version: '1' }));
    expect(panel.tabSelectedIndex).toBe(0);
    expect(panel.linkedBinary).toBe(binaries[0]);
    expect(downloadBinary).not.toHaveBeenCalled();
  });

  it('distinguishes missing, malformed and ambiguous IDs from ordinary package visits', () => {
    const panel = mountPanel();
    for (const version of ['10', '', '1foo', ['1', '2']]) {
      query.next(convertToParamMap({ version }));
      expect(panel.linkMissing).toBeTrue();
      expect(panel.linkedBinary).toBeUndefined();
    }
    query.next(convertToParamMap({}));
    expect(panel.linkMissing).toBeFalse();
    expect(panel.linkedBinary).toBeUndefined();
    expect(downloadBinary).not.toHaveBeenCalled();
  });
});
