'use strict';
/* Поездки — мини-приложение. Данные с домашнего сервера (адрес приходит в ?api=). */

const tg = window.Telegram && window.Telegram.WebApp;
const params = new URLSearchParams(location.search);
const DEV_USER = params.get('dev');

const BOT = 'Shumahery_bot';
const APP_LINK = `https://t.me/${BOT}?startapp`;

// Адрес сервера: из ?api=, иначе запомненный. Telegram может дописать к ссылке свои параметры —
// поэтому берём только https://хост[:порт][/путь], без ?… и #…
function cleanApi(raw) {
  if (!raw) return '';
  try {
    const u = new URL(String(raw).split(/[?#]/)[0]);
    if (u.protocol !== 'https:' && !/^(localhost|127\.0\.0\.1)$/.test(u.hostname)) return '';
    return u.origin + u.pathname.replace(/\/+$/, '');
  } catch (_) { return ''; }
}
let API = cleanApi(params.get('api'));
if (API) localStorage.setItem('api', API); else API = cleanApi(localStorage.getItem('api'));
// приложение открыто прямо с сервера (https://сервер/app/) — значит, сервер тут же
if (location.pathname.startsWith('/app') && location.protocol === 'https:') API = location.origin;
else if (!API && location.pathname.startsWith('/app')) API = location.origin;
const apiHost = () => { try { return new URL(API).host; } catch (_) { return API; } };

const S = { me: null, tab: 'trips', date: null, dir: null, days: [], period: 'this_week', calcBody: null, calc: null, calcParams: null };

// ───────────────────────────────────────────── иконки
const ICONS = {
  car: '<path d="M5 16.5V11l2-5h10l2 5v5.5"/><path d="M3.5 16.5h17v2.5h-17z"/><circle cx="7.5" cy="13.5" r="1"/><circle cx="16.5" cy="13.5" r="1"/>',
  wheel: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2"/><path d="M12 14v6.5M10.2 11 4 9.3M13.8 11 20 9.3"/>',
  user: '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5"/>',
  users: '<circle cx="9" cy="9" r="3.2"/><path d="M3 19.5c.6-3.2 3-5 6-5s5.4 1.8 6 5"/><path d="M15.5 5.8a3.2 3.2 0 0 1 0 6.4M17.5 14.6c1.8.6 3 2.2 3.5 4.9"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  userPlus: '<circle cx="10" cy="8.5" r="3.5"/><path d="M3.5 20c.8-3.6 3.4-5.5 6.5-5.5 1.6 0 3 .4 4.2 1.3M18 14v6M15 17h6"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  seat: '<path d="M7 4h6a2 2 0 0 1 2 2v7H9a2 2 0 0 1-2-2z"/><path d="M6 13h11a2 2 0 0 1 2 2v2H6z"/><path d="M8 17v3M17 17v3"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  ban: '<circle cx="12" cy="12" r="8.5"/><path d="m6 6 12 12"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7.5a2 2 0 0 0 2 2h2.5"/>',
  receipt: '<path d="M6 3.5h12v17l-2-1.3-2 1.3-2-1.3-2 1.3-2-1.3-2 1.3z"/><path d="M9 8.5h6M9 12h6M9 15.5h3.5"/>',
  route: '<circle cx="6" cy="18" r="2.2"/><circle cx="18" cy="6" r="2.2"/><path d="M8.2 18H15a3 3 0 0 0 0-6H9a3 3 0 0 1 0-6h6.8"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.4M12 18.8v2.4M4.2 7.5l2 1.2M17.8 15.3l2 1.2M4.2 16.5l2-1.2M17.8 8.7l2-1.2"/><circle cx="12" cy="12" r="7"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
  card: '<rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="M3 10h18M7 14.5h4"/>',
  doc: '<path d="M7 3.5h7l4 4v13H7z"/><path d="M14 3.5v4h4M9.5 12.5h6M9.5 16h6"/>',
  bell: '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15z"/><path d="M10 20.5a2.2 2.2 0 0 0 4 0"/>',
  pen: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  alert: '<path d="M12 4 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17.2v.3"/>',
  chev: '<path d="m6 9 6 6 6-6"/>',
  send: '<path d="M4 12 20 4l-4 16-4.5-6.5z"/><path d="M11.5 13.5 20 4"/>',
  flag: '<path d="M5 21V4"/><path d="M5 4h11l-2 4 2 4H5"/>',
  pin: '<path d="M12 21s-6.5-6.2-6.5-11.5a6.5 6.5 0 0 1 13 0C18.5 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.3"/>',
  plug: '<path d="M9 3v5M15 3v5M6.5 8h11v3a5.5 5.5 0 0 1-11 0z"/><path d="M12 16.5V21"/>',
};
const icon = (name, cls = '') => {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 24 24');
  s.setAttribute('class', 'ico ' + cls);
  s.innerHTML = ICONS[name] || '';
  return s;
};

// ───────────────────────────────────────────── утилиты
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') for (const [sk, sv] of Object.entries(v)) { if (sk.startsWith('--')) el.style.setProperty(sk, sv); else el.style[sk] = sv; }
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'html') el.innerHTML = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const $ = (id) => document.getElementById(id);
const cur = () => (S.me ? S.me.currency : '');
const amount = (c) => (c / 100).toFixed(2).replace('.', ',');
const money = (c) => amount(c) + ' ' + cur();
const WD = ['вс', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'];
const MON = ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
const asDate = (iso) => new Date(iso + 'T12:00:00');
const dateLabel = (iso) => { const d = asDate(iso); return `${WD[d.getDay()]}, ${d.getDate()} ${MON[d.getMonth()]}`; };
const shortRange = (a, b) => { const x = asDate(a), y = asDate(b); return x.getMonth() === y.getMonth() ? `${x.getDate()}–${y.getDate()} ${MON[y.getMonth()]}` : `${x.getDate()} ${MON[x.getMonth()]} – ${y.getDate()} ${MON[y.getMonth()]}`; };
const dirLabel = (d) => (S.me && S.me.directions[d]) || d;
const plural = (n, one, few, many) => { const m10 = n % 10, m100 = n % 100; return m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? few : many; };
const rides = (n) => `${n} ${plural(n, 'поездка', 'поездки', 'поездок')}`;
const haptic = (t = 'light') => { try { tg.HapticFeedback.impactOccurred(t); } catch (_) {} };
const buzz = (t = 'success') => { try { tg.HapticFeedback.notificationOccurred(t); } catch (_) {} };
const dayWord = (iso) => { const off = Math.round((asDate(iso) - asDate(S.me.today)) / 864e5); return off === 0 ? 'Сегодня' : off === 1 ? 'Завтра' : off === -1 ? 'Вчера' : dateLabel(iso); };

const AV = ['#ffd8a8', '#c6e8cf', '#c4ddfb', '#f9cfe0', '#e2d6f6', '#fde68a', '#bfeadb', '#fbd3c9', '#d9e7b0'];
const initials = (name) => { const w = String(name).trim().split(/\s+/); return (w.length > 1 ? w[0][0] + w[1][0] : w[0].slice(0, 1)).toUpperCase(); };
const avColor = (key) => { let x = 0; for (const c of String(key)) x = (x * 31 + c.charCodeAt(0)) >>> 0; return AV[x % AV.length]; };
const avatar = (name, key) => h('div', { class: 'avatar', style: { background: avColor(key ?? name) } }, initials(name));

let toastTimer;
function toast(text, err = false) {
  const t = $('toast');
  t.replaceChildren(icon(err ? 'alert' : 'check'), h('span', {}, text));
  t.className = err ? 'err' : ''; t.hidden = false;
  t.style.animation = 'none'; void t.offsetWidth; t.style.animation = '';
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.hidden = true), 2800);
  if (err) buzz('error');
}
const confirmBox = (text) => new Promise((res) => (tg && tg.initData && tg.showConfirm ? tg.showConfirm(text, res) : res(window.confirm(text))));

async function copy(text, el) {
  try { await navigator.clipboard.writeText(text); }
  catch (_) { const ta = h('textarea', {}, text); document.body.append(ta); ta.select(); document.execCommand('copy'); ta.remove(); }
  buzz(); if (el) { el.classList.add('copied'); el.querySelector('.ico').outerHTML = icon('check').outerHTML; }
  toast('Скопировано');
}

async function api(path, body) {
  const headers = { 'Content-Type': 'application/json' };
  if (tg && tg.initData) headers.Authorization = 'tma ' + tg.initData;
  if (DEV_USER) headers['X-Dev-User'] = DEV_USER;
  let r;
  try { r = await fetch(API + path, { method: body ? 'POST' : 'GET', headers, body: body ? JSON.stringify(body) : undefined }); }
  catch (_) { const e = new Error(`Сервер ${apiHost()} не отвечает. Возможно, он выключен — попробуй чуть позже.`); e.offline = true; throw e; }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(data.error || 'Ошибка ' + r.status); e.status = r.status; throw e; }
  return data;
}

async function act(fn, okText) {
  try {
    const res = await fn();
    if (okText) { buzz(); toast(typeof okText === 'function' ? okText(res) : okText); }
    await render();
    return res;
  } catch (e) { toast(e.message, true); }
}

// ───────────────────────────────────────────── шторка
let closeSheet = null;
function sheet(title, sub, body) {
  const root = $('sheet-root');
  const close = () => {
    root.replaceChildren(); closeSheet = null;
    if (tg && tg.BackButton) { tg.BackButton.hide(); tg.BackButton.offClick(close); }
  };
  const back = h('div', { class: 'sheet-back', onclick: (e) => { if (e.target === back) close(); } },
    h('div', { class: 'sheet', role: 'dialog' }, h('div', { class: 'grip' }), h('h3', {}, title), sub ? h('div', { class: 'sub' }, sub) : null, body));
  root.replaceChildren(back);
  closeSheet = close;
  if (tg && tg.BackButton) { tg.BackButton.onClick(close); tg.BackButton.show(); }
  return close;
}

