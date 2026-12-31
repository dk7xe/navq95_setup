'use strict';

const byId = (id) => document.getElementById(id);

function element(tag, text, className) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (className) e.className = className;
  return e;
}

async function request(path, options) {
  const response = await fetch(path, options);
  if (response.status === 401) {
    location.reload();          // session ended: back to the login page
    throw new Error('not logged in');
  }
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response;
}

const post = (path, body) =>
  request(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body});

// ---- services and nodes --------------------------------------------------

function showServices(groups) {
  const tables = groups.map((group) => {
    const table = element('table');
    table.append(element('caption', group.title));
    for (const unit of group.units) {
      const row = element('tr');
      const name = element('td', unit.name.replace(/\.service$/, ''));
      name.title = unit.description;
      const state = element('td', unit.state, 'state ' + unit.level);
      if (unit.since) state.title = 'active since ' + unit.since;
      if (unit.restarts) state.textContent += ' (' + unit.restarts + ' restarts)';
      row.append(name, state);
      table.append(row);
    }
    return table;
  });
  byId('services').replaceChildren(...tables);
}

const openNamespaces = new Set();

function showNodes(ros) {
  const box = byId('nodes');
  if (!ros.available) {
    box.replaceChildren(element('p', 'ROS 2 is not available.'));
    return;
  }
  // Nodes inside a namespace (for example the MAVROS plugins) are folded.
  const top = [];
  const spaces = new Map();
  for (const name of ros.nodes) {
    const parts = name.split('/').filter(Boolean);
    if (parts.length === 1) {
      top.push(name);
    } else {
      const space = '/' + parts[0];
      if (!spaces.has(space)) spaces.set(space, []);
      spaces.get(space).push(name);
    }
  }
  const list = (names) => {
    const ul = element('ul');
    ul.append(...names.map((n) => element('li', n)));
    return ul;
  };
  const folds = [...spaces].map(([space, names]) => {
    const details = element('details');
    details.open = openNamespaces.has(space);
    details.addEventListener('toggle', () => {
      if (details.open) openNamespaces.add(space); else openNamespaces.delete(space);
    });
    details.append(element('summary', space + ' (' + names.length + ')'), list(names));
    return details;
  });
  box.replaceChildren(element('p', ros.nodes.length + ' running'), list(top), ...folds);
}

function showSystem(system) {
  const hottest = Math.max(...system.temperatures.map((t) => t.celsius));
  const gb = (bytes) => (bytes / 2 ** 30).toFixed(1) + ' GB';
  const ram = system.memory;
  const usedPercent = Math.round(100 * (ram.total - ram.available) / ram.total);
  byId('system').replaceChildren(
    tile('System time', system.time.slice(11), '', system.time.slice(0, 10)),
    tile('CPU load', system.cpu === null ? '...' : system.cpu + ' %', system.cpu > 90 ? 'warn' : '',
      'load ' + system.load.join(' / ') + ' on ' + system.cpus + ' cores'),
    tile('Temperature', system.temperatures.length ? hottest + ' °C' : 'no data',
      hottest >= 85 ? 'bad' : hottest >= 70 ? 'warn' : '',
      system.temperatures.map((t) => t.name + ' ' + t.celsius + ' °C').join(' · ')),
    tile('RAM available', gb(ram.available), usedPercent >= 95 ? 'bad' : usedPercent >= 85 ? 'warn' : '',
      gb(ram.total - ram.available) + ' of ' + gb(ram.total) + ' used (' + usedPercent + ' %)' +
      (ram.swap_total ? ' · swap used ' + gb(ram.swap_total - ram.swap_free) : '')));
}

// ---- tracking class --------------------------------------------------------

const tracking = byId('tracking');

// ---- detection model -------------------------------------------------------

const model = byId('model');

function modelName(file) {
  const found = /^(yolov8([nsmlx]))-/.exec(file);
  const size = {n: 'nano', s: 'small', m: 'medium', l: 'large', x: 'extra large'};
  return found ? found[1] + ' (' + size[found[2]] + ')' : file;
}

function showModel(vision) {
  const next = vision.next;
  model.disabled = !next || !next.models.length;
  if (!next) {
    model.replaceChildren(element('option', 'navq95_vision not installed'));
    model.dataset.models = '';
    byId('model-state').textContent = '';
    return;
  }
  // The configured file may be missing on the board; show it anyway.
  const names = next.models.includes(next.configured) ?
    next.models : [...next.models, next.configured];
  if (model.dataset.models !== names.join('\n')) {
    model.replaceChildren(...names.map((name) => {
      const option = element('option', modelName(name));
      option.value = name;
      option.disabled = !next.models.includes(name);
      return option;
    }));
    model.dataset.models = names.join('\n');
  }
  if (document.activeElement !== model) model.value = next.configured;
  byId('model-state').textContent = !vision.model ? 'Model in use: unknown (vision node not running).' :
    'Model in use: ' + modelName(vision.model) +
    (vision.model === next.configured ? '' : ' · restart needed for ' + modelName(next.configured));
}

