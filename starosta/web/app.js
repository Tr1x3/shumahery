'use strict';
/* Журнал пропусков группы — мини-приложение Telegram. Раздаётся тем же сервером, что и API. */

const tg = window.Telegram && window.Telegram.WebApp;
const params = new URLSearchParams(location.search);
const DEV_USER = params.get('dev');
const inTelegram = () => !!(tg && tg.initData);

const S = { sheet: localStorage.getItem('sheet') === 'final' ? 'final' : 'color', me: null, tab: 'day', date: null, month: null, dayData: null, monthData: null };

// ───────────────────────────────────────────── иконки
const ICONS = {
  day: '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M9 3v4M15 3v4"/><path d="m9.5 14.5 2 2 3.5-3.5"/>',
  month: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M4 9.5h16M9.5 9.5V20M15 9.5V20M4 15h16"/>',
  users: '<circle cx="9" cy="9" r="3.2"/><path d="M3 19.5c.6-3.2 3-5 6-5s5.4 1.8 6 5"/><path d="M15.5 5.8a3.2 3.2 0 0 1 0 6.4M17.5 14.6c1.8.6 3 2.2 3.5 4.9"/>',
  left: '<path d="m14.5 6-6 6 6 6"/>',
  right: '<path d="m9.5 6 6 6-6 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  file: '<path d="M7 3.5h7l4 4v13H7z"/><path d="M14 3.5v4h4"/><path d="M9.5 12h6M9.5 15.5h6"/>',
  grid: '<path d="M7 3.5h7l4 4v13H7z"/><path d="M14 3.5v4h4"/><path d="M9.5 12.5h2v2h-2zM13.5 12.5h2v2h-2zM9.5 16h2v2h-2z"/>',
  copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7.5a2 2 0 0 0 2 2h2.5"/>',
  share: '<path d="M12 4v11M7.5 8.5 12 4l4.5 4.5"/><path d="M6 13v5.5h12V13"/>',
  pen: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  trash: '<path d="M5 7h14M10 7V5h4v2M7 7l1 13h8l1-13"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  phone: '<rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 18h2"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
  alert: '<path d="M12 4 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17.2v.3"/>',
  upload: '<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M5 15v4.5h14V15"/>',
};
const icon = (name, cls = '') => {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 24 24');
  s.setAttribute('class', 'ico ' + cls);
  s.setAttribute('aria-hidden', 'true');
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
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const $ = (id) => document.getElementById(id);
const WD = ['вс', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'];
const WD_FULL = ['Воскресенье', 'Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота'];
const MON_GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const asDate = (iso) => new Date(iso + 'T12:00:00');
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const addDays = (s, n) => { const d = asDate(s); d.setDate(d.getDate() + n); return iso(d); };
const addMonths = (ym, n) => { const [y, m] = ym.split('-').map(Number); const d = new Date(y, m - 1 + n, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`; };
const plural = (n, one, few, many) => { const a = n % 10, b = n % 100; return a === 1 && b !== 11 ? one : a >= 2 && a <= 4 && (b < 12 || b > 14) ? few : many; };
const hoursText = (n) => `${n} ${plural(n, 'час', 'часа', 'часов')}`;
const people = (n) => `${n} ${plural(n, 'человек', 'человека', 'человек')}`;
const shortName = (full) => full.split(' ').slice(0, 2).join(' ');
const reasons = () => S.me.reasons[S.sheet];
const reason = (key) => reasons().find((r) => r.key === key) || reasons()[reasons().length - 1];
const SHEETS = { color: 'Рабочий', final: 'Итоговый' };
const haptic = (t = 'light') => { try { tg.HapticFeedback.impactOccurred(t); } catch (_) {} };
const buzz = (t = 'success') => { try { tg.HapticFeedback.notificationOccurred(t); } catch (_) {} };
const dayTitle = (s) => { const d = asDate(s); return `${WD_FULL[d.getDay()]}, ${d.getDate()} ${MON_GEN[d.getMonth()]}`; };
const dayShort = (s) => { const d = asDate(s); return `${WD[d.getDay()]}, ${d.getDate()} ${MON_GEN[d.getMonth()]}`; };

let toastTimer;
function toast(text, err = false) {
  const t = $('toast');
  t.replaceChildren(icon(err ? 'alert' : 'check'), h('span', {}, text));
  t.className = err ? 'err' : ''; t.hidden = false;
  t.style.animation = 'none'; void t.offsetWidth; t.style.animation = '';
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.hidden = true), 2600);
  if (err) buzz('error');
}
const confirmBox = (text) => new Promise((res) => (inTelegram() && tg.showConfirm ? tg.showConfirm(text, res) : res(window.confirm(text))));

async function copy(text) {
  try { await navigator.clipboard.writeText(text); }
  catch (_) { const ta = h('textarea', {}, text); document.body.append(ta); ta.select(); document.execCommand('copy'); ta.remove(); }
  buzz(); toast('Скопировано');
}

async function api(path, body) {
  const headers = { 'Content-Type': 'application/json' };
  if (inTelegram()) headers.Authorization = 'tma ' + tg.initData;
  if (DEV_USER) headers['X-Dev-User'] = DEV_USER;
  let r;
  try { r = await fetch(path, { method: body ? 'POST' : 'GET', headers, body: body ? JSON.stringify(body) : undefined }); }
  catch (_) { const e = new Error('Нет связи с сервером. Попробуй чуть позже'); e.offline = true; throw e; }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(data.error || 'Ошибка ' + r.status); e.status = r.status; e.data = data; throw e; }
  return data;
}

async function act(fn, okText) {
  try {
    const res = await fn();
    if (okText) { buzz(); toast(typeof okText === 'function' ? okText(res) : okText); }
    await render();
    return res;
  } catch (e) { toast(e.message, true); return null; }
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
    h('div', { class: 'sheet', role: 'dialog', 'aria-label': title }, h('div', { class: 'grip' }),
      h('h3', {}, title), sub ? h('div', { class: 'sub' }, sub) : null, body));
  root.replaceChildren(back);
  closeSheet = close;
  if (tg && tg.BackButton) { tg.BackButton.onClick(close); tg.BackButton.show(); }
  return close;
}

const pageTop = (kicker, title, right) => h('header', { class: 'top' }, h('div', { class: 'grow' }, h('div', { class: 'kicker' }, kicker), h('h1', {}, title)), right || null);
const section = (text, right) => h('div', { class: 'section' }, h('span', {}, text), right || null);
const dot = (color) => h('span', { class: 'dot', style: { background: color } });
const iconBtn = (name, label, onclick) => h('button', { class: 'iconbtn', 'aria-label': label, onclick }, icon(name));

// Два отчёта ведутся отдельно: у каждого свои отметки и часы
const sheetSwitch = () => h('div', { class: 'seg', role: 'group', 'aria-label': 'Отчёт' }, Object.entries(SHEETS).map(([key, label]) =>
  h('button', { class: S.sheet === key ? 'on' : '', 'aria-pressed': String(S.sheet === key), onclick: () => {
    if (S.sheet === key) return;
    S.sheet = key; localStorage.setItem('sheet', key); haptic(); render();
  } }, label)));

// ───────────────────────────────────────────── вкладка «День»
async function renderDay(root) {
  const data = S.dayData = await api(`/api/day?sheet=${S.sheet}&date=${S.date}`);
  const picker = h('input', { type: 'date', class: 'hidden-picker', value: S.date, onchange: (e) => { if (e.target.value) { S.date = e.target.value; render(); } } });
  const title = h('button', { class: 'titlebtn', onclick: () => { try { picker.showPicker(); } catch (_) { picker.click(); } } }, dayTitle(S.date));
  root.append(h('header', { class: 'top' }, h('div', { class: 'grow' }, h('div', { class: 'kicker' }, `Группа ${S.me.group}`), title, picker)));
  root.append(sheetSwitch());

  const tip = homeTip();
  if (tip) root.append(tip);

  root.append(h('div', { class: 'week' },
    iconBtn('left', 'Прошлая неделя', () => { S.date = addDays(S.date, -7); haptic(); render(); }),
    h('div', { class: 'days' }, data.week.map((w) => {
      const d = asDate(w.date);
      return h('button', { class: 'wd' + (w.date === S.date ? ' on' : '') + (w.date === S.me.today ? ' today' : ''), onclick: () => { S.date = w.date; haptic(); render(); } },
        h('span', { class: 'n' }, WD[d.getDay()]), h('b', {}, d.getDate()), h('i', { class: w.absent ? 'has' : '' }, w.absent || ''));
    })),
    iconBtn('right', 'Следующая неделя', () => { S.date = addDays(S.date, 7); haptic(); render(); })));

  if (!data.students.length) {
    root.append(h('div', { class: 'empty' }, icon('users'), h('b', {}, 'Список группы пуст'),
      h('p', {}, 'Добавь учащихся — вставь ФИО списком или пришли боту ведомость .xlsx.'),
      h('button', { class: 'btn primary', onclick: addStudents }, 'Добавить список')));
    return;
  }

  const absent = data.students.filter((s) => s.mark);
  const sum = absent.reduce((a, s) => a + s.mark.hours, 0);
  const step = (delta) => act(() => api('/api/day/hours', { sheet: S.sheet, date: S.date, hours: Math.max(0, Math.min(12, data.hours + delta)) }));
  root.append(h('div', { class: 'bar' },
    h('div', { class: 'grow' },
      h('div', { class: 'k' }, 'Часов в этот день'),
      h('div', { class: 'v' }, absent.length ? `Отсутствуют: ${absent.length} · ${sum} ч` : data.hours ? 'Все на месте' : 'Занятий нет')),
    h('div', { class: 'stepper' },
      h('button', { 'aria-label': 'Меньше часов', onclick: () => step(-1), disabled: data.hours <= 0 }, icon('minus')),
      h('b', {}, data.hours),
      h('button', { 'aria-label': 'Больше часов', onclick: () => step(1), disabled: data.hours >= 12 }, icon('plus')))));

  root.append(h('div', { class: 'list' }, data.students.map((s) => {
    const m = s.mark, r = m && reason(m.reason);
    return h('button', { class: 'row' + (m ? ' absent' : ''), style: m ? { '--c': r.color } : null, onclick: () => markSheet(s, S.date, data.hours) },
      h('div', { class: 'grow' }, h('div', { class: 't' }, shortName(s.name)),
        m ? h('div', { class: 's' }, r.label + (m.comment ? ' · ' + m.comment : '')) : null),
      m ? h('span', { class: 'hrs' }, m.hours, h('small', {}, 'ч')) : null);
  })));
  root.append(h('p', { class: 'foot' }, 'Нажми на фамилию, чтобы отметить отсутствие'));
}

function markSheet(student, date, dayHours) {
  const m = student.mark;
  let hours = m ? m.hours : (dayHours || 2);
  let why = m ? m.reason : null;
  const hv = h('b', {}, hours);
  const quick = h('div', { class: 'chips' });
  const setHours = (v) => { hours = Math.max(1, Math.min(12, v)); hv.textContent = hours; paintQuick(); haptic(); };
  const paintQuick = () => quick.replaceChildren(...[...new Set([dayHours, 2, 4, 6].filter((x) => x > 0))].map((x) =>
    h('button', { class: 'chip' + (x === hours ? ' on' : ''), onclick: () => setHours(x) }, x === dayHours ? `Весь день · ${x}` : `${x} ч`)));
  paintQuick();
  const reasonBox = h('div', { class: 'reasons' });
  const paintReasons = () => reasonBox.replaceChildren(...reasons().map((r) => h('button', {
    class: 'reason' + (why === r.key ? ' on' : ''), style: { '--c': r.color }, onclick: () => { why = r.key; haptic(); paintReasons(); },
  }, dot(r.color), h('span', {}, r.label))));
  paintReasons();
  const comment = h('input', { class: 'input', type: 'text', maxlength: 120, placeholder: 'Комментарий, например: 2 трпо', value: (m && m.comment) || '' });
  const save = async () => {
    const res = await act(() => api('/api/mark', { sheet: S.sheet, student_id: student.id, date, hours, reason: why || 'unknown', comment: comment.value }));
    if (res) { buzz(); close(); }
  };
  const close = sheet(student.name, `${dayShort(date)} · ${SHEETS[S.sheet].toLowerCase()} отчёт`,
    h('div', { class: 'stack' },
      h('div', { class: 'label' }, 'Пропустил'),
      h('div', { class: 'bigstep' },
        h('button', { 'aria-label': 'Меньше', onclick: () => setHours(hours - 1) }, icon('minus')),
        h('div', {}, hv, h('span', {}, 'ч')),
        h('button', { 'aria-label': 'Больше', onclick: () => setHours(hours + 1) }, icon('plus'))),
      quick,
      h('div', { class: 'label' }, 'Причина'), reasonBox,
      comment,
      h('button', { class: 'btn primary', onclick: save }, m ? 'Сохранить' : 'Отметить отсутствие'),
      m ? h('button', { class: 'btn ghost', onclick: async () => { if (await act(() => api('/api/mark/clear', { sheet: S.sheet, student_id: student.id, date }), 'Отметка снята') !== null) close(); } }, 'Был на занятиях') : null));
}

// ───────────────────────────────────────────── вкладка «Месяц»
async function renderMonth(root) {
  const data = S.monthData = await api(`/api/month?sheet=${S.sheet}&month=${S.month}`);
  root.append(pageTop(`Группа ${S.me.group}`, data.title, h('div', { class: 'pair' },
    iconBtn('left', 'Прошлый месяц', () => { S.month = addMonths(S.month, -1); haptic(); render(); }),
    iconBtn('right', 'Следующий месяц', () => { S.month = addMonths(S.month, 1); haptic(); render(); }))));

  root.append(sheetSwitch());
  root.append(h('div', { class: 'stats' },
    h('div', {}, h('b', {}, data.total), h('span', {}, 'часов пропущено')),
    h('div', {}, h('b', {}, data.excused), h('span', {}, 'уважительных')),
    h('div', {}, h('b', { class: data.unexcused ? 'red' : '' }, data.unexcused), h('span', {}, 'неуважительных'))));

  const exp = (kind) => act(() => api('/api/export', { month: S.month, kind }), 'Файл отправлен в чат с ботом');
  root.append(h('div', { class: 'card export' },
    h('button', { class: 'btn', onclick: () => exp(S.sheet) }, icon(S.sheet === 'color' ? 'grid' : 'file'), `${SHEETS[S.sheet]} отчёт в Excel`),
    h('div', { class: 'muted' }, data.unknown
      ? h('span', { class: 'warn' }, dot(reason('unknown').color), `Ещё ${hoursText(data.unknown)} «не знаю» — они только в общей сумме`)
      : 'Таблица Excel придёт файлом в чат с ботом')));

  if (!data.students.length) { root.append(h('div', { class: 'empty' }, icon('month'), h('b', {}, 'Пока пусто'), h('p', {}, 'Добавь список группы во вкладке «Группа».'))); return; }
  const [y, mo] = S.month.split('-').map(Number);
  const sundays = new Set(); for (let d = 1; d <= data.days; d++) if (new Date(y, mo - 1, d).getDay() === 0) sundays.add(d);
  const sorted = [...data.students].sort((a, b) => b.total - a.total || a.name.localeCompare(b.name, 'ru'));
  root.append(section('По учащимся'));
  root.append(h('div', { class: 'list' }, sorted.map((s) => h('button', { class: 'row mrow', onclick: () => studentSheet(s) },
    h('div', { class: 'grow' },
      h('div', { class: 't' }, shortName(s.name)),
      h('div', { class: 'strip' }, Array.from({ length: data.days }, (_, i) => {
        const m = s.marks[i + 1];
        return h('i', { class: m ? 'm' : sundays.has(i + 1) ? 'sun' : '', style: m ? { background: reason(m.r).color } : null });
      }))),
    s.total ? h('div', { class: 'tot' }, h('b', {}, s.total), h('small', {}, s.unexcused ? `н/у ${s.unexcused}` : 'ч')) : h('div', { class: 'tot zero' }, '—')))));
}

function studentSheet(s) {
  const days = Object.keys(s.marks).map(Number).sort((a, b) => a - b);
  const date = (d) => `${S.month}-${String(d).padStart(2, '0')}`;
  const body = days.length
    ? h('div', { class: 'list flat' }, days.map((d) => {
      const m = s.marks[d], r = reason(m.r);
      return h('button', { class: 'row absent', style: { '--c': r.color }, onclick: async () => {
        closeSheet && closeSheet();
        const day = await api(`/api/day?sheet=${S.sheet}&date=${date(d)}`).catch(() => null);
        markSheet({ id: s.id, name: s.name, mark: { hours: m.h, reason: m.r, comment: m.c } }, date(d), day ? day.hours : m.h);
      } }, h('div', { class: 'grow' }, h('div', { class: 't' }, dayShort(date(d))), h('div', { class: 's' }, r.label + (m.c ? ' · ' + m.c : ''))),
      h('span', { class: 'hrs' }, m.h, h('small', {}, 'ч')));
    }))
    : h('p', { class: 'muted center' }, 'В этом месяце без пропусков');
  sheet(s.name, s.total ? `${hoursText(s.total)} · неуважительных ${s.unexcused}` : S.monthData.title, body);
}

// ───────────────────────────────────────────── вкладка «Группа»
async function renderGroup(root) {
  const [{ students }, access] = await Promise.all([api('/api/students'), S.me.admin ? api('/api/access') : null]);
  root.append(pageTop('Настройки', `Группа ${S.me.group}`, h('button', { class: 'btn small', onclick: editGroup }, icon('pen'), 'Номер')));

  root.append(section(`Список · ${people(students.length)}`, h('button', { class: 'link', onclick: addStudents }, icon('plus'), 'Добавить')));
  if (students.length) {
    root.append(h('div', { class: 'list' }, students.map((s, i) => h('button', { class: 'row', onclick: () => studentEdit(s) },
      h('span', { class: 'num' }, i + 1), h('div', { class: 'grow t' }, s.name)))));
  } else {
    root.append(h('div', { class: 'card muted' }, 'Вставь ФИО списком или пришли боту ведомость .xlsx — список возьмётся из столбца «ФИО».'));
  }

  if (access) {
    root.append(section('Доступ', h('button', { class: 'link', onclick: invite }, icon('link'), 'Пригласить')));
    root.append(h('div', { class: 'list' }, access.members.map((m) => h('div', { class: 'row static' },
      h('div', { class: 'grow' }, h('div', { class: 't' }, m.name), h('div', { class: 's' }, m.admin ? 'владелец' : m.username ? '@' + m.username : 'может отмечать')),
      m.admin ? null : iconBtn('x', 'Убрать доступ', async () => {
        if (await confirmBox(`Забрать доступ у ${m.name}?`)) act(() => api('/api/access/remove', { user_id: m.user_id }), 'Доступ закрыт');
      })))));
    if (access.invites.length) root.append(h('p', { class: 'foot' }, `Неиспользованных приглашений: ${access.invites.length}`));
  }

  root.append(section('Телефон'));
  root.append(h('div', { class: 'list' }, h('button', { class: 'row', onclick: () => Home.add() },
    icon('phone', 'lead'), h('div', { class: 'grow' }, h('div', { class: 't' }, 'На экран «Домой»'), h('div', { class: 's' }, Home.added() ? 'Иконка уже есть' : 'Открывать журнал одним нажатием')))));
}

function addStudents() {
  const ta = h('textarea', { class: 'input', rows: 8, placeholder: 'Иванов Иван Иванович\nПетрова Анна Сергеевна\n…' });
  const close = sheet('Добавить в список', 'Каждый человек — с новой строки. Порядок по алфавиту наведётся сам.',
    h('div', { class: 'stack' }, ta,
      h('button', { class: 'btn primary', onclick: async () => {
        const res = await act(() => api('/api/students/add', { names: ta.value }), (r) => (r.added ? `Добавлено: ${r.added}` : 'Новых нет — все уже в списке'));
        if (res) { await refreshMe(); close(); render(); }
      } }, 'Добавить'),
      h('p', { class: 'muted small' }, 'Можно и так: пришли боту ведомость .xlsx — ФИО возьмутся из неё.')));
  setTimeout(() => ta.focus(), 250);
}

function studentEdit(s) {
  const inp = h('input', { class: 'input', value: s.name, maxlength: 80 });
  const close = sheet('Учащийся', null, h('div', { class: 'stack' }, inp,
    h('button', { class: 'btn primary', onclick: async () => { if (await act(() => api('/api/students/rename', { id: s.id, name: inp.value }), 'Сохранено') !== null) close(); } }, 'Сохранить'),
    h('button', { class: 'btn ghost danger', onclick: async () => {
      if (!(await confirmBox(`Убрать ${s.name} из списка? Пропуски за прошлые месяцы останутся в таблицах.`))) return;
      if (await act(() => api('/api/students/remove', { id: s.id }), 'Убран из списка') !== null) { await refreshMe(); close(); }
    } }, icon('trash'), 'Убрать из списка')));
}

function editGroup() {
  const inp = h('input', { class: 'input', value: S.me.group, maxlength: 20, inputmode: 'numeric' });
  const close = sheet('Номер группы', 'Пишется в заголовке таблиц', h('div', { class: 'stack' }, inp,
    h('button', { class: 'btn primary', onclick: async () => {
      if (await act(() => api('/api/group', { group: inp.value }), 'Сохранено') !== null) { await refreshMe(); close(); render(); }
    } }, 'Сохранить')));
}

async function invite() {
  let res;
  try { res = await api('/api/access/invite', {}); } catch (e) { toast(e.message, true); return; }
  const share = () => {
    const url = `https://t.me/share/url?url=${encodeURIComponent(res.link)}&text=${encodeURIComponent('Доступ к журналу пропусков группы')}`;
    if (inTelegram() && tg.openTelegramLink) tg.openTelegramLink(url); else window.open(url);
  };
  sheet('Приглашение', `Ссылка на одного человека, действует ${res.days} дней`, h('div', { class: 'stack' },
    h('button', { class: 'copyrow', onclick: () => copy(res.link) }, h('span', { class: 'grow ellipsis' }, res.link), icon('copy')),
    h('button', { class: 'btn primary', onclick: share }, icon('share'), 'Отправить в Telegram'),
    h('p', { class: 'muted small' }, 'Человек откроет ссылку, нажмёт «Старт» у бота — и журнал станет ему доступен. Забрать доступ можно здесь же.')));
  render();
}

// ───────────────────────────────────────────── экран «Домой»
const Home = {
  status: localStorage.getItem('homeAdded') ? 'added' : 'unknown',
  link: () => `tg://resolve?domain=${S.me.bot}&startapp=home`,
  native: () => !!(tg && tg.addToHomeScreen && tg.isVersionAtLeast && tg.isVersionAtLeast('8.0')),
  added() { return this.status === 'added'; },
  markAdded() { this.status = 'added'; localStorage.setItem('homeAdded', '1'); document.querySelectorAll('.hometip').forEach((el) => el.remove()); },
  check() {
    const start = (tg && tg.initDataUnsafe && tg.initDataUnsafe.start_param) || params.get('tgWebAppStartParam');
    if (start === 'home') this.markAdded();
    if (!this.native() || !tg.checkHomeScreenStatus) return;
    try { tg.checkHomeScreenStatus((st) => { if (st === 'added') this.markAdded(); else if (!this.added()) this.status = st || 'unknown'; }); } catch (_) {}
    try { tg.onEvent('homeScreenAdded', () => { this.markAdded(); buzz(); toast('Иконка на экране «Домой»'); }); } catch (_) {}
  },
  add() {
    if (this.native() && this.status !== 'unsupported' && !this.added()) { try { tg.addToHomeScreen(); return; } catch (_) {} }
    homeSheet();
  },
};
const isIOS = () => (tg && tg.platform && tg.platform !== 'unknown' ? tg.platform === 'ios' : /iPhone|iPad|iPod/.test(navigator.userAgent));

function homeSheet() {
  const step = (n, ...text) => h('div', { class: 'step' }, h('span', { class: 'n' }, n), h('div', {}, ...text));
  const link = h('button', { class: 'copyrow', onclick: () => copy(Home.link()) }, h('span', { class: 'grow ellipsis' }, Home.link()), icon('copy'));
  sheet('На экран «Домой»', 'Журнал — одним нажатием', isIOS()
    ? h('div', { class: 'stack' },
      step(1, 'Скопируй ссылку:'), link,
      step(2, 'Открой «Команды» (Shortcuts) → ', h('b', {}, '«+»'), ' справа вверху.'),
      step(3, h('b', {}, '«Добавить действие»'), ' → ', h('b', {}, '«Открыть URL»'), ' → вставь ссылку.'),
      step(4, 'Нажми на название вверху → ', h('b', {}, '«Переименовать»'), ' → «Журнал».'),
      step(5, 'Там же ', h('b', {}, '«На экран „Домой“»'), ' → ', h('b', {}, '«Добавить»'), '.'))
    : h('div', { class: 'stack' },
      step(1, 'Нажми ', h('b', {}, '⋮'), ' справа вверху этого окна.'),
      step(2, 'Выбери ', h('b', {}, '«Добавить на главный экран»'), '.'),
      h('p', { class: 'muted small' }, 'Нет такого пункта — обнови Telegram или сделай ярлык из ссылки:'), link));
}

function homeTip() {
  if (Home.added() || localStorage.getItem('homeTip') === 'done') return null;
  const el = h('div', { class: 'hometip' },
    icon('phone', 'lead'),
    h('div', { class: 'grow' }, h('b', {}, 'Журнал на экран «Домой»'), h('div', { class: 's' }, 'Открывать одним нажатием')),
    h('button', { class: 'btn small', onclick: () => Home.add() }, 'Добавить'),
    h('button', { class: 'x', 'aria-label': 'Скрыть', onclick: () => { localStorage.setItem('homeTip', 'done'); el.remove(); } }, icon('x')));
  return el;
}

// ───────────────────────────────────────────── каркас
const TABS = [['day', 'День', 'day'], ['month', 'Месяц', 'month'], ['group', 'Группа', 'users']];
function renderTabs() {
  const nav = $('tabs');
  nav.hidden = false;
  nav.replaceChildren(...TABS.map(([key, label, ic]) => h('button', { class: S.tab === key ? 'on' : '', onclick: () => { if (S.tab !== key) { S.tab = key; haptic(); window.scrollTo(0, 0); render(); } } }, icon(ic), h('span', {}, label))));
}

let renderSeq = 0;
async function render() {
  const seq = ++renderSeq;
  const root = h('div', { class: 'page' });
  try {
    if (S.tab === 'day') await renderDay(root);
    else if (S.tab === 'month') await renderMonth(root);
    else await renderGroup(root);
  } catch (e) { if (seq === renderSeq) return gate(e); }
  if (seq !== renderSeq) return;
  $('app').replaceChildren(root);
  renderTabs();
}

async function refreshMe() { S.me = await api('/api/me'); }

function screen(ic, title, text, ...actions) {
  $('tabs').hidden = true;
  $('app').replaceChildren(h('div', { class: 'gate' }, h('div', { class: 'gate-ic' }, icon(ic)), h('h2', {}, title), h('p', {}, text), ...actions));
}

async function gate(e) {
  if (e.status === 401 || (!inTelegram() && !DEV_USER)) {
    let bot = '';
    try { bot = (await api('/api/bot')).bot; } catch (_) {}
    return screen('lock', 'Только в Telegram', 'Журнал открывается из бота в Telegram.',
      bot ? h('a', { class: 'btn primary', href: `https://t.me/${bot}?startapp` }, 'Открыть в Telegram') : null);
  }
  if (e.status === 403) {
    return screen('lock', 'Нет доступа', 'Журнал доступен только по приглашению. Попроси ссылку у владельца журнала.',
      e.data && e.data.id ? h('p', { class: 'muted small' }, `Твой Telegram id: ${e.data.id}`) : null);
  }
  return screen('alert', e.offline ? 'Нет связи' : 'Что-то пошло не так', e.message,
    h('button', { class: 'btn primary', onclick: boot }, 'Повторить'));
}

async function boot() {
  if (tg) {
    try { tg.ready(); tg.expand(); } catch (_) {}
    try { tg.setHeaderColor('#0f0f10'); tg.setBackgroundColor('#0f0f10'); tg.setBottomBarColor && tg.setBottomBarColor('#0f0f10'); } catch (_) {}
    try { tg.disableVerticalSwipes && tg.disableVerticalSwipes(); } catch (_) {}
  }
  if (!inTelegram() && !DEV_USER) return gate({ status: 401 });
  try { await refreshMe(); } catch (e) { return gate(e); }
  Home.check();
  if (!S.date) {
    const t = S.me.today;
    S.date = asDate(t).getDay() === 0 ? addDays(t, -1) : t;  // в воскресенье — суббота
    S.month = t.slice(0, 7);
  }
  if (!S.me.students) S.tab = 'group';
  render();
}

boot();