const field = (label, input, hint) => h('label', { class: 'field' }, h('span', {}, label), input, hint ? h('span', { class: 'hint' }, hint) : null);
const switchEl = (label, sub, input) => h('label', { class: 'switch' }, h('div', {}, h('div', {}, label), sub ? h('div', { class: 's' }, sub) : null), input);
const pageTop = (kicker, title, right) => h('div', { class: 'top' }, h('div', {}, h('div', { class: 'kicker' }, kicker), h('h1', {}, title)), right || null);
const section = (text, right) => h('div', { class: 'section' }, h('span', {}, text), right || null);

// ───────────────────────────────────────────── вкладка «Поездки»
async function renderTrips(root) {
  if (!S.days.length) S.days = (await api('/api/days')).days;
  if (!S.date || !S.days.some((d) => d.date === S.date)) {
    const first = S.days.find((d) => d.offset >= 0);
    S.date = first ? first.date : S.days[0] && S.days[0].date;
  }
  if (!S.date) { root.append(pageTop('Шумахеры', 'Нет дней'), empty('route', 'Ближайших дней для поездок нет')); return; }
  if (!S.dir) S.dir = S.date === S.me.today && new Date().getHours() >= 13 ? 'back' : 'to';

  const sch = await api('/api/schedule?date=' + S.date);
  const tip = homeTip();
  root.append(pageTop('Шумахеры', dayWord(S.date), S.date === S.me.today || dayWord(S.date) === 'Завтра' ? h('div', { class: 'muted sm', style: { paddingBottom: '4px' } }, dateLabel(S.date)) : null));

  const strip = h('div', { class: 'days' }, S.days.map((d) => {
    const dt = asDate(d.date);
    const early = d.offset > S.me.book_ahead;
    return h('button', {
      class: 'day' + (d.date === S.date ? ' on' : '') + (d.date === S.me.today ? ' today' : '') + (d.offset < 0 ? ' past' : ''),
      onclick: () => { haptic(); S.date = d.date; S.dir = null; render(); },
      'aria-label': d.label,
    }, h('span', { class: 'wd' }, WD[dt.getDay()]), h('span', { class: 'dn' }, dt.getDate()), h('span', { class: 'mark' }), early ? icon('lock', 'lock') : null);
  }));
  root.append(strip);
  if (tip) root.append(tip);
  requestAnimationFrame(() => { const on = strip.querySelector('.on'); if (on) strip.scrollLeft = on.offsetLeft - strip.clientWidth / 2 + on.clientWidth / 2; });

  root.append(h('div', { class: 'seg' }, sch.directions.map((d) => {
    const times = d.trips.filter((t) => t.time && t.status !== 'cancelled').map((t) => t.time).sort();
    const mine = d.trips.some((t) => t.my_booking_id);
    return h('button', { class: d.direction === S.dir ? 'on' : '', onclick: () => { haptic(); S.dir = d.direction; render(); } },
      h('div', { class: 't' }, d.label), h('div', { class: 's' }, mine ? 'ты записан' : times.length ? 'с ' + times[0] : 'время уточняется'));
  })));

  const isStaff = S.me.user.is_driver || S.me.user.is_admin;
  if (!sch.can_book && !isStaff) root.append(h('div', { class: 'note' }, icon('lock'), h('span', {}, sch.reason)));
  else if (S.me.user.is_admin && asDate(S.date) > asDate(S.me.today) && Math.round((asDate(S.date) - asDate(S.me.today)) / 864e5) > S.me.book_ahead)
    root.append(h('div', { class: 'note' }, icon('lock'), h('span', {}, 'Остальным бронь ещё закрыта — ты записываешься раньше всех.')));

  const dir = sch.directions.find((d) => d.direction === S.dir) || sch.directions[0];
  if (!dir.trips.length) root.append(empty('car', 'Водителей пока нет. Админ назначает их во вкладке «Люди».'));
  for (const t of dir.trips) root.append(ticket(t, sch, dir));
}

const empty = (ic, text) => h('div', { class: 'empty' }, icon(ic), h('div', {}, text));

function ticket(t, sch, dir) {
  const drivingMyself = dir.trips.some((x) => x.is_my_trip && x.status !== 'cancelled');
  const canBook = !t.is_my_trip && !drivingMyself && sch.can_book && t.status === 'open' && !dir.my_booking && t.free > 0;
  let status;
  if (t.status === 'departed' && t.finished) status = h('span', { class: 'pill go' }, icon('check'), 'Завершена');
  else if (t.status === 'departed') status = h('span', { class: 'pill go' + (t.date === S.me.today ? ' live' : '') }, h('span', { class: 'dot' }), t.date === S.me.today ? 'В пути' : 'Состоялась');
  else if (t.status === 'cancelled') status = h('span', { class: 'pill stop' }, 'Не едет');
  else if (t.free === 0) status = h('span', { class: 'pill' }, 'Мест нет');
  else status = h('span', { class: 'pill' + (t.time ? '' : ' wait') }, t.time ? `Свободно ${t.free} из ${t.seats}` : 'Время уточняется');

  // схема машины: колонки задних рядов (по 3) + передний ряд (водитель и пассажир)
  const seatEls = [];
  for (let i = 0; i < t.seats; i++) {
    const p = t.passengers[i];
    if (p) {
      seatEls.push(h('button', {
        class: 'seat taken' + (p.me ? ' me' : '') + (p.guest ? ' guest' : ''),
        style: { background: avColor(p.user_id ?? p.name) },
        title: p.name, 'aria-label': p.name,
        onclick: () => (t.can_manage ? passengerSheet(t, p) : toast(p.me ? 'Это ты' : p.name)),
      }, initials(p.name)));
    } else {
      seatEls.push(h('button', {
        class: 'seat vacant' + (canBook || (t.can_manage && t.status !== 'cancelled') ? ' can' : ''),
        'aria-label': 'Свободное место',
        onclick: () => (canBook ? book(t) : t.can_manage && t.status !== 'cancelled' ? addPassenger(t) : null),
      }, canBook || t.can_manage ? icon('plus') : null));
    }
  }
  const front = h('div', { class: 'col front' },
    h('div', { class: 'seat driver', title: t.driver_name, 'aria-label': 'Водитель ' + t.driver_name }, icon('wheel')),
    seatEls[0] || h('div', { class: 'seat', style: { visibility: 'hidden' } }));
  const back = [];
  for (let i = 1; i < seatEls.length; i += 3) back.push(h('div', { class: 'col' }, seatEls.slice(i, i + 3)));
  const car = h('div', { class: 'car' }, back, front);

  const names = t.passengers.length
    ? h('div', { class: 'names' }, 'Едут: ', t.passengers.map((p, i) => [i ? ', ' : '', p.me ? h('b', {}, 'ты') : p.name + (p.guest ? ' (гость)' : '')]))
    : h('div', { class: 'names' }, t.status === 'cancelled' ? 'Поездки не будет' : canBook ? 'Пока никого — займи любое место' : 'Пока никто не записан');

  const foot = h('div', { class: 'ticket-foot' });
  if (t.is_my_trip || t.can_manage) driverControls(t, foot);
  if (!t.is_my_trip) {
    if (t.my_booking_id) {
      if (t.status !== 'departed') foot.append(h('button', { class: 'btn ghost', onclick: () => unbook(t) }, 'Отменить бронь'));
    } else if (canBook) {
      foot.append(h('button', { class: 'btn primary', onclick: () => book(t) }, 'Занять место', h('span', { class: 'sub' }, t.time ? '· ' + t.time : '')));
    } else if (!drivingMyself && sch.can_book && t.status === 'open' && !dir.my_booking && t.free === 0) {
      foot.append(h('button', { class: 'btn', disabled: true }, 'Мест нет'));
    }
  }

  return h('article', { class: 'ticket' + (t.status === 'cancelled' ? ' cancelled' : '') },
    h('div', { class: 'ticket-head' },
      h('div', {}, h('div', { class: 'when' + (t.time ? '' : ' tbd') }, t.time || '––:––')),
      h('div', { class: 'who' }, h('b', { class: 'ellipsis' }, t.is_my_trip ? 'Ты за рулём' : t.driver_name), h('span', {}, t.car || dirLabel(t.direction)))),
    h('div', { class: 'ticket-status' }, status, t.my_booking_id ? h('span', { class: 'pill go' }, icon('check'), 'Ты едешь') : null,
      t.price_cents ? h('span', { class: 'pill' }, '≈ ' + money(t.price_cents) + ' / место') : null),
    t.live ? liveMap(t) : null,
    car, names,
    foot.children.length ? [h('div', { class: 'perf' }), foot] : h('div', { style: { height: '16px' } }));
}