model.addEventListener('change', async () => {
  try {
    await post('/api/vision/model', JSON.stringify({model: model.value}));
  } catch (error) {
    byId('connection').textContent = 'Could not set the model.';
  }
  model.blur();
});

function showVision(vision) {
  showModel(vision);
  tracking.disabled = !vision.available;
  if (!vision.available) {
    tracking.replaceChildren(element('option', 'vision node not running'));
    tracking.dataset.classes = '';
    return;
  }
  // Another program may have set a name the model does not know.
  const names = vision.classes.includes(vision.tracking) ?
    vision.classes : [...vision.classes, vision.tracking];
  const classes = names.join('\n');
  if (tracking.dataset.classes !== classes) {
    tracking.replaceChildren(...names.map((name) => {
      const option = element('option', name);
      option.value = name;
      return option;
    }));
    tracking.dataset.classes = classes;
  }
  if (document.activeElement !== tracking) tracking.value = vision.tracking;
}

tracking.addEventListener('change', async () => {
  try {
    await post('/api/vision/trackingclass', JSON.stringify({class: tracking.value}));
  } catch (error) {
    byId('connection').textContent = 'Could not set the tracking object.';
  }
  tracking.blur();
});

// ---- video (WebRTC, WHEP) --------------------------------------------------

/** One stream of MediaMTX, fetched directly from it (same certificate). */
class Player {
  constructor(container, port, path) {
    this.url = 'https://' + location.hostname + ':' + port + '/' + path;
    this.video = element('video');
    Object.assign(this.video, {autoplay: true, muted: true, playsInline: true, controls: true});
    this.state = element('p');
    const link = element('a', 'Open the stream page');
    Object.assign(link, {href: this.url, target: '_blank', rel: 'noopener'});
    const note = element('p', ' (needed once if the browser has not yet accepted the certificate there)', 'note');
    note.prepend(link);
    container.append(this.video, this.state, note);
    this.peer = null;
    this.retry = null;
    this.stopped = false;
    this.start();
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.retry);
    if (this.peer) this.peer.close();
    this.peer = null;
  }

  restart(reason) {
    if (this.stopped) return;
    this.state.textContent = reason;
    if (this.peer) this.peer.close();
    this.peer = null;
    clearTimeout(this.retry);
    this.retry = setTimeout(() => this.start(), 5000);
  }

  async start() {
    const connection = new RTCPeerConnection();
    this.peer = connection;
    connection.addTransceiver('video', {direction: 'recvonly'});
    connection.ontrack = (event) => { this.video.srcObject = event.streams[0]; };
    connection.onconnectionstatechange = () => {
      if (connection !== this.peer) return;
      if (connection.connectionState === 'connected') {
        this.state.textContent = '';
      } else if (['failed', 'disconnected', 'closed'].includes(connection.connectionState)) {
        this.restart('Stream interrupted, reconnecting...');
      }
    };
    this.state.textContent = 'Connecting to the stream...';
    try {
      await connection.setLocalDescription(await connection.createOffer());
      // Send the offer with all candidates at once (at most 2 s of gathering).
      await new Promise((resolve) => {
        if (connection.iceGatheringState === 'complete') resolve();
        connection.onicegatheringstatechange = () => {
          if (connection.iceGatheringState === 'complete') resolve();
        };
        setTimeout(resolve, 2000);
      });
      const response = await fetch(this.url + '/whep', {
        method: 'POST',
        headers: {'Content-Type': 'application/sdp'},
        body: connection.localDescription.sdp,
      });
      if (!response.ok) throw new Error('HTTP ' + response.status);
      await connection.setRemoteDescription({type: 'answer', sdp: await response.text()});
    } catch (error) {
      if (connection === this.peer) this.restart('Stream not available, retrying...');
    }
  }
}

let players = [];

function stopPlayers() {
  players.forEach((player) => player.stop());
  players = [];
  byId('vision-video').replaceChildren();
  byId('streams').replaceChildren();
  byId('streams').dataset.names = '';
}

function showStreams(info) {
  byId('streams-state').textContent = !info.available ? 'MediaMTX configuration not readable.' :
    info.streams.length ? '' : 'No streams are configured.';
  const names = info.streams.join('\n');
  if (byId('streams').dataset.names === names) return;
  stopPlayers();
  byId('streams').dataset.names = names;
  for (const name of info.streams) {
    const section = element('section');
    section.append(element('h3', name));
    byId('streams').append(section);
    players.push(new Player(section, info.port, name));
  }
}

