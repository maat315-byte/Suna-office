#!/usr/bin/env node
// 영상 편집 피드백 페이지 서버
// - 기본: 이 컴퓨터(127.0.0.1)에서만 열립니다. 다른 기기에서는 접속할 수 없습니다.
// - 핸드폰 모드(--phone): 같은 와이파이의 기기도 접속 코드가 든 주소로 열 수 있습니다.
// - 영상: ./컨펌본 폴더   피드백: ./feedback.json
// - 실행: node server.js   (옵션: --phone --open --videos 폴더 --feedback 파일 --port 번호)
'use strict';

const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const os = require('os');

const ROOT = __dirname;
const argv = process.argv.slice(2);
function opt(name, def) {
  const i = argv.indexOf('--' + name);
  return i >= 0 && argv[i + 1] ? argv[i + 1] : def;
}

const VIDEO_DIR = path.resolve(opt('videos', path.join(ROOT, '컨펌본')));
const FEEDBACK_FILE = path.resolve(opt('feedback', path.join(ROOT, 'feedback.json')));
const PORT = Number(opt('port', process.env.PORT || 4321));
const PHONE = argv.includes('--phone');
const HOST = PHONE ? '0.0.0.0' : '127.0.0.1';
const KEY_FILE = path.join(ROOT, '.phone-key');
const INDEX_HTML = path.join(ROOT, 'public', 'index.html');
// 그림 교체용으로 올린 이미지가 저장되는 폴더 (feedback.json 옆)
const ATTACH_DIR = path.join(path.dirname(FEEDBACK_FILE), '첨부');

// 피드백 종류
const TYPES = {
  memo: '메모',
  cut: '구간 삭제',
  image: '그림 교체',
  audio: '오디오 수정',
};
const AUDIO_ACTIONS = {
  volume_down: '소리 줄이기',
  volume_up: '소리 키우기',
  mute: '소리 없애기',
  music_change: '배경음악 바꾸기',
  noise: '잡음 제거',
  narration: '내레이션 다시',
  other: '기타',
};
const IMAGE_TYPES = {
  '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
  '.webp': 'image/webp', '.gif': 'image/gif', '.heic': 'image/heic',
};

const VIDEO_TYPES = {
  '.mp4': 'video/mp4',
  '.m4v': 'video/mp4',
  '.mov': 'video/mp4', // H.264 .mov는 이 형식으로 보내야 크롬에서도 재생됩니다
  '.webm': 'video/webm',
};

// ---------- 피드백 파일 ----------

function loadFeedback() {
  let text;
  try {
    text = fs.readFileSync(FEEDBACK_FILE, 'utf8');
  } catch (e) {
    if (e.code === 'ENOENT') return { version: 1, updatedAt: null, items: [] };
    throw e;
  }
  // 파일이 깨져 있으면 덮어쓰지 않도록 여기서 오류를 냅니다.
  const data = JSON.parse(text);
  if (!Array.isArray(data.items)) data.items = [];
  return data;
}

function saveFeedback(data) {
  data.version = 1;
  data.updatedAt = new Date().toISOString();
  data.items.sort((a, b) =>
    a.video === b.video ? a.time - b.time : a.video.localeCompare(b.video, 'ko'));
  const tmp = FEEDBACK_FILE + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2) + '\n', 'utf8');
  fs.renameSync(tmp, FEEDBACK_FILE);
  return data;
}

