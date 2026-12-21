/* Fase 9 — PWA/offline.
 *
 * Só guarda, na mesma origem: shell, manifest/ícones, último /api agregado
 * sanitizado, histórico limitado e arquivo de previsões limitado.
 * Nunca guarda pesquisas (/api/search), health/métricas, tiles externos,
 * credenciais nem detalhes de deslocações individuais. Requer HTTPS ou
 * localhost, como qualquer service worker.
 */
const VERSION = 'v2';
const SHELL_CACHE = `mimir-shell-${VERSION}`;
const DATA_CACHE = `mimir-data-${VERSION}`;
const CACHES = [SHELL_CACHE, DATA_CACHE];
const SHELL = ['/', '/manifest.json', '/icon-192.png', '/icon-512.png'];
const DATA_PATHS = new Set(['/api', '/api/history', '/api/forecasts']);
const PRIVATE_KEYS = [
  'mil', 'mil_tracks', 'ships', 'ship_tracks', 'flights_lisbon',
  'war_events', 'iss', 'satellites',
];
const CAPS = {
  news: 60, quakes: 50, alerts: 50, events: 50, history: 96,
  forecasts: 100, cyber: 50, anomalies: 50, signals: 50, polymarket: 30,
};
const NETWORK_TIMEOUT_MS = 8000;

function jsonResponse(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {'Content-Type': 'application/json', ...extraHeaders},
  });
}

function capArray(value, cap) {
  return Array.isArray(value) ? value.slice(-cap) : value;
}

function sanitize(pathname, data, cachedAt) {
  if (pathname === '/api' && data && typeof data === 'object') {
    const clean = {...data};
    for (const key of PRIVATE_KEYS) delete clean[key];
    for (const [key, cap] of Object.entries(CAPS)) {
      if (key in clean) clean[key] = capArray(clean[key], cap);
    }
    clean.offline = false;
    clean.offline_snapshot = {
      cached_at: cachedAt,
      as_of: clean.updated || null,
      limited: true,
      private_tracking_removed: true,
    };
    return clean;
  }
  if (pathname === '/api/history') return capArray(data, CAPS.history);
  if (pathname === '/api/forecasts') return capArray(data, CAPS.forecasts);
  return data;
}

async function fetchWithTimeout(request) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), NETWORK_TIMEOUT_MS);
  try {
    return await fetch(request, {signal: controller.signal});
  } finally {
    clearTimeout(timer);
  }
}

async function cachedData(cache, pathname) {
  const saved = await cache.match(pathname);
  if (!saved) return null;
  const cachedAt = saved.headers.get('X-Mimir-Cached-At') || '';
  const headers = {
    'X-Mimir-Offline': '1',
    'X-Mimir-Cached-At': cachedAt,
    'Cache-Control': 'no-store',
  };
  if (pathname !== '/api') {
    return new Response(await saved.text(), {status: 200, headers: {
      'Content-Type': 'application/json', ...headers,
    }});
  }
  const data = await saved.json();
  data.offline = true;
  data.offline_snapshot = {
    ...(data.offline_snapshot || {}),
    cached_at: cachedAt || data.offline_snapshot?.cached_at || null,
    as_of: data.updated || data.offline_snapshot?.as_of || null,
    limited: true,
    private_tracking_removed: true,
  };
  return jsonResponse(data, 200, headers);
}

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL_CACHE);
    await cache.addAll(SHELL);
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys
      .filter(key => key.startsWith('mimir-') && !CACHES.includes(key))
      .map(key => caches.delete(key)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return;
  const isShell = SHELL.includes(url.pathname) || url.pathname === '/index.html';
  const isData = DATA_PATHS.has(url.pathname);
  // Pesquisa, health, operações, métricas e externos: sempre rede, sem cache.
  if (!isShell && !isData) return;

  event.respondWith((async () => {
    const cache = await caches.open(isData ? DATA_CACHE : SHELL_CACHE);
    const cacheKey = url.pathname === '/index.html' ? '/' : url.pathname;
    try {
      const response = await fetchWithTimeout(event.request);
      if (response.ok && isData) {
        const cachedAt = new Date().toISOString();
        const data = sanitize(url.pathname, await response.clone().json(), cachedAt);
        await cache.put(cacheKey, jsonResponse(data, 200, {
          'X-Mimir-Cached-At': cachedAt,
          'Cache-Control': 'no-store',
        }));
        return response;
      }
      if (response.ok && isShell) {
        await cache.put(cacheKey, response.clone());
        return response;
      }
      // 503 (ou outro erro do servidor) com snapshot: mostrar dados antigos
      // explicitamente marcados, nunca fingir que são atuais.
      if (isData) return (await cachedData(cache, cacheKey)) || response;
      return (await cache.match(cacheKey)) || response;
    } catch (error) {
      if (isData) {
        return (await cachedData(cache, cacheKey)) || jsonResponse(
          {error: 'offline and no cached snapshot'}, 503,
          {'X-Mimir-Offline': '1', 'Cache-Control': 'no-store'});
      }
      return (await cache.match(cacheKey)) || Response.error();
    }
  })());
});