// ---- recording (MediaMTX) ----------------------------------------------------

const REC_TEXTS = ['directory', 'deleteAfter', 'segmentDuration', 'format', 'fileName', 'partDuration', 'maxPartSize'];
let recDirty = false;     // the form has unsaved changes
let recSaved = 0;         // time of the result before saving

/** Table of the recorded files with a download link each. */
function showRecordings(rec) {
  const table = byId('rec-files');
  const key = JSON.stringify(rec.list);
  if (table.dataset.key === key) return;
  table.dataset.key = key;
  byId('rec-none').hidden = rec.list.length > 0;
  const mb = (bytes) => (bytes / 1e6).toFixed(1) + ' MB';
  const rows = rec.list.length ? [netRow('th', ['Recorded', 'File', 'Size', ''])] : [];
  for (const file of rec.list) {
    const link = element('a', 'Download');
    link.href = '/api/mediamtx/file?name=' + encodeURIComponent(file.name);
    link.download = '';
    rows.push(netRow('td', [new Date(file.time * 1000).toLocaleString(), file.name, mb(file.size), link]));
  }
  if (rec.files > rec.list.length) {
    rows.push(netRow('td', ['', (rec.files - rec.list.length) + ' older files are not listed', '', '']));
  }
  table.replaceChildren(...rows);
}

function showRecording(info) {
  const rec = info.recording;
  byId('record').hidden = !rec;
  byId('recorded').hidden = !rec || Boolean(rec.error);
  if (!rec) return;
  const state = byId('record-state');
  byId('record-form').hidden = Boolean(rec.error);
  if (rec.error) {
    state.className = 'bad';
    state.textContent = 'Recording settings not readable: ' + rec.error;
    return;
  }
  const gb = (bytes) => (bytes / 1e9).toFixed(1) + ' GB';
  state.className = '';
  state.textContent = (rec.settings.record ? 'Recording: ' + rec.settings.streams.join(', ') : 'Not recording') +
    ' · ' + rec.files + ' file(s), ' + gb(rec.bytes) + ' · ' + gb(rec.free) + ' free';
  showRecordings(rec);
  const box = byId('rec-streams');
  const names = info.streams.join('\n');
  if (box.dataset.names !== names) {
    box.dataset.names = names;
    box.replaceChildren(element('legend', 'Streams to record'), ...info.streams.map((name) => {
      const label = element('label');
      const check = element('input');
      check.type = 'checkbox';
      check.value = name;
      label.append(check, ' ' + name);
      return label;
    }));
  }
  if (!recDirty) {
    byId('rec-record').checked = rec.settings.record;
    for (const key of REC_TEXTS) byId('rec-' + key).value = rec.settings[key];
    // Nothing recorded yet: offer all streams.
    for (const check of box.querySelectorAll('input')) {
      check.checked = !rec.settings.record || rec.settings.streams.includes(check.value);
    }
  }
  byId('record-form').querySelector('button[type="submit"]').disabled = !rec.editable || rec.pending;
  if (recSaved && rec.result && rec.result.time !== recSaved) {
    recSaved = 0;
    recDirty = false;
    const message = byId('rec-message');
    message.className = rec.result.ok ? 'ok' : 'bad';
    message.textContent = rec.result.message;
  }
}

byId('record-form').addEventListener('input', () => { recDirty = true; });

byId('record-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = byId('rec-message');
  const values = {
    record: byId('rec-record').checked,
    streams: [...byId('rec-streams').querySelectorAll('input:checked')].map((check) => check.value),
  };
  for (const key of REC_TEXTS) values[key] = byId('rec-' + key).value;
  const before = (await json('/api/mediamtx')).recording.result;
  const response = await fetch('/api/mediamtx/recording', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(values),
  });
  if (response.status === 401) location.reload();
  message.className = response.ok ? '' : 'bad';
  message.textContent = response.ok ? 'Applying ...' : (await response.json()).error;
  if (response.ok) {
    recSaved = before ? before.time : -1;
    setTimeout(refresh, 7000);
  }
});

byId('rec-reload').addEventListener('click', () => {
  recDirty = false;
  byId('rec-message').textContent = '';
  refresh();
});

// ---- mavlink-router ----------------------------------------------------------

const editor = byId('mavlink-text');
let loaded = null;          // the file as last read: {version, text}
let waiting = 0;            // time of the result before saving

