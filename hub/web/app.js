/* ORB web interface: orb, dashboard, voice, gestures, settings. Served by the hub at /ui/. */
(() => {
'use strict';

// ---------- small helpers ----------
const $ = (s, r = document) => r.querySelector(s);
const h = (tag, props = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) e.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid != null) e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return e;
};
const clear = (e) => { while (e.firstChild) e.removeChild(e.firstChild); };

const S = {
  token: localStorage.getItem('orb_token') || '',
  devices: [], mode: 9, emotion: 'calm', random: false, dash: true, ttsServer: false,
  session: localStorage.getItem('orb_session') || (crypto.randomUUID ? crypto.randomUUID() : String(Date.now())),
};
localStorage.setItem('orb_session', S.session);

async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch(path, {
    method,
    headers: { 'X-Hub-Token': S.token, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch (e) { /* no body */ }
  if (!res.ok) {
    const d = data && data.detail;
    const err = new Error((d && d.message) || res.statusText || 'Request failed');
    err.code = d && d.code; err.status = res.status;
    throw err;
  }
  return data;
}

let toastTimer = 0;
function toast(msg) {
  const t = $('#toast'); t.textContent = msg; t.style.display = 'block';
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.style.display = 'none'; }, 3600);
}
function setStatus(msg) { $('#status').textContent = msg || ''; }

// ---------- orb engine ----------
const ORBS = [
  ['Dionysus', 'Joy', '#ffa21f', 'joy'], ['Antares', 'Anger & Fury', '#ff4430', 'anger'],
  ['Mara', 'Sadness & Grief', '#3b66ff', 'sadness'], ['Astraea', 'Calm & Serenity', '#2fe3b0', 'calm'],
  ['Freya', 'Love & Devotion', '#ff3fa8', 'love'], ['Nova', 'Surprise & Shock', '#3fb6ff', 'surprise'],
  ['Hydra', 'Fear & Dread', '#a35bff', 'fear'], ['Zosma', 'Confusion & Disorientation', '#d04bff', 'confusion'],
  ['Sirius', 'Curiosity & Exploration', '#33c9ff', 'curiosity'],
];
const EMO = { surprise: { T: 2.6, s: 1.8 }, fear: { T: 3, s: 1.2 }, calm: { T: 8, s: .5 }, anger: { T: 2.2, s: 2.2 },
  sadness: { T: 9, s: .35 }, joy: { T: 3.2, s: 1.4 }, confusion: { T: 4, s: 2 }, love: { T: 5, s: .8 }, curiosity: { T: 4.5, s: 1.1 } };
let IMGS = [];
fetch('/ui/orb_images.json').then((r) => r.json()).then((d) => {
  IMGS = d.map((pair) => pair.map((src) => { const i = new Image(); i.src = src; return i; }));
}).catch(() => toast('Could not load the orb images'));

const cv = $('#orb'), ctx = cv.getContext('2d');
let W, H, SZ, CX, CY, BG;
function resize() {
  const d = Math.min(devicePixelRatio || 1, 2);
  W = innerWidth; H = innerHeight; cv.width = W * d; cv.height = H * d; ctx.setTransform(d, 0, 0, d, 0, 0);
  SZ = Math.max(240, Math.min(W * .9, H * .8, 780)); CX = W / 2; CY = H * .44;
  BG = ctx.createRadialGradient(CX, CY, 0, CX, CY, Math.max(W, H) * .7);
  BG.addColorStop(0, '#0a1120'); BG.addColorStop(1, '#04060c');
}
addEventListener('resize', resize); resize();

let cur = 3, prev = 3, mix = 1, ph = 0, spin = 0, boost = 0, flash = 0, pop = 0, jit = 0, peaked = false, nextR = 0, last = 0;
const rip = [], SP = [];
for (let i = 0; i < 80; i++) SP.push({ a: Math.random() * 6.28, v: (.25 + Math.random() * .7) * (Math.random() < .5 ? -1 : 1), r: .5 + Math.random() * .24, y: .25 + Math.random() * .55, t: Math.random() * 3.14 });
const ripple = () => rip.push(0);
const FX = [() => { flash = 1; }, ripple, () => { boost = 5; }, () => { pop = .14; }, () => { jit = 1; }, () => { ph = Math.PI; }, () => { flash = .7; ripple(); boost = 3; }];

