// Run after npm run build:review. This test reads only public catalog data.
// Use test-only origin interception for compiled files, no server or sign-in required.
const {chromium, expect} = require('@playwright/test');
const {join} = require('node:path');
const {mkdirSync} = require('node:fs');
const origin = 'https://review.invalid';
const compiled = join(__dirname, '../dist/san11-platform/browser');
const output = process.env.CAPTURE_DIR;
const historyLink = process.env.HISTORY_LINK || 'categories/1/packages/97?version=150';
const errors = [], methods = new Set();
const allowed = /^\/san11_platform\.San11Platform\/(ListPackages|ListTags|SearchPackages|ListBinaries)$/;
const historyId = historyLink.split('version=')[1];
async function open(browser, width) {
  const ctx = await browser.newContext({viewport:{width,height:width<500 ? 844:930},locale:'zh-CN',
    permissions:['clipboard-write','clipboard-read']});
  await ctx.route('**/*',async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin === origin && req.method()==='GET' && /^[\w./-]+$/.test(url.pathname)) {
      return route.fulfill({path:join(compiled,url.pathname==='/'?'index.html':url.pathname)});
    }
    if (url.origin==='https://api.san11pk.org:8090' && allowed.test(url.pathname)
        && req.method()==='POST' && !req.headers().sid && !req.headers().authorization) {
      methods.add(url.pathname.split('/').pop());
      return route.continue();
    }
    if (req.resourceType()==='image' && req.method()==='GET') return route.continue();
    errors.push('unexpected request ' + req.method() + ' ' + url.pathname.slice(0,100));
    return route.abort();
  });
  const page=await ctx.newPage();
  page.on('pageerror',e=>errors.push(e.message.slice(0,240)));
  page.on('console',m=>{if(m.type()==='error') console.warn(m.text().slice(0,190))});
  page.setDefaultTimeout(16000);
  return page;
}

async function picture(page,label) {
  await page.evaluate(()=>document.fonts.ready);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(page.viewportSize().width);
  if (output) {
    mkdirSync(output,{recursive:true});
    await page.screenshot({path:join(output,label+'.png'),animations:'disabled'});
  }
}

(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
 try {
  const p=await open(browser,1380);
  await p.addInitScript(() => localStorage.setItem('sid','test-only-never-send'));
  await p.goto(origin);
  await expect(p.locator('a.resource-card').first()).toBeVisible({timeout:20000});
  await p.goto(origin+'/#/search?query='+encodeURIComponent('耕地'));
  await expect(p.locator('a.resource-card').first()).toBeVisible({timeout:20000});
  await p.goto(origin+'/#/'+historyLink);
  const row=p.locator('.linked-version');
  await expect(row).toBeVisible({timeout:20000});
  await expect(row).toBeInViewport();
  await expect(p.locator('.recommended-download').first()).toBeDisabled();
  await picture(p,'version-pc');
  await row.locator('[aria-label="复制版本链接"]').click();
  const link=await p.evaluate(()=>navigator.clipboard.readText());
  expect(link).toBe(origin+'/#/'+historyLink);
  await row.locator('[aria-label="加入合集"]').click();
  await p.locator('input[name=title]').fill('三国志 11 · 内政篇');
  await p.locator('textarea[name=description]').fill('测试配置，按顺序安装，先备份存档。');
  await p.getByRole('button',{name:'新建并加入'}).click();
  await p.getByRole('button',{name:'查看合集'}).click();
  await expect(p.locator('a.resource')).toHaveCount(1);
  await p.reload();
  await expect(p.locator('a.resource')).toHaveCount(1,{timeout:12000});
  await p.locator('a.resource').click();
  await expect(row).toBeVisible({timeout:20000});
  await row.locator('[aria-label="加入合集"]').click();
  await expect(p.locator('mat-dialog-container button[type=submit]')).toBeDisabled();
  await p.getByRole('button',{name:'取消'}).click();
  await p.goto(origin+'/#/categories/1');
  const another=p.locator('a.resource-card').filter({hasNotText:'耕地'}).first();
  await another.click();
  await p.locator('.recommended-actions button').filter({hasText:'加入合集'}).first().click();
  await p.locator('mat-dialog-container button[type=submit]').click();
  await p.getByRole('button',{name:'查看合集'}).click();
  await expect(p.locator('a.resource')).toHaveCount(2);
  await p.locator('li button[aria-label^="管理 "]').last().click();
  await p.getByRole('menuitem',{name:'上移'}).click();
  await expect(p.locator('a.resource').last()).toHaveAttribute('href',new RegExp('version='+historyId+'$'));
  await picture(p,'pack-pc');
  await p.getByRole('button',{name:'复制分享链接'}).click();
  const shared=await p.evaluate(()=>navigator.clipboard.readText());
  expect(shared).toMatch(/^https:\/\/review\.invalid\/#\/packs#pack=[\w-]+$/);
  if (output) require('node:fs').writeFileSync(join(output,'example.txt'),shared.slice(origin.length));
  const mobile=await open(browser,390);
  await mobile.goto(shared);
  await expect(mobile.locator('a.resource')).toHaveCount(2);
  await picture(mobile,'pack-mobile');
  await mobile.getByRole('button',{name:'收藏到我的合集'}).click();
  await expect(mobile.getByRole('heading',{name:'我的 MOD 合集'})).toBeVisible();
  await mobile.locator('a.resource').last().click();
  await expect(mobile.locator('.linked-version')).toBeInViewport({timeout:20000});
  await expect(mobile.getByText('已保存到当前浏览器。')).toHaveCount(0);
  await picture(mobile,'version-mobile');
  await mobile.goto(link+'9999');
  await expect(mobile.locator('.missing-version')).toBeVisible();
  await mobile.goto(origin+'/#/packs#pack=bad');
  await expect(mobile.getByText('无法打开这个合集')).toBeVisible();
  await mobile.goto(origin+'/#/signin');
  await expect(mobile.locator('a.resource-card').first()).toBeVisible({timeout:20000});
  await expect(mobile.locator('.signin-button')).toHaveCount(0);
  expect([...methods].sort()).toEqual(['ListBinaries','ListPackages','ListTags','SearchPackages']);
  expect(errors).toEqual([]);
  console.log('PASS version links, add, persistence, duplicate, order, two browsers, save, unavailable states, guest guard');
 } finally {
  console.log('RPC methods',Array.from(methods),'errors',errors.slice(0,4));
  await browser.close();
 }
})().catch(e=>{console.error(e);process.exitCode=1});
