import { DestroyRef, Injectable, Type, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatDialog, MatDialogConfig } from '@angular/material/dialog';
import { EMPTY, catchError, defer, finalize, switchMap } from 'rxjs';
import { ProgressService } from '../progress.service';
import { NotificationService } from './notification.service';

// Provide on the button's host component so a late import can't open after navigating away.
@Injectable()
export class LazyDialogService {
  private readonly destroyRef = inject(DestroyRef);
  private readonly dialog = inject(MatDialog);
  private readonly progress = inject(ProgressService);
  private readonly notifications = inject(NotificationService);
  private loading = false;

  open<T, D>(load: () => Promise<Type<T>>, config: MatDialogConfig<D>, onClose?: (result: unknown) => void) {
    if (this.loading) return;

    this.loading = true;
    this.progress.loading();
    defer(load).pipe(
      finalize(() => {
        this.loading = false;
        this.progress.complete();
      }),
      catchError(() => {
        this.notifications.warn('加载编辑器失败，请刷新页面后重试。');
        return EMPTY;
      }),
      switchMap(component => this.dialog.open(component, config).afterClosed()),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe(onClose);
  }
}