function setOrb(i) {
  if (i !== cur) { prev = cur; cur = i; mix = 0; }
  flash = 1; pop = .1; ripple(); renderHeader();
}
function setOrbByEmotion(e) {
  S.emotion = EMO[e] ? e : 'calm';
  const i = ORBS.findIndex((o) => o[3] === S.emotion);
  setOrb(i < 0 ? 3 : i);
}
function setMode(k) {
  S.mode = k;
  if (k < 9) setOrb(k); else setOrbByEmotion(S.emotion);
  renderModes();
}
function renderHeader() {
  $('#orbname').textContent = (S.mode === 9 ? 'Emotion · ' : '') + ORBS[cur][0];
  $('#orbsub').textContent = ORBS[cur][1];
  document.documentElement.style.setProperty('--ac', ORBS[cur][2]);
}
function renderModes() {
  const bar = $('#modes'); clear(bar);
  ORBS.forEach((o, k) => bar.append(h('button', { class: S.mode === k ? 'on' : '', title: o[1], onclick: () => setMode(k) }, h('i', { style: 'background:' + o[2] }), o[0])));
  bar.append(h('button', { class: S.mode === 9 ? 'on' : '', onclick: () => setMode(9) }, '✦ Emotion'));
}

function pic(im, r, s, a) {
  if (!im || !im.complete || a <= 0) return;
  ctx.save(); ctx.rotate(r); ctx.globalAlpha = Math.min(1, a); ctx.drawImage(im, -SZ * s / 2, -SZ * s / 2, SZ * s, SZ * s); ctx.restore();
}
function drawOrb(i, a, p, t) {
  if (!IMGS[i]) return;
  const [A, B] = IMGS[i], c = ORBS[i][2], f = 1 + flash * .2;
  ctx.globalAlpha = Math.min(1, a * (.3 + .25 * p + flash * .3));
  const g = ctx.createRadialGradient(0, 0, 0, 0, 0, SZ * .8);
  g.addColorStop(0, c + '00'); g.addColorStop(.38, c + '00'); g.addColorStop(.5, c + '55'); g.addColorStop(1, c + '00');
  ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0, SZ * .8, 0, 6.3); ctx.fill();
  pic(A, Math.sin(t * .5) * .1, 1 + .03 * Math.sin(t * 1.1), a * (1 - p) * f);
  pic(A, -Math.sin(t * .4) * .15, 1.1, a * (1 - p) * .22);
  pic(B, spin * .5, 1.02 + .07 * p, a * p * .85 * f);
  pic(B, -spin * .3, 1.14, a * p * .18 * f);
  ctx.fillStyle = c;
  SP.forEach((q) => {
    const x = Math.cos(q.a) * q.r * SZ, y = Math.sin(q.a) * q.r * SZ * q.y, cs = Math.cos(q.t), sn = Math.sin(q.t), d = (Math.sin(q.a) + 1) / 2;
    ctx.globalAlpha = Math.min(1, a * (.25 + .6 * d)); ctx.beginPath(); ctx.arc(x * cs - y * sn, x * sn + y * cs, (1 + 2 * d) * SZ / 400, 0, 6.3); ctx.fill();
  });
}
function frame(ms) {
  const t = ms / 1000, dt = Math.min(t - last, .05); last = t;
  const P = S.mode === 9 ? EMO[S.emotion] : { T: 6, s: 1 };
  ph += dt * 6.2832 / P.T; const p = (1 - Math.cos(ph)) / 2;
  if (p > .985 && !peaked) { peaked = true; ripple(); } if (p < .5) peaked = false;
  boost *= Math.pow(.15, dt); flash *= Math.pow(.05, dt); pop *= Math.pow(.02, dt); jit *= Math.pow(.02, dt);
  spin += dt * (P.s + boost); mix = Math.min(1, mix + dt / .9);
  SP.forEach((q) => { q.a += dt * q.v * (P.s + boost); });
  if (S.random && t > nextR) { FX[Math.random() * FX.length | 0](); nextR = t + 1.2 + Math.random() * 2.6; }
  const e = mix < 1 ? mix * mix * (3 - 2 * mix) : 1, j = jit * 8 + (S.mode === 9 && S.emotion === 'fear' ? 1.5 : 0);
  ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = 1; ctx.fillStyle = BG; ctx.fillRect(0, 0, W, H);
  ctx.globalCompositeOperation = 'lighter';
  ctx.save(); ctx.translate(CX + (Math.random() - .5) * j, CY + (Math.random() - .5) * j);
  const sc = 1 + .025 * Math.sin(t * 1.3) + pop + .06 * Math.sin(Math.PI * e); ctx.scale(sc, sc);
  if (mix < 1) drawOrb(prev, 1 - e, p, t); drawOrb(cur, e, p, t);
  ctx.restore();
  for (let k = rip.length - 1; k >= 0; k--) {
    rip[k] += dt / 1.6; if (rip[k] >= 1) { rip.splice(k, 1); continue; }
    ctx.globalAlpha = (1 - rip[k]) * .6; ctx.strokeStyle = ORBS[cur][2]; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(CX, CY, SZ * (.3 + .75 * rip[k]), 0, 6.3); ctx.stroke();
  }
  requestAnimationFrame(frame);
}

