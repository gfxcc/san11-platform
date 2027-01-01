import { inject, Injectable } from '@angular/core';
import { ActivatedRouteSnapshot, Resolve, Router } from '@angular/router';
import { catchError, EMPTY, expand, first, mergeMap, Observable } from 'rxjs';
import { GetPackageRequest, ListPackagesRequest, Package, ResourceState } from '../../../proto/san11-platform.pb';
import { NotificationService } from '../../common/notification.service';
import { isPreview } from '../../common/preview';
import { San11PlatformServiceService } from '../../service/san11-platform-service.service';

@Injectable({ providedIn: 'root' })
export class PackageResolverService implements Resolve<Package> {
  private readonly service = inject(San11PlatformServiceService);
  private readonly router = inject(Router);
  private readonly notices = inject(NotificationService);

  resolve(route: ActivatedRouteSnapshot): Observable<Package> {
    const parent = `categories/${route.params['categoryId']}`;
    const name = `${parent}/packages/${route.params['packageId']}`;
    // A pasted URL must not turn an unpublished ID into a preview. Only
    // resolve resources found in the public catalog, even on direct entry.
    const list = (pageToken = '') => this.service.listPackages(new ListPackagesRequest({parent, pageToken}));
    const resource = isPreview
      ? list().pipe(
          expand(page => page.nextPageToken ? list(page.nextPageToken) : EMPTY),
          mergeMap(page => page.packages),
          first(item => item.name === name && item.state === ResourceState.NORMAL),
        )
      : this.service.getPackage(new GetPackageRequest({name}));
    return resource.pipe(catchError(() => {
      this.notices.warn('资源暂不可用，请检查链接或稍后重试。');
      if (!this.router.navigated) void this.router.navigateByUrl('/' + parent, {replaceUrl: true});
      return EMPTY;
    }));
  }
}
