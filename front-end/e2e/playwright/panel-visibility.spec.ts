import { expect, Page, test } from '@playwright/test';
import { Timestamp } from '@ngx-grpc/well-known-types';
import { Article, ListBinariesResponse, Package, ResourceState, User } from '../../src/proto/san11-platform.pb';

// gRPC-Web text encodes a length-prefixed protobuf and an end-of-stream trailer.
function grpcResponse(bytes: Uint8Array) {
  const frame = (type: number, payload: Uint8Array) => {
    const header = Buffer.alloc(5);
    header[0] = type;
    header.writeUInt32BE(payload.length, 1);
    return Buffer.concat([header, payload]);
  };
  return Buffer.concat([
    frame(0, bytes),
    frame(0x80, Buffer.from('grpc-status: 0\r\n')),
  ]).toString('base64');
}

async function mockResources(page: Page, pending: boolean, versions?: ListBinariesResponse) {
  const authorId = '71';
  const replies: Record<string, Uint8Array> = {
    GetPackage: new Package({
      name: 'categories/1/packages/9', packageName: '示例资源', authorId,
      state: pending ? ResourceState.UNDER_REVIEW : ResourceState.NORMAL,
    }).serializeBinary(),
    GetArticle: new Article({
      name: 'articles/9', subject: '示例文章', authorId, state: ResourceState.NORMAL,
      updateTime: Timestamp.fromDate(new Date()),
    }).serializeBinary(),
    GetUser: new User({ name: 'users/71', userId: authorId, username: '作者' }).serializeBinary(),
    ListBinaries: versions?.serializeBinary() ?? new Uint8Array(),
  };

  await page.route('**/san11_platform.San11Platform/*', route => {
    const method = route.request().url().split('/').pop()!;
    return route.fulfill({
      contentType: 'application/grpc-web-text+proto',
      headers: { 'access-control-allow-origin': '*' },
      // The other calls populate unrelated lists, e.g. tags and comments.
      body: grpcResponse(replies[method] ?? new Uint8Array()),
    });
  });
}

for (const width of [320, 393, 641, 1340]) {
  test(`package panels align at ${width}px and a long changelog scrolls inside its dialog`, async ({ page }) => {
    await page.setViewportSize({ width, height: 700 });
    await mockResources(page, false, new ListBinariesResponse({
      binaries: [{
        name: 'categories/1/packages/9/binaries/1', tag: 'SIRE 2',
        version: { major: '1', minor: '0', patch: '0' }, size: '8.16 MB', downloadCount: '2642',
        description: '<p>更新说明</p>'.repeat(50),
      }],
    }));
    await page.goto('/categories/1/packages/9', { waitUntil: 'domcontentloaded' });
    const summary = page.locator('.version-summary-pill');
    await expect(summary).toBeVisible();
    await expect(page.locator('#discussion .app-list-header')).toBeVisible();
    // Production builds load the full stylesheet asynchronously.
    await expect(page.locator('#versions .app-section-header')).toHaveCSS('min-height', '58px');
    await page.evaluate(() => document.fonts.ready);
    // The drawer transition can still change the column width after fonts load.
    await expect(async () => {
      const spacing = await summary.evaluate(pill => {
        const rect = (selector: string) => document.querySelector(selector)!.getBoundingClientRect();
        const badge = pill.getBoundingClientRect();
        const header = rect('#versions .app-section-header');
        const panel = rect('#versions');
        const intro = rect('.meta-content');
        const discussion = rect('#discussion .app-list-panel');
        const sections = ['.meta-content', '#versions', '#discussion'];
        return {
          top: badge.top - header.top, bottom: header.bottom - badge.bottom,
          before: panel.top - intro.bottom, after: discussion.top - panel.bottom,
          heights: sections.map(s => rect(s + ' :is(.app-section-header, .app-list-header)').height),
          titles: sections.map(s => rect(s + ' .app-section-title').left),
          insets: rect('.recommended-version-copy').left - header.left,
        };
      });
      expect(Math.min(spacing.top, spacing.bottom)).toBeGreaterThanOrEqual(10);
      expect(Math.abs(spacing.top - spacing.bottom)).toBeLessThanOrEqual(2);
      expect(spacing.before).toBeGreaterThanOrEqual(10);
      expect(Math.abs(spacing.before - spacing.after)).toBeLessThanOrEqual(1);
      expect(spacing.heights).toEqual([58, 58, 58]);
      expect(Math.max(...spacing.titles) - Math.min(...spacing.titles)).toBeLessThanOrEqual(1);
      expect(spacing.insets).toBeGreaterThanOrEqual(14);
    }).toPass({ timeout: 5_000 });

    await page.getByRole('button', { name: '更新日志', exact: true }).first().click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('heading', { name: '更新日志' })).toBeVisible();
    const body = dialog.locator('.ui-dialog-body');
    await expect(body.locator('.ck-editor__editable')).toContainText('更新说明');
    await expect.poll(() => body.evaluate(el => el.scrollHeight > el.clientHeight)).toBe(true);
    const confirm = dialog.getByRole('button', { name: '确认' });
    await expect(confirm).toBeInViewport({ ratio: 1 });
    await confirm.click();
    await expect(dialog).toHaveCount(0);
  });
}