// ---------- devices and dashboard ----------
function caps(d) { return d.capabilities || []; }
async function sendCommand(id, action, params = {}) {
  try {
    const cmd = await api('/commands', { method: 'POST', body: { device_id: id, action, params, source: 'ui' } });
    toast(`${action}: ${cmd.status}${cmd.error ? ' (' + cmd.error.replace(/_/g, ' ') + ')' : ''}`);
  } catch (e) { toast(`${action} failed: ${e.message}`); }
  scheduleRefresh();
}
function button(label, fn, cls = '') { return h('button', { class: cls, onclick: fn }, label); }

function deviceCard(d) {
  const st = d.state || {}, c = caps(d);
  const asleep = d.status === 'offline' ? false : !!st.asleep;
  const acts = [];
  if (st.locked && c.includes('unlock')) acts.push(button('Unlock', () => {
    const pin = prompt('PIN or passcode digits (leave empty if the screen has none)');
    if (pin === null) return;
    sendCommand(d.id, 'unlock', pin.trim() ? { pin: pin.trim() } : {});
  }));
  else if (c.includes('lock')) acts.push(button('Lock', () => sendCommand(d.id, 'lock')));
  if (c.includes('mute')) acts.push(st.muted ? button('Unmute', () => sendCommand(d.id, 'unmute')) : button('Mute', () => sendCommand(d.id, 'mute')));
  if (c.includes('volume_up')) { acts.push(button('Vol −', () => sendCommand(d.id, 'volume_down'))); acts.push(button('Vol +', () => sendCommand(d.id, 'volume_up'))); }
  if (asleep && c.includes('wake')) acts.push(button('Wake', () => sendCommand(d.id, 'wake')));
  else if (c.includes('sleep')) acts.push(button('Sleep', () => sendCommand(d.id, 'sleep')));
  if (c.includes('shutdown')) acts.push(button('Shut down', () => { if (confirm(`Shut down ${d.name}?`)) sendCommand(d.id, 'shutdown'); }, 'danger'));

  const volume = st.muted ? 0 : (typeof st.volume === 'number' ? st.volume : null);
  const kids = [
    h('div', { class: 'head' },
      h('div', {}, h('div', { class: 'name' }, d.name), h('small', {}, `${d.type} · ${d.os} · ${d.driver.replace('_', ' ')}`)),
      h('span', { class: 'pill ' + (d.status === 'online' ? 'ok' : 'zz') }, d.status.toUpperCase())),
    h('div', { class: 'chips' },
      h('span', { class: 'chip' + (st.locked ? ' warn' : '') }, st.locked ? 'Locked' : 'Unlocked'),
      st.muted ? h('span', { class: 'chip' }, 'Muted') : null,
      st.powered_off ? h('span', { class: 'chip warn' }, 'Powered off') : null),
    d.battery != null ? [h('small', {}, `Battery ${d.battery}%`), h('div', { class: 'bar' }, h('u', { style: `width:${d.battery}%` }))] : null,
    volume != null ? [h('small', {}, st.muted ? 'Muted' : `Volume ${volume}%`), h('div', { class: 'bar' }, h('u', { style: `width:${volume}%` }))] : null,
    h('div', { class: 'acts' }, acts),
  ];
  if (c.includes('launch_app')) {
    const input = h('input', { type: 'text', placeholder: 'app: chrome, notepad, ms-settings:' });
    const run = (action) => { const v = input.value.trim(); if (!v) { toast('Type an app name first'); return; } sendCommand(d.id, action, { app: v }); };
    kids.push(h('div', { class: 'approw' }, input, button('Open', () => run('launch_app')), c.includes('kill_app') ? button('Close', () => run('kill_app')) : null));
  }
  kids.push(h('div', { class: 'acts' }, button('Remove', async () => {
    if (!confirm(`Remove ${d.name} from ORB?`)) return;
    try { await api(`/devices/${d.id}`, { method: 'DELETE' }); } catch (e) { toast(e.message); }
    scheduleRefresh();
  })));
  return h('div', { class: 'card' }, kids);
}
function renderDevices() {
  const grid = $('#grid'); clear(grid);
  const online = S.devices.filter((d) => d.status === 'online').length;
  $('#dsum').textContent = `${S.devices.length} devices · ${online} online`;
  S.devices.forEach((d) => grid.append(deviceCard(d)));
  grid.append(h('div', { class: 'addcard', onclick: openAddDevice }, '+ Add device'));
}
function setDash(show) { S.dash = show; $('#dash').classList.toggle('hidden', !show); }

