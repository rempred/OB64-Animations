import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';

function parseArgs(argv) {
  const opts = { hash: '#sequence' };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    if (k.startsWith('--')) opts[k.slice(2)] = argv[++i];
  }
  return opts;
}

function findBrowser(explicit) {
  const candidates = [
    explicit,
    process.env.OB64_CHROME_EXE,
    process.env.CHROME_EXE,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ].filter(Boolean);
  for (const c of candidates) {
    if (existsSync(c)) return c;
  }
  throw new Error('No headless Chrome/Chromium/Edge binary found. Pass --browser or set OB64_CHROME_EXE.');
}

const args = parseArgs(process.argv.slice(2));
if (!args.html || !args.out || !args.width || !args.height) {
  console.error('Usage: node check-playback.mjs --html <Review.html> --out <playback.json> --width <W> --height <H> [--hash #sequence] [--browser <path>]');
  process.exit(2);
}

const width = Number(args.width);
const height = Number(args.height);
const browserExe = findBrowser(args.browser);
const profile = await mkdtemp(path.join(tmpdir(), 'OB64Review-'));

const chrome = spawn(
  browserExe,
  [
    '--headless=new',
    '--disable-extensions',
    '--disable-background-timer-throttling',
    '--disable-renderer-backgrounding',
    '--no-first-run',
    '--remote-debugging-port=0',
    '--window-size=1000,700',
    '--force-device-scale-factor=1',
    '--user-data-dir=' + profile,
    'about:blank',
  ],
  { windowsHide: true, stdio: 'ignore' }
);

let socket;
try {
  let port;
  for (let i = 0; i < 120 && !port; i++) {
    try {
      port = (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0].trim();
    } catch {
      await delay(100);
    }
  }
  if (!port) throw new Error('Timed out waiting for headless browser DevTools port.');

  const tabs = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  socket = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = reject;
  });

  let id = 0;
  const pending = new Map();
  socket.onmessage = ({ data }) => {
    const reply = JSON.parse(data);
    if (pending.has(reply.id)) {
      const [ok, fail] = pending.get(reply.id);
      pending.delete(reply.id);
      if (reply.error) fail(Error(reply.error.message));
      else ok(reply.result);
    }
  };
  const call = (method, params = {}) =>
    new Promise((ok, fail) => {
      pending.set(++id, [ok, fail]);
      socket.send(JSON.stringify({ id, method, params }));
    });

  async function evaluate(expression) {
    const result = await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails));
    return result.result.value;
  }

  const url = pathToFileURL(path.resolve(args.html)).href + (args.hash || '');
  await call('Page.navigate', { url });
  for (let i = 0; i < 100; i++) {
    if (await evaluate("document.querySelector('#status')?.textContent")) break;
    await delay(100);
  }

  const samples = await evaluate(`(async()=>{
    const w = ${width}, h = ${height};
    if (canvases.some(c => Math.round(c.getBoundingClientRect().width) !== w || Math.round(c.getBoundingClientRect().height) !== h)) {
      throw Error('Unexpected 1x canvas scale');
    }
    await load();
    const observed = [];
    const canvas = document.createElement('canvas');
    canvas.width = w * 2; canvas.height = h;
    const ctx = canvas.getContext('2d');
    let previous = -1;
    return new Promise(resolve => {
      let first;
      function watch(now) {
        if (first === undefined) first = now;
        if (index !== previous) {
          if (index === 0 && previous > 0) { resolve({ elapsed: now - first, frames: observed }); return; }
          ctx.clearRect(0, 0, w * 2, h);
          canvases.forEach((c, j) => ctx.drawImage(c, w * j, 0));
          observed.push({ index, t: now - first, hold: selected().ticks[index], image: canvas.toDataURL() });
          previous = index;
        }
        requestAnimationFrame(watch);
      }
      requestAnimationFrame(watch);
    });
  })()`);

  await writeFile(path.resolve(args.out), JSON.stringify(samples));
  console.log(`Actual-size (${width}x${height}) dual-camera playback: ${samples.frames.length} occurrences in ${Math.round(samples.elapsed)} ms`);
} finally {
  if (socket) socket.close();
  chrome.kill();
  await rm(profile, { recursive: true, force: true }).catch(() => {});
}
