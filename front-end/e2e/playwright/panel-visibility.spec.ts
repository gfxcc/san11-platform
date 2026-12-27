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

test('phone version summary has breathing room and even gaps to adjacent panels', async ({ page }) => {
  await page.setViewportSize({ width: 393, height: 800 });
  await mockResources(page, false, new ListBinariesResponse({
    binaries: [{
      name: 'categories/1/packages/9/binaries/1', tag: 'SIRE 2',
      version: { major: '1', minor: '0', patch: '0' }, size: '8.16 MB', downloadCount: '2642',
    }],
  }));
  await page.goto('/categories/1/packages/9', { waitUntil: 'domcontentloaded' });
  const summary = page.locator('.version-summary-pill');
  await expect(summary).toBeVisible();
  const spacing = await summary.evaluate(pill => {
    const badge = pill.getBoundingClientRect();
    const header = pill.closest('.app-section-header')!.getBoundingClientRect();
    const panel = pill.closest('#versions')!.getBoundingClientRect();
    const intro = document.querySelector('.meta-content')!.getBoundingClientRect();
    const discussion = document.querySelector('#discussion .app-list-panel')!.getBoundingClientRect();
    return {
      top: badge.top - header.top, bottom: header.bottom - badge.bottom,
      before: panel.top - intro.bottom, after: discussion.top - panel.bottom,
    };
  });
  expect(Math.min(spacing.top, spacing.bottom)).toBeGreaterThanOrEqual(10);
  expect(Math.abs(spacing.top - spacing.bottom)).toBeLessThanOrEqual(2);
  expect(spacing.before).toBeGreaterThanOrEqual(10);
  expect(Math.abs(spacing.before - spacing.after)).toBeLessThanOrEqual(1);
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
