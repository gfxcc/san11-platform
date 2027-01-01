import { expect, Page, test } from '@playwright/test';

async function signIn(page: Page, username = 'dev_admin') {
  await page.goto('/signin');
  await page.getByLabel('用户名/邮箱').fill(username);
  await page.getByLabel('密码', { exact: true }).fill('devpass');
  await Promise.all([
    page.waitForEvent('load'),
    page.getByRole('button', { name: '登录', exact: true }).click(),
  ]);
  await expect(page).toHaveURL(/\/categories\/1$/);
  await expect(page.getByRole('button', { name: username, exact: true })).toBeVisible();
}

async function settings(page: Page) {
  await page.goto('/admin-message-board');
  await page.getByRole('button', { name: '站点设置', exact: true }).click();
  const toggle = page.getByRole('switch', { name: 'Package 自动审核' });
  await expect(toggle).toBeEnabled();
  return toggle;
}

for (const width of [1280, 390]) {
  test(`panel navigation stays in place when switching both ways at ${width}px`, async ({ page }) => {
    await signIn(page);
    await page.setViewportSize({ width, height: 844 });
    await page.goto('/admin-message-board');
    const navigation = page.getByRole('navigation', { name: '管理面板' });
    const top = () => navigation.evaluate(element => element.getBoundingClientRect().top);
    await expect(page.getByRole('heading', { name: '数据概览' })).toBeVisible();
    await page.evaluate(() => document.fonts.ready.then(() => true));
    const initialTop = await top();

    await navigation.getByRole('button', { name: '站点设置' }).click();
    await expect(page.getByRole('switch', { name: 'Package 自动审核' })).toBeEnabled();
    expect(await top()).toBeCloseTo(initialTop, 0);

    await navigation.getByRole('button', { name: '运营概览' }).click();
    await expect(page.getByRole('heading', { name: '数据概览' })).toBeVisible();
    expect(await top()).toBeCloseTo(initialTop, 0);
  });
}

test('admin can persist the auto approval setting and keep settings separate from telemetry', async ({ page }) => {
  await signIn(page);
  const toggle = await settings(page);
  const initial = await toggle.getAttribute('aria-checked');
  const opposite = initial === 'true' ? 'false' : 'true';
  try {
    await expect(page.getByRole('heading', { name: '界面风格' })).toBeVisible();
    await expect(page.getByRole('heading', { name: '数据概览', exact: true })).toHaveCount(0);
    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-checked', opposite);
    await expect(toggle).toBeEnabled();
    const restored = await settings(page);
    await expect(restored).toHaveAttribute('aria-checked', opposite);
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(restored).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.getByRole('button', { name: '运营概览', exact: true }).click();
    await expect(page.getByRole('heading', { name: '数据概览', exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: '界面风格' })).toHaveCount(0);
  } finally {
    const current = await settings(page);
    if (await current.getAttribute('aria-checked') !== initial) {
      await current.click();
      await expect(current).toHaveAttribute('aria-checked', initial!);
      await expect(current).toBeEnabled();
    }
  }
});

test('failed save keeps the last saved value and permits retry', async ({ page }) => {
  await signIn(page);
  const toggle = await settings(page);
  const initial = await toggle.getAttribute('aria-checked');
  await page.route('**/san11_platform.San11Platform/UpdateSiteSettings', route => route.abort());
  await toggle.click();
  await expect(page.getByRole('alert')).toContainText('保存失败');
  await expect(toggle).toHaveAttribute('aria-checked', initial!);
  await expect(toggle).toBeEnabled();
});

test('regular users cannot load or change site settings', async ({ page }) => {
  await signIn(page, 'dev_user');
  await page.goto('/admin-message-board');
  await page.getByRole('button', { name: '站点设置', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('设置加载失败');
  await expect(page.getByRole('switch', { name: 'Package 自动审核' })).toBeDisabled();
});

test('traffic report distinguishes a partial sample, a complete period and denied access', async ({ page }) => {
  await signIn(page);
  await page.setViewportSize({ width: 390, height: 844 });
  let state = 'partial';
  await page.route('**/_traffic/report', async route => {
    if (state === 'denied') return route.fulfill({ status: 403 });
    return route.fulfill({ json: {
      days: [{ day: '2026-12-01', views: 100, visitors: 20 }], today: '2026-12-01',
      visitors: 20, views: 100, completeViews: state === 'partial' ? null : 25000,
      totals: { devices: { desktop: 80, mobile: 20 }, countries: { CN: 100 }, pages: { '/search': 100 } },
    } });
  });
  await page.goto('/admin-message-board');
  await page.getByRole('button', { name: '访问统计', exact: true }).click();
  const panel = page.locator('app-traffic');
  await expect(panel).toContainText('采集满 30 个完整自然日');
  await expect(panel).toContainText('80%');
  await expect(panel).toContainText('5.0');
  await expect(panel.getByText('搜索', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  state = 'full';
  await panel.getByRole('button', { name: '刷新' }).click();
  await expect(panel).toContainText('2.00 美元');
  state = 'denied';
  await panel.getByRole('button', { name: '刷新' }).click();
  await expect(panel.getByRole('alert')).toContainText('管理员');
  await expect(panel).not.toContainText('人均浏览页数');
});

test('admin download estimates include Gateway links and recalculate without horizontal page overflow', async ({ page }) => {
  await signIn(page);
  const day = '2026-12-29';
  await page.route('**/_traffic/report', route => route.fulfill({json: {
    today: day, days: [], totals: {devices: {}, countries: {}, pages: {}},
    visitors: 0, views: 0, completeViews: null,
    downloads: [{day, web: 123, gateway: 456, other: 2, bytes: 12 * 1024 ** 3,
      external: 5, unknown: 1, estimated: 9, alert: true}]
  }}));
  await page.goto('/admin-message-board?panel=traffic');
  const panel = page.locator('app-downloads');
  await expect(panel).toContainText('今日流量已触发提醒');
  await expect(panel).toContainText('581 次');
  await expect(panel).toContainText('$1.44');
  await panel.getByRole('spinbutton').fill('0.2');
  await expect(panel).toContainText('$2.40');
  await panel.locator('summary').click();
  await expect(panel.getByRole('cell', {name: '456'})).toBeVisible();
  for (const width of [1280, 390, 320]) {
    await page.setViewportSize({width, height: 844});
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
});