function driverControls(t, foot) {
  const other = !t.is_my_trip;  // админ управляет чужой машиной
  const past = t.date < S.me.today;
  if (other) foot.append(h('div', { class: 'muted xs' }, `Ты админ · действуешь за водителя: ${t.driver_name}`));
  if (t.status === 'open' && t.date === S.me.today) {
    foot.append(other
      ? h('button', { class: 'btn dark', onclick: async () => { if (await confirmBox(`${t.driver_name}: отметить, что машина выехала? Всем придёт сообщение.`)) depart(t); } }, icon('arrow'), 'Отметить «Выехал»')
      : swipe('Свайпни — я выехал', () => depart(t)));
  }
  if (past && t.status !== 'departed') {
    const mark = (happened, text) => act(() => api('/api/trip/confirm', tripBody(t, { happened })), text);
    foot.append(h('button', { class: 'btn', onclick: () => mark(true, 'Засчитано') }, icon('check'), 'Поездка была'));
  }
  if (t.status === 'departed' && !t.finished && t.date === S.me.today) {
    if (t.is_my_trip && t.tracking && t.tg_live) {
      foot.append(h('div', { class: 'note go' }, icon('pin'), h('span', {}, 'Трансляция из Telegram идёт — пассажиры видят машину, даже если свернёшь Telegram.')));
    } else if (t.is_my_trip && t.tracking) {
      foot.append(h('div', { class: 'note' }, icon('alert'), h('span', {},
        'Сейчас машину видно, только пока открыто приложение. Чтобы было видно и в фоне — один раз включи в чате с ботом: 📎 → Геопозиция → «Транслировать» → «Пока не выключу». Берём её только в пути.')));
      foot.append(h('div', { class: 'grid2' },
        h('button', { class: 'btn ghost', onclick: () => (tg && tg.close ? tg.close() : null) }, 'Перейти в чат'),
        Track.tripId === t.trip_id && Track.on ? h('button', { class: 'btn ghost', disabled: true }, icon('pin'), 'Гео из приложения')
          : h('button', { class: 'btn ghost', onclick: () => Track.start(t.trip_id) }, icon('pin'), 'Гео из приложения')));
    }
    foot.append(h('button', { class: 'btn primary', onclick: () => finishTrip(t) }, icon('flag'), 'Завершить поездку'));
  }
  const tool = (ic, label, fn, cls = '', disabled = false) => h('button', { class: 'tool ' + cls, onclick: fn, disabled }, icon(ic), label);
  const tools = h('div', { class: 'tools' });
  if (t.status === 'departed') tools.append(tool('undo', 'Не выехал', () => tripAction('/api/trip/reopen', t, 'Отметка снята')));
  else tools.append(tool('clock', t.time ? 'Время' : 'Время', () => setTime(t), '', t.status === 'cancelled'));
  tools.append(tool('userPlus', 'Записать', () => addPassenger(t), '', t.free <= 0 || t.status === 'cancelled'));
  tools.append(tool('seat', `Мест: ${t.seats}`, () => setSeats(t)));
  if (t.status === 'cancelled') tools.append(tool('undo', other ? 'Едет' : 'Еду', () => tripAction('/api/trip/reopen', t, 'Поездка снова в силе')));
  else tools.append(tool('ban', other ? 'Не едет' : 'Не еду', () => cancelTrip(t), 'danger', t.status === 'departed'));
  foot.append(tools);
}

function swipe(label, onDone) {
  const knob = h('button', { class: 'knob', 'aria-label': label }, icon('arrow'));
  const fill = h('div', { class: 'fill' });
  const el = h('div', { class: 'swipe' }, fill, h('div', { class: 'label' }, h('span', {}, label)), knob);
  let startX = null, x = 0, max = 0, moved = false;
  const set = (v) => { x = Math.max(0, Math.min(max, v)); knob.style.left = 5 + x + 'px'; fill.style.width = x + 30 + 'px'; };
  knob.addEventListener('pointerdown', (e) => { startX = e.clientX - x; max = el.clientWidth - knob.clientWidth - 10; moved = false; knob.setPointerCapture(e.pointerId); el.classList.remove('done'); });
  knob.addEventListener('pointermove', (e) => { if (startX == null) return; moved = true; set(e.clientX - startX); if (x > max * 0.92) haptic('soft'); });
  const end = () => {
    if (startX == null) return; startX = null;
    if (x >= max * 0.85) { set(max); haptic('heavy'); onDone(); }
    else { el.classList.add('done'); set(0); if (!moved) toast('Потяни кружок вправо до конца'); }
  };
  knob.addEventListener('pointerup', end); knob.addEventListener('pointercancel', end);
  return el;
}

const tripBody = (t, extra = {}) => ({ driver_id: t.driver_id, date: t.date, direction: t.direction, ...extra });
function book(t) { haptic('medium'); return act(() => api('/api/book', tripBody(t)), 'Место твоё'); }
async function unbook(t) { if (await confirmBox('Отменить бронь?')) act(() => api('/api/unbook', { booking_id: t.my_booking_id }), 'Бронь отменена'); }
async function depart(t) {
  const r = await act(() => api('/api/trip/depart', tripBody(t)), (r) => `Отмечено. Уведомления: ${r.notified}`);
  if (r && r.trip_id && t.is_my_trip && t.tracking) Track.start(r.trip_id);  // геолокация включается только здесь — после «Выехал»
}
async function finishTrip(t) {
  if (!(await confirmBox(`Завершить поездку?${t.tracking ? ' Геолокация выключится, пассажиры' : ' Пассажиры'} получат сообщение.`))) return;
  if (t.is_my_trip) Track.stop();
  act(() => api('/api/trip/finish', tripBody(t)), (r) => `Поездка завершена. Сообщение получили: ${r.notified}`);
}

// ───────────────────────────────────────────── геолокация водителя
const Track = {
  tripId: null, on: false, watch: null, timer: null, last: 0, lock: null,
  start(tripId) {
    this.stop();
    this.tripId = tripId;
    const send = (lat, lon, accuracy, heading) => {
      const now = Date.now();
      if (now - this.last < 4000) return;
      this.last = now;
      api('/api/trip/location', { trip_id: tripId, lat, lon, accuracy, heading }).catch((e) => { if (e.status === 409) this.stop(); });
    };
    const fail = (why) => { this.stop(); toast(why, true); render(); };
    if (navigator.geolocation) {
      this.on = true;
      this.watch = navigator.geolocation.watchPosition(
        (p) => send(p.coords.latitude, p.coords.longitude, p.coords.accuracy, p.coords.heading),
        (e) => (e.code === 1 && tg && tg.LocationManager ? this.viaTelegram(send, fail) : fail(e.code === 1 ? 'Нет доступа к геолокации — разреши её Telegram в настройках телефона' : 'Не получается определить место')),
        { enableHighAccuracy: true, maximumAge: 3000, timeout: 20000 });
    } else if (tg && tg.LocationManager) this.viaTelegram(send, fail);
    else return fail('Это устройство не отдаёт геолокацию');
    try { navigator.wakeLock && navigator.wakeLock.request('screen').then((l) => { this.lock = l; }).catch(() => {}); } catch (_) {}
    toast('Геолокация включена — пассажиры видят машину');
  },
  viaTelegram(send, fail) {
    const lm = tg.LocationManager;
    if (this.watch != null) { navigator.geolocation.clearWatch(this.watch); this.watch = null; }
    lm.init(() => {
      if (!lm.isLocationAvailable) return fail('Геолокация недоступна');
      this.on = true;
      const tick = () => lm.getLocation((loc) => { if (loc) send(loc.latitude, loc.longitude, loc.horizontal_accuracy, loc.course); else if (!lm.isAccessGranted) fail('Нет доступа к геолокации'); });
      tick(); this.timer = setInterval(tick, 5000);
    });
  },
  stop() {
    if (this.watch != null && navigator.geolocation) navigator.geolocation.clearWatch(this.watch);
    if (this.timer) clearInterval(this.timer);
    if (this.lock) this.lock.release().catch(() => {});
    Object.assign(this, { tripId: null, on: false, watch: null, timer: null, lock: null, last: 0 });
  },
};

// ───────────────────────────────────────────── карта с машиной
const Maps = new Map();  // trip_id → { el, map, marker, info }
let leafletReady = null;
function loadLeaflet() {
  if (window.L) return Promise.resolve();
  if (leafletReady) return leafletReady;
  const add = (tag, attrs) => new Promise((ok, err) => { const el = document.createElement(tag); Object.assign(el, attrs, { crossOrigin: '' }); el.onload = ok; el.onerror = err; document.head.append(el); });
  leafletReady = Promise.all([
    add('link', { rel: 'stylesheet', href: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css', integrity: 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=' }),
    add('script', { src: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js', integrity: 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=' }),
  ]).catch((e) => { leafletReady = null; throw e; });
  return leafletReady;
}

function liveMap(t) {
  let m = Maps.get(t.trip_id);
  if (!m) {
    const box = h('div', { class: 'map' });
    const info = h('div', { class: 'map-info' }, 'Ждём геолокацию водителя…');
    m = { el: h('div', { class: 'mapcard' }, box, info), box, info, map: null, marker: null };
    Maps.set(t.trip_id, m);
  }
  pollMaps();
  return m.el;
}

