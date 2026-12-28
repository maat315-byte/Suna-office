#!/usr/bin/env node
// 영상 편집 피드백 페이지 서버
// - 이 컴퓨터(127.0.0.1)에서만 열립니다. 다른 기기에서는 접속할 수 없습니다.
// - 영상: ./컨펌본 폴더   피드백: ./feedback.json
// - 실행: node server.js   (옵션: --videos 폴더 --feedback 파일 --port 번호)
'use strict';

const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const ROOT = __dirname;
const argv = process.argv.slice(2);
function opt(name, def) {
  const i = argv.indexOf('--' + name);
  return i >= 0 && argv[i + 1] ? argv[i + 1] : def;
}

const VIDEO_DIR = path.resolve(opt('videos', path.join(ROOT, '컨펌본')));
const FEEDBACK_FILE = path.resolve(opt('feedback', path.join(ROOT, 'feedback.json')));
const PORT = Number(opt('port', process.env.PORT || 4321));
const HOST = '127.0.0.1';
const INDEX_HTML = path.join(ROOT, 'public', 'index.html');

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
  // 이 컴퓨터의 브라우저 주소로 들어온 요청만 받습니다.
  const host = req.headers.host || '';
  if (host !== `127.0.0.1:${PORT}` && host !== `localhost:${PORT}`) {
    return send(res, 403, { error: '이 컴퓨터에서만 열 수 있습니다.' });
  }

  const url = new URL(req.url, `http://${host}`);
  const parts = url.pathname.split('/').filter(Boolean).map(decodeURIComponent);

  if (req.method === 'GET' && url.pathname === '/') {
    return send(res, 200, fs.readFileSync(INDEX_HTML), 'text/html; charset=utf-8');
  }

  if (req.method === 'GET' && url.pathname === '/api/videos') {
    return send(res, 200, { folder: VIDEO_DIR, videos: listVideos() });
  }

  if (req.method === 'GET' && parts[0] === 'video' && parts.length === 2) {
    const file = videoPath(parts[1]);
    if (!file) return send(res, 404, { error: '영상을 찾을 수 없습니다.' });
    return streamVideo(req, res, file);
  }

  if (parts[0] === 'api' && parts[1] === 'feedback') {
    if (req.method === 'GET' && parts.length === 2) {
      return send(res, 200, loadFeedback());
    }

    if (req.method === 'POST' && parts.length === 2) {
      const body = await readBody(req);
      const note = String(body.note || '').trim();
      const time = Number(body.time);
      if (!note) return send(res, 400, { error: '메모가 비어 있습니다.' });
      if (!videoPath(body.video)) return send(res, 400, { error: '영상을 찾을 수 없습니다.' });
      if (!Number.isFinite(time) || time < 0) return send(res, 400, { error: '시간이 올바르지 않습니다.' });
      const data = loadFeedback();
      const item = {
        id: crypto.randomUUID().slice(0, 8),
        video: body.video,
        time: Math.round(time * 100) / 100,
        timecode: timecode(time),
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
      : '서버 오류가 났습니다.';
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
  console.log(`  주소:   http://${HOST}:${PORT}`);
  console.log(`  영상:   ${VIDEO_DIR}`);
  console.log(`  피드백: ${FEEDBACK_FILE}`);
  console.log('끄려면 이 창에서 Ctrl+C 를 누르세요.\n');
  if (argv.includes('--open')) openBrowser(`http://${HOST}:${PORT}`);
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