function showMavlink(info) {
  const message = byId('mavlink-message');
  if (!info.available) {
    message.textContent = 'Configuration not readable: ' + info.error;
    return;
  }
  byId('mavlink-path').textContent = info.path;
  const blocks = info.sections.map((section) => {
    const table = element('table');
    table.append(element('caption', (section.type + ' ' + section.name).trim()));
    for (const [key, value] of section.keys) {
      const row = element('tr');
      row.append(element('td', key), element('td', value, 'value'));
      table.append(row);
    }
    return table;
  });
  byId('mavlink-sections').replaceChildren(
    ...info.errors.map((error) => element('p', error, 'bad')), ...blocks);
  // Never overwrite text the user has changed.
  if (!loaded || editor.value === loaded.text) {
    if (!loaded || loaded.version !== info.version) editor.value = info.text;
    loaded = {version: info.version, text: editor.value};
  }
  byId('mavlink-save').disabled = !info.editable || info.pending;
  if (info.result && waiting && info.result.time !== waiting) {
    message.textContent = info.result.message;
    message.className = info.result.ok ? 'ok' : 'bad';
    waiting = 0;
    loaded = null;              // show the file that is now active
    if (info.result.ok) showMavlink(info); else loaded = {version: info.version, text: editor.value};
  }
  byId('mavlink-save').dataset.last = info.result ? info.result.time : -1;
}

byId('mavlink-save').addEventListener('click', async () => {
  const message = byId('mavlink-message');
  if (!confirm('Save the file and restart mavlink-router?')) return;
  message.className = '';
  message.textContent = 'Saving...';
  const response = await fetch('/api/mavlink', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text: editor.value, version: loaded.version}),
  });
  if (response.status === 401) location.reload();
  if (response.ok) {
    waiting = Number(byId('mavlink-save').dataset.last);
    byId('mavlink-save').disabled = true;
    message.textContent = 'Restarting mavlink-router...';
  } else {
    message.className = 'bad';
    message.textContent = (await response.json()).error;
  }
});

byId('mavlink-reload').addEventListener('click', () => {
  loaded = null;
  byId('mavlink-message').textContent = '';
  refresh();
});

// ---- PX4 ---------------------------------------------------------------------

function tile(title, value, level, detail) {
  const box = element('div', undefined, 'tile');
  box.append(element('span', title, 'note'), element('strong', value, level));
  if (detail) box.append(element('span', detail));
  return box;
}

function showPx4(px4) {
  if (!px4.connected) {
    byId('px4-tiles').replaceChildren(tile('Connection', 'not connected', 'bad', 'no data from MAVROS'));
  } else {
    const tiles = [
      tile('Connection', 'connected', 'ok'),
      tile('Arming state', px4.armed ? 'ARMED' : 'disarmed', px4.armed ? 'warn' : 'ok', px4.landed),
      tile('Flight mode', px4.mode, '', 'system: ' + px4.system),
    ];
    const gps = px4.gps;
    if (gps) {
      const parts = [(gps.satellites ?? '?') + ' satellites'];
      if (gps.hdop !== null) parts.push('HDOP ' + gps.hdop);
      if (gps.latitude !== null) parts.push(gps.latitude.toFixed(6) + ', ' + gps.longitude.toFixed(6));
      tiles.push(tile('GPS fix', gps.fix, gps.ok ? 'ok' : 'warn', parts.join(' · ')));
    } else {
      tiles.push(tile('GPS fix', 'no data', 'warn'));
    }
    if (px4.battery) {
      tiles.push(tile('Battery', px4.battery.voltage + ' V', '',
        px4.battery.percent === null ? '' : px4.battery.percent + ' %'));
    }
    if (px4.unhealthy) {
      tiles.push(tile('Sensor health', px4.unhealthy.length ? px4.unhealthy.length + ' not healthy' : 'all healthy',
        px4.unhealthy.length ? 'bad' : 'ok', px4.unhealthy.join(', ')));
    }
    if (px4.load !== undefined) tiles.push(tile('CPU load', px4.load + ' %', ''));
    const ram = px4.memory;
    if (ram) {
      const kb = (bytes) => Math.round(bytes / 1024) + ' kB';
      tiles.push(tile('RAM free', kb(ram.free), ram.free < 0.1 * ram.total ? 'bad' : 'ok',
        kb(ram.used) + ' of ' + kb(ram.total) + ' used (' + Math.round(100 * ram.used / ram.total) + ' %), peak ' + kb(ram.max_used) +
        (ram.age > 30 ? ' · ' + ram.age + ' s old' : '')));
    } else {
      tiles.push(tile('RAM free', 'no data', 'warn'));
    }
    byId('px4-tiles').replaceChildren(...tiles);
  }
  if (!px4.messages.length) {
    byId('px4-messages').replaceChildren(element('p', 'No messages.'));
    return;
  }
  const table = element('table');
  for (const message of px4.messages) {
    const level = message.severity <= 3 ? 'bad' : message.severity === 4 ? 'warn' : '';
    const row = element('tr');
    row.append(element('td', new Date(message.time * 1000).toLocaleString()),
      element('td', message.level, level), element('td', message.text, level));
    table.append(row);
  }
  byId('px4-messages').replaceChildren(table);
}