function timecode(sec) {
  const s = Math.floor(sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const mm = String(m).padStart(2, '0');
  const ss = String(r).padStart(2, '0');
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

// ---------- 영상 목록 ----------

function listVideos() {
  if (!fs.existsSync(VIDEO_DIR)) return [];
  return fs.readdirSync(VIDEO_DIR, { withFileTypes: true })
    .filter((d) => d.isFile() && !d.name.startsWith('.') &&
      VIDEO_TYPES[path.extname(d.name).toLowerCase()])
    .map((d) => {
      const st = fs.statSync(path.join(VIDEO_DIR, d.name));
      return { name: d.name, size: st.size, modified: st.mtime.toISOString() };
    })
    .sort((a, b) => a.name.localeCompare(b.name, 'ko'));
}

function videoPath(name) {
  if (!name || name !== path.basename(name) || name.startsWith('.')) return null;
  if (!VIDEO_TYPES[path.extname(name).toLowerCase()]) return null;
  const p = path.join(VIDEO_DIR, name);
  return fs.existsSync(p) && fs.statSync(p).isFile() ? p : null;
}

// ---------- 핸드폰 모드: 접속 코드 ----------

function phoneKey() {
  try {
    const k = fs.readFileSync(KEY_FILE, 'utf8').trim();
    if (/^[a-z2-9]{10}$/.test(k)) return k;
  } catch {}
  const abc = 'abcdefghjkmnpqrstuvwxyz23456789';
  const k = Array.from(crypto.randomBytes(10), (b) => abc[b % abc.length]).join('');
  fs.writeFileSync(KEY_FILE, k + '\n', { mode: 0o600 });
  return k;
}
const KEY = PHONE ? phoneKey() : null;

// Tailscale 주소(100.64.0.0/10): 밖에서도(LTE/5G) 핸드폰에서 접속할 수 있는 주소
const isTailscale = (ip) => /^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./.test(ip);
const isHomeLan = (ip) => /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/.test(ip);

function phoneUrls() {
  const ips = Object.values(os.networkInterfaces()).flat()
    .filter((a) => a && a.family === 'IPv4' && !a.internal && (isTailscale(a.address) || isHomeLan(a.address)))
    .map((a) => a.address);
  // 밖에서도 되는 Tailscale 주소를 먼저 보여 줍니다.
  ips.sort((a, b) => isTailscale(b) - isTailscale(a));
  return ips.map((ip) => ({
    where: isTailscale(ip) ? '어디서나 (Tailscale)' : '같은 와이파이에서만',
    url: `http://${ip}:${PORT}/?key=${KEY}`,
  }));
}

function sameKey(a) {
  if (!KEY || typeof a !== 'string' || a.length !== KEY.length) return false;
  return crypto.timingSafeEqual(Buffer.from(a), Buffer.from(KEY));
}
function cookieKey(req) {
  const m = /(?:^|;\s*)fbkey=([a-z2-9]+)/.exec(req.headers.cookie || '');
  return m ? m[1] : null;
}
const isLoopback = (req) =>
  ['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(req.socket.remoteAddress);

// 코드를 계속 틀리는 기기는 10분 동안 막습니다.
const failures = new Map();
function blocked(ip) {
  const f = failures.get(ip);
  return f && f.count >= 20 && Date.now() - f.since < 10 * 60 * 1000;
}
function fail(ip) {
  const f = failures.get(ip);
  if (!f || Date.now() - f.since > 10 * 60 * 1000) failures.set(ip, { count: 1, since: Date.now() });
  else f.count++;
}

// true면 통과, false면 이미 응답을 보냈습니다.
function authorize(req, res, url) {
  const host = req.headers.host || '';
  if (isLoopback(req) && (host === `127.0.0.1:${PORT}` || host === `localhost:${PORT}`)) return true;
  if (!PHONE) { send(res, 403, { error: '이 컴퓨터에서만 열 수 있습니다.' }); return false; }

  const ip = req.socket.remoteAddress;
  if (blocked(ip)) { send(res, 429, { error: '잠시 후 다시 시도하세요.' }); return false; }
  if (sameKey(cookieKey(req))) return true;

  const given = url.searchParams.get('key');
  if (sameKey(given)) {
    // 한 번 코드로 들어오면 이 기기에 기억시키고, 주소창에서 코드는 지웁니다.
    res.writeHead(302, {
      'Set-Cookie': `fbkey=${KEY}; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000`,
      Location: url.pathname,
    });
    res.end();
    return false;
  }
  if (given !== null || url.pathname === '/') fail(ip);
  send(res, 403, '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">' +
    '<body style="font:16px sans-serif;padding:24px">접속 코드가 없거나 맞지 않습니다.<br>' +
    '컴퓨터의 검은 창에 나온 핸드폰 주소를 그대로 열어 주세요.</body>', 'text/html; charset=utf-8');
  return false;
}

// ---------- HTTP ----------

function send(res, status, body, type = 'application/json; charset=utf-8') {
  const buf = Buffer.isBuffer(body) ? body
    : Buffer.from(typeof body === 'string' ? body : JSON.stringify(body));
  res.writeHead(status, { 'Content-Type': type, 'Content-Length': buf.length, 'Cache-Control': 'no-store' });
  res.end(buf);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (c) => {
      size += c.length;
      if (size > 1e6) { reject(new Error('too large')); req.destroy(); return; }
      chunks.push(c);
    });
    req.on('end', () => {
      try { resolve(chunks.length ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : {}); }
      catch (e) { reject(e); }
    });
    req.on('error', reject);
  });
}