async function refreshDevices() {
  try { S.devices = await api('/devices'); renderDevices(); }
  catch (e) { if (e.status === 401) { setStatus('Enter your hub token in Settings'); } else setStatus('Hub unreachable'); }
}
async function refreshLog() {
  try {
    const rows = await api('/commands?limit=6'); const box = $('#log'); clear(box);
    const names = Object.fromEntries(S.devices.map((d) => [d.id, d.name]));
    rows.forEach((r) => box.append(h('div', { class: 'logrow' },
      h('b', {}, `${names[r.device_id] || 'device'} → ${r.action}`), ' ',
      h('span', { class: 'pill ' + (r.status === 'acked' ? 'ok' : 'bad') }, r.status.toUpperCase()),
      h('div', {}, h('small', {}, `${new Date(r.created_at + 'Z').toLocaleTimeString()} · ${r.source} · risk ${r.risk}`)))));
    if (!rows.length) box.append(h('small', {}, 'No commands yet'));
  } catch (e) { /* shown elsewhere */ }
}
async function refreshRoom() {
  try {
    const rooms = await api('/room'); const box = $('#room'); clear(box);
    const ids = Object.keys(rooms);
    if (!ids.length) box.append(h('small', {}, 'No room node connected'));
    ids.forEach((id) => {
      const r = rooms[id];
      const line = [r.temperature != null ? `${r.temperature}°C` : null, r.humidity != null ? `${r.humidity}%` : null,
        r.motion != null ? (r.motion ? 'motion' : 'no motion') : null, r.light != null ? `light ${r.light}` : null].filter(Boolean).join(' · ');
      const row = h('div', { class: 'logrow' }, h('b', {}, id), h('div', {}, h('small', {}, line)));
      (r.relays || []).forEach((on, ch) => row.append(button(`Relay ${ch + 1}: ${on ? 'on' : 'off'}`, async () => {
        try { await api(`/room/${id}/relays/${ch}`, { method: 'POST', body: { on: !on } }); } catch (e) { toast(e.message); }
      }, on ? 'on' : '')));
      box.append(row);
    });
  } catch (e) { /* ignore */ }
}
async function refreshSuggestions() {
  try {
    const rows = await api('/assistant/suggestions'); const box = $('#sugg'); clear(box);
    if (!rows.length) box.append(h('small', {}, 'Habits appear after a few days of use'));
    rows.forEach((r) => box.append(h('div', { class: 'sugg' }, r.text)));
  } catch (e) { /* ignore */ }
}
let refreshTimer = 0;
function scheduleRefresh() {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(async () => { await refreshDevices(); refreshLog(); refreshRoom(); }, 300);
}