async function updateMap(tripId, m) {
  let r;
  try { r = await api('/api/trip/location?trip_id=' + tripId); } catch (_) { return; }
  if (!r.live) { Maps.delete(tripId); if (S.tab === 'trips') render(); return; }
  const loc = r.location;
  if (!loc) { m.info.textContent = 'Ждём геолокацию водителя…'; return; }
  const ago = loc.age < 15 ? 'только что' : loc.age < 90 ? `${loc.age} с назад` : `${Math.round(loc.age / 60)} мин назад`;
  m.info.textContent = (loc.age > 180 ? 'Связь с машиной пропала · ' : 'Машина здесь · ') + ago;
  try { await loadLeaflet(); } catch (_) { m.info.textContent = 'Карта не загрузилась'; return; }
  const pos = [loc.lat, loc.lon];
  if (!m.map) {
    m.map = L.map(m.box, { zoomControl: false, attributionControl: true }).setView(pos, 15);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(m.map);
    m.marker = L.marker(pos, { icon: L.divIcon({ className: 'carpin', html: '<div class="carpin-halo"></div><div class="carpin-rot">' + CAR_SVG + '</div>', iconSize: [88, 88], iconAnchor: [44, 44] }), keyboard: false }).addTo(m.map);
    // во время зума машинка не «едет», а сразу встаёт на место
    m.map.on('zoomstart', () => m.box.classList.add('zooming'));
    m.map.on('zoomend', () => setTimeout(() => m.box.classList.remove('zooming'), 60));
  } else {
    m.marker.setLatLng(pos);
    if (!m.map.getBounds().pad(-0.2).contains(pos)) m.map.panTo(pos);
  }
  // куда смотрит машинка: курс из GPS, а если его нет — по тому, куда сдвинулась
  let heading = typeof loc.heading === 'number' && !Number.isNaN(loc.heading) ? loc.heading : null;
  if (heading == null && m.prev && m.map.distance(m.prev, pos) > 8) heading = bearing(m.prev, pos);
  if (heading != null) {
    const cur = m.heading ?? heading;
    m.heading = cur + ((((heading - cur) % 360) + 540) % 360 - 180);  // поворот по короткой дуге
    const rot = m.el.querySelector('.carpin-rot');
    if (rot) rot.style.transform = `rotate(${m.heading}deg)`;
  }
  m.prev = pos;
  setTimeout(() => m.map && m.map.invalidateSize(), 50);
}

const CAR_SVG = '<svg class="car-top" viewBox="0 -22 48 124" aria-hidden="true"><defs><linearGradient id="shm-body" x1="0" x2="1"><stop offset="0" stop-color="#16181c"/><stop offset=".28" stop-color="#2c3038"/><stop offset=".5" stop-color="#4a505b"/><stop offset=".72" stop-color="#2c3038"/><stop offset="1" stop-color="#16181c"/></linearGradient><linearGradient id="shm-roof" x1="0" x2="1"><stop offset="0" stop-color="#1b1e23"/><stop offset=".5" stop-color="#353a43"/><stop offset="1" stop-color="#1b1e23"/></linearGradient><linearGradient id="shm-glass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7f9bb0"/><stop offset=".45" stop-color="#2b3947"/><stop offset="1" stop-color="#0d1218"/></linearGradient><linearGradient id="shm-beam" gradientUnits="userSpaceOnUse" x1="0" y1="7" x2="0" y2="-21"><stop offset="0" stop-color="#ffd76a" stop-opacity=".55"/><stop offset="1" stop-color="#ffd76a" stop-opacity="0"/></linearGradient><clipPath id="shm-clip"><path d="M24 4C33 4 38 8 38.5 16L39 62C39 71 34 76 24 76C14 76 9 71 9 62L9.5 16C10 8 15 4 24 4Z"/></clipPath></defs><ellipse cx="24" cy="42" rx="18" ry="37" fill="rgba(0,0,0,.6)" filter="blur(3px)"/><path d="M12 7L1 -21H21L18 6Z" fill="url(#shm-beam)"/><path d="M36 7L47 -21H27L30 6Z" fill="url(#shm-beam)"/><rect x="6.5" y="13" width="4.5" height="12" rx="2" fill="#0a0b0d"/><rect x="37" y="13" width="4.5" height="12" rx="2" fill="#0a0b0d"/><rect x="6.5" y="54" width="4.5" height="12" rx="2" fill="#0a0b0d"/><rect x="37" y="54" width="4.5" height="12" rx="2" fill="#0a0b0d"/><path d="M9.8 24L6.2 23C4.9 23 4.7 26.2 6 26.5L9.8 26.8Z" fill="#2a2e35"/><path d="M38.2 24L41.8 23C43.1 23 43.3 26.2 42 26.5L38.2 26.8Z" fill="#2a2e35"/><path d="M24 4C33 4 38 8 38.5 16L39 62C39 71 34 76 24 76C14 76 9 71 9 62L9.5 16C10 8 15 4 24 4Z" fill="url(#shm-body)"/><g clip-path="url(#shm-clip)" fill="#ffc42e"><rect x="20.6" y="0" width="2.2" height="80"/><rect x="25.2" y="0" width="2.2" height="80"/></g><path d="M15 8.5C17 13 17 18 15.5 22M33 8.5C31 13 31 18 32.5 22" stroke="rgba(255,255,255,.14)" stroke-width=".8" fill="none"/><path d="M12.5 27C19 23.5 29 23.5 35.5 27L33 37C27 35.6 21 35.6 15 37Z" fill="url(#shm-glass)"/><path d="M16 26.2C19 25.3 21 25 23 25L18.5 35.6 15.6 36.3Z" fill="rgba(255,255,255,.16)"/><path d="M12 29L14.3 37.5 14 53.5 12 57Z" fill="#10161c"/><path d="M36 29L33.7 37.5 34 53.5 36 57Z" fill="#10161c"/><path d="M15 38C21 36.8 27 36.8 33 38L33.5 54C27 55.2 21 55.2 14.5 54Z" fill="url(#shm-roof)"/><g fill="#ffc42e"><path d="M20.6 37.2H22.8V54.9H20.6Z"/><path d="M25.2 37.2H27.4V54.9H25.2Z"/></g><path d="M14.5 55.5C21 56.8 27 56.8 33.5 55.5L35 63C28 65 20 65 13 63Z" fill="url(#shm-glass)"/><path d="M11.5 9.5C13 6.8 15.5 5.6 18.5 5.3L18 8C15.5 8.4 13.4 9.3 11.8 10.8Z" fill="#fff6d0"/><path d="M36.5 9.5C35 6.8 32.5 5.6 29.5 5.3L30 8C32.5 8.4 34.6 9.3 36.2 10.8Z" fill="#fff6d0"/><path d="M11 70.5C12 72.5 14 73.8 17 74.4V72.3C14.6 71.8 12.8 71 11.4 69.6Z" fill="#ff3b30"/><path d="M37 70.5C36 72.5 34 73.8 31 74.4V72.3C33.4 71.8 35.2 71 36.6 69.6Z" fill="#ff3b30"/><path d="M24 4C33 4 38 8 38.5 16L39 62C39 71 34 76 24 76C14 76 9 71 9 62L9.5 16C10 8 15 4 24 4Z" fill="none" stroke="rgba(255,255,255,.55)" stroke-width=".9"/></svg>';
const bearing = (a, b) => {
  const r = Math.PI / 180, [la1, lo1] = a.map((x) => x * r), [la2, lo2] = b.map((x) => x * r);
  const y = Math.sin(lo2 - lo1) * Math.cos(la2), x = Math.cos(la1) * Math.sin(la2) - Math.sin(la1) * Math.cos(la2) * Math.cos(lo2 - lo1);
  return (Math.atan2(y, x) / r + 360) % 360;
};

let mapTimer = null;
function pollMaps() {
  if (mapTimer) return;
  const tick = () => {
    for (const [id, m] of Maps) if (!document.body.contains(m.el)) { if (m.map) m.map.remove(); Maps.delete(id); }
    if (!Maps.size) { clearInterval(mapTimer); mapTimer = null; return; }
    if (!document.hidden) for (const [id, m] of Maps) updateMap(id, m);
  };
  setTimeout(tick, 0);
  mapTimer = setInterval(tick, 5000);
}
function tripAction(path, t, text) { return act(() => api(path, tripBody(t)), text); }

function passengerSheet(t, p) {
  const close = sheet(p.name, p.guest ? 'Гость без Telegram' : `${dateLabel(t.date)} · ${dirLabel(t.direction).toLowerCase()}`, h('div', { class: 'stack' },
    h('button', { class: 'btn danger', onclick: () => { close(); act(() => api('/api/unbook', { booking_id: p.booking_id }), `${p.name} — место освобождено`); } }, icon('x'), 'Убрать из поездки')));
}

function setTime(t) {
  const input = h('input', { type: 'time', class: 'huge', value: t.time || (t.direction === 'to' ? '07:30' : '15:00') });
  const notify = h('input', { type: 'checkbox', checked: true });
  const close = sheet('Время выезда', `${dayWord(t.date)} · ${dirLabel(t.direction).toLowerCase()}`, h('div', { class: 'stack' },
    input,
    switchEl('Разослать всем', 'Каждый получит сообщение с временем', notify),
    h('button', { class: 'btn primary', onclick: () => {
      if (!input.value) return toast('Укажи время', true);
      close();
      act(() => api('/api/trip/time', tripBody(t, { time: input.value, notify: notify.checked })), (r) => (notify.checked ? `Сохранено, разослано: ${r.notified}` : 'Сохранено'));
    } }, 'Сохранить')));
}

function setSeats(t) {
  let n = t.seats;
  const v = h('div', { class: 'v' }, n);
  const step = (d) => { n = Math.max(1, Math.min(8, n + d)); v.textContent = n; haptic(); };
  const close = sheet('Места для пассажиров', 'Для этой поездки', h('div', { class: 'stack' },
    h('div', { class: 'stepper' }, h('button', { onclick: () => step(-1), 'aria-label': 'Меньше' }, '−'), v, h('button', { onclick: () => step(1), 'aria-label': 'Больше' }, '+')),
    h('button', { class: 'btn primary', onclick: () => { close(); act(() => api('/api/trip/seats', tripBody(t, { seats: n })), 'Сохранено'); } }, 'Сохранить')));
}