function readRaw(req, limit) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (c) => {
      size += c.length;
      if (size > limit) { reject(new Error('파일이 너무 큽니다 (40MB까지).')); req.destroy(); return; }
      chunks.push(c);
    });
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

function streamVideo(req, res, file) {
  const size = fs.statSync(file).size;
  const type = VIDEO_TYPES[path.extname(file).toLowerCase()];
  const range = /^bytes=(\d*)-(\d*)$/.exec(req.headers.range || '');
  if (!range) {
    res.writeHead(200, { 'Content-Type': type, 'Content-Length': size, 'Accept-Ranges': 'bytes' });
    fs.createReadStream(file).pipe(res);
    return;
  }
  let start = range[1] ? parseInt(range[1], 10) : 0;
  let end = range[2] ? parseInt(range[2], 10) : size - 1;
  if (!range[1] && range[2]) { start = Math.max(0, size - parseInt(range[2], 10)); end = size - 1; }
  end = Math.min(end, size - 1);
  if (start > end || start >= size) {
    res.writeHead(416, { 'Content-Range': `bytes */${size}` });
    res.end();
    return;
  }
  res.writeHead(206, {
    'Content-Type': type,
    'Content-Length': end - start + 1,
    'Content-Range': `bytes ${start}-${end}/${size}`,
    'Accept-Ranges': 'bytes',
  });
  fs.createReadStream(file, { start, end }).pipe(res);
}

