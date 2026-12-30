import { expect, test } from '@playwright/test';

// The development backend seeds this public package in categories/1.
const detailPath = '/categories/1/packages/910001';

test('catalog cards support browser tabs and keyboard navigation', async ({ page, context }) => {
  await page.goto('/categories/1');
  const card = page.locator('app-package-card').getByRole('link', { name: 'DEV 作者测试资源', exact: true });
  await expect(card).toHaveAttribute('href', detailPath);

  // Modified clicks open independent tabs, which need not have a window.opener.
  for (const options of [{ modifiers: ['ControlOrMeta' as const] }, { button: 'middle' as const }]) {
    const [detail] = await Promise.all([
      context.waitForEvent('page'),
      card.click(options),
    ]);
    await expect(detail).toHaveURL(detailPath);
    await expect(page).toHaveURL('/categories/1');
    await detail.close();
  }

  await card.focus();
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Tab');
  await expect(card).toBeFocused();
  await expect(card).toHaveCSS('outline-style', 'solid');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(detailPath);
});
