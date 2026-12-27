import { ChangeDetectionStrategy, Component, Input } from '@angular/core';

const audienceLabels = {
  author: '作者可见',
  admin: '管理员可见',
  authorOrAdmin: '作者和管理员可见',
} as const;

@Component({
  selector: 'app-panel-heading',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (level === 3) {
      <h3>{{ heading }}</h3>
    } @else {
      <h2>{{ heading }}</h2>
    }
    @if (audience) {
      <span class="permission-badge">
        <mat-icon aria-hidden="true">lock_outline</mat-icon>
        {{ labels[audience] }}
      </span>
    }
  `,
  styles: [`
    :host {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px 8px;
      min-width: 0;
    }
    h2, h3 {
      margin: 0;
      color: var(--primary-strong);
      font-size: 1.05rem;
      font-weight: 850;
      line-height: 1.35;
    }
    h3 {
      color: var(--text-muted);
      font-size: .9rem;
    }
    .permission-badge {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 3px 8px;
      border-radius: 999px;
      background: rgba(100, 116, 139, .1);
      color: #475569;
      font-size: .75rem;
      line-height: 1.4;
      font-weight: 600;
      white-space: nowrap;
    }
    mat-icon {
      width: 14px;
      height: 14px;
      font-size: 14px;
    }
  `],
})
export class PanelHeadingComponent {
  @Input({ required: true }) heading!: string;
  @Input() level: 2 | 3 = 2;
  // Omit for public panels. The containing section controls access.
  @Input() audience?: keyof typeof audienceLabels;
  readonly labels = audienceLabels;
}
