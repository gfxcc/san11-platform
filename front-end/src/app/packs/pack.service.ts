import { isPreview } from '../common/preview';
import { DestroyRef, Injectable, inject, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { Binary, Package } from 'src/proto/san11-platform.pb';
import { InteractionService } from '../common/interaction.service';
import { NotificationService } from '../common/notification.service';
import { version2str } from '../utils/binary_util';
import { copyShareLink } from '../utils/version-link';
import { PackChoice, PackDialogComponent } from './pack-dialog.component';
import { MAX_ITEMS, ModPack, PackItem, decodePack, encodePack, validPack } from './pack.model';

export { ModPack, PackItem } from './pack.model';
const KEY = 'san11.mod-packs.v1';

@Injectable({providedIn: 'root'})
export class PackService {
  private readonly dialog = inject(MatDialog);
  private readonly interactions = inject(InteractionService);
  private readonly notices = inject(NotificationService);
  private readonly snack = inject(MatSnackBar);
  private readonly router = inject(Router);
  private readonly state = signal<ModPack[]>(this.load() ?? []);
  readonly packs = this.state.asReadonly();
  readonly decode = decodePack;

  constructor() {
    const update = (e: StorageEvent) => {
      if (e.key === KEY || e.key === null) this.state.set(this.load() ?? []);
    };
    window.addEventListener('storage', update);
    inject(DestroyRef).onDestroy(() => window.removeEventListener('storage', update));
  }

  private load(): ModPack[] | null {
    try {
      const stored = JSON.parse(localStorage.getItem(KEY) ?? '[]');
      if (Array.isArray(stored) && stored.every(p => validPack(p) && typeof p.id === 'string' && p.id)) return stored;
    } catch { /* Storage may be disabled, full, or unreadable. */ }
    return null;
  }

  private commit(next: ModPack[]): boolean {
    if (!next.every(validPack)) {
      this.notices.warn('合集内容超出限制，请检查名称、简介和版本。');
      return false;
    }
    const current = this.load();
    if (!current) {
      this.notices.warn('无法读取浏览器中的合集，为保护原数据，已取消保存。');
      return false;
    }
    if (JSON.stringify(current) !== JSON.stringify(this.state())) {
      this.state.set(current);
      this.notices.warn('其他标签页修改了合集，请检查后重试。');
      return false;
    }
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      this.notices.warn('保存失败，请检查浏览器的存储权限和可用空间。');
      return false;
    }
    this.state.set(next);
    return true;
  }

  private update(pack: ModPack, fields: Partial<ModPack>): boolean {
    if (!this.state().includes(pack)) {
      this.notices.warn('合集已变更，请重新操作。');
      return false;
    }
    return this.commit(this.state().map(p => p === pack ? {...p, ...fields} : p));
  }

  private ask(item?: PackItem, editing?: ModPack): Promise<PackChoice | undefined> {
    return firstValueFrom(this.dialog.open<PackDialogComponent, unknown, PackChoice>(PackDialogComponent, {
      data: { packs: this.state(), item, editing }, width: '430px', maxWidth: 'calc(100vw - 28px)',
      autoFocus: 'first-tabbable', restoreFocus: true,
    }).afterClosed());
  }

  private insert(pack: Omit<ModPack,'id'>): string | null {
    const id = crypto.randomUUID();
    return this.commit([{...pack, id}, ...this.state()]) ? id : null;
  }

  async create(): Promise<string | null> {
    const choice = await this.ask();
    return choice ? this.insert({title: choice.title, description: choice.description, items: []}) : null;
  }

  async edit(pack: ModPack): Promise<void> {
    const choice = await this.ask(undefined, pack);
    if (choice) this.update(pack, {title: choice.title, description: choice.description});
  }

  async add(resource: Package, binary: Binary): Promise<void> {
    const item: PackItem = {
      packageName: resource.name, title: resource.packageName,
      branch: binary.tag || '默认', binaryId: binary.name.split('/').pop(),
      version: version2str(binary.version),
    };
    if (binary.name !== resource.name + '/binaries/' + item.binaryId) {
      this.notices.warn('资源和版本信息不匹配。');
      return;
    }
    const before = this.state();
    const selection = await this.ask(item);
    if (!selection) return;
    const {id, title, description} = selection;
    if (before !== this.state()) {
      this.notices.warn('合集已变更，请重新选择。');
      return;
    }
    let target = id;
    if (!id) {
      target = this.insert({title, description, items: [item]});
      if (!target) return;
    } else {
      const pack = before.find(p => p.id === id);
      if (!pack) return;
      const items = [...pack.items];
      const index = items.findIndex(i => i.packageName === item.packageName);
      if (index >= 0) items[index] = item;
      else if (items.length < MAX_ITEMS) items.push(item);
      else return this.notices.warn('每个合集最多可添加 ' + MAX_ITEMS + ' 项资源。');
      if (!this.update(pack, {items})) return;
    }
    this.snack.open('已加入合集', '查看合集', {duration: 4500}).onAction().subscribe(() =>
      this.router.navigate(['/packs'], {queryParams: {id: target}}));
  }

  move(pack: ModPack, item: PackItem, offset: number): void {
    const items = [...pack.items];
    const i = items.indexOf(item);
    if (i < 0 || !items[i + offset]) return;
    items.splice(i, 1);
    items.splice(i + offset, 0, item);
    this.update(pack, {items});
  }

  remove(pack: ModPack, item: PackItem): void {
    this.interactions.confirm({title:'移出合集', message:'将「' + item.title + '」移出当前合集？', confirmText:'移出'})
      .subscribe(ok => { if (ok) this.update(pack, {items: pack.items.filter(i => i !== item)}); });
  }

  delete(pack: ModPack): void {
    this.interactions.confirm({title:'删除合集', danger:true, confirmText:'删除',
      message:'删除本地的「' + pack.title + '」？已分享的链接仍可使用。'})
      .subscribe(ok => { if (ok) this.commit(this.state().filter(p => p !== pack)); });
  }

  async share(pack: ModPack): Promise<void> {
    const token = encodePack(pack);
    if (!token) return this.notices.warn('无法生成分享链接，请减少合集内容再试。');
    const url = new URL((isPreview ? '/#' : '') + '/packs#pack=' + token, location.origin).href;
    if (await copyShareLink(url)) this.notices.success('已复制合集链接。修改后请重新分享。');
  }

  save(pack: ModPack): string | null {
    const same = this.state().find(p => p.title === pack.title && p.description === pack.description
      && JSON.stringify(p.items) === JSON.stringify(pack.items));
    if (same) {
      this.notices.success('已在我的合集中。');
      return same.id;
    }
    const id = this.insert({title: pack.title, description: pack.description, items: pack.items});
    if (id) this.notices.success('已保存到当前浏览器。');
    return id;
  }
}
