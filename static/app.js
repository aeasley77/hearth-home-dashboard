/* Hearth dashboard: deliberately plain JavaScript, no frontend build tools. */
'use strict';

const state = { settings: { timezone: 'America/New_York' }, tasks: [], events: [], weather: null };
const $ = (id) => document.getElementById(id);
const DAY_MS = 86400000;
let renderedDay = '';
const WEATHER_CODES = {
  0: ['Clear sky', '☀️'], 1: ['Mostly clear', '🌤️'], 2: ['Partly cloudy', '⛅'],
  3: ['Cloudy', '☁️'], 45: ['Foggy', '🌫️'], 48: ['Foggy', '🌫️'],
  51: ['Light drizzle', '🌦️'], 53: ['Drizzle', '🌦️'], 55: ['Drizzle', '🌧️'],
  56: ['Freezing drizzle', '🌧️'], 57: ['Freezing drizzle', '🌧️'],
  61: ['Light rain', '🌦️'], 63: ['Rain', '🌧️'], 65: ['Heavy rain', '🌧️'],
  66: ['Freezing rain', '🌧️'], 67: ['Freezing rain', '🌧️'],
  71: ['Light snow', '🌨️'], 73: ['Snow', '❄️'], 75: ['Heavy snow', '❄️'],
  77: ['Snow grains', '❄️'], 80: ['Rain showers', '🌦️'], 81: ['Rain showers', '🌧️'],
  82: ['Heavy showers', '🌧️'], 85: ['Snow showers', '🌨️'], 86: ['Snow showers', '🌨️'],
  95: ['Thunderstorms', '⛈️'], 96: ['Thunderstorms', '⛈️'], 99: ['Thunderstorms', '⛈️'],
};

