/**
 * Resolves an access token for calling the Home Assistant HTTP/WebSocket APIs.
 *
 * AudioTube is registered as an "iframe" panel, so it runs in a same-origin
 * <iframe> inside the real Home Assistant frontend. That frontend already
 * maintains a fully authenticated connection and exposes it on its own
 * window as `window.hassConnection` (a Promise<{ auth, conn }>) — this is
 * set up identically whether the user is in a normal browser tab or the
 * iOS/Android Companion App, because it happens *before* our panel is even
 * loaded. Reading it via `window.parent.hassConnection` (same-origin, so a
 * plain property access, no postMessage needed) is Home Assistant's own
 * mechanism for this and works everywhere.
 *
 * (Earlier versions of this file tried to reimplement the Companion App's
 * "external auth" postMessage protocol directly from inside this iframe.
 * That bridge is apparently only exposed to the top frame, not nested
 * iframes, so it silently never resolved here — hence this simpler,
 * documented approach instead. See home-assistant/frontend
 * `src/entrypoints/core.ts`, which sets `window.hassConnection`.)
 */

let authPromise = null;
let connectionPromise = null;

function topHassConnection() {
  const topWindow = window.parent && window.parent !== window ? window.parent : window;
  if (!topWindow.hassConnection) {
    throw new Error('Home Assistant-Verbindung wurde nicht gefunden (window.hassConnection fehlt).');
  }
  return topWindow.hassConnection;
}

async function getAuth() {
  if (!authPromise) {
    authPromise = topHassConnection().then(({ auth }) => auth);
  }
  return authPromise;
}

/**
 * Returns Home Assistant's own live websocket Connection (home-assistant-js-websocket),
 * so features like per-user synced storage can reuse the existing session
 * instead of opening a second connection.
 * @returns {Promise<import('home-assistant-js-websocket').Connection>}
 */
export async function getConnection() {
  if (!connectionPromise) {
    connectionPromise = topHassConnection().then(({ conn }) => conn);
  }
  return connectionPromise;
}

/**
 * @param {{ force?: boolean }} [options] - force=true refreshes the token even if it looks valid (used to retry after a 401).
 * @returns {Promise<string|null>} access token, or null if no HA connection is available at all.
 */
export async function getAccessToken(options = {}) {
  let auth;
  try {
    auth = await getAuth();
  } catch {
    return null;
  }
  const expiresInMs = auth.data.expires ? auth.data.expires - Date.now() : null;
  if (options.force || !auth.data.access_token || (expiresInMs !== null && expiresInMs <= 10000)) {
    await auth.refreshAccessToken(Boolean(options.force));
  }
  return auth.data.access_token;
}

// Every 401 counts as a failed login for HA's ip_ban. A stale token must cost
// at most one failed request, never a burst from all pollers at once.
const AUTH_BLOCK_MS = 60000;
const CONNECTION_WAIT_MS = 15000;
let verifiedToken = null;
let rejectedToken = null;
let blockedUntil = 0;
let refreshing = null;
let gate = Promise.resolve();

document.addEventListener('visibilitychange', () => {
  if (!document.hidden) verifiedToken = null;
});

function authError() {
  return new Error('Home Assistant-Anmeldung abgelaufen. Bitte Home Assistant neu laden.');
}

/** Resolves once HA's own websocket is (re)connected, i.e. its auth succeeded. */
async function waitForConnection(conn) {
  if (conn.connected) return;
  await new Promise((resolve, reject) => {
    const onReady = () => {
      clearTimeout(timer);
      conn.removeEventListener('ready', onReady);
      resolve();
    };
    const timer = setTimeout(() => {
      conn.removeEventListener('ready', onReady);
      reject(new Error('Home Assistant ist nicht verbunden.'));
    }, CONNECTION_WAIT_MS);
    conn.addEventListener('ready', onReady);
  });
}

function refreshAfterReject(token) {
  rejectedToken = token;
  verifiedToken = null;
  refreshing ??= (async () => {
    try {
      const fresh = await getAccessToken({ force: true });
      if (fresh && fresh !== token) return fresh;
    } catch {
      // handled below
    }
    blockedUntil = Date.now() + AUTH_BLOCK_MS;
    return null;
  })().finally(() => { refreshing = null; });
  return refreshing;
}

async function usableToken() {
  if (Date.now() < blockedUntil) throw authError();
  const token = await getAccessToken();
  if (!token) throw authError();
  if (token !== rejectedToken) return token;
  const fresh = await refreshAfterReject(token);
  if (!fresh) throw authError();
  return fresh;
}

function authorizedFetch(path, options, token) {
  return fetch(path, {
    ...options,
    headers: { ...(options.headers || {}), Authorization: `Bearer ${token}` },
  });
}

/**
 * fetch() against the HA API with the panel's login token. Requests with a
 * token that hasn't succeeded yet are sent one at a time, and a rejected
 * token is never sent again.
 * @param {string} path
 * @param {RequestInit} [options]
 * @returns {Promise<Response>}
 */
export async function haFetch(path, options = {}) {
  let conn;
  try {
    conn = await getConnection();
  } catch {
    return fetch(path, options); // not embedded in Home Assistant
  }
  await waitForConnection(conn);
  let token = await usableToken();
  if (token === verifiedToken) {
    const response = await authorizedFetch(path, options, token);
    if (response.status !== 401) return response;
    await refreshAfterReject(token);
  }

  const previous = gate;
  let release;
  gate = new Promise(resolve => { release = resolve; });
  try {
    await previous;
    token = await usableToken();
    let response = await authorizedFetch(path, options, token);
    if (response.status === 401 && await refreshAfterReject(token)) {
      token = await usableToken();
      response = await authorizedFetch(path, options, token);
      if (response.status === 401) {
        rejectedToken = token;
        blockedUntil = Date.now() + AUTH_BLOCK_MS;
      }
    }
    if (response.status === 401) throw authError();
    verifiedToken = token;
    return response;
  } finally {
    release();
  }
}
