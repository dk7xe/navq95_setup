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

let peer = null;
let retry = null;
let streamUrl = null;       // MediaMTX, from /api/vision

function restartVideo(reason) {
  byId('stream-state').textContent = reason;
  if (peer) peer.close();
  peer = null;
  clearTimeout(retry);
  retry = setTimeout(startVideo, 5000);
}

async function startVideo() {
  const connection = new RTCPeerConnection();
  peer = connection;
  connection.addTransceiver('video', {direction: 'recvonly'});
  connection.ontrack = (event) => { byId('video').srcObject = event.streams[0]; };
  connection.onconnectionstatechange = () => {
    if (connection !== peer) return;
    if (connection.connectionState === 'connected') {
      byId('stream-state').textContent = '';
    } else if (['failed', 'disconnected', 'closed'].includes(connection.connectionState)) {
      restartVideo('Stream interrupted, reconnecting...');
    }
  };
  byId('stream-state').textContent = 'Connecting to the stream...';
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
    // Directly to MediaMTX, which uses the certificate of this server.
    const response = await fetch(streamUrl + '/whep', {
      method: 'POST',
      headers: {'Content-Type': 'application/sdp'},
      body: connection.localDescription.sdp,
    });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    await connection.setRemoteDescription({type: 'answer', sdp: await response.text()});
  } catch (error) {
    if (connection === peer) restartVideo('Stream not available, retrying...');
  }
}

// ---- main ------------------------------------------------------------------

async function refresh() {
  try {
    const status = await (await request('/api/status')).json();
    byId('host').textContent = status.host;
    showServices(status.services);
    showNodes(status.ros);
    const vision = await (await request('/api/vision')).json();
    showVision(vision);
    if (!streamUrl) {
      streamUrl = 'https://' + location.hostname + ':' + vision.stream.port + '/' + vision.stream.path;
      byId('stream-link').href = streamUrl;
      startVideo();
    }
    byId('connection').textContent = '';
  } catch (error) {
    byId('connection').textContent = 'No connection to the board.';
  }
  setTimeout(refresh, 5000);
}

byId('logout').addEventListener('click', async () => {
  await post('/api/logout', '{}');
  location.reload();
});

refresh();