// ---- RC switch ---------------------------------------------------------------

const RC_COUNT = {'2way': 2, '3way': 3, '6pos': 6};
const RC_ACTIONS = [['none', 'nothing'], ['command', 'execute command'], ['play', 'play music'],
  ['say', 'say text'], ['flightmode', 'set flight mode']];
let rcInfo = null;      // files and modes for the form
let rcDirty = false;    // the form has unsaved changes

// Channels PX4 uses on this board (parameters RC_MAP_*, read 2026-12-29).
const RC_USED = {1: 'roll', 2: 'pitch', 3: 'yaw', 4: 'throttle', 5: 'arm switch', 6: 'flight mode',
  7: 'KILL switch', 8: 'loiter switch', 9: 'return switch', 10: 'offboard switch'};

function rcWarning() {
  const channel = Number(byId('rc-channel').value);
  byId('rc-warning').textContent = RC_USED[channel] ?
    'Warning: PX4 uses channel ' + channel + ' as ' + RC_USED[channel] + '. Choose 11 or higher.' : '';
}

function options(select, pairs, value) {
  select.replaceChildren(...pairs.map(([key, label]) => {
    const option = element('option', label);
    option.value = key;
    return option;
  }));
  // Keep a stored value that is not offered any more (a deleted file).
  if (value && !pairs.some(([key]) => String(key) === String(value))) {
    const option = element('option', value + ' (missing)');
    option.value = value;
    select.append(option);
  }
  if (value !== undefined && value !== '') select.value = value;
}

/** Input for the value of one action. */
function rcValue(action, value) {
  let field;
  if (action === 'play' || action === 'flightmode') {
    field = element('select');
    const list = action === 'play' ? rcInfo.files : rcInfo.modes;
    options(field, list.map((n) => [n, n]), value);
  } else {
    field = element('input');
    field.type = 'text';
    field.maxLength = 500;
    field.value = value;
    field.disabled = action === 'none';
    field.placeholder = {command: 'command line', say: 'text to speak', none: ''}[action];
  }
  field.className = 'rc-value';
  field.setAttribute('aria-label', 'value');
  return field;
}

/** Thresholds spread evenly over 1000..2000 us. */
const rcThresholds = (count) =>
  Array.from({length: count - 1}, (_, i) => Math.round(1000 + 1000 * (i + 1) / count));

function rcRows(count, thresholds, positions) {
  const rows = [];
  for (let i = 0; i < count; i++) {
    const entry = positions[i] || {action: 'none', value: ''};
    const row = element('fieldset');
    row.append(element('legend', 'Position ' + (i + 1)));
    const range = element('p', i === 0 ? 'lowest values' : 'from PWM ');
    if (i > 0) {
      const threshold = element('input');
      Object.assign(threshold, {type: 'number', min: 800, max: 2200, value: thresholds[i - 1], className: 'rc-threshold'});
      threshold.setAttribute('aria-label', 'threshold of position ' + (i + 1));
      range.append(threshold, ' µs');
    }
    const action = element('select');
    action.className = 'rc-action';
    action.setAttribute('aria-label', 'action');
    options(action, RC_ACTIONS, entry.action);
    action.addEventListener('change', () => row.lastChild.replaceWith(rcValue(action.value, '')));
    row.append(range, action, rcValue(entry.action, entry.value));
    rows.push(row);
  }
  byId('rc-positions').replaceChildren(...rows);
}

function showRcSwitch(info) {
  rcInfo = info;
  if (!rcDirty) {
    const config = info.config;
    options(byId('rc-channel'), Array.from({length: 18},
      (_, i) => [i + 1, (i + 1) + (RC_USED[i + 1] ? ' (PX4: ' + RC_USED[i + 1] + ')' : '')]), config.channel);
    byId('rc-enabled').checked = config.enabled;
    byId('rc-type').value = config.type;
    // Do not rebuild the fields while one of them is in use.
    if (!byId('rc-positions').contains(document.activeElement)) {
      rcRows(RC_COUNT[config.type], config.thresholds, config.positions);
    }
  }
  const node = info.node;
  const state = byId('rc-node');
  state.className = node && !node.config_error ? 'ok' : 'warn';
  state.textContent = !node ? 'The rc_switch node is not running.' :
    node.config_error ? 'Node reports: ' + node.config_error : 'The rc_switch node is running.';

  const channel = Number(byId('rc-channel').value);
  const pwm = info.channels[channel - 1];
  let text = 'Channel ' + channel + ': ' + (pwm ? pwm + ' µs' : 'no RC signal');
  if (node && node.channel === channel) {
    text += ' · position ' + (node.position || 'unknown');
    if (node.last) {
      text += ' · last action: position ' + node.last.position + ', ' + node.last.action + ' "' + node.last.value + '" ' +
        (node.last.ok === null ? '(running)' : node.last.ok ? '(done)' : '(failed: ' + node.last.message + ')');
    }
  }
  byId('rc-live').textContent = text;
  rcWarning();
  [...byId('rc-positions').children].forEach((row, i) => {
    row.classList.toggle('active', Boolean(node && node.channel === channel && node.position === i + 1));
  });
}

