import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { AngularMaterialModule } from '../angular-material.module';
import { GlobalConstants } from '../common/global-constants';
import { SharedModule } from '../shared/shared.module';
import { getCategoryId } from '../utils/package_util';
import { ModPack, PackItem, PackService } from './pack.service';

@Component({
  selector: 'app-packs',
  standalone: true,
  imports: [AngularMaterialModule, RouterLink, SharedModule],
  templateUrl: './packs.component.html',
  styleUrls: ['./packs.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PacksComponent {
  readonly service = inject(PackService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly fragment = toSignal(this.route.fragment, { initialValue: this.route.snapshot.fragment });
  private readonly query = toSignal(this.route.queryParamMap, { initialValue: this.route.snapshot.queryParamMap });

  // A broken share must never fall back to displaying or editing a local pack.
  readonly shared = computed(() => this.fragment() !== null);
  readonly showPicker = computed(() => !this.shared() && this.service.packs().length > 1);
  readonly selected = computed(() => {
    const fragment = this.fragment();
    if (fragment !== null) {
      return fragment.startsWith('pack=') ? this.service.decode(fragment.slice(5)) : null;
    }
    const packs = this.service.packs();
    return packs.find(pack => pack.id === this.query().get('id')) ?? packs[0];
  });

  category(item: PackItem): string {
    const id = String(getCategoryId(item.packageName));
    return GlobalConstants.categories.find(category => category.value === id)?.text;
  }

  select(id: string | null): void {
    if (id) void this.router.navigate(['/packs'], { queryParams: { id } });
  }

  async create(): Promise<void> {
    this.select(await this.service.create());
  }

  save(pack: ModPack): void {
    this.select(this.service.save(pack));
  }
}
