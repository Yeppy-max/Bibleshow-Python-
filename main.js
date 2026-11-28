'use strict';
// Scriptona – aplicație desktop Electron.
// Pornește serverul local (bibleshow-server împachetat sau `python bibleshow.py`), deschide panoul de control
// într-o fereastră proprie și fereastra de proiecție (/live) pe monitorul ales.
const { app, BrowserWindow, Menu, dialog, screen, shell } = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const http = require('http');
const net = require('net');
const path = require('path');

const isWin = process.platform === 'win32';
let server = null, port = 0, panel = null, live = null, quitting = false, restarting = false;

app.setName('Scriptona');
app.commandLine.appendSwitch('ozone-platform-hint', 'auto');                  // Wayland / X11 automat
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');  // fundaluri video
if (process.env.BIBLESHOW_NOGPU) app.disableHardwareAcceleration();           // calculatoare foarte vechi

// ---------------------------------------------------------------- căi și configurare
const userDir = () => app.getPath('userData');
const dataDir = () => path.join(userDir(), 'data');
const cfgFile = () => path.join(userDir(), 'config.json');
const logFile = () => path.join(userDir(), 'server.log');
const iconPath = () => { const p = path.join(__dirname, 'build', 'icon.png'); return fs.existsSync(p) ? p : undefined; };
const loadCfg = () => { try { return JSON.parse(fs.readFileSync(cfgFile(), 'utf8')); } catch (e) { return {}; } };
const saveCfg = c => { try { fs.mkdirSync(userDir(), { recursive: true }); fs.writeFileSync(cfgFile(), JSON.stringify(c, null, 1)); } catch (e) { /* ignorat */ } };
const url = p => `http://127.0.0.1:${port}${p}`;
const tail = f => { try { return fs.readFileSync(f, 'utf8').split('\n').slice(-12).join('\n'); } catch (e) { return ''; } };

// ---------------------------------------------------------------- server local
const tryListen = p => new Promise((res, rej) => {
  const s = net.createServer(); s.once('error', rej);
  s.listen(p, '127.0.0.1', () => { const got = s.address().port; s.close(() => res(got)); });
});
async function pickPort(preferred) {  // portul fix păstrează datele din browser (program, istoric); altfel unul liber
  for (const p of [preferred, 0]) { try { return await tryListen(p); } catch (e) { /* ocupat */ } }
  throw new Error('Nu găsesc niciun port liber.');
}

function serverCommand() {
  const exe = isWin ? 'bibleshow-server.exe' : 'bibleshow-server';
  const bins = [path.join(__dirname, 'server', exe)];
  if (process.resourcesPath) bins.unshift(path.join(process.resourcesPath, exe));
  for (const b of bins) if (fs.existsSync(b)) return { cmds: [b], args: ['--no-tui'] };
  const py = path.join(__dirname, 'server', 'bibleshow.py');
  if (!fs.existsSync(py)) throw new Error('Nu găsesc serverul. Pune bibleshow.py în folderul server/ (vezi README).');
  const pys = process.env.PYTHON ? [process.env.PYTHON] : isWin ? ['py', 'python', 'python3'] : ['python3', 'python'];
  return { cmds: pys, args: [py, '--no-tui'] };
}