// ---------- modals ----------
function openModal(nodes) { const box = $('#mbox'); clear(box); nodes.forEach((n) => box.append(n)); $('#modal').classList.add('open'); }
function closeModal() { $('#modal').classList.remove('open'); }
$('#modal').addEventListener('click', (e) => { if (e.target.id === 'modal') closeModal(); });
const field = (label, input) => [h('label', {}, label), input];

function openAddDevice() {
  const codeBox = h('div', {});
  const winType = h('select', {}, h('option', { value: 'laptop' }, 'Laptop'), h('option', { value: 'pc' }, 'PC'));
  const aName = h('input', { type: 'text', placeholder: 'My phone' });
  const aType = h('select', {}, h('option', { value: 'phone' }, 'Phone'), h('option', { value: 'tablet' }, 'Tablet'));
  const aAddr = h('input', { type: 'text', placeholder: '192.168.1.20:5555' });
  const aCode = h('input', { type: 'text', placeholder: '6-digit pairing code (optional)', inputmode: 'numeric' });
  const oName = h('input', { type: 'text', placeholder: 'Name' });
  const oKind = h('select', {}, h('option', { value: 'virtual' }, 'Virtual test device'), h('option', { value: 'ios' }, 'iPhone / iPad (status only)'));
  const done = async (fn) => { try { await fn(); closeModal(); toast('Device added'); scheduleRefresh(); } catch (e) { toast(e.message); } };
  openModal([
    h('h3', {}, 'Add a device'),
    h('b', {}, 'Windows laptop or PC'),
    ...field('Type', winType),
    h('div', { class: 'row' }, button('Get pairing code', async () => {
      try {
        const r = await api('/devices/pair/start', { method: 'POST', body: { device_type: winType.value, os: 'windows' } });
        clear(codeBox); codeBox.append(h('div', { class: 'code' }, r.code),
          h('small', {}, 'On that computer, from the ORB folder with the venv active, run:'),
          h('div', {}, h('code', {}, `python -m agent_windows.main pair --code ${r.code}`)),
          h('small', {}, 'The code works once and expires in 5 minutes.'));
      } catch (e) { toast(e.message); }
    }, 'accent')), codeBox, h('hr'),
    h('b', {}, 'Android phone or tablet (over Wi-Fi, no app needed)'),
    ...field('Name', aName), ...field('Type', aType), ...field('Address shown in Wireless debugging', aAddr), ...field('Pairing code', aCode),
    h('div', { class: 'row' }, button('Add Android device', () => done(async () => {
      const body = { name: aName.value.trim(), type: aType.value, address: aAddr.value.trim() };
      if (aCode.value.trim()) await api('/devices/adb/pair', { method: 'POST', body: { ...body, pairing_code: aCode.value.trim() } });
      else await api('/devices/adb', { method: 'POST', body });
    }), 'accent')), h('hr'),
    h('b', {}, 'Other'), ...field('Name', oName), ...field('Kind', oKind),
    h('div', { class: 'row' }, button('Add', () => done(async () => {
      const name = oName.value.trim();
      if (oKind.value === 'ios') await api('/devices/ios-stub', { method: 'POST', body: { name, type: 'phone', os: 'ios' } });
      else await api('/devices/virtual', { method: 'POST', body: { name, type: 'tablet', os: 'android' } });
    })), button('Close', closeModal)),
  ]);
}

