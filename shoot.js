const { chromium } = require('playwright');
const [,, out, query] = process.argv;
// GPU=1 draws on the computer's graphics card, a hundred times faster than SwiftShader on the processor;
// where there are two cards, the faster one
const gpu = !!process.env.GPU;
const args = gpu
  ? ['--enable-gpu', '--ignore-gpu-blocklist', '--disable-gpu-watchdog', '--force_high_performance_gpu']
  : ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--disable-gpu-watchdog'];
(async () => {
  // the full browser's headless mode keeps the graphics card; the lighter headless shell does not
  const b = await chromium.launch({ args, ...(gpu ? { channel: 'chromium' } : {}) });
  const q = new URLSearchParams(query);
  const p = await b.newPage({ viewport: { width: +q.get('w'), height: +q.get('h') } });
  p.on('console', m => console.log('console', m.text()));
  await p.goto('http://localhost:' + (process.env.PORT || 8765) + '/web/' + (process.env.PAGE || 'terrain.html') + '?' + query);
  if (gpu) {
    const r = await p.evaluate(() => { const g = document.createElement('canvas').getContext('webgl2'); const x = g && g.getExtension('WEBGL_debug_renderer_info'); return x ? g.getParameter(x.UNMASKED_RENDERER_WEBGL) : 'unknown'; });
    console.log('renderer', r);
    if (/swiftshader/i.test(r)) { console.log('no graphics card for the browser: drop GPU=1 or update the card\'s driver'); process.exit(1); }
  }
  await p.waitForFunction(() => window.done || window.error, null, { timeout: 7000000, polling: 500 });
  const e = await p.evaluate(() => window.error); if (e) { console.log(e); process.exit(1); }
  console.log(JSON.stringify(await p.evaluate(() => window.info)));
  await p.locator('canvas').screenshot({ path: out });
  await b.close();
})();
