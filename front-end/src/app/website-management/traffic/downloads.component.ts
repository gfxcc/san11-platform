import { CommonModule } from '@angular/common';
import { Component, Input, OnChanges } from '@angular/core';
import { FormsModule } from '@angular/forms';

export interface DownloadDay {
  day: string;
  web: number;
  gateway: number;
  other: number;
  bytes: number;
  external: number;
  estimated: number;
  unknown: number;
  alert: boolean;
}

@Component({
  standalone: true,
  selector: 'app-downloads',
  imports: [CommonModule, FormsModule],
  templateUrl: './downloads.component.html',
  styleUrls: ['./downloads.component.css']
})
export class DownloadsComponent implements OnChanges {
  @Input() rows: DownloadDay[] | null;
  @Input() today: string;
  current?: DownloadDay;
  rate: number | null = 0.12;
  readonly gib = 1024 ** 3;
  total = 0;
  sources: {label: string; count: number}[] = [];

  ngOnChanges(): void {
    this.current = this.rows?.find(row => row.day === this.today);
    this.sources = (['web', 'gateway', 'other'] as const).map((key, i) => ({
      label: ['网站', '公共 Gateway', '其他客户端'][i],
      count: (this.rows || []).reduce((sum, row) => sum + row[key], 0)
    }));
    this.total = this.sources.reduce((sum, item) => sum + item.count, 0);
  }

  get validRate(): boolean {
    return this.rate != null && Number.isFinite(this.rate) && this.rate >= 0 && this.rate <= 100;
  }
}