byId('rc-form').addEventListener('input', () => {
  rcDirty = true;
  rcWarning();
});

byId('rc-type').addEventListener('change', () => {
  const count = RC_COUNT[byId('rc-type').value];
  rcRows(count, rcThresholds(count), rcRead().positions);
});

function rcRead() {
  return {
    enabled: byId('rc-enabled').checked,
    channel: Number(byId('rc-channel').value),
    type: byId('rc-type').value,
    thresholds: [...document.querySelectorAll('.rc-threshold')].map((field) => Number(field.value)),
    positions: [...byId('rc-positions').children].map((row) => ({
      action: row.querySelector('.rc-action').value,
      value: row.querySelector('.rc-value').value,
    })),
  };
}

byId('rc-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = byId('rc-message');
  const channel = Number(byId('rc-channel').value);
  if (byId('rc-enabled').checked && RC_USED[channel] &&
      !confirm('PX4 uses channel ' + channel + ' as ' + RC_USED[channel] + '. Run actions on it anyway?')) return;
  const response = await fetch('/api/rcswitch', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(rcRead()),
  });
  if (response.status === 401) location.reload();
  message.className = response.ok ? 'ok' : 'bad';
  message.textContent = response.ok ? 'Saved.' : (await response.json()).error;
  if (response.ok) {
    rcDirty = false;
    document.activeElement.blur();
    refresh();
  }
});

byId('rc-reload').addEventListener('click', () => {
  rcDirty = false;
  byId('rc-message').textContent = '';
  document.activeElement.blur();
  refresh();
});

// ---- follow-me ---------------------------------------------------------------

let fmInfo = null;
let fmDirty = false;    // the form has unsaved changes

function fmBuild(groups) {
  byId('fm-groups').replaceChildren(...groups.map((group) => {
    const box = element('fieldset', undefined, 'fm-group');
    box.append(element('legend', group.title));
    for (const field of group.fields) {
      const label = element('label');
      const input = element('input');
      input.id = 'fm-' + field.key;
      if (field.type === 'bool') input.type = 'checkbox';
      else if (field.type === 'text') Object.assign(input, {type: 'text', maxLength: 200});
      else Object.assign(input, {type: 'number', min: field.min, max: field.max, step: field.type === 'int' ? 1 : 'any', required: true});
      label.append(element('span', field.label), input);
      box.append(label);
    }
    return box;
  }));
}

function fmFill(values) {
  for (const [key, value] of Object.entries(values)) {
    const input = byId('fm-' + key);
    if (input.type === 'checkbox') input.checked = value;
    else input.value = value;
  }
}

function showFollowMe(info) {
  fmInfo = info;
  if (!byId('fm-groups').children.length) fmBuild(info.groups);
  if (!fmDirty && !byId('fm-groups').contains(document.activeElement)) fmFill(info.config);
  const node = info.node;
  const state = byId('fm-node');
  state.className = node && !node.config_error && !info.error && info.installed ? 'ok' : 'warn';
  state.textContent = !info.installed ? 'Follow-me is not installed (no follow.yaml).' :
    info.error ? 'File: ' + info.error :
    !node ? 'The follow_me node is not running.' :
    node.config_error ? 'Node cannot use the settings: ' + node.config_error :
    node.pending ? 'Changes wait until offboard is left.' : 'The follow_me node is running.';
  byId('fm-live').textContent = !node ? '' :
    (node.enabled ? 'Setpoints on' : 'Dry run') + (node.active ? ' · OFFBOARD ACTIVE' : ' · offboard not active') +
    ' · following class: ' + node.target + ' · ' + node.status + ' · forward ' + node.forward + ' m/s · up ' + node.up + ' m/s · yaw ' + node.yaw_rate_deg + ' deg/s' +
    (node.height === null ? ' · no height' : ' · height ' + node.height + ' m (' + node.height_source + ')');
}

byId('fm-form').addEventListener('input', () => { fmDirty = true; });

