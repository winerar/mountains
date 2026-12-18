const { chromium } = require('playwright');
const [,, out, query] = process.argv;
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--disable-gpu-watchdog'] });
  const q = new URLSearchParams(query);
  const p = await b.newPage({ viewport: { width: +q.get('w'), height: +q.get('h') } });
  p.on('console', m => console.log('console', m.text()));
  await p.goto('http://localhost:' + (process.env.PORT || 8765) + '/web/' + (process.env.PAGE || 'terrain.html') + '?' + query);
  await p.waitForFunction(() => window.done || window.error, null, { timeout: 7000000, polling: 500 });
  const e = await p.evaluate(() => window.error); if (e) { console.log(e); process.exit(1); }
  console.log(JSON.stringify(await p.evaluate(() => window.info)));
  await p.locator('canvas').screenshot({ path: out });
  await b.close();
})();