function spawnOne(cmd, args, env, log) {
  return new Promise((res, rej) => {
    const c = spawn(cmd, args, { env, cwd: dataDir(), windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
    c.stdout.pipe(log, { end: false }); c.stderr.pipe(log, { end: false });
    c.once('error', rej); c.once('spawn', () => res(c));
  });
}

function waitReady(timeoutMs = 25000) {
  const end = Date.now() + timeoutMs;
  return new Promise((res, rej) => {
    const retry = () => (Date.now() > end ? rej(new Error('Serverul nu a pornit la timp.')) : setTimeout(tick, 200));
    const tick = () => {
      const req = http.get({ host: '127.0.0.1', port, path: '/api/info', timeout: 1000 }, r => { r.resume(); res(); });
      req.on('error', retry); req.on('timeout', () => { req.destroy(); retry(); });
    };
    tick();
  });
}

async function startServer() {
  const cfg = loadCfg();
  fs.mkdirSync(dataDir(), { recursive: true });
  port = await pickPort(cfg.port || 8000);
  const env = { ...process.env, PORT: String(port), BIBLESHOW_DATA: dataDir(), PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' };
  if (cfg.bible && fs.existsSync(cfg.bible)) env.BIBLE_FILE = cfg.bible; else delete env.BIBLE_FILE;
  const log = fs.createWriteStream(logFile(), { flags: 'w' });
  const sc = serverCommand();
  let child = null, lastErr = null;
  for (const cmd of sc.cmds) { try { child = await spawnOne(cmd, sc.args, env, log); break; } catch (e) { lastErr = e; } }
  if (!child) throw new Error('Nu pot porni serverul (' + (lastErr && lastErr.message) + ').\nInstalează Python 3 + Flask sau folosește varianta împachetată (README).');
  server = child;
  const exited = new Promise((_, rej) => child.once('exit', code =>
    rej(new Error(`Serverul s-a oprit (cod ${code}).\n\n${tail(logFile())}`))));
  child.on('exit', () => {
    if (server === child) {
      server = null;
      if (!quitting && !restarting) { dialog.showErrorBox('Scriptona', 'Serverul s-a oprit neașteptat.\n\n' + tail(logFile())); app.quit(); }
    }
  });
  await Promise.race([waitReady(), exited]);
}

function stopServer() {
  return new Promise(res => {
    const c = server; if (!c) return res();
    server = null; c.once('exit', () => res());
    if (isWin) spawn('taskkill', ['/pid', String(c.pid), '/T', '/F'], { windowsHide: true }); else c.kill();
    setTimeout(res, 3000);
  });
}

async function restartServer() {
  restarting = true;
  try {
    await stopServer(); await startServer();
    if (panel) panel.loadURL(url('/'));
    if (live) live.loadURL(url('/live'));
  } catch (e) { dialog.showErrorBox('Scriptona', String(e.message || e)); } finally { restarting = false; }
}

// ---------------------------------------------------------------- ferestre
const webPrefs = { contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false };

function createPanel() {
  panel = new BrowserWindow({ width: 1480, height: 900, minWidth: 360, minHeight: 500, backgroundColor: '#0a1120',
    title: 'Scriptona', icon: iconPath(), autoHideMenuBar: true, show: false, webPreferences: webPrefs });
  panel.once('ready-to-show', () => panel.show());
  panel.loadURL(url('/'));
  panel.webContents.setWindowOpenHandler(({ url: u }) => {      // butonul „⛶ /live” din panou
    if (/\/live(\?|$)/.test(u)) openLive();
    else if (/^https?:/.test(u)) shell.openExternal(u);
    return { action: 'deny' };
  });
  panel.on('closed', () => { panel = null; if (live) live.close(); });
}

function targetDisplay() {
  const cfg = loadCfg(), ds = screen.getAllDisplays();
  if (cfg.display === 0) return null;                            // fereastră normală
  const chosen = ds.find(d => d.id === cfg.display);
  if (chosen) return chosen;
  const primary = screen.getPrimaryDisplay();
  return ds.find(d => d.id !== primary.id) || null;              // automat: primul monitor extern
}

function openLive() {
  if (live) { live.focus(); return; }
  const d = targetDisplay();
  const opts = { backgroundColor: '#000000', title: 'Scriptona – Live', icon: iconPath(), autoHideMenuBar: true, show: false, webPreferences: webPrefs };
  if (d) Object.assign(opts, { x: d.bounds.x, y: d.bounds.y, width: d.bounds.width, height: d.bounds.height, frame: false });
  else Object.assign(opts, { width: 1280, height: 720 });
  live = new BrowserWindow(opts);
  live.setMenuBarVisibility(false);
  live.once('ready-to-show', () => { live.show(); if (d) live.setFullScreen(true); });
  live.loadURL(url('/live'));
  live.on('closed', () => { live = null; buildMenu(); });
  buildMenu();
}

function setDisplay(v) {
  const c = loadCfg(); if (v === undefined) delete c.display; else c.display = v; saveCfg(c);
  if (live) { live.once('closed', openLive); live.close(); } else buildMenu();
}

// ---------------------------------------------------------------- meniu și acțiuni
async function chooseBible() {
  const r = await dialog.showOpenDialog(panel, { title: 'Alege fișierul Bibliei', properties: ['openFile'],
    filters: [{ name: 'Biblie (XML Zefania / JSON)', extensions: ['xml', 'json'] }] });
  if (r.canceled || !r.filePaths[0]) return;
  const src = r.filePaths[0], dst = path.join(dataDir(), path.basename(src));
  try { if (path.resolve(src) !== path.resolve(dst)) fs.copyFileSync(src, dst); }
  catch (e) { dialog.showErrorBox('Scriptona', 'Nu pot copia fișierul: ' + e.message); return; }
  const cfg = loadCfg(); cfg.bible = dst; saveCfg(cfg);
  await restartServer();
}

function about() {
  dialog.showMessageBox(panel || undefined, { type: 'info', title: 'Scriptona', message: 'Scriptona ' + app.getVersion(),
    detail: `Electron ${process.versions.electron} · Chromium ${process.versions.chrome}\nDate: ${dataDir()}` });
}

function buildMenu() {
  const cfg = loadCfg(), ds = screen.getAllDisplays(), primary = screen.getPrimaryDisplay();
  const displayItems = [
    { label: 'Automat (monitor extern, dacă există)', type: 'radio', checked: cfg.display === undefined, click: () => setDisplay(undefined) },
    ...ds.map((d, i) => ({ label: `Ecran ${i + 1} — ${d.bounds.width}×${d.bounds.height}${d.id === primary.id ? ' (principal)' : ''}`,
      type: 'radio', checked: cfg.display === d.id, click: () => setDisplay(d.id) })),
    { label: 'Fereastră normală (fără ecran dedicat)', type: 'radio', checked: cfg.display === 0, click: () => setDisplay(0) }];
  const tpl = [
    ...(process.platform === 'darwin' ? [{ role: 'appMenu' }] : []),
    { label: 'Fișier', submenu: [
      { label: 'Alege Biblia…', click: chooseBible },
      { label: 'Deschide folderul de date', click: () => shell.openPath(dataDir()) },
      { label: 'Repornește serverul', click: restartServer },
      { type: 'separator' }, { role: 'quit', label: 'Ieșire' }] },
    { label: 'Proiecție', submenu: [
      { label: live ? 'Închide proiecția' : 'Deschide proiecția', accelerator: 'CmdOrCtrl+L', click: () => (live ? live.close() : openLive()) },
      { label: 'Fullscreen proiecție', accelerator: 'F11', enabled: !!live, click: () => live && live.setFullScreen(!live.isFullScreen()) },
      { label: 'Ecran pentru proiecție', submenu: displayItems },
      { label: 'Deschide proiecția la pornire', type: 'checkbox', checked: cfg.autoLive !== false,
        click: m => { const c = loadCfg(); c.autoLive = m.checked; saveCfg(c); } }] },
    { label: 'Vizualizare', submenu: [
      { label: 'Reîncarcă panoul', accelerator: 'CmdOrCtrl+R', click: () => panel && panel.reload() },
      { role: 'zoomIn' }, { role: 'zoomOut' }, { role: 'resetZoom' },
      { role: 'toggleDevTools', label: 'Instrumente dezvoltator' }] },
    { label: 'Ajutor', submenu: [{ label: 'Jurnalul serverului', click: () => shell.openPath(logFile()) }, { label: 'Despre', click: about }] }];
  Menu.setApplicationMenu(Menu.buildFromTemplate(tpl));
}

// ---------------------------------------------------------------- pornire / oprire
async function main() {
  buildMenu();
  screen.on('display-added', buildMenu); screen.on('display-removed', buildMenu);
  try { await startServer(); }
  catch (e) { dialog.showErrorBox('Scriptona – serverul nu a pornit', String(e.message || e)); app.quit(); return; }
  createPanel();
  if (loadCfg().autoLive !== false) openLive();
}

if (!app.requestSingleInstanceLock()) { app.quit(); }
else {
  app.on('second-instance', () => { if (panel) { if (panel.isMinimized()) panel.restore(); panel.focus(); } });
  app.whenReady().then(main);
  app.on('window-all-closed', () => app.quit());
  app.on('before-quit', () => { quitting = true; stopServer(); });
}
