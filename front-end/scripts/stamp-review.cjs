// Only stamp the static review build, never change the production metadata.
const {execFileSync} = require('node:child_process');
const {readFileSync, writeFileSync} = require('node:fs');
const {join} = require('node:path');
const dist = join(__dirname, '../dist/san11-platform/browser');
const sha = execFileSync('git', ['rev-parse', 'HEAD'], {encoding:'utf8'}).trim();
const index = join(dist, 'index.html');
const html = readFileSync(index, 'utf8').replace(/<title>.*?<\/title>/,
  '<title>San11 分享平台 · 内部测试</title><meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer">');
writeFileSync(index, html);
writeFileSync(join(dist, 'review.json'), JSON.stringify({sha, mode:'catalog-read-only'}));
