import { expect, Page, Request, Route, test } from '@playwright/test';
import { SearchPackagesRequest, SearchPackagesResponse } from '../../src/proto/san11-platform.pb';

function respond(route: Route, bytes: Uint8Array = new Uint8Array(), status = 0) {
  const frame = (type: number, payload: Uint8Array) => {
    const header = Buffer.alloc(5);
    header[0] = type;
    header.writeUInt32BE(payload.length, 1);
    return Buffer.concat([header, payload]);
  };
  return route.fulfill({
    contentType: 'application/grpc-web-text+proto',
    headers: { 'access-control-allow-origin': '*' },
    body: Buffer.concat([
      status ? Buffer.alloc(0) : frame(0, bytes),
      frame(0x80, Buffer.from(`grpc-status: ${status}\r\n`)),
    ]).toString('base64'),
  });
}

async function mockSearch(page: Page) {
  const requests: SearchPackagesRequest[] = [];
  let release: () => void;
  const blocked = new Promise<void>(resolve => { release = resolve; });
  const isSlow = (request: Request) => {
    if (!request.url().endsWith('/SearchPackages') || !request.postData()) return false;
    const bytes = Buffer.from(request.postData()!, 'base64');
    return SearchPackagesRequest.deserializeBinary(bytes.subarray(5)).query === 'slow';
  };
  const slowDone = Promise.race([
    page.waitForEvent('requestfinished', isSlow),
    page.waitForEvent('requestfailed', isSlow),
  ]);
  const failed = new Set<string>();
  await page.route('**/san11_platform.San11Platform/*', async route => {
    if (!route.request().url().endsWith('/SearchPackages')) return respond(route);
    const frame = Buffer.from(route.request().postData()!, 'base64');
    const request = SearchPackagesRequest.deserializeBinary(frame.subarray(5));
    requests.push(request);
    if (request.query === 'slow') await blocked;
    if (request.query === 'retry' && !failed.has(request.pageSize)) {
      failed.add(request.pageSize);
      return respond(route, undefined, 14);
    }
    return respond(route, new SearchPackagesResponse({
      packages: [{ name: 'categories/1/packages/8', packageName: request.query, authorId: '71' }],
    }).serializeBinary());
  });
  return { requests, release: () => { release(); return slowDone; } };
}

test('quick matches ignore old responses and recover after errors and clearing', async ({ page }) => {
  const { requests, release } = await mockSearch(page);
  await page.goto('/');
  const input = page.locator('.search-input');
  const results = page.locator('.search-suggestion-result span');
  await input.fill('slow');
  await expect.poll(() => requests[0]?.query).toBe('slow');
  await input.fill('new');
  await expect(results).toHaveText(['new']);
  await release();
  await expect(results).toHaveText(['new']);

  await input.fill('retry');
  await expect(page.getByText(/快速匹配暂时不可用/)).toBeVisible();
  await expect(results).toHaveCount(0);
  await expect(page.getByText('正在查找资源…')).toHaveCount(0);
  await input.press('Escape');
  await expect(page.locator('.search-suggestions')).toHaveCount(0);
  await input.focus();
  await expect(results).toHaveText(['retry']);
  await page.getByRole('button', { name: '清空搜索' }).click();
  await expect(input).toHaveValue('');
  await expect(page.locator('.search-suggestions')).toHaveCount(0);
});

test('full search replaces pending results and can retry without leaving the page', async ({ page }) => {
  const { requests, release } = await mockSearch(page);
  await page.goto('/search?query=slow');
  await expect.poll(() => requests[0]?.query).toBe('slow');
  const input = page.locator('.search-input');
  await input.fill('retry');
  await input.press('Enter');
  await expect(page.getByRole('heading', { name: '暂时无法获取搜索结果' })).toBeVisible();
  await expect(page.locator('app-package-card')).toHaveCount(0);
  await page.getByRole('button', { name: '重试', exact: true }).click();
  await expect(page.locator('app-package-card h2')).toHaveText(['retry']);
  await release();
  await expect(page.locator('app-package-card h2')).toHaveText(['retry']);
  await expect(page.locator('.catalog-title h1')).toHaveText('搜索：retry');
  await expect(page.locator('.search-suggestions')).toHaveCount(0);
});