function cancelTrip(t) {
  const reason = h('input', { placeholder: 'Причина, если хочешь' });
  const close = sheet(t.is_my_trip ? 'Не еду' : `${t.driver_name} не едет`, `${dayWord(t.date)} · ${dirLabel(t.direction).toLowerCase()}. Записанным придёт сообщение.`, h('div', { class: 'stack' },
    reason,
    h('button', { class: 'btn danger', onclick: () => { close(); act(() => api('/api/trip/cancel', tripBody(t, { reason: reason.value })), 'Поездка отменена'); } }, 'Отменить поездку')));
}

function addPassenger(t) {
  const taken = new Set(t.passengers.map((p) => p.user_id));
  const users = S.me.users.filter((u) => !taken.has(u.id) && u.id !== t.driver_id);
  const search = h('input', { placeholder: 'Найти по имени', type: 'search' });
  const list = h('div', { class: 'picklist' });
  let close;
  const pick = (body, name) => { close(); act(() => api('/api/book', tripBody(t, body)), `${name} — записан(а)`); };
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    const found = users.filter((u) => u.name.toLowerCase().includes(q));
    list.replaceChildren(...found.map((u) => h('button', { class: 'item', onclick: () => pick({ user_id: u.id }, u.name) }, avatar(u.name, u.id), h('div', { class: 't grow' }, u.name), icon('plus', 'faint'))));
    if (q) list.append(h('button', { class: 'item', onclick: () => pick({ guest_name: search.value.trim() }, search.value.trim()) },
      h('div', { class: 'avatar', style: { background: 'var(--surface-2)' } }, icon('user')),
      h('div', { class: 'grow' }, h('div', { class: 't' }, `«${search.value.trim()}»`), h('div', { class: 's' }, 'Записать гостем, без Telegram'))));
    if (!list.children.length) list.append(h('div', { class: 'muted sm', style: { padding: '10px 8px' } }, 'Все уже записаны'));
  };
  close = sheet('Записать пассажира', `${dayWord(t.date)} · ${dirLabel(t.direction).toLowerCase()}`, h('div', {}, search, list));
  search.addEventListener('input', draw); draw();
}

// ───────────────────────────────────────────── вкладка «Кабинет»
function periods() {
  const t = asDate(S.me.today);
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const add = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const ws = add(t, -((t.getDay() + 6) % 7));
  return {
    this_week: { label: 'Эта неделя', from: iso(ws), to: iso(add(ws, 6)) },
    last_week: { label: 'Прошлая', from: iso(add(ws, -7)), to: iso(add(ws, -1)) },
    month: { label: 'Месяц', from: iso(new Date(t.getFullYear(), t.getMonth(), 1, 12)), to: iso(new Date(t.getFullYear(), t.getMonth() + 1, 0, 12)) },
  };
}

async function renderCabinet(root) {
  const P = periods();
  const p = P[S.period] || P.this_week;
  const data = await api(`/api/cabinet?from=${p.from}&to=${p.to}`);
  const u = S.me.user;
  root.append(pageTop('Кабинет', u.name));

  const unpaid = data.bills.filter((b) => !b.paid);
  if (unpaid.length) {
    root.append(section('К оплате', h('span', {}, money(unpaid.reduce((a, b) => a + b.cents, 0)))));
    unpaid.forEach((b) => root.append(bill(b)));
  }

  root.append(section(data.my_car ? 'Период' : 'Мои поездки'));
  root.append(h('div', { class: 'seg two', style: { '--n': 3 } }, Object.entries(P).map(([id, x]) =>
    h('button', { class: id === S.period ? 'on' : '', onclick: () => { haptic(); S.period = id; render(); } }, x.label))));

  if (data.my_car) {
    myCar(root, data.my_car, p);
    if (!data.drivers.length && !data.bills.length) { cabinetSettings(root, u); return; }
    root.append(section('Я пассажир'));
  }

  const est = data.drivers.reduce((a, g) => a + (g.estimate_cents || 0), 0);
  root.append(h('div', { class: 'hero' }, h('div', { class: 'stripe' }),
    h('div', { class: 'lbl' }, shortRange(p.from, p.to)),
    h('div', { class: 'big' }, data.total_rides),
    h('div', { class: 'lbl' }, plural(data.total_rides, 'поездка', 'поездки', 'поездок')),
    h('div', { class: 'split' },
      h('div', {}, h('div', { class: 'lbl' }, 'Примерно к оплате'), h('b', { class: 'num' }, est ? money(est) : '—')),
      data.drivers.length ? h('div', {}, h('div', { class: 'lbl' }, 'Водители'), h('b', {}, data.drivers.map((g) => `${g.driver_name} · ${g.count}`).join(', '))) : null)));

  const byDay = new Map();
  for (const g of data.drivers) for (const r of g.rides) {
    if (!byDay.has(r.date)) byDay.set(r.date, []);
    byDay.get(r.date).push({ ...r, driver: g.driver_name });
  }
  if (byDay.size) {
    const order = { to: 0, back: 1 };
    root.append(h('div', { class: 'list timeline', style: { marginTop: '10px' } }, [...byDay.entries()].sort().map(([d, list]) => {
      const dt = asDate(d);
      return h('div', { class: 'tl-day' },
        h('div', { class: 'tl-date' }, h('div', { class: 'dn' }, dt.getDate()), h('div', { class: 'wd' }, WD[dt.getDay()])),
        h('div', { class: 'tl-rides' }, list.sort((a, b) => order[a.direction] - order[b.direction]).map((r) => h('div', { class: 'tl-ride' },
          h('span', {}, dirLabel(r.direction), h('span', { class: 'muted' }, ' · ' + r.driver)),
          r.status === 'departed' ? h('span', { class: 'pill go' }, 'была') : r.status === 'cancelled' ? h('span', { class: 'pill stop' }, 'отмена') : h('span', { class: 'pill' }, r.time || 'ждёт')))));
    })));
    if (est) root.append(h('p', { class: 'faint xs', style: { margin: '8px 6px 0' } }, 'Сумма примерная. Точный счёт пришлёт водитель в конце недели.'));
  } else root.append(empty('route', 'В этот период поездок не было'));

  const paid = data.bills.filter((b) => b.paid);
  if (paid.length) {
    root.append(section('Оплачено'));
    root.append(h('div', { class: 'list' }, paid.map((b) => h('div', { class: 'item' }, avatar(b.driver_name, b.driver_id),
      h('div', { class: 'grow' }, h('div', { class: 't' }, b.driver_name), h('div', { class: 's' }, `${shortRange(b.date_from, b.date_to)} · ${rides(b.rides)}`)),
      h('b', { class: 'num' }, money(b.cents))))));
  }

  cabinetSettings(root, u);
}

function payRow(l, withPeriod) {
  return h('div', { class: 'item' }, avatar(l.name, l.user_id ?? l.name),
    h('div', { class: 'grow' }, h('div', { class: 't' }, l.name),
      h('div', { class: 's' }, (withPeriod ? shortRange(l.date_from, l.date_to) + ' · ' : '') + money(l.cents))),
    l.paid ? h('span', { class: 'pill go' }, icon('check'), 'оплатил') : h('span', { class: 'pill stop' }, 'не оплатил'),
    S.me.user.is_admin ? h('button', { class: 'btn small', onclick: async () => {
      if (await confirmBox(l.paid ? `${l.name}: снять отметку об оплате?` : `${l.name}: отметить, что оплачено ${money(l.cents)}?`))
        act(() => api('/api/driver/paid', { line_id: l.id, paid: !l.paid }), l.paid ? 'Отметка снята' : 'Отмечено');
    } }, l.paid ? 'Снять' : 'Отметить') : null);
}

function payments(root, pm) {
  if (!pm) return;
  const total = pm.lines.length;
  root.append(section('Оплаты за ' + shortRange(pm.from, pm.to), h('span', {}, `${pm.paid} из ${total}`)));
  root.append(h('div', { class: 'list pay' }, total ? pm.lines.map((l) => payRow(l, false)) : h('div', { class: 'item muted sm' }, 'В этом счёте никто ничего не должен')));
  if (pm.older.length) {
    root.append(section('Долги с прошлых недель'));
    root.append(h('div', { class: 'list pay' }, pm.older.map((l) => payRow(l, true))));
  }
}

function myCar(root, c, p) {
  payments(root, c.payments);
  root.append(section('Моя машина'));
  const r = c.result;
  const owed = r ? r.people.reduce((a, x) => a + x.cents, 0) : 0;
  root.append(h('div', { class: 'hero' }, h('div', { class: 'stripe' }),
    h('div', { class: 'lbl' }, 'Моя машина · ' + shortRange(p.from, p.to)),
    h('div', { class: 'big' }, c.done),
    h('div', { class: 'lbl' }, plural(c.done, 'поездка состоялась', 'поездки состоялись', 'поездок состоялось')),
    h('div', { class: 'split' },
      h('div', {}, h('div', { class: 'lbl' }, 'Пассажиры должны'), h('b', { class: 'num' }, r ? money(owed) : '—')),
      h('div', {}, h('div', { class: 'lbl' }, c.counts_self ? 'Моя доля' : 'Остаётся на мне'), h('b', { class: 'num' }, r ? money(r.driver_cents) : '—')))));
  if (c.error) root.append(h('div', { class: 'note' }, icon('alert'), h('span', {}, c.error)));
  if (r && r.people.length) {
    root.append(h('div', { class: 'list', style: { marginTop: '10px' } }, r.people.map((x) => h('div', { class: 'item' },
      avatar(x.name, x.user_id ?? x.name),
      h('div', { class: 'grow' }, h('div', { class: 't' }, x.name), h('div', { class: 's' }, rides(x.rides))),
      h('b', { class: 'num' }, money(x.cents)))).concat(h('div', { class: 'item' },
      h('div', { class: 'avatar', style: { background: 'var(--surface-2)' } }, icon('wheel')),
      h('div', { class: 'grow' }, h('div', { class: 't' }, 'Я, водитель'), h('div', { class: 's' }, c.counts_self ? 'моя доля как у всех' : 'пустые места и остаток')),
      h('b', { class: 'num' }, money(r.driver_cents))))));
    root.append(h('p', { class: 'faint xs', style: { margin: '8px 6px 0' } }, 'Только состоявшиеся поездки. Точные суммы и счета — во вкладке «Расчёт».'));
  }
  if (c.trips.length) {
    root.append(h('div', { class: 'list', style: { marginTop: '10px' } }, c.trips.map((t) => h('div', { class: 'item' },
      h('div', { class: 'grow' },
        h('div', { class: 't' }, `${dateLabel(t.date)} · ${dirLabel(t.direction).toLowerCase()}${t.time ? ' · ' + t.time : ''}`),
        h('div', { class: 's ellipsis' }, t.passengers.join(', ') || 'без пассажиров')),
      h('div', { class: 'stack', style: { justifyItems: 'end', gap: '4px' } },
        t.status === 'departed' ? h('span', { class: 'pill go' }, t.finished ? 'завершена' : t.date === S.me.today ? 'в пути' : 'была') : h('span', { class: 'pill' }, 'впереди'),
        t.price_cents ? h('span', { class: 'muted xs num' }, '≈ ' + money(t.price_cents) + ' / место') : null)))));
  } else root.append(empty('car', 'В этот период ты никого не возил'));
}

