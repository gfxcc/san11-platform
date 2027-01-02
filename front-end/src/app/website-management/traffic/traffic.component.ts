/// <reference lib="es2021.intl" />
import { DownloadDay, DownloadsComponent } from './downloads.component';
import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';

interface Day { day: string; views: number; visitors: number; }
interface TrafficReport {
  downloads?: DownloadDay[] | null;
  today: string;
  days: Day[];
  visitors: number;
  views: number;
  completeViews: number | null;
  totals: Record<'pages' | 'devices' | 'countries', Record<string, number>>;
}

const names: Record<string, string> = {
  desktop: '电脑', mobile: '手机及平板', '/categories/1': 'SIRE 插件',
  '/categories/2': '修改工具', '/categories/3': 'MOD', '/categories/4': 'PK2 插件',
  '/articles': '专栏文章', '/search': '搜索', '/discussion': '讨论区', '/other': '其他页面',
  ZZ: '地区未知',
};

@Component({
  standalone: true,
  imports: [CommonModule, DownloadsComponent],
  selector: 'app-traffic',
  templateUrl: './traffic.component.html',
  styleUrls: ['./traffic.component.css']
})
export class TrafficComponent implements OnInit {
  report?: TrafficReport;
  loading = false;
  error = '';
  today?: Day;
  peak = 1;
  groups: {title: string; rows: {name: string; count: number; percent: number; link?: string}[]}[] = [];

  ngOnInit(): void { void this.load(); }

  async load(): Promise<void> {
    if (this.loading) return;
    this.loading = true;
    this.error = '';
    this.report = undefined;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch('/_traffic/report', {
        headers: {sid: localStorage.getItem('sid') || ''}, signal: controller.signal,
        cache: 'no-store', credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer'
      });
      if (!response.ok) {
        this.error = response.status === 403 ? '需要有效的管理员登录。' : '暂时无法读取统计，请稍后重试。';
        return;
      }
      const data: TrafficReport = await response.json();
      this.today = data.days.find(row => row.day === data.today);
      this.peak = Math.max(1, ...data.days.map(row => row.views));
      const regions = typeof Intl.DisplayNames === 'function' ? new Intl.DisplayNames('zh-CN', {type: 'region'}) : null;
      this.groups = (['devices', 'countries', 'pages'] as const).map((key, index) => ({
        title: ['设备', '国家或地区', '热门页面'][index],
        rows: Object.entries(data.totals[key]).sort((a, b) => b[1] - a[1]).map(([label, count]) => {
          const link = /^\/categories\/[1-4]\/packages\/\d+$/.test(label) ? label : undefined;
          const region = key === 'countries' && /^[A-Z]{2}$/.test(label) ? regions?.of(label) : undefined;
          const name = link ? names[link.split('/packages')[0]] + ' · 资源 #' + link.split('/').pop()
            : names[label] || region || label;
          return {name, count, percent: 100 * count / data.views, link};
        })
      }));
      this.report = data;
    } catch {
      this.error = '暂时无法读取统计，请稍后重试。';
    } finally {
      clearTimeout(timer);
      this.loading = false;
    }
  }
}
