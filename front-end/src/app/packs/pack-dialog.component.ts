import { Component, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { AngularMaterialModule } from '../angular-material.module';
import { ModPack, PackItem } from './pack.model';

interface PackData { packs: ModPack[]; editing?: ModPack; item?: PackItem; }
export interface PackChoice { id: string; title: string; description: string; }

@Component({
  standalone: true,
  imports: [AngularMaterialModule, FormsModule],
  template: `
    <form (ngSubmit)="submit()">
      <h2 mat-dialog-title>{{data.item ? '加入合集' : data.editing ? '编辑合集' : '新建合集'}}</h2>
      <mat-dialog-content>
        @if (data.item; as item) {
          <div class="version"><mat-icon>extension</mat-icon>
            <div><strong>{{item.title}}</strong><small>{{item.branch}} · {{item.version}}</small></div>
          </div>
          @if (data.packs.length) {
            <mat-form-field appearance="outline">
              <mat-label>选择合集</mat-label>
              <mat-select name="pack" [(ngModel)]="id">
                @for (p of data.packs; track p.id) {
                  <mat-option [value]="p.id">{{p.title}} · {{p.items.length}} 项</mat-option>
                }
                <mat-option value="">＋ 新建合集</mat-option>
              </mat-select>
            </mat-form-field>
          }
        }
        @if (!id) {
          <mat-form-field appearance="outline">
            <mat-label>合集名称</mat-label>
            <input matInput required name="title" [(ngModel)]="title" maxlength="48" placeholder="例如，原版增强组合">
          </mat-form-field>
          <mat-form-field appearance="outline">
            <mat-label>简介或安装顺序（可选）</mat-label>
            <textarea matInput name="description" [(ngModel)]="description" maxlength="240" rows="3"></textarea>
          </mat-form-field>
        }
        @if (previous; as old) {
          <p>{{same ? '此版本已在合集中。' : '将替换合集中的 ' + old.branch + ' · ' + old.version + '，保留原有顺序。'}}</p>
        } @else {
          <p>保存在当前浏览器。分享链接包含合集内容，请勿填写私人信息。</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>取消</button>
        <button mat-flat-button color="primary" type="submit" [disabled]="same || (!id && !title.trim())">
          {{data.item ? (previous ? '替换版本' : id ? '加入' : '新建并加入') : data.editing ? '保存修改' : '创建合集'}}
        </button>
      </mat-dialog-actions>
    </form>`,
  styles: [`
    mat-form-field { width:100%; display:block }
    mat-dialog-content { padding-top: 8px !important }
    p, small { display:block; margin:0; color:var(--text-muted); font-size:14px; line-height:1.6 }
    .version { display:flex; align-items:center; padding:14px; background:var(--surface-muted,#f4f6fd);
      gap:12px; margin:0 0 20px; border-radius:14px; overflow-wrap:anywhere }
    .version mat-icon { flex:none; color:var(--primary-color,#4056ba) }
    strong { color:var(--text-color); font-size:16px }
    mat-dialog-actions { padding: 10px 24px 22px; gap: 6px }
  `],
})
export class PackDialogComponent {
  readonly data: PackData = inject(MAT_DIALOG_DATA);
  readonly dialog = inject(MatDialogRef<PackDialogComponent, PackChoice>);
  id = this.data.item ? this.data.packs[0]?.id ?? '' : '';
  title = this.data.editing?.title ?? '';
  description = this.data.editing?.description ?? '';
  get previous(): PackItem | undefined {
    return this.data.packs.find(p => p.id === this.id)?.items.find(i => i.packageName === this.data.item?.packageName);
  }
  get same(): boolean { return !!this.previous && this.previous.binaryId === this.data.item?.binaryId; }
  submit(): void {
    if (this.same || (!this.id && !this.title.trim())) return;
    this.dialog.close({ id: this.id, title: this.title.trim(), description: this.description.trim() });
  }
}
