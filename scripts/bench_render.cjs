const assert = require('node:assert/strict');
const { existsSync } = require('node:fs');
const fs = require('node:fs/promises');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { gzipSync } = require('node:zlib');
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright-core');

const root = path.resolve(__dirname, '..');
const web = path.join(root, 'web');
const out = path.join(root, 'results');
const directions = ['instances', 'lod', 'cull', 'ktx', 'materials', 'resolution'];
const cases = [
  { name: 'off', preset: 'render-off' },
  { name: 'on', preset: 'render-on' },
  ...directions.map(key => ({ name: 'no-' + key, preset: 'render-on', disabled: key })),
];
const auxiliary = ['lazy', 'prefetch', 'worker', 'pool', 'reuse'];
const { rooms } = require('../web/assets/museum.json');
const viewport = { width: 1440, height: 960 };
const contentTypes = {
  '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json',
  '.jpg': 'image/jpeg', '.png': 'image/png', '.ktx2': 'image/ktx2', '.wasm': 'application/wasm',
};

async function serveWeb() {
  const server = http.createServer(async (request, response) => {
    try {
      const pathname = decodeURIComponent(new URL(request.url, 'http://localhost').pathname);
      const file = path.resolve(web, '.' + (pathname === '/' ? '/index.html' : pathname));
      if (!file.startsWith(web + path.sep)) {
        response.writeHead(403).end();
        return;
      }
      const body = await fs.readFile(file);
      response.writeHead(200, {
        'Content-Type': contentTypes[path.extname(file)] || 'application/octet-stream',
        'Content-Length': body.length,
        'Cache-Control': 'no-store',
      }).end(body);
    } catch {
      response.writeHead(404).end();
    }
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  return server;
}

async function visit(browser, base, condition, callback, audit = false) {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const page = await context.newPage();
  const pageErrors = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  page.on('console', message => {
    if (/WebGL: INVALID_|GL_INVALID_/.test(message.text())) pageErrors.push(message.text());
  });
  try {
    const session = await context.newCDPSession(page);
    await session.send('Network.enable');
    await session.send('Network.setCacheDisabled', { cacheDisabled: true });
    if (audit) {
      await page.addInitScript(() => {
        window.textureAllocations = [];
        const storage = WebGL2RenderingContext.prototype.texStorage2D;
        WebGL2RenderingContext.prototype.texStorage2D = function (target, levels, format, width, height) {
          const result = storage.call(this, target, levels, format, width, height);
          if (target === this.TEXTURE_2D) window.textureAllocations.push({ format, levels, width, height });
          return result;
        };
      });
    }
    const query = new URLSearchParams({ bench: '1', preset: condition.preset });
    if (condition.disabled) query.set(condition.disabled, '0');
    await page.goto(base + '?' + query);
    await page.waitForFunction(() => window.museum?.ready || window.museum?.errors.length);
    assert.deepEqual(await page.evaluate(() => museum.errors), []);
    const config = await page.evaluate(() => museum.cfg);
    for (const key of directions) {
      assert.equal(config[key], condition.name !== 'off' && condition.disabled !== key, key + ' in ' + condition.name);
    }
    assert(auxiliary.every(key => config[key]) && !config.stereo && !config.stress);
    const result = await callback(page);
    assert.deepEqual(pageErrors, []);
    assert.deepEqual(await page.evaluate(() => museum.errors), []);
    return result;
  } finally {
    await context.close();
  }
}

function checkScene(stats, condition, hall) {
  const enabled = key => condition.name !== 'off' && condition.disabled !== key;
  assert.equal(stats.width, enabled('resolution') ? 672 : 960);
  assert.equal(stats.height, enabled('resolution') ? 378 : 540);
  assert.equal(stats.instances, enabled('instances') ? rooms[hall].boxes.length : 0);
  assert.equal(stats.lodDistances.length, rooms[hall].exhibits.length);
  assert(stats.lodDistances.every(distance => enabled('lod') ? distance > 0 : distance === null));
  assert.equal(stats.cullableMeshes > 0, enabled('cull'));
}

async function auditTexturesAndQuality(browser, base, condition) {
  return visit(browser, base, condition, async page => {
    await page.addStyleTag({ content: '.stage-top,.stage-bottom,.hero-copy,.stage::after,#message{display:none!important}' });
    const halls = [], images = [];
    for (let hall = 0; hall < rooms.length; hall++) {
      await page.evaluate(hall => museum.snap(hall), hall);
      const stats = await page.evaluate(() => museum.renderStats());
      checkScene(stats, condition, hall);
      halls.push(stats);
      images.push((await page.locator('#view').screenshot({ type: 'png' })).toString('base64'));
    }
    const inventory = await page.evaluate(() => ({
      allocations: window.textureAllocations,
      resources: performance.getEntriesByType('resource').flatMap(entry => {
        const pathname = new URL(entry.name).pathname;
        if (!/\/(?:basalt|(?:orrery|porcelain|tidal)(?:-plate)?)\.(?:png|jpg|ktx2)$|\/basis_transcoder\.(?:js|wasm)$/.test(pathname)) return [];
        return [{ file: pathname.split('/').pop(), bytes: entry.encodedBodySize }];
      }),
    }));
    const textures = inventory.resources.filter(resource => !resource.file.startsWith('basis_transcoder'));
    assert.equal(textures.length, 7);
    assert(textures.every(resource => resource.bytes > 0 && resource.file.endsWith('.ktx2') === (condition.name === 'on')));
    return { halls, ...inventory, images };
  }, true);
}

async function makeQualitySheet(browser, off, on) {
  const page = await browser.newPage();
  try {
    return await page.evaluate(async ({ off, on }) => {
      async function loadPixels(encoded) {
        const image = new Image();
        image.src = 'data:image/png;base64,' + encoded;
        await image.decode();
        const canvas = document.createElement('canvas');
        canvas.width = image.width;
        canvas.height = image.height;
        const context = canvas.getContext('2d');
        context.drawImage(image, 0, 0);
        return { image, pixels: context.getImageData(0, 0, image.width, image.height).data };
      }

      const sheet = document.createElement('canvas');
      sheet.width = 960;
      sheet.height = 862;
      const context = sheet.getContext('2d');
      context.fillStyle = '#142024';
      context.fillRect(0, 0, sheet.width, sheet.height);
      context.font = '18px sans-serif';
      context.fillStyle = '#ffffff';
      context.fillText('六项全关 · 960 × 540', 16, 26);
      context.fillText('六项全开 · 672 × 378', 496, 26);
      const scores = [];
      for (let hall = 0; hall < off.length; hall++) {
        const left = await loadPixels(off[hall]), right = await loadPixels(on[hall]);
        const y = 38 + 274 * hall;
        context.drawImage(left.image, 0, y, 480, 270);
        context.drawImage(right.image, 480, y, 480, 270);
        if (left.image.width !== right.image.width || left.image.height !== right.image.height) {
          throw Error('Screenshot display sizes differ');
        }
        let absolute = 0, square = 0;
        for (let i = 0; i < left.pixels.length; i += 4) {
          for (let channel = 0; channel < 3; channel++) {
            const delta = left.pixels[i + channel] - right.pixels[i + channel];
            absolute += Math.abs(delta);
            square += delta * delta;
          }
        }
        const samples = left.pixels.length * 3 / 4;
        scores.push({ mae: absolute / samples, psnr: square ? 10 * Math.log10(255 ** 2 * samples / square) : null });
      }
      return { jpeg: sheet.toDataURL('image/jpeg', .92).split(',')[1], scores };
    }, { off, on });
  } finally {
    await page.close();
  }
}

function median(values) {
  const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  if (!sorted.length) return null;
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

async function verify(browser, base) {
  for (const condition of cases.slice(0, 2)) {
    await visit(browser, base, condition, async page => {
      checkScene(await page.evaluate(async () => {
        await museum.snap(0);
        return museum.renderStats();
      }), condition, 0);
      const result = await page.evaluate(() => museum.beginInteraction(6));
      assert.deepEqual(result.textureEvents, []);
      assert.equal(result.interaction.pick_hits, 2);
      assert.equal(result.interaction.pick_misses, 0);
      assert(result.interaction.ring_snap_ok);
      await page.evaluate(() => document.getElementById('study').click());
      await page.waitForSelector('#studio[open]');
      await page.getByRole('button', { name: '线框', exact: true }).click();
      await page.locator('#endStudy').click();
      console.log(condition.name + ': 拾取、吸附、轨环拆装与观察台通过', result.environment);
    });
  }
  await visit(browser, base, cases[0], async page => {
    await page.locator('#lab').click();
    await page.locator('[data-tab=config]').click();
    for (const key of directions) await page.locator('input[data-key=' + key + ']').check();
    await page.locator('#apply').click();
    await page.waitForFunction(() => window.museum?.ready);
    const flags = await page.evaluate(() => museum.cfg);
    assert(directions.every(key => flags[key]) && auxiliary.every(key => flags[key]));
    console.log('原有优化开关面板应用六项渲染配置通过');
  });
  for (const condition of cases.slice(0, 2)) {
    const { allocations } = await auditTexturesAndQuality(browser, base, condition);
    console.log(condition.name + ': 三厅纹理与截图通过', allocations.filter(({ width, height }) =>
      (width === 512 && height === 512) || (width === 1536 && height === 768) || (width === 1024 && height === 1024)));
  }
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1, offline: true });
  try {
    const page = await context.newPage();
    await page.goto(pathToFileURL(path.join(root, '打开博物馆.html')).href + '?bench=1&preset=render-on');
    await page.waitForFunction(() => window.museum?.ready || window.museum?.errors.length);
    for (let hall = 0; hall < rooms.length; hall++) {
      await page.evaluate(hall => museum.snap(hall), hall);
      checkScene(await page.evaluate(() => museum.renderStats()), cases[1], hall);
    }
    const result = await page.evaluate(() => museum.begin(3));
    assert.deepEqual(result.textureEvents, []);
    assert.deepEqual(await page.evaluate(() => museum.errors), []);
    console.log('离线单文件六项全开通过');
  } finally {
    await context.close();
  }
}

async function record(browser, base) {
  const repeats = Number(process.env.REPS || 3);
  const seconds = Number(process.env.SECONDS_PER_RUN || 12);
  assert(Number.isInteger(repeats) && repeats > 0 && Number.isFinite(seconds) && seconds >= 3);
  const trials = [];
  for (let repeat = 1; repeat <= repeats; repeat++) {
    const offset = (repeat - 1) * 3 % cases.length;
    const order = cases.slice(offset).concat(cases.slice(0, offset));
    if (repeat % 2 === 0) order.reverse();
    for (const condition of order) {
      const result = await visit(browser, base, condition, async page => {
        const halls = [];
        for (let hall = 0; hall < rooms.length; hall++) {
          await page.evaluate(hall => museum.snap(hall), hall);
          const stats = await page.evaluate(() => museum.renderStats());
          checkScene(stats, condition, hall);
          halls.push(stats);
        }
        const run = await page.evaluate(seconds => museum.begin(seconds), seconds);
        assert.deepEqual(run.textureEvents, []);
        assert(run.summary.frames > 0);
        return { ...run, condition: condition.name, repeat, halls };
      });
      trials.push(result);
      const { fps, cpu_ms, gpu_ms, draws, triangles } = result.summary;
      console.log(`${repeat}/${repeats} ${condition.name} | ${fps.toFixed(2)} FPS | CPU ${cpu_ms.toFixed(2)} / GPU ${gpu_ms?.toFixed(2) ?? '—'} ms | ${draws.toFixed(1)} calls | ${Math.round(triangles)} tris`);
    }
  }
  const off = await auditTexturesAndQuality(browser, base, cases[0]);
  const on = await auditTexturesAndQuality(browser, base, cases[1]);
  const quality = await makeQualitySheet(browser, off.images, on.images);
  delete off.images;
  delete on.images;
  const keys = ['frames', 'fps', 'ft_p95_ms', 'cpu_ms', 'cpu_p95_ms', 'gpu_ms', 'gpu_p95_ms', 'draws', 'triangles'];
  const summary = cases.map(condition => {
    const records = trials.filter(trial => trial.condition === condition.name);
    return {
      ...condition,
      flags: records[0].flags, width: records[0].width, height: records[0].height, halls: records[0].halls,
      first_ms: median(records.map(trial => trial.first_ms)),
      gpu_samples: median(records.map(trial => trial.frames.filter(frame => Number.isFinite(frame.gpu)).length)),
      ...Object.fromEntries(keys.map(key => [key, median(records.map(trial => trial.summary[key]))])),
    };
  });
  const report = {
    recorded_at: new Date().toISOString(), repeats, seconds, viewport,
    browser: browser.version(), cpu: os.cpus()[0]?.model, platform: os.platform(), release: os.release(),
    environment: trials[0].environment, cases: summary, audit: { off, on }, quality: quality.scores,
  };
  await fs.writeFile(path.join(out, 'render-benchmark.json'), JSON.stringify(report, null, 2) + '\n');
  await fs.writeFile(path.join(out, 'render-frames.json.gz'), gzipSync(JSON.stringify(trials)));
  await fs.writeFile(path.join(out, 'render-quality.jpg'), Buffer.from(quality.jpeg, 'base64'));
}

async function main() {
  const executablePath = [process.env.EDGE, process.env.CHROME,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', '/usr/bin/google-chrome',
    '/usr/bin/microsoft-edge'].filter(Boolean).find(candidate => existsSync(candidate));
  assert(executablePath, 'Set EDGE or CHROME to an installed Chromium executable');
  const args = ['--headless=new', '--disable-background-timer-throttling', '--disable-renderer-backgrounding'];
  if (process.env.RENDER_ANGLE) args.push('--use-gl=angle', '--use-angle=' + process.env.RENDER_ANGLE);
  const server = await serveWeb();
  const base = 'http://127.0.0.1:' + server.address().port + '/';
  try {
    const browser = await chromium.launch({ executablePath, headless: true, ignoreDefaultArgs: ['--headless=old'], args });
    try {
      if (process.argv[2] === 'verify') await verify(browser, base);
      else await record(browser, base);
    } finally {
      await browser.close();
    }
  } finally {
    server.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