// ───────────────────────────────────────────── иконка на экране «Домой»
// Ссылка для иконки с меткой «home»: открыли с неё — значит, иконка на этом телефоне уже есть
const HOME_LINK = `tg://resolve?domain=${BOT}&startapp=home`;
const Home = {
  status: localStorage.getItem('homeAdded') ? 'added' : 'unknown',
  native() { return !!(tg && tg.addToHomeScreen && tg.isVersionAtLeast && tg.isVersionAtLeast('8.0')); },
  added() { return this.status === 'added'; },
  markAdded() {
    if (this.added()) return;
    this.status = 'added';
    localStorage.setItem('homeAdded', '1');
    document.querySelectorAll('.hometip').forEach((el) => el.remove());  // прячем подсказку сразу, без перерисовки
  },
  check() {
    const start = (tg && tg.initDataUnsafe && tg.initDataUnsafe.start_param) || params.get('tgWebAppStartParam');
    if (start === 'home') this.markAdded();
    if (!this.native() || !tg.checkHomeScreenStatus) { if (!this.added()) this.status = 'unsupported'; return; }
    try { tg.checkHomeScreenStatus((st) => { if (st === 'added') this.markAdded(); else if (!this.added()) this.status = st || 'unknown'; }); } catch (_) {}
    try { tg.onEvent('homeScreenAdded', () => { this.markAdded(); buzz(); toast('Готово — иконка на экране «Домой»'); }); } catch (_) {}
  },
  add() {
    // Telegram умеет сам (Android и новые версии на iPhone) — тогда одно нажатие
    if (this.native() && this.status !== 'unsupported' && !this.added()) { try { tg.addToHomeScreen(); return; } catch (_) {} }
    homeSheet();
  },
};
const isIOS = () => (tg && tg.platform && tg.platform !== 'unknown' ? tg.platform === 'ios' : /iPhone|iPad|iPod/.test(navigator.userAgent));

function homeSheet() {
  const step = (n, ...text) => h('div', { class: 'step' }, h('span', { class: 'n' }, n), h('div', {}, ...text));
  const link = h('button', { class: 'copyrow', onclick: () => copy(HOME_LINK, link) },
    h('div', { style: { minWidth: 0 } }, h('div', { class: 'k' }, 'Ссылка — нажми, чтобы скопировать'), h('div', { class: 'v sm ellipsis' }, HOME_LINK)), icon('copy'));
  const body = isIOS()
    ? h('div', { class: 'stack' },
      step(1, 'Скопируй ссылку:'), link,
      step(2, 'Открой приложение ', h('b', {}, '«Команды»'), ' (Shortcuts) → ', h('b', {}, '«+»'), ' справа вверху.'),
      step(3, h('b', {}, '«Добавить действие»'), ' → найди ', h('b', {}, '«Открыть URL»'), ' → нажми на синее «URL» и вставь ссылку.'),
      step(4, 'Нажми на название вверху → ', h('b', {}, '«Переименовать»'), ' → «Шумахеры». Там же можно выбрать значок.'),
      step(5, 'Ещё раз на название → ', h('b', {}, '«На экран „Домой“»'), ' → ', h('b', {}, '«Добавить»'), '.'),
      h('div', { class: 'note' }, icon('check'), h('span', {}, 'Иконка откроет Telegram сразу в «Шумахерах».')))
    : h('div', { class: 'stack' },
      step(1, 'Нажми ', h('b', {}, '⋮'), ' справа вверху этого окна.'),
      step(2, 'Выбери ', h('b', {}, '«Добавить на главный экран»'), '.'),
      h('div', { class: 'muted sm' }, 'Если такого пункта нет — обнови Telegram или сделай ярлык из этой ссылки:'), link);
  sheet('На экран «Домой»', 'Чтобы открывать поездки одним нажатием', body);
}

function homeTip() {
  if (Home.added() || localStorage.getItem('homeTip') === 'done') return null;
  const el = h('div', { class: 'hometip' },
    h('div', { class: 'ic' }, icon('plus')),
    h('div', { class: 'grow' }, h('b', {}, 'Добавь на экран «Домой»'), h('div', { class: 'muted sm' }, 'Поездки — в одно нажатие')),
    h('button', { class: 'btn small', onclick: () => Home.add() }, 'Добавить'),
    h('button', { class: 'x', 'aria-label': 'Скрыть', onclick: () => { localStorage.setItem('homeTip', 'done'); el.remove(); } }, icon('x')));
  return el;
}

function cabinetSettings(root, u) {
  root.append(section('Настройки'));
  const notify = h('input', { type: 'checkbox', checked: u.notify === 'all', onchange: (e) => act(() => api('/api/me', { notify: e.target.checked ? 'all' : 'mine' }).then(loadMe), 'Сохранено') });
  root.append(h('div', { class: 'card' },
    switchEl('Сообщения обо всех поездках', 'Если выключить — только о тех, куда ты записан', notify),
    h('div', { class: 'row spread', style: { marginTop: '8px' } }, h('div', {}, h('div', { class: 'muted sm' }, 'Имя для других'), h('b', {}, u.name)),
      h('button', { class: 'btn small', onclick: renameSelf }, icon('pen'), 'Изменить')),
    h('div', { class: 'row spread', style: { marginTop: '12px' } },
      h('div', {}, h('div', { class: 'muted sm' }, 'Иконка на телефоне'), h('b', {}, Home.added() ? 'Уже на экране «Домой»' : 'Открывать одним нажатием')),
      h('button', { class: 'btn small', onclick: () => (Home.added() ? homeSheet() : Home.add()) }, icon('plus'), Home.added() ? 'Ещё раз' : 'Добавить'))));
}

function bill(b) {
  const r = h('div', { class: 'receipt' },
    h('div', { class: 'row' }, avatar(b.driver_name, b.driver_id), h('div', { class: 'grow' }, h('b', {}, b.driver_name), h('div', { class: 'muted sm' }, `${shortRange(b.date_from, b.date_to)} · ${rides(b.rides)}`))),
    h('div', { class: 'amount' }, amount(b.cents), h('small', {}, cur())));
  if (b.pay_how) r.append(h('div', { class: 'how' }, b.pay_how));
  if (b.pay_number) { const row = h('button', { class: 'copyrow', onclick: () => copy(b.pay_number.replace(/\s/g, ''), row) }, h('div', {}, h('div', { class: 'k' }, 'Номер'), h('div', { class: 'v' }, b.pay_number)), icon('copy')); r.append(row); }
  const sumRow = h('button', { class: 'copyrow', onclick: () => copy(b.amount, sumRow) }, h('div', {}, h('div', { class: 'k' }, 'Сумма'), h('div', { class: 'v' }, b.amount)), icon('copy'));
  r.append(sumRow);
  const acts = h('div', { class: b.pay_url ? 'grid2' : '', style: { marginTop: '12px' } });
  if (b.pay_url) acts.append(h('button', { class: 'btn dark', onclick: () => (tg && tg.openLink ? tg.openLink(b.pay_url) : window.open(b.pay_url)) }, icon('card'), 'Оплатить'));
  acts.append(h('button', { class: 'btn primary', onclick: async () => {
    if (await confirmBox(`Отметить, что ты оплатил ${money(b.cents)}?`)) act(() => api('/api/bill/claim', { line_id: b.id }), 'Отмечено как оплачено');
  } }, 'Я оплатил'));
  r.append(acts);
  return r;
}

function renameSelf() {
  const input = h('input', { value: S.me.user.name, maxlength: 40 });
  const close = sheet('Как тебя называть', 'Так тебя увидят водители и попутчики', h('div', { class: 'stack' }, input,
    h('button', { class: 'btn primary', onclick: () => { close(); act(() => api('/api/me', { name: input.value }).then(loadMe), 'Сохранено'); } }, 'Сохранить')));
}