async function handle(req, res) {
  const url = new URL(req.url, 'http://localhost');
  if (!authorize(req, res, url)) return;
  const parts = url.pathname.split('/').filter(Boolean).map(decodeURIComponent);

  if (req.method === 'GET' && url.pathname === '/') {
    return send(res, 200, fs.readFileSync(INDEX_HTML), 'text/html; charset=utf-8');
  }

  if (req.method === 'GET' && url.pathname === '/qrcode.js') {
    return send(res, 200, fs.readFileSync(path.join(ROOT, 'public', 'qrcode.js')), 'text/javascript; charset=utf-8');
  }

  if (req.method === 'GET' && url.pathname === '/api/info') {
    // 핸드폰 주소(접속 코드 포함)는 이 컴퓨터에서 연 화면에만 알려 줍니다.
    return send(res, 200, { phone: PHONE, phoneUrls: PHONE && isLoopback(req) ? phoneUrls() : [] });
  }

  if (req.method === 'POST' && url.pathname === '/api/upload-video') {
    // 핸드폰(또는 컴퓨터)에서 올린 영상을 컨펌본 폴더에 저장합니다. 큰 파일도 되도록 바로 디스크에 씁니다.
    const raw = path.basename(String(url.searchParams.get('name') || 'video.mp4'));
    const ext = path.extname(raw).toLowerCase();
    if (!VIDEO_TYPES[ext]) return send(res, 400, { error: '영상 파일(mp4, mov, m4v, webm)만 올릴 수 있습니다.' });
    const base = raw.slice(0, -ext.length).replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').replace(/^\.+/, '').slice(0, 80) || 'video';
    let name = base + ext;
    for (let n = 2; fs.existsSync(path.join(VIDEO_DIR, name)); n++) name = `${base} (${n})${ext}`;
    const tmp = path.join(VIDEO_DIR, `.upload-${crypto.randomBytes(4).toString('hex')}`);
    const LIMIT = 4 * 1024 ** 3;
    await new Promise((resolve, reject) => {
      let size = 0;
      const out = fs.createWriteStream(tmp);
      req.on('data', (c) => {
        size += c.length;
        if (size > LIMIT) { req.destroy(); out.destroy(); reject(new Error('파일이 너무 큽니다 (4GB까지).')); }
      });
      req.on('aborted', () => { out.destroy(); reject(new Error('업로드가 중간에 끊겼습니다.')); });
      out.on('finish', resolve);
      out.on('error', reject);
      req.pipe(out);
    }).catch((e) => { fs.rmSync(tmp, { force: true }); throw e; });
    if (!fs.statSync(tmp).size) { fs.rmSync(tmp, { force: true }); return send(res, 400, { error: '빈 파일입니다.' }); }
    fs.renameSync(tmp, path.join(VIDEO_DIR, name));
    return send(res, 201, { name });
  }

  if (req.method === 'GET' && url.pathname === '/api/videos') {
    return send(res, 200, { folder: VIDEO_DIR, videos: listVideos() });
  }

  if (req.method === 'GET' && parts[0] === 'video' && parts.length === 2) {
    const file = videoPath(parts[1]);
    if (!file) return send(res, 404, { error: '영상을 찾을 수 없습니다.' });
    return streamVideo(req, res, file);
  }

  if (req.method === 'POST' && url.pathname === '/api/upload') {
    const ext = path.extname(String(url.searchParams.get('name') || '')).toLowerCase();
    if (!IMAGE_TYPES[ext]) return send(res, 400, { error: '그림 파일(png, jpg, webp, gif, heic)만 올릴 수 있습니다.' });
    const buf = await readRaw(req, 40e6);
    if (!buf.length) return send(res, 400, { error: '빈 파일입니다.' });
    fs.mkdirSync(ATTACH_DIR, { recursive: true });
    const stamp = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
    const name = `${stamp}_${crypto.randomBytes(3).toString('hex')}${ext}`;
    fs.writeFileSync(path.join(ATTACH_DIR, name), buf);
    return send(res, 201, { image: name });
  }

  if (req.method === 'GET' && parts[0] === '첨부' && parts.length === 2) {
    const name = path.basename(parts[1]);
    const file = path.join(ATTACH_DIR, name);
    const type = IMAGE_TYPES[path.extname(name).toLowerCase()];
    if (name !== parts[1] || !type || !fs.existsSync(file)) return send(res, 404, { error: 'not found' });
    return send(res, 200, fs.readFileSync(file), type);
  }

  if (parts[0] === 'api' && parts[1] === 'feedback') {
    if (req.method === 'GET' && parts.length === 2) {
      return send(res, 200, loadFeedback());
    }

    if (req.method === 'POST' && parts.length === 2) {
      const body = await readBody(req);
      const type = TYPES[body.type] ? body.type : 'memo';
      const note = String(body.note || '').trim();
      const time = Number(body.time);
      const end = body.end == null || body.end === '' ? null : Number(body.end);
      if (!videoPath(body.video)) return send(res, 400, { error: '영상을 찾을 수 없습니다.' });
      if (!Number.isFinite(time) || time < 0) return send(res, 400, { error: '시간이 올바르지 않습니다.' });
      if (end !== null && (!Number.isFinite(end) || end <= time)) {
        return send(res, 400, { error: '끝 시간은 시작 시간보다 뒤여야 합니다.' });
      }
      if (type === 'memo' && !note) return send(res, 400, { error: '메모가 비어 있습니다.' });
      if (type === 'cut' && end === null) return send(res, 400, { error: '지울 구간의 끝 시간을 정해 주세요.' });
      const audioAction = type === 'audio' ? (AUDIO_ACTIONS[body.audioAction] ? body.audioAction : 'other') : null;
      if (type === 'audio' && audioAction === 'other' && !note) {
        return send(res, 400, { error: '어떻게 고칠지 메모를 써 주세요.' });
      }
      let image = null;
      if (type === 'image') {
        if (body.image) {
          image = path.basename(String(body.image));
          if (!fs.existsSync(path.join(ATTACH_DIR, image))) return send(res, 400, { error: '첨부한 그림을 찾을 수 없습니다.' });
        }
        if (!image && !note) return send(res, 400, { error: '바꿀 그림을 첨부하거나 메모를 써 주세요.' });
      }
      const r2 = (n) => Math.round(n * 100) / 100;
      const data = loadFeedback();
      const item = {
        id: crypto.randomUUID().slice(0, 8),
        video: body.video,
        type,
        typeLabel: TYPES[type],
        time: r2(time),
        timecode: timecode(time),
        end: end === null ? null : r2(end),
        endTimecode: end === null ? null : timecode(end),
        audioAction,
        audioActionLabel: audioAction ? AUDIO_ACTIONS[audioAction] : null,
        image: image ? `첨부/${image}` : null,
        note,
        createdAt: new Date().toISOString(),
        done: false,
        doneAt: null,
        doneNote: null,
      };
      data.items.push(item);
      saveFeedback(data);
      return send(res, 201, item);
    }

    if ((req.method === 'PATCH' || req.method === 'DELETE') && parts.length === 3) {
      const data = loadFeedback();
      const idx = data.items.findIndex((it) => it.id === parts[2]);
      if (idx < 0) return send(res, 404, { error: '피드백을 찾을 수 없습니다.' });
      if (req.method === 'DELETE') {
        data.items.splice(idx, 1);
        saveFeedback(data);
        return send(res, 200, { ok: true });
      }
      const body = await readBody(req);
      const item = data.items[idx];
      if (typeof body.note === 'string' && body.note.trim()) item.note = body.note.trim();
      if (typeof body.done === 'boolean') {
        item.done = body.done;
        item.doneAt = body.done ? (item.doneAt || new Date().toISOString()) : null;
        if (!body.done) item.doneNote = null;
      }
      saveFeedback(data);
      return send(res, 200, item);
    }
  }

  send(res, 404, { error: 'not found' });
}