async function openSettings() {
  let providers = [];
  try { providers = await api('/providers'); } catch (e) { /* maybe no token yet */ }
  const cfg = (p) => providers.find((x) => x.purpose === p) || {};
  const tokenIn = h('input', { type: 'password', placeholder: 'HUB_API_TOKEN from your .env', value: S.token });
  const llmP = h('select', {}, ...['none', 'gemini', 'ollama'].map((v) => h('option', { value: v, selected: cfg('llm').provider === v }, v)));
  const llmModel = h('input', { type: 'text', placeholder: 'default model', value: cfg('llm').model || '' });
  const llmEnd = h('input', { type: 'text', placeholder: 'Ollama address (default http://127.0.0.1:11434)', value: cfg('llm').endpoint || '' });
  const llmKey = h('input', { type: 'password', placeholder: cfg('llm').has_key ? 'key saved (leave empty to keep)' : 'API key' });
  const ttsP = h('select', {}, ...['browser', 'elevenlabs'].map((v) => h('option', { value: v, selected: cfg('tts').provider === v }, v)));
  const ttsVoice = h('input', { type: 'text', placeholder: 'ElevenLabs voice id', value: cfg('tts').voice || '' });
  const ttsKey = h('input', { type: 'password', placeholder: cfg('tts').has_key ? 'key saved (leave empty to keep)' : 'API key' });
  const save = async (purpose, body) => {
    try { await api(`/providers/${purpose}`, { method: 'PUT', body }); toast('Saved'); closeModal(); loadProviders(); }
    catch (e) { toast(e.message); }
  };
  openModal([
    h('h3', {}, 'Settings'),
    ...field('Hub token (stored in this browser only)', tokenIn),
    h('div', { class: 'row' }, button('Save token', () => { S.token = tokenIn.value.trim(); localStorage.setItem('orb_token', S.token); closeModal(); start(); }, 'accent')),
    h('hr'), h('b', {}, 'Language model (optional, for sentences the built-in rules do not understand)'),
    ...field('Provider', llmP), ...field('Model', llmModel), ...field('Ollama address', llmEnd), ...field('API key (Gemini)', llmKey),
    h('small', {}, 'Numbers longer than 3 digits are hidden before anything is sent to an outside service. Needs HUB_SECRET_KEY in .env.'),
    h('div', { class: 'row' },
      button('Save', () => {
        if (llmP.value === 'none') { api('/providers/llm', { method: 'DELETE' }).then(() => { toast('Language model turned off'); closeModal(); }).catch((e) => toast(e.message)); return; }
        save('llm', { provider: llmP.value, model: llmModel.value.trim() || null, endpoint: llmEnd.value.trim() || null, api_key: llmKey.value.trim() || null });
      }, 'accent'),
      button('Test', async () => { try { await api('/providers/llm/test', { method: 'POST' }); toast('Language model works'); } catch (e) { toast(e.message); } })),
    h('hr'), h('b', {}, 'Voice output'),
    ...field('Provider (browser is free)', ttsP), ...field('ElevenLabs voice id', ttsVoice), ...field('ElevenLabs API key', ttsKey),
    h('div', { class: 'row' },
      button('Save voice', () => save('tts', { provider: ttsP.value, voice: ttsVoice.value.trim() || null, api_key: ttsKey.value.trim() || null }), 'accent'),
      button('Close', closeModal)),
  ]);
}
async function loadProviders() {
  try { const rows = await api('/providers'); const t = rows.find((r) => r.purpose === 'tts'); S.ttsServer = !!(t && t.provider === 'elevenlabs' && t.has_key); } catch (e) { S.ttsServer = false; }
}

