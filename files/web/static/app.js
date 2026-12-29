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

// ---- tracking class --------------------------------------------------------

const tracking = byId('tracking');

function showVision(vision) {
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
    row.append(element('td', new Date(message.time * 1000).toLocaleTimeString()),
      element('td', message.level, level), element('td', message.text, level));
    table.append(row);
  }
  byId('px4-messages').replaceChildren(table);
}

// ---- pages ---------------------------------------------------------------------

const json = async (path) => (await request(path)).json();

// Per page: what to fetch regularly, how often (ms).
const PAGES = {
  status: [2000, async () => {
    const status = await json('/api/status');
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
    if (page === 'mediamtx') showStreams(info);
  }],
  mavlink: [2000, async () => showMavlink(await json('/api/mavlink'))],
  px4: [1000, async () => showPx4(await json('/api/px4'))],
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