// ───────────────────────────────────────────── вкладка «Водитель»
async function renderDriver(root) {
  const drivers = S.me.user.is_admin ? S.me.drivers : [];
  const mine = !!S.me.user.is_driver;
  if (!mine && !drivers.length) { root.append(pageTop('Водитель', 'Расчёт'), empty('car', 'Водителей пока нет. Назначь их во вкладке «Люди».')); return; }
  if (!drivers.some((d) => d.id === S.drv)) S.drv = mine ? S.me.user.id : drivers[0].id;
  const drv = S.drv;
  const { settings: st, unconfirmed, presets, settlements } = await api('/api/driver?driver_id=' + drv);
  root.append(pageTop('Водитель', 'Расчёт'));
  if (drivers.length > 1 || (drivers.length && !mine)) {
    root.append(h('div', { class: 'seg two', style: { '--n': drivers.length } }, drivers.map((d) => h('button', {
      class: d.id === drv ? 'on' : '', onclick: () => { haptic(); S.drv = d.id; S.calc = null; S.calcBody = null; render(); } }, d.name))));
  }

  if (unconfirmed.length) {
    root.append(h('div', { class: 'note' }, icon('alert'), h('span', {}, 'Эти поездки без отметки «выехал». В расчёт попадут только те, что были.')));
    root.append(h('div', { class: 'list' }, unconfirmed.map((x) => h('div', { class: 'item' },
      h('div', { class: 'grow' }, h('div', { class: 't' }, `${dateLabel(x.date)} · ${dirLabel(x.direction).toLowerCase()}`), h('div', { class: 's ellipsis' }, x.passengers.join(', ') || 'без пассажиров')),
      h('button', { class: 'btn small go', onclick: () => act(() => api('/api/trip/confirm', { trip_id: x.trip_id, happened: true }), 'Засчитано') }, 'Была'),
      h('button', { class: 'btn small', onclick: () => act(() => api('/api/trip/confirm', { trip_id: x.trip_id, happened: false }), 'Убрано') }, 'Нет')))));
  }

  if (!S.calcBody) { const d = presets.find((p) => p.id === 'since_last') || presets.find((p) => p.id === 'this_week'); S.calcBody = { from: d.from, to: d.to, preset: d.id }; }
  const reset = () => { S.calc = null; };
  const from = h('input', { type: 'date', value: S.calcBody.from, onchange: (e) => { S.calcBody.from = e.target.value; S.calcBody.preset = null; reset(); render(); } });
  const to = h('input', { type: 'date', value: S.calcBody.to, onchange: (e) => { S.calcBody.to = e.target.value; S.calcBody.preset = null; reset(); render(); } });
  const pv = {};
  const box = h('div', { class: 'stack' });
  if (st.mode === 'per_day') {
    pv.daily_cost = h('input', { inputmode: 'decimal', value: String(st.daily_cost_cents / 100).replace('.', ',') });
    pv.driver_counts_self = h('input', { type: 'checkbox', checked: !!st.driver_counts_self });
    box.append(field(`Цена дня, ${cur()}`, pv.daily_cost, 'Делится на все поездки за день'), switchEl('Считать и мои поездки', 'Водитель тоже занимает долю', pv.driver_counts_self));
  } else {
    pv.distance = h('input', { inputmode: 'decimal', value: st.distance, placeholder: '250' });
    pv.rate = h('input', { inputmode: 'decimal', value: st.rate, placeholder: '6,5' });
    pv.price = h('input', { inputmode: 'decimal', value: st.price, placeholder: '2,50' });
    pv.driver_pays = h('input', { type: 'checkbox', checked: !!st.driver_pays });
    box.append(h('div', { class: 'grid3' }, field('Пробег, км', pv.distance), field('л/100 км', pv.rate), field(`${cur()} за л`, pv.price)),
      switchEl('Я тоже скидываюсь', 'Моя доля в каждой поездке', pv.driver_pays));
  }
  const collect = () => { const params = {}; for (const [k, el] of Object.entries(pv)) params[k] = el.type === 'checkbox' ? el.checked : el.value; return { driver_id: drv, from: S.calcBody.from, to: S.calcBody.to, params }; };

  root.append(h('div', { class: 'card stack' },
    h('div', { class: 'seg two', style: { '--n': presets.length, margin: 0 } }, presets.map((p) => h('button', {
      class: S.calcBody.preset === p.id ? 'on' : '',
      onclick: () => { haptic(); S.calcBody = { from: p.from, to: p.to, preset: p.id }; reset(); render(); },
    }, p.label))),
    h('div', { class: 'grid2' }, field('С', from), field('По', to)),
    box,
    h('button', { class: 'btn dark', onclick: async () => {
      try { S.calcParams = collect(); S.calc = await api('/api/driver/calc', S.calcParams); haptic(); render(); }
      catch (e) { toast(e.message, true); }
    } }, 'Посчитать')));

  if (S.calc) root.append(h('div', { style: { marginTop: '14px' } }, calcReceipt(S.calc, S.calcParams)));

  if (settlements.length) {
    root.append(section('Выставленные счета'));
    settlements.forEach((s) => {
      const paidCnt = s.lines.filter((l) => l.paid).length;
      root.append(h('details', { class: 'card fold' },
        h('summary', {}, h('div', { class: 'row spread' },
          h('div', {}, h('b', {}, shortRange(s.date_from, s.date_to)), h('div', { class: 'muted sm' }, `${money(s.total_cents)} · оплатили ${paidCnt} из ${s.lines.length}`)),
          paidCnt === s.lines.length ? h('span', { class: 'pill go' }, 'всё') : icon('chev', 'chev'))),
        h('div', { class: 'list pay', style: { marginTop: '8px', boxShadow: 'none' } }, s.lines.map((l) => payRow(l, false)))));
    });
  }

  root.append(section(drv === S.me.user.id ? 'Мой график' : 'График'));
  root.append(h('div', { class: 'note' }, icon('clock'), h('span', {}, 'Обычная неделя: в какие дни ты ездишь и во сколько. Отдельный день меняй прямо в поездке — «Не еду», «Еду», «Время».')));
  const wk = await api('/api/driver/week?driver_id=' + drv);
  root.append(h('div', { class: 'list week' }, wk.days.map((d) => h('div', { class: 'item' },
    h('div', { class: 'wday' }, d.label.slice(0, 2)),
    h('div', { class: 'slots' }, Object.entries(wk.directions).map(([dir, label]) => {
      const s = d.slots[dir];
      return h('button', { class: 'slot' + (s.active ? '' : ' off'), onclick: () => editSlot(d, dir, label, s) },
        h('span', { class: 's' }, label), h('b', {}, s.active ? s.time || 'время?' : 'не еду'));
    }))))));

  root.append(section('Машина и оплата'));
  const f = {
    car: h('input', { value: st.car, placeholder: 'Серый Passat' }),
    seats: h('input', { type: 'number', min: 1, max: 8, value: st.seats, inputmode: 'numeric' }),
    mode: h('select', {}, h('option', { value: 'per_day', selected: st.mode === 'per_day' }, 'Цена дня на всех, кто ехал'),
      h('option', { value: 'fuel', selected: st.mode === 'fuel' }, 'По топливу: км × расход × цена')),
    pay_how: h('textarea', { placeholder: 'БНБ-Банк → ЕРИП → пополнение карты по номеру телефона' }, st.pay_how),
    pay_number: h('input', { value: st.pay_number, placeholder: 'Номер карты или телефона', inputmode: 'numeric' }),
    pay_url: h('input', { value: st.pay_url, placeholder: 'https://…', inputmode: 'url' }),
  };
  root.append(h('div', { class: 'card stack' },
    h('div', { class: 'grid2' }, field('Машина', f.car), field('Мест', f.seats)),
    field('Как считать', f.mode),
    field('Как оплатить', f.pay_how, 'Придёт каждому вместе со счётом'),
    field('Номер', f.pay_number, 'Копируется одним нажатием'),
    field('Ссылка на оплату', f.pay_url, 'Если банк даёт такую. {amount} заменится суммой'),
    h('button', { class: 'btn primary', onclick: () => act(() => api('/api/driver/settings', {
      driver_id: drv,
      car: f.car.value, seats: +f.seats.value, mode: f.mode.value, pay_how: f.pay_how.value, pay_number: f.pay_number.value, pay_url: f.pay_url.value,
    }).then(() => { S.calc = null; return loadMe(); }), 'Сохранено') }, 'Сохранить')));
}

function editSlot(d, dir, label, s) {
  const going = h('input', { type: 'checkbox', checked: s.active });
  const input = h('input', { type: 'time', class: 'huge', value: s.time || (dir === 'to' ? '07:30' : '15:00') });
  const timeBox = h('div', { class: 'stack' }, input, h('button', { class: 'btn ghost small', onclick: () => { input.value = ''; } }, 'Время пока не знаю'));
  const sync = () => { timeBox.style.display = going.checked ? '' : 'none'; };
  going.addEventListener('change', sync); sync();
  const close = sheet(d.label, label, h('div', { class: 'stack' },
    switchEl('Еду в этот день', 'Выключи, если обычно не можешь', going),
    timeBox,
    h('button', { class: 'btn primary', onclick: () => {
      close();
      act(() => api('/api/driver/week', { driver_id: S.drv, weekday: d.weekday, direction: dir, active: going.checked, time: going.checked ? input.value : '' }),
        (r) => (r.kept ? `Сохранено. В ${r.kept} поездк. уже есть люди — их поменяй в самой поездке` : 'Сохранено'));
    } }, 'Сохранить')));
}