test('the open drawer follows its rendered width when styles arrive late', async ({ page }) => {
  await page.setViewportSize({ width: 641, height: 820 });
  await mockResources(page, false);
  await page.goto('/categories/1/packages/9', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#versions')).toBeVisible();
  const drawer = page.locator('mat-sidenav');
  const content = page.locator('mat-sidenav-content');
  await expect(drawer).toHaveCSS('width', '280px');
  // Reproduce a changed drawer measurement without sending a window resize.
  const style = await page.addStyleTag({ content: 'mat-sidenav { width: 220px !important; }' });
  await expect(content).toHaveCSS('margin-left', '220px');
  await style.evaluate(element => (element as HTMLStyleElement).remove());
  await expect(content).toHaveCSS('margin-left', '280px');
  expect(await page.locator('.detail-main').evaluate(el => el.clientWidth)).toBeGreaterThan(300);
});

const roles = [
  { role: 'guest', owner: false, admin: false, pending: false },
  { role: 'reader', owner: false, admin: false, pending: false },
  { role: 'author', owner: true, admin: false, pending: true },
  { role: 'admin', owner: false, admin: true, pending: true },
  { role: 'admin who owns the resource', owner: true, admin: true, pending: false },
];

for (const { role, owner, admin, pending } of roles) {
  test(`detail panels identify their audience for ${role}`, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 720 });
    if (role !== 'guest') {
      await page.addInitScript(({ owner, admin }) => {
        localStorage.setItem('userId', owner ? '71' : '72');
        localStorage.setItem('userType', admin ? 'ADMIN' : 'REGULAR');
        localStorage.setItem('username', '测试用户');
      }, { owner, admin });
    }
    await mockResources(page, pending);

    type Panel = [selector: string, title: string, audience: string | false];
    async function checkPanels(panels: Panel[]) {
      for (const [selector, title, audience] of panels) {
        const panel = page.locator(selector);
        if (!audience) {
          await expect(panel).toHaveCount(0);
          continue;
        }
        const heading = page.getByRole('heading', { name: title, exact: true });
        const badge = panel.locator('app-panel-heading', { has: heading }).locator('.permission-badge');
        await expect(badge).toBeVisible();
        await expect(badge).toMatchAriaSnapshot(`- text: ${audience}`);
        expect(await badge.evaluate(el => el.getBoundingClientRect().right)).toBeLessThanOrEqual(320);
      }
      await expect(page.locator('.permission-badge')).toHaveCount(panels.filter(([, , audience]) => audience).length);
    }

    await page.goto('/categories/1/packages/9', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('.resource-summary')).toBeVisible();
    await checkPanels([
      ['.resource-status-card', '内部状态', (owner || admin) && '作者和管理员可见'],
      ['.author-workspace', '作者工具', owner && '作者可见'],
      ['.admin-management', '状态管理', admin && '管理员可见'],
      ['.screenshot-manager', '截图管理', owner && '作者可见'],
      ['.maintenance-card', '资源健康度', owner && '作者可见'],
      ['.auto-review-widget', '自动审批', admin && pending && '管理员可见'],
    ]);

    await page.goto('/articles/9', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('.article-summary')).toBeVisible();
    await checkPanels([
      ['.article-status-card', '内部状态', (owner || admin) && '作者和管理员可见'],
      ['.author-workspace', '作者工具', owner && '作者可见'],
      ['.admin-workspace', '状态管理', admin && '管理员可见'],
    ]);
    if (admin) {
      // The article and comment editors expand above the admin panel as they load.
      await expect(page.locator('.article-main .ck-editor__editable')).toHaveCount(2);
      const more = page.locator('.admin-workspace').getByRole('button', { name: '更多操作' });
      await more.scrollIntoViewIfNeeded();
      await more.click();
      await expect(page.getByRole('menuitem', { name: '删除文章' })).toBeVisible();
    }
  });
}

test('authors can open the version editor and revisit the package after lazy navigation', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => {
    localStorage.setItem('userId', '71');
    localStorage.setItem('userType', 'REGULAR');
    localStorage.setItem('username', '作者');
  });
  await mockResources(page, false);
  await page.goto('/categories/1/packages/9', { waitUntil: 'domcontentloaded' });

  const intro = page.locator('#description-container .ck-editor__editable');
  await expect(intro).toBeVisible();
  await page.getByRole('button', { name: '发布新版本' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('heading', { name: '更新版本' })).toBeVisible();
  await dialog.locator('.ck-editor__editable').fill('更新说明');
  await dialog.getByRole('button', { name: '取消' }).click();
  await page.getByRole('button', { name: '放弃并退出' }).click();
  await expect(dialog).toHaveCount(0);

  await page.locator('.meta-content').getByRole('button', { name: '编辑介绍' }).click();
  await intro.fill('资源介绍草稿');
  await expect(page.getByRole('button', { name: '保存介绍' })).toBeVisible();
  const cancel = page.locator('.meta-content').getByRole('button', { name: '取消' });
  const editor = page.locator('#description-container .ck-editor');
  const height = (await editor.boundingBox())!.height;
  // A mouse press blurs the editor before the browser delivers the click.
  await intro.blur();
  await expect(editor.locator('.ck-editor__top')).toBeVisible();
  expect((await editor.boundingBox())!.height).toBeCloseTo(height, 0);
  await intro.focus();
  await cancel.click();
  await expect(cancel).toBeHidden();
  await expect(intro).not.toContainText('资源介绍草稿');

  await page.locator('app-sidebar').getByText('修改工具').click();
  await expect(page.locator('.catalog-page')).toBeVisible();
  await page.goBack();
  await expect(intro).toBeVisible();
  expect(errors).toEqual([]);
});