byId('fm-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const values = {};
  for (const group of fmInfo.groups) {
    for (const field of group.fields) {
      const input = byId('fm-' + field.key);
      values[field.key] = field.type === 'bool' ? input.checked : field.type === 'text' ? input.value : Number(input.value);
    }
  }
  if (values.enable_control && !fmInfo.config.enable_control &&
      !confirm('Send setpoints to PX4? The offboard switch then hands the vehicle to follow-me.')) return;
  const message = byId('fm-message');
  const response = await fetch('/api/followme', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(values),
  });
  if (response.status === 401) location.reload();
  message.className = response.ok ? 'ok' : 'bad';
  message.textContent = response.ok ? 'Saved.' : (await response.json()).error;
  if (response.ok) {
    fmDirty = false;
    document.activeElement.blur();
    refresh();
  }
});

byId('fm-reload').addEventListener('click', () => {
  fmDirty = false;
  byId('fm-message').textContent = '';
  document.activeElement.blur();
  refresh();
});

byId('fm-defaults').addEventListener('click', () => {
  if (!fmInfo) return;
  const values = {};
  for (const group of fmInfo.groups) for (const field of group.fields) values[field.key] = field.default;
  fmDirty = true;
  fmFill(values);
  byId('fm-message').textContent = 'Defaults filled in, not saved yet.';
});

// ---- network -----------------------------------------------------------------

/** Table row; a cell is a text, a list of lines or an element. */
function netRow(tag, cells) {
  const row = element('tr');
  for (const cell of cells) {
    const td = element(tag);
    if (Array.isArray(cell)) td.append(...cell.map((line) => element('div', line)));
    else td.append(cell);
    row.append(td);
  }
  return row;
}

function showNetwork(net) {
  const routes = [netRow('th', ['Family', 'Gateway', 'Interface', 'Source address', 'Metric', 'Set by'])];
  const used = new Set();
  for (const route of net.routes) {
    const first = !used.has(route.family);
    used.add(route.family);
    routes.push(netRow('td', [route.family, route.gateway || 'direct', route.interface, route.source || '',
      route.metric + (first ? ' (used)' : ''), route.origin || '']));
  }
  if (!net.routes.length) routes.push(netRow('td', ['no default route', '', '', '', '', '']));
  byId('net-routes').replaceChildren(...routes);

  const levels = {up: 'ok', 'no link': 'warn', off: 'note'};
  const rows = [netRow('th', ['Interface', 'State', 'IP addresses', 'Details'])];
  for (const link of net.interfaces) {
    const kind = link.kind + (link.parent ? ' on ' + link.parent : '') + (link.master ? ', in ' + link.master : '');
    const details = [kind, [link.speed && link.speed + ' Mbit/s', 'MTU ' + link.mtu].filter(Boolean).join(', ')];
    if (link.mac) details.push(link.mac);
    rows.push(netRow('td', [element('strong', link.name), element('span', link.state, levels[link.state]),
      link.addresses.length ? link.addresses : '–', details]));
  }
  byId('net-interfaces').replaceChildren(...rows);
}

// ---- audio -------------------------------------------------------------------

const AUDIO_LEVELS = {
  DEFAULT_VOLUME: (v) => v + ' %',
  OUTPUT_LEVEL: (v) => v + ' (' + (v - 121) + ' dB)',
  DIGITAL_LEVEL: (v) => v + ' (' + ((v - 96) * 0.75).toFixed(2) + ' dB)',
};
let audioDirty = false;   // the form has unsaved changes

function audioLabels() {
  for (const [key, format] of Object.entries(AUDIO_LEVELS)) {
    const input = byId('audio-' + key);
    input.nextElementSibling.textContent = format(Number(input.value));
  }
}

function showAudio(info) {
  byId('audio-form').hidden = !info.config;
  if (!info.config) {
    byId('connection').textContent = 'Audio settings not readable: ' + info.error;
    return;
  }
  if (audioDirty) return;
  for (const key of Object.keys(AUDIO_LEVELS)) byId('audio-' + key).value = info.config[key] ?? 0;
  audioLabels();
}

byId('audio-form').addEventListener('input', () => {
  audioDirty = true;
  audioLabels();
});

byId('audio-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = byId('audio-message');
  const values = Object.fromEntries(Object.keys(AUDIO_LEVELS).map((key) => [key, Number(byId('audio-' + key).value)]));
  const response = await fetch('/api/audio', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(values),
  });
  if (response.status === 401) location.reload();
  const result = await response.json();
  const ok = response.ok && !result.apply_error;
  message.className = ok ? 'ok' : 'bad';
  message.textContent = ok ? 'Saved.' :
    result.apply_error ? 'Saved, but the levels could not be set: ' + result.apply_error : result.error;
  if (response.ok) {
    audioDirty = false;
    refresh();
  }
});