function condition(code) { return WEATHER_CODES[code] || ['Changing conditions', '🌤️']; }
function rounded(value) { return typeof value === 'number' ? Math.round(value) : '--'; }
function el(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = String(text);
  return item;
}
function add(parent, ...children) {
  children.forEach((child) => parent.appendChild(child));
  return parent;
}
function clearChildren(parent) {
  while (parent.firstChild) parent.removeChild(parent.firstChild);
}
function valueAt(values, index) {
  return values && values[index] !== undefined ? values[index] : undefined;
}
function todayISO() {
  const parts = new Intl.DateTimeFormat('en-US', { timeZone: state.settings.timezone, year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date());
  const get = (type) => {
    const part = parts.find((item) => item.type === type);
    return part ? part.value : '';
  };
  return `${get('year')}-${get('month')}-${get('day')}`;
}
function dayDate(day) { return new Date(`${day}T12:00:00Z`); }
function dayLabel(day, options = { weekday: 'short', timeZone: 'UTC' }) { return new Intl.DateTimeFormat('en-US', options).format(dayDate(day)); }
function humanDay(day) {
  if (!day) return 'No due date';
  const now = todayISO();
  if (day === now) return 'Today';
  const tomorrow = new Date(dayDate(now).getTime() + DAY_MS).toISOString().slice(0, 10);
  if (day === tomorrow) return 'Tomorrow';
  return dayLabel(day, { month: 'short', day: 'numeric', timeZone: 'UTC' });
}
function eventTime(start) {
  const [hours, minutes] = start.slice(11, 16).split(':').map(Number);
  const hour12 = hours % 12 || 12;
  return `${hour12}:${minutes < 10 ? `0${minutes}` : minutes} ${hours < 12 ? 'AM' : 'PM'}`;
}
async function api(url, options = {}) {
  const requestOptions = {
    method: options.method || 'GET',
    headers: options.body ? { 'Content-Type': 'application/json' } : {},
    cache: 'no-store',
  };
  if (options.body) requestOptions.body = options.body;
  const response = await fetch(url, requestOptions);
  let data;
  try { data = await response.json(); } catch (err) { throw new Error('Unexpected response from the dashboard server'); }
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}
function refreshClock() {
  let now = new Date();
  let timezone = state.settings.timezone;
  const hour = Number(new Intl.DateTimeFormat('en-US', { timeZone: timezone, hour: 'numeric', hour12: false }).format(now)) % 24;
  const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  clearChildren($('greeting'));
  add($('greeting'), document.createTextNode(greeting), el('span', 'soft-period', '.'));
  $('clock-message').textContent = hour < 12 ? 'Here’s to a good day ahead.' : hour < 17 ? 'One thing at a time.' : 'Make room for what matters.';
  const parts = new Intl.DateTimeFormat('en-US', { timeZone: timezone, hour: 'numeric', minute: '2-digit', hour12: true }).formatToParts(now);
  $('clock-time').textContent = parts.filter((x) => x.type === 'hour' || x.type === 'minute' || x.type === 'literal' && x.value.includes(':')).map((x) => x.value).join('');
  const dayPeriod = parts.find((x) => x.type === 'dayPeriod');
  $('clock-ampm').textContent = dayPeriod ? dayPeriod.value : '';
  $('clock-long-date').textContent = new Intl.DateTimeFormat('en-US', { timeZone: timezone, weekday: 'long', month: 'long', day: 'numeric' }).format(now);
  $('topbar-date').textContent = new Intl.DateTimeFormat('en-US', { timeZone: timezone, weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }).format(now);
}
function renderWeather() {
  const { weather, settings } = state;
  const location = settings.location_label || 'Set your city';
  $('weather-location').textContent = location;
  $('location-tag').textContent = `⌖  ${location}`;
  if (!weather || !weather.current || !weather.daily) {
    $('temperature').textContent = '--';
    $('weather-description').textContent = 'Forecast temporarily unavailable';
    $('weather-update').textContent = 'WEATHER OFFLINE';
    $('weather-icon').textContent = '☁️';
    clearChildren($('forecast-list'));
    $('forecast-list').appendChild(el('div', 'empty-state', 'Weather is unavailable. Check your network connection, or set your city using the gear icon.'));
    return;
  }
  $('weather-update').textContent = weather.status === 'stale' ? 'LAST KNOWN' : 'LIVE FORECAST';
  $('temperature').textContent = rounded(weather.current.temperature_2m);
  $('weather-description').textContent = condition(weather.current.weather_code)[0];
  $('weather-icon').textContent = condition(weather.current.weather_code)[1];
  const daily = weather.daily;
  $('high-low').textContent = `${rounded(valueAt(daily.temperature_2m_max, 0))}° / ${rounded(valueAt(daily.temperature_2m_min, 0))}°`;
  $('feels-like').textContent = `${rounded(weather.current.apparent_temperature)}°`;
  $('rain-chance').textContent = `${rounded(valueAt(daily.precipitation_probability_max, 0))}%`;
  const days = daily.time || [];
  const lows = daily.temperature_2m_min || [];
  const highs = daily.temperature_2m_max || [];
  const min = Math.min(...lows.filter(Number.isFinite), 0), max = Math.max(...highs.filter(Number.isFinite), 80);
  const span = Math.max(1, max - min);
  const list = $('forecast-list'); clearChildren(list);
  const rows = document.createDocumentFragment();
  days.slice(0, 5).forEach((day, i) => {
    const row = el('div', 'forecast-day');
    const name = day === todayISO() ? 'Today' : dayLabel(day);
    const symbol = el('span', 'forecast-icon', condition(valueAt(daily.weather_code, i))[1]);
    const bar = el('span', 'forecast-bar');
    const fill = el('span');
    const low = Number.isFinite(lows[i]) ? lows[i] : min, high = Number.isFinite(highs[i]) ? highs[i] : low;
    fill.style.left = `${Math.max(0, (low - min) / span * 100)}%`;
    fill.style.width = `${Math.max(7, (high - low) / span * 100)}%`;
    bar.appendChild(fill);
    const temp = el('div', 'forecast-temp');
    add(temp, document.createTextNode(`${rounded(highs[i])}° `), el('span', 'low', `${rounded(lows[i])}°`));
    add(row, el('span', 'day-name', name), symbol, bar, temp, el('span', 'rain-tiny', `☂ ${rounded(valueAt(daily.precipitation_probability_max, i))}%`));
    rows.appendChild(row);
  });
  list.appendChild(rows);
}
function renderEvents() {
  const list = $('agenda-list'); clearChildren(list);
  const events = state.events.filter((e) => e.start_at.slice(0, 10) >= todayISO()).slice(0, 5);
  $('event-count').textContent = String(state.events.filter((e) => e.start_at.slice(0, 10) >= todayISO()).length);
  if (!events.length) {
    list.appendChild(el('div', 'empty-state', 'Your calendar is clear. Use “Add event” to put birthdays, appointments, and important dates on the dashboard.'));
    return;
  }
  const rows = document.createDocumentFragment();
  events.forEach((event) => {
    const row = el('div', 'agenda-item');
    const dateBox = el('div', 'date-box');
    add(dateBox, el('span', 'month', dayLabel(event.start_at.slice(0, 10), { month: 'short', timeZone: 'UTC' }).toUpperCase()), el('span', 'day', event.start_at.slice(8, 10)));
    const details = el('div');
    const time = event.all_day ? 'All day' : eventTime(event.start_at);
    add(details, el('div', 'event-title', event.title), el('div', 'event-time', `${humanDay(event.start_at.slice(0, 10))} · ${time}${event.source === 'google' ? ' · Google' : ''}`));
    if (event.source === 'google') {
      add(row, dateBox, el('span', `calendar-stripe ${event.color}`), details, el('span', 'event-source', 'G'));
    } else {
      const del = el('button', 'item-delete', '×');
      del.type = 'button'; del.title = `Delete event ${event.title}`; del.setAttribute('aria-label', del.title);
      del.addEventListener('click', () => removeItem('events', event.id, event.title));
      add(row, dateBox, el('span', `calendar-stripe ${event.color}`), details, del);
    }
    rows.appendChild(row);
  });
  list.appendChild(rows);
}
function renderTasks() {
  const list = $('tasks-list'); clearChildren(list);
  const tasks = state.tasks;
  $('task-count').textContent = String(tasks.filter((x) => !x.completed).length);
  if (!tasks.length) {
    list.appendChild(el('div', 'empty-state', 'Nothing to remember yet. Add trash pickup, HVAC filters, errands, or any household to-do.'));
    return;
  }
  const rows = document.createDocumentFragment();
  tasks.forEach((task) => {
    const row = el('div', `task-row${task.completed ? ' done' : ''}`);
    const check = el('input', 'task-check');
    check.type = 'checkbox'; check.checked = task.completed;
    check.setAttribute('aria-label', `Mark ${task.title} ${task.completed ? 'incomplete' : 'complete'}`);
    check.addEventListener('change', async () => {
      try { await api(`/api/tasks/${task.id}`, { method: 'PATCH', body: JSON.stringify({ completed: check.checked }) }); await refreshData(); }
      catch (err) { check.checked = !check.checked; alert(err.message); }
    });
    const copy = el('div', 'task-copy');
    add(copy, el('div', 'task-title', task.title), el('div', 'task-tag', task.category));
    const isUrgent = !task.completed && task.due_date && task.due_date <= todayISO();
    const due = el('div', `task-due${isUrgent ? ' urgent' : ''}`, humanDay(task.due_date));
    const del = el('button', 'item-delete', '×');
    del.type = 'button'; del.title = `Delete reminder ${task.title}`; del.setAttribute('aria-label', del.title);
    del.addEventListener('click', () => removeItem('tasks', task.id, task.title));
    add(row, check, copy, due, del); rows.appendChild(row);
  });
  list.appendChild(rows);
}
async function refreshData() {
  try {
    const data = await api('/api/dashboard');
    Object.assign(state, data);
    applyTheme(data.settings && data.settings.theme ? data.settings.theme : 'standard');
    updateCalendarSettings(data.google_calendar || {});
    $('service-status').textContent = 'LOCAL DASHBOARD';
    $('last-sync').textContent = `Updated ${new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: '2-digit' }).format(new Date())}`;
    $('greeting-caption').textContent = `Welcome to ${state.settings.home_name}. A little less to keep in your head.`;
    refreshClock(); renderWeather(); renderEvents(); renderTasks();
    renderedDay = todayISO();
  } catch (err) {
    $('service-status').textContent = 'CONNECTION LOST';
    $('last-sync').textContent = 'Server connection unavailable';
    console.error('Dashboard refresh failed:', err);
  }
}
async function removeItem(resource, id, title) {
  if (!window.confirm(`Delete “${title}”?`)) return;
  try { await api(`/api/${resource}/${id}`, { method: 'DELETE' }); await refreshData(); }
  catch (err) { alert(err.message); }
}
function openModal(kind) {
  $('modal-backdrop').hidden = false;
  $('modal-error').hidden = true;
  $('task-form').hidden = kind !== 'task';
  $('event-form').hidden = kind !== 'event';
  $('settings-form').hidden = kind !== 'settings';
  $('modal-heading').textContent = kind === 'task' ? 'Add a reminder' : kind === 'event' ? 'Add an event' : 'Dashboard settings';
  if (kind === 'settings') {
    $('home-name-input').value = state.settings.home_name || '';
    $('dashboard-theme-select').value = state.settings.theme || 'standard';
    updateCalendarSettings(state.google_calendar || {});
  }
  if (kind === 'event') {
    const date = new Date(); date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
    $('event-form').elements.start_at.value = date.toISOString().slice(0, 16);
  }
  setTimeout(() => {
    const firstInput = $('modal-backdrop').querySelector('input:not([hidden])');
    if (firstInput) firstInput.focus();
  }, 30);
}
function applyTheme(theme) {
  const allowed = ['standard', 'bottomland', 'bottomland-detailed', 'skyrim', 'skyrim-keep', 'fallout', 'fallout-retro'];
  const selected = allowed.includes(theme) ? theme : 'standard';
  document.body.dataset.theme = selected;
  const descriptions = {
    standard: 'Calm dark colors and clean cards.',
    bottomland: 'A restrained moss, bark, and field khaki palette.',
    'bottomland-detailed': 'Full repeating bark-and-leaf woodland camo with field-gear framing.',
    skyrim: 'Cool Nordic slate, steel, and old gold.',
    'skyrim-keep': 'Stone walls, timber headers, carved gold details, and medieval framing.',
    fallout: 'A clean, green phosphor inspired Pip-Boy palette.',
    'fallout-retro': 'Vintage CRT scanlines, phosphor glow, and a terminal-style interface.',
  };
  const description = $('theme-description');
  if (description) description.textContent = descriptions[selected];
}
async function saveTheme(theme) {
  const select = $('dashboard-theme-select');
  const previous = state.settings.theme || 'standard';
  applyTheme(theme);
  try {
    const result = await api('/api/settings', { method: 'PATCH', body: JSON.stringify({ theme }) });
    state.settings = result.settings;
  } catch (err) {
    select.value = previous;
    applyTheme(previous);
    modalError(`Could not save theme: ${err.message}`);
  }
}
function updateCalendarSettings(calendar) {
  const status = $('google-calendar-status');
  const button = $('google-calendar-connect');
  if (!status || !button) return;
  if (!calendar.configured) {
    status.textContent = 'Add the Google OAuth client ID and secret to the server configuration to connect.';
    button.disabled = true;
    button.textContent = 'Google OAuth not configured';
  } else if (calendar.connected) {
    const lastSync = calendar.last_sync ? `Last successful sync ${new Date(calendar.last_sync).toLocaleString()}` : 'Waiting for first sync';
    status.textContent = calendar.status === 'stale' ? `Google is unavailable. Showing saved events. ${lastSync}.` : `Connected · ${lastSync}`;
    button.disabled = calendar.status !== 'stale';
    button.textContent = calendar.status === 'stale' ? 'Reconnect Google Calendar' : 'Google Calendar connected';
  } else {
    status.textContent = 'Read-only access to your primary Google calendar. Start this from the dashboard computer.';
    button.disabled = false;
    button.textContent = 'Connect Google Calendar';
  }
}
async function connectGoogleCalendar() {
  const button = $('google-calendar-connect');
  const status = $('google-calendar-status');
  button.disabled = true;
  status.textContent = 'Opening Google authorization…';
  try {
    const data = await api('/api/calendar/connect');
    window.location.assign(data.authorization_url);
  } catch (err) {
    status.textContent = err.message;
    button.disabled = false;
  }
}
function closeModal() { $('modal-backdrop').hidden = true; clearChildren($('location-results')); }
function modalError(message) { $('modal-error').textContent = message; $('modal-error').hidden = false; }
function formValues(form) {
  const values = {};
  for (let i = 0; i < form.elements.length; i += 1) {
    const field = form.elements[i];
    if (field.name && !field.disabled && (!(field.type === 'checkbox' || field.type === 'radio') || field.checked)) {
      values[field.name] = field.value;
    }
  }
  return values;
}
async function submitForm(event, kind) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = formValues(form);
  try {
    await api(kind === 'task' ? '/api/tasks' : '/api/events', { method: 'POST', body: JSON.stringify(data) });
    form.reset(); closeModal(); await refreshData();
  } catch (err) { modalError(err.message); }
}
async function findCity() {
  const query = $('city-search').value.trim();
  const results = $('location-results'); clearChildren(results);
  if (query.length < 2) { modalError('Enter at least two characters.'); return; }
  $('modal-error').hidden = true;
  results.appendChild(el('div', 'settings-note', 'Searching...'));
  try {
    const cities = await api(`/api/locations?q=${encodeURIComponent(query)}`);
    clearChildren(results);
    if (!cities.length) { results.appendChild(el('div', 'settings-note', 'No cities found. Try another search.')); return; }
    for (const city of cities) {
      const button = el('button', 'city-result', `⌖  ${city.label}`);
      button.type = 'button';
      button.addEventListener('click', async () => {
        try {
          await api('/api/settings', { method: 'PATCH', body: JSON.stringify({
            location_label: city.label, latitude: city.latitude,
            longitude: city.longitude, timezone: city.timezone,
          }) });
          closeModal(); await refreshData();
        } catch (err) { modalError(err.message); }
      });
      results.appendChild(button);
    }
  } catch (err) { clearChildren(results); modalError(err.message); }
}
function initialize() {
  $('add-task-btn').addEventListener('click', () => openModal('task'));
  $('add-event-btn').addEventListener('click', () => openModal('event'));
  $('settings-btn').addEventListener('click', () => openModal('settings'));
  $('close-modal').addEventListener('click', closeModal);
  $('modal-backdrop').addEventListener('click', (event) => { if (event.target === event.currentTarget) closeModal(); });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closeModal(); });
  $('task-form').addEventListener('submit', (event) => submitForm(event, 'task'));
  $('event-form').addEventListener('submit', (event) => submitForm(event, 'event'));
  $('search-city-btn').addEventListener('click', findCity);
  $('city-search').addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); findCity(); } });
  $('save-home-name').addEventListener('click', async () => {
    try { await api('/api/settings', { method: 'PATCH', body: JSON.stringify({ home_name: $('home-name-input').value }) }); closeModal(); await refreshData(); }
    catch (err) { modalError(err.message); }
  });
  $('google-calendar-connect').addEventListener('click', connectGoogleCalendar);
  $('dashboard-theme-select').addEventListener('change', (event) => saveTheme(event.target.value));
  refreshClock(); refreshData();
  setInterval(refreshClock, 1000);
  setInterval(refreshData, 15 * 60 * 1000);
  // The minute check keeps dates, deadlines and upcoming items fresh across midnight.
  setInterval(() => {
    const today = todayISO();
    if (today !== renderedDay) {
      renderedDay = today;
      renderEvents(); renderTasks();
    }
  }, 60 * 1000);
}
document.addEventListener('DOMContentLoaded', initialize);
