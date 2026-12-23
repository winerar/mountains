const { chromium } = require('playwright');
const path = require('path');
const [,, out, query] = process.argv;
// GPU=1 draws on the computer's graphics card, a hundred times faster than SwiftShader on the processor;
// where there are two cards, the faster one
const gpu = !!process.env.GPU;
const args = gpu
  ? ['--enable-gpu', '--ignore-gpu-blocklist', '--disable-gpu-watchdog', '--force_high_performance_gpu',
     // Vulkan hands the shader to the card's own driver: Direct3D's compiler stalls on a shader this
     // size, and OpenGL on a laptop's discrete card loses the context; ANGLE= picks another
     '--use-angle=' + (process.env.ANGLE || 'vulkan')]
  : ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--disable-gpu-watchdog'];
(async () => {
  const q = new URLSearchParams(query), viewport = { width: +q.get('w'), height: +q.get('h') };
  // the full browser's headless mode keeps the graphics card; the lighter headless shell does not.
  // A profile that outlives the browser keeps the compiled shader, so only the first frame compiles it.
  const b = gpu
    ? await chromium.launchPersistentContext(path.join(__dirname, 'data', 'chrome-gpu-' + (process.env.PORT || 8765)), { args, channel: 'chromium', viewport })
    : await chromium.launch({ args });
  // the browser closed however the frame ends: left open after a lost context, its processes held
  // gigabytes of memory on the laptop
  try { await shoot(b, gpu ? (b.pages()[0] || await b.newPage()) : await b.newPage({ viewport })); }
  catch (e) { console.log(String(e && e.message || e)); process.exitCode = 1; }
  // a crashed browser may never answer close: then out regardless, and Playwright kills what is left
  finally { await Promise.race([b.close().catch(() => {}), new Promise(r => setTimeout(r, 15000))]); process.exit(); }
})();

async function shoot(b, p) {
  p.on('console', m => console.log('console', m.text()));
  // the profile also keeps fetched files, and a replaced data file with an old date was drawn from it
  if (gpu) await (await b.newCDPSession(p)).send('Network.setCacheDisabled', { cacheDisabled: true });
  // a crashed graphics process takes the context with it and the page would wait for ever
  await p.addInitScript(() => addEventListener('webglcontextlost', () => { window.error = window.error || 'context lost'; }, true));
  await p.goto('http://localhost:' + (process.env.PORT || 8765) + '/' + (process.env.WEB || 'web') + '/' + (process.env.PAGE || 'terrain.html') + '?' + query);
  if (gpu) {
    // the page's own context: a laptop may give a high-performance one a different card
    const r = await p.evaluate(() => { const g = typeof gl !== 'undefined' ? gl : document.createElement('canvas').getContext('webgl2', { powerPreference: 'high-performance' }); const x = g && g.getExtension('WEBGL_debug_renderer_info'); return x ? g.getParameter(x.UNMASKED_RENDERER_WEBGL) : 'unknown'; });
    console.log('renderer', r);
    if (/swiftshader/i.test(r)) throw new Error('no graphics card for the browser: drop GPU=1 or update the card\'s driver');
  }
  // a card draws a frame in minutes: one that has not is stuck, and a stuck browser holds gigabytes
  await p.waitForFunction(() => window.done || window.error, null, { timeout: gpu ? 1200000 : 7000000, polling: 500 });
  const e = await p.evaluate(() => window.error); if (e) throw new Error(e);
  console.log(JSON.stringify(await p.evaluate(() => window.info)));
  await p.locator('canvas').screenshot({ path: out });
}