byId('audio-reload').addEventListener('click', () => {
  audioDirty = false;
  byId('audio-message').textContent = '';
  refresh();
});

// ---- log upload --------------------------------------------------------------

const LU_CHECKS = ['enabled', 'after_boot', 'at_disarm'];
const LU_TEXTS = ['server', 'fingerprint', 'description', 'feedback', 'email', 'access',
  'log_dir', 'backup_dir', 'state_topic'];
let luDirty = false;    // the form has unsaved changes

function showLogUpload(info) {
  if (!luDirty) {
    for (const key of LU_CHECKS) byId('lu-' + key).checked = info.config[key];
    for (const key of LU_TEXTS) byId('lu-' + key).value = info.config[key];
  }
  const node = info.node;
  const state = byId('lu-state');
  const problem = info.error || (node && node.config_error);
  state.className = node && !problem ? 'ok' : 'warn';
  state.textContent = problem ? 'Settings not usable: ' + problem :
    !node ? 'The log upload service is not running.' :
    node.state + ' · ' + node.found + ' log(s) in the log directory, ' + node.queued + ' waiting for upload';

  const rows = (node ? node.history : []).map((entry) => {
    const name = element(entry.url ? 'a' : 'span', entry.file);
    if (entry.url && /^https?:\/\//.test(entry.url)) {
      Object.assign(name, {href: entry.url, target: '_blank', rel: 'noopener noreferrer'});
    }
    return netRow('td', [new Date(entry.time * 1000).toLocaleString(), name,
      element('span', entry.ok ? 'uploaded' : 'failed', entry.ok ? 'ok' : 'bad'), entry.message]);
  });
  byId('lu-history').replaceChildren(...rows);
}

byId('lu-form').addEventListener('input', () => { luDirty = true; });

byId('lu-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = byId('lu-message');
  const values = {};
  for (const key of LU_CHECKS) values[key] = byId('lu-' + key).checked;
  for (const key of LU_TEXTS) values[key] = byId('lu-' + key).value;
  const response = await fetch('/api/logupload', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(values),
  });
  if (response.status === 401) location.reload();
  message.className = response.ok ? 'ok' : 'bad';
  message.textContent = response.ok ? 'Saved.' : (await response.json()).error;
  if (response.ok) {
    luDirty = false;
    refresh();
  }
});

byId('lu-reload').addEventListener('click', () => {
  luDirty = false;
  byId('lu-message').textContent = '';
  refresh();
});

// ---- pages ---------------------------------------------------------------------

const json = async (path) => (await request(path)).json();

// Per page: what to fetch regularly, how often (ms).
const PAGES = {
  status: [2000, async () => {
    const status = await json('/api/status');
    showSystem(status.system);
    showServices(status.services);
    showNodes(status.ros);
  }],
  vision: [2000, async () => {
    const vision = await json('/api/vision');
    showVision(vision);
    if (!players.length && page === 'vision') {
      players.push(new Player(byId('vision-video'), vision.stream.port, vision.stream.path));
    }
  }],
  mediamtx: [10000, async () => {
    const info = await json('/api/mediamtx');
    if (page === 'mediamtx') {
      showStreams(info);
      showRecording(info);
    }
  }],
  mavlink: [2000, async () => showMavlink(await json('/api/mavlink'))],
  px4: [1000, async () => showPx4(await json('/api/px4'))],
  rcswitch: [1000, async () => showRcSwitch(await json('/api/rcswitch'))],
  followme: [1000, async () => showFollowMe(await json('/api/followme'))],
  network: [3000, async () => showNetwork(await json('/api/network'))],
  audio: [3000, async () => showAudio(await json('/api/audio'))],
  logupload: [2000, async () => showLogUpload(await json('/api/logupload'))],
};

let page = null;
let timer = null;
let round = 0;

async function refresh() {
  clearTimeout(timer);
  const current = ++round;
  const [interval, update] = PAGES[page];
  try {
    await update();
    byId('connection').textContent = '';
  } catch (error) {
    byId('connection').textContent = 'No connection to the board.';
  }
  if (current === round) timer = setTimeout(refresh, interval);
}

function showPage() {
  const name = location.hash.slice(1);
  page = Object.hasOwn(PAGES, name) ? name : 'status';
  stopPlayers();
  for (const key of Object.keys(PAGES)) byId('page-' + key).hidden = key !== page;
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === '#' + page) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  refresh();
}

byId('logout').addEventListener('click', async () => {
  await post('/api/logout', '{}');
  location.reload();
});

window.addEventListener('hashchange', showPage);
showPage();
