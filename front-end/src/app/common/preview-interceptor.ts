import { Injectable } from '@angular/core';
import { GrpcEvent, GrpcMessage, GrpcMetadata, GrpcRequest } from '@ngx-grpc/common';
import { GrpcHandler, GrpcInterceptor } from '@ngx-grpc/core';
import { Observable, throwError } from 'rxjs';

// Use exact paths. Some reads (e.g. GetThread) update production counters.
const publicReads = new Set(['ListPackages', 'SearchPackages', 'ListTags', 'ListBinaries']
  .map(method => '/san11_platform.San11Platform/' + method));

@Injectable()
export class PreviewInterceptor implements GrpcInterceptor {
  intercept<Q extends GrpcMessage, S extends GrpcMessage>(
    request: GrpcRequest<Q, S>, next: GrpcHandler
  ): Observable<GrpcEvent<S>> {
    if (!publicReads.has(request.path)) {
      return throwError(() => new Error('内部测试仅开放资源浏览和本地合集'));
    }
    return next.handle({ ...request, requestMetadata: new GrpcMetadata({ client: 'web' }) });
  }
}
