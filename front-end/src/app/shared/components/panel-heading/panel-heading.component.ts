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
      <h2 class="app-section-title">{{ heading }}</h2>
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
    h3 {
      margin: 0;
      font-weight: var(--weight-strong);
      line-height: 1.35;
      color: var(--text-muted);
      font-size: var(--type-label);
    }
    .permission-badge {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 3px 8px;
      border-radius: 999px;
      background: rgba(100, 116, 139, .1);
      color: var(--text-muted);
      font-size: var(--type-caption);
      line-height: 1.4;
      font-weight: var(--weight-medium);
      white-space: nowrap;
    }
    mat-icon {
      width: var(--icon-xs);
      height: var(--icon-xs);
      font-size: var(--icon-xs);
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