function calcReceipt(c, body) {
  const rows = c.people.map((p) => h('tr', {}, h('td', {}, p.name), h('td', { class: 'c' }, p.ride_count), h('td', {}, money(p.cents))));
  rows.push(h('tr', { class: 'dim' }, h('td', {}, S.drv === S.me.user.id ? 'Твоя доля' : 'Доля водителя'), h('td', { class: 'c' }), h('td', {}, money(c.driver_cents))));
  rows.push(h('tr', { class: 'total' }, h('td', {}, 'Всего'), h('td', { class: 'c' }, c.people.reduce((a, p) => a + p.ride_count, 0)), h('td', {}, money(c.total_cents))));
  return h('div', { class: 'receipt' },
    h('div', { class: 'row spread' }, h('b', {}, 'Расчёт'), h('span', { class: 'muted sm' }, shortRange(body.from, body.to))),
    c.unconfirmed ? h('div', { class: 'note', style: { margin: '12px 0 0' } }, icon('alert'), h('span', {}, `${c.unconfirmed} ${plural(c.unconfirmed, 'поездка', 'поездки', 'поездок')} без отметки не посчитаны`)) : null,
    c.overlap && c.overlap.length ? h('div', { class: 'note', style: { margin: '12px 0 0', background: 'var(--stop-soft)' } }, icon('alert'), h('span', {}, `За часть этих дней счёт уже выставлен (${c.overlap.join('; ')}). Отправишь — посчитаются второй раз.`)) : null,
    c.mode === 'fuel' ? h('div', { class: 'muted sm', style: { marginTop: '6px' } }, `${String(c.litres).replace('.', ',')} л топлива на ${rides(c.legs)}`) : null,
    h('table', { class: 'lines', style: { marginTop: '10px' } }, rows),
    h('div', { class: 'stack', style: { marginTop: '16px', gap: '8px' } },
      h('button', { class: 'btn primary', onclick: async () => {
        if (!(await confirmBox(`Отправить счета: ${c.people.length} чел.? Тебе придёт PDF.`))) return;
        const r = await act(() => api('/api/driver/send', body), (x) => `Счета отправлены: ${x.sent}`);
        if (r) { S.calc = null; render(); }
      } }, icon('send'), 'Отправить счета'),
      h('button', { class: 'btn ghost', onclick: () => act(() => api('/api/driver/pdf', body), 'PDF в чате с ботом') }, icon('doc'), 'Только PDF мне')));
}

// ───────────────────────────────────────────── вкладка «Люди» (админ)
async function renderAdmin(root) {
  const { users } = await api('/api/admin/users');
  root.append(pageTop('Админ', 'Люди', h('span', { class: 'muted sm', style: { paddingBottom: '4px' } }, users.filter((u) => u.status === 'active').length + ' с доступом')));
  const upd = (u, patch, text) => act(() => api('/api/admin/user', { id: u.id, ...patch }).then(loadMe), text);
  const pending = users.filter((u) => u.status === 'pending');
  if (pending.length) {
    root.append(section('Просятся'));
    pending.forEach((u) => root.append(h('div', { class: 'card' },
      h('div', { class: 'row' }, avatar(u.name, u.id), h('div', { class: 'grow' }, h('b', {}, u.name), h('div', { class: 'muted sm' }, u.username ? '@' + u.username : 'без ника'))),
      h('div', { class: 'grid3', style: { marginTop: '12px' } },
        h('button', { class: 'btn small primary', onclick: () => upd(u, { status: 'active' }, 'Доступ открыт') }, 'Пустить'),
        h('button', { class: 'btn small', onclick: () => upd(u, { status: 'active', is_driver: true }, 'Добавлен водитель') }, 'Водитель'),
        h('button', { class: 'btn small danger', onclick: () => upd(u, { status: 'blocked' }, 'Отказано') }, 'Нет')))));
  }
  root.append(section('Все'));
  root.append(h('div', { class: 'list' }, users.filter((u) => u.status !== 'pending').map((u) => h('button', { class: 'item', style: u.status === 'blocked' ? { opacity: .5 } : null, onclick: () => userSheet(u, upd) },
    avatar(u.name, u.id),
    h('div', { class: 'grow' }, h('div', { class: 't' }, u.name), h('div', { class: 's' }, [u.is_driver ? 'водитель' : 'пассажир', u.is_admin ? 'админ' : null, u.status === 'blocked' ? 'доступ закрыт' : null].filter(Boolean).join(' · '))),
    icon('chev', 'faint')))));
  root.append(h('p', { class: 'faint xs', style: { margin: '10px 6px' } }, 'Новые люди пишут боту /start — заявка появится здесь и в чате.'));
}

function userSheet(u, upd) {
  const name = h('input', { value: u.name, maxlength: 40 });
  const drv = h('input', { type: 'checkbox', checked: !!u.is_driver });
  const track = h('input', { type: 'checkbox', checked: !!u.tracking });
  const trackRow = switchEl('Отслеживание', 'Пассажиры видят машину на карте, пока она в пути', track);
  const sync = () => { trackRow.style.display = drv.checked ? '' : 'none'; };
  drv.addEventListener('change', sync); sync();
  const on = h('input', { type: 'checkbox', checked: u.status === 'active', disabled: !!u.is_admin });
  const close = sheet(u.name, u.username ? '@' + u.username : '', h('div', { class: 'stack' },
    field('Имя', name),
    h('div', {}, switchEl('Водитель', 'Появится как машина в поездках', drv), trackRow, switchEl('Доступ', 'Может открыть приложение', on)),
    h('button', { class: 'btn primary', onclick: () => { close(); upd(u, { name: name.value, is_driver: drv.checked, tracking: track.checked, status: on.checked ? 'active' : 'blocked' }, 'Сохранено'); } }, 'Сохранить')));
}

// ───────────────────────────────────────────── каркас
const TABS = [
  { id: 'trips', icon: 'car', label: 'Поездки', show: () => true, fn: renderTrips },
  { id: 'cabinet', icon: 'user', label: 'Кабинет', show: () => true, fn: renderCabinet },
  { id: 'driver', icon: 'receipt', label: 'Расчёт', show: () => S.me.user.is_driver || S.me.user.is_admin, fn: renderDriver },
  { id: 'admin', icon: 'users', label: 'Люди', show: () => S.me.user.is_admin, fn: renderAdmin },
];

function renderTabs() {
  const nav = $('tabs');
  nav.hidden = false;
  nav.replaceChildren(...TABS.filter((t) => t.show()).map((t) => h('button', {
    class: t.id === S.tab ? 'on' : '', 'aria-label': t.label,
    onclick: () => { if (S.tab === t.id) return; haptic(); S.tab = t.id; window.scrollTo(0, 0); render(); },
  }, icon(t.icon), h('span', {}, t.label))));
}

let seq = 0;
async function render() {
  const my = ++seq;
  const tab = TABS.find((t) => t.id === S.tab && t.show()) || TABS[0];
  S.tab = tab.id;
  renderTabs();
  const root = h('div', {});
  try { await tab.fn(root); }
  catch (e) { root.replaceChildren(errorGate(e)); }
  if (my !== seq) return;
  const y = window.scrollY;
  $('app').replaceChildren(root);
  window.scrollTo(0, y);
}

async function loadMe() { S.me = await api('/api/me'); S.days = []; }

function gateEl(ic, title, text, retry) {
  return h('div', { class: 'gate' }, h('div', { class: 'mark' }, icon(ic)), h('h2', {}, title), h('p', {}, text),
    retry ? h('button', { class: 'btn dark', style: { width: 'auto', marginTop: '6px' }, onclick: () => (S.me ? render() : boot()) }, 'Ещё раз') : null);
}
const gate = (...a) => { $('app').replaceChildren(gateEl(...a)); $('tabs').hidden = true; };

// Разные беды — разные экраны, чтобы было понятно, что не так
function errorGate(e) {
  if (e.status === 401) return outsideTelegram('Telegram не подтвердил, кто ты. Закрой приложение и открой его заново из чата с ботом.');
  if (e.status === 403) return gateEl('lock', 'Доступа пока нет', e.message, false);
  if (e.offline) return gateEl('plug', 'Нет связи с сервером', e.message, true);
  return gateEl('alert', 'Ошибка сервера', `${e.message}${e.status ? ` (код ${e.status})` : ''} · ${apiHost()}`, true);
}

function outsideTelegram(text) {
  const el = gateEl('car', 'Шумахеры', text || 'Приложение работает только внутри Telegram.', false);
  el.append(h('a', { class: 'btn primary', href: APP_LINK, style: { width: 'auto', marginTop: '6px', textDecoration: 'none' } }, 'Открыть в Telegram'));
  return el;
}

function applyTheme() {
  const bg = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim();
  try { tg.setHeaderColor(bg); tg.setBackgroundColor(bg); tg.setBottomBarColor && tg.setBottomBarColor(bg); } catch (_) {}
}

async function boot() {
  applyTheme();
  if (tg) { tg.ready(); tg.expand(); try { tg.disableVerticalSwipes && tg.disableVerticalSwipes(); } catch (_) {} }
  // вне Telegram нет подписи initData — к серверу даже не обращаемся
  if (!(tg && tg.initData) && !DEV_USER) { $('app').replaceChildren(outsideTelegram()); $('tabs').hidden = true; return; }
  if (!API) return gate('plug', 'Не знаю, где сервер', 'Открой приложение кнопкой «Поездки» в чате с ботом — в ней есть адрес сервера. Потом будет открываться и так.');
  Home.check();
  try { await loadMe(); }
  catch (e) { $('app').replaceChildren(errorGate(e)); $('tabs').hidden = true; return; }
  if (params.get('tab')) S.tab = params.get('tab');
  render();
  document.addEventListener('visibilitychange', () => { if (!document.hidden && S.tab === 'trips' && !closeSheet) render(); });
  setInterval(() => { if (!document.hidden && S.tab === 'trips' && !closeSheet) render(); }, 30000);
}

boot();