// ---------- conversation and voice ----------
function bubble(who, text) {
  const chat = $('#chat'); chat.append(h('div', { class: 'bubble ' + who }, text));
  while (chat.children.length > 14) chat.removeChild(chat.firstChild);
  chat.scrollTop = chat.scrollHeight;
}
async function speak(text) {
  if (S.ttsServer) {
    try {
      const res = await fetch('/voice/speak', { method: 'POST', headers: { 'X-Hub-Token': S.token, 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
      if (res.ok) { const url = URL.createObjectURL(await res.blob()); const a = new Audio(url); a.onended = () => URL.revokeObjectURL(url); await a.play(); return; }
    } catch (e) { /* fall back to the browser voice */ }
  }
  try { speechSynthesis.cancel(); speechSynthesis.speak(new SpeechSynthesisUtterance(text)); } catch (e) { /* no speech */ }
}
async function sendUtterance(text) {
  text = text.trim(); if (!text) return;
  bubble('me', text); setStatus('Thinking…'); boost = 3;
  try {
    const r = await api('/assistant/utterance', { method: 'POST', body: { text, session_id: S.session } });
    bubble('orb', r.reply); setStatus('');
    if (S.mode === 9) setOrbByEmotion(r.orb_emotion); else { flash = 1; ripple(); }
    speak(r.reply); scheduleRefresh();
  } catch (e) { setStatus(''); bubble('orb', 'Sorry: ' + e.message); toast(e.message); }
}
let rec = null, listening = false;
function toggleMic() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { toast('Voice input needs Chrome or Edge. You can type instead.'); return; }
  if (listening) { rec.stop(); return; }
  rec = new SR(); rec.lang = 'en-IN'; rec.interimResults = false;
  rec.onstart = () => { listening = true; $('#mic').classList.add('on'); setStatus('Listening…'); flash = 1; boost = 3; };
  rec.onresult = (e) => sendUtterance(e.results[0][0].transcript);
  rec.onerror = (e) => toast('Voice error: ' + e.error + (e.error === 'not-allowed' ? ' (allow the microphone for this page)' : ''));
  rec.onend = () => { listening = false; $('#mic').classList.remove('on'); setStatus(''); };
  try { rec.start(); } catch (e) { /* already started */ }
}

// ---------- hand gestures (open palm shows, closed fist hides) ----------
const G = { on: false, rec: null, stream: null, raf: 0, name: '', since: 0, fired: false };
const MP = 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14';
async function startGestures() {
  try {
    toast('Loading hand tracking…');
    const mod = await import(`${MP}/vision_bundle.mjs`);
    const files = await mod.FilesetResolver.forVisionTasks(`${MP}/wasm`);
    G.rec = await mod.GestureRecognizer.createFromOptions(files, {
      baseOptions: { modelAssetPath: 'https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task' },
      runningMode: 'VIDEO', numHands: 1,
    });
    G.stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
    const v = $('#cam'); v.srcObject = G.stream; await v.play(); v.classList.add('show');
    G.on = true; $('#gbtn').classList.add('on'); toast('Show an open palm to open the dashboard, a closed fist to hide it'); gestureLoop();
  } catch (e) { toast('Gestures unavailable: ' + (e.message || e)); stopGestures(); }
}
function stopGestures() {
  G.on = false; cancelAnimationFrame(G.raf); $('#gbtn').classList.remove('on'); $('#cam').classList.remove('show');
  if (G.stream) G.stream.getTracks().forEach((t) => t.stop());
  G.stream = null; G.rec = null;
}
function gestureLoop() {
  if (!G.on) return;
  const now = performance.now();
  try {
    const res = G.rec.recognizeForVideo($('#cam'), now);
    const g = res.gestures && res.gestures[0] && res.gestures[0][0];
    const name = g && g.score > .6 ? g.categoryName : '';
    if (name !== G.name) { G.name = name; G.since = now; G.fired = false; }
    else if (!G.fired && name && now - G.since > 600) {
      if (name === 'Open_Palm') { setDash(true); G.fired = true; } else if (name === 'Closed_Fist') { setDash(false); G.fired = true; }
    }
  } catch (e) { /* skip this frame */ }
  G.raf = requestAnimationFrame(gestureLoop);
}

// ---------- live updates and start-up ----------
let ws = null;
function connectWs() {
  if (!S.token) return;
  if (ws) { ws.onclose = null; ws.close(); }
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(`${proto}://${location.host}/ws/ui?token=${encodeURIComponent(S.token)}`);
  ws.onmessage = () => scheduleRefresh();
  ws.onclose = () => setTimeout(connectWs, 3000);
  ws.onerror = () => ws.close();
}
function start() {
  if (!S.token) { openSettings(); return; }
  setStatus(''); refreshDevices().then(() => { refreshLog(); refreshRoom(); refreshSuggestions(); });
  loadProviders(); connectWs();
}

$('#send').onclick = () => { const i = $('#say'); sendUtterance(i.value); i.value = ''; };
$('#say').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('#send').click(); });
$('#mic').onclick = toggleMic;
$('#rnd').onchange = (e) => { S.random = e.target.checked; nextR = 0; };
$('#gbtn').onclick = () => { if (G.on) stopGestures(); else startGestures(); };
$('#dbtn').onclick = () => setDash(!S.dash);
$('#sbtn').onclick = openSettings;
$('#addbtn').onclick = openAddDevice;

renderModes(); renderHeader(); requestAnimationFrame(frame); start();
setInterval(refreshSuggestions, 120000);
})();