const server = http.createServer((req, res) => {
  handle(req, res).catch((e) => {
    console.error(e);
    const msg = e instanceof SyntaxError
      ? 'feedback.json 파일 형식이 깨져 있습니다. 파일을 확인해 주세요.'
      : /^(파일이 너무|업로드가)/.test(e.message) ? e.message : '서버 오류가 났습니다.';
    if (!res.headersSent) send(res, 500, { error: msg });
    else res.end();
  });
});

server.on('error', (e) => {
  if (e.code === 'EADDRINUSE') {
    console.error(`\n${PORT}번 포트를 이미 쓰고 있습니다. 피드백 페이지가 이미 켜져 있는지 확인하거나,`);
    console.error(`다른 번호로 실행하세요: node server.js --port 4322\n`);
  } else {
    console.error(e);
  }
  process.exit(1);
});

fs.mkdirSync(VIDEO_DIR, { recursive: true });
server.listen(PORT, HOST, () => {
  console.log('\n영상 피드백 페이지가 켜졌습니다.');
  console.log(`  주소:   http://127.0.0.1:${PORT}`);
  console.log(`  영상:   ${VIDEO_DIR}`);
  console.log(`  피드백: ${FEEDBACK_FILE}`);
  console.log(`  첨부:   ${ATTACH_DIR}`);
  if (PHONE) {
    const urls = phoneUrls();
    console.log('\n[핸드폰 모드] 핸드폰에서 아래 주소를 여세요.');
    if (urls.length) urls.forEach((u) => console.log(`  ${u.where}: ${u.url}`));
    else console.log('  (주소를 찾지 못했습니다. 컴퓨터가 와이파이/공유기나 Tailscale에 연결돼 있는지 확인하세요.)');
    if (!urls.some((u) => u.where.includes('Tailscale'))) {
      console.log('  밖에서도 쓰려면 컴퓨터와 핸드폰에 Tailscale을 설치하고 같은 계정으로 로그인한 뒤 다시 켜세요.');
    }
    console.log('  이 주소에는 접속 코드가 들어 있습니다. 다른 사람에게 보내지 마세요.');
  }
  console.log('끄려면 이 창에서 Ctrl+C 를 누르세요.\n');
  if (argv.includes('--open')) openBrowser(`http://127.0.0.1:${PORT}`);
});

// 서버가 켜진 뒤 기본 브라우저로 페이지를 엽니다 (Mac / Windows / Linux).
function openBrowser(url) {
  const { spawn } = require('child_process');
  const [cmd, args] =
    process.platform === 'win32' ? ['cmd', ['/c', 'start', '', url]] :
    process.platform === 'darwin' ? ['open', [url]] : ['xdg-open', [url]];
  try {
    spawn(cmd, args, { stdio: 'ignore', detached: true })
      .on('error', () => console.log(`브라우저에서 ${url} 을 열어 주세요.`))
      .unref();
  } catch {
    console.log(`브라우저에서 ${url} 을 열어 주세요.`);
  }
}
