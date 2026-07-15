/**
 * Single API client for the whole app.
 *
 * - Attaches the bearer token to every request.
 * - On a 401, transparently refreshes once and retries the original request.
 *   Concurrent 401s share one refresh promise so we never stampede.
 * - Normalizes FastAPI's error shapes into a plain `ApiError` with `.message`.
 */

import { API_CONFIG } from '../config/appConfig';
import { ERROR_MESSAGES } from '../constants/messages';

const BASE = `${API_CONFIG.baseUrl}${API_CONFIG.versionPath}`;
const REQUEST_TIMEOUT_MS = API_CONFIG.requestTimeoutMs;
const NETWORK_RETRY_DELAYS = [600, 1400, 3000];

const KEY_ACCESS = 'pos.access';
const KEY_REFRESH = 'pos.refresh';

export const tokens = {
  get access() {
    return localStorage.getItem(KEY_ACCESS);
  },
  get refresh() {
    return localStorage.getItem(KEY_REFRESH);
  },
  set({ access_token, refresh_token }) {
    localStorage.setItem(KEY_ACCESS, access_token);
    localStorage.setItem(KEY_REFRESH, refresh_token);
  },
  clear() {
    localStorage.removeItem(KEY_ACCESS);
    localStorage.removeItem(KEY_REFRESH);
  },
};

export class ApiError extends Error {
  constructor(message, status, detail, code) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.code = code;
  }
}

export function isNetworkError(err) {
  return err?.status === 0 || err?.code === 'NETWORK_ERROR' || err?.code === 'TIMEOUT';
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function emitConnection(status, detail) {
  window.dispatchEvent(new CustomEvent('pos:connection', { detail: { status, detail } }));
}

function emitDataChange(path, method) {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent('pos:data-changed', { detail: { path, method } }));
}

/**
 * FastAPI returns `{detail: "..."}` for HTTPException and our AppError handler,
 * but `{detail: [{loc, msg, type}, ...]}` for pydantic validation failures.
 * Flatten both into one readable string.
 */
function readDetail(body, status) {
  if (!body) return `Request failed (${status})`;
  if (typeof body.message === 'string') return body.message;
  if (body.error && typeof body.error.message === 'string') return body.error.message;
  const d = body.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) {
    return d
      .map((e) => {
        const field = Array.isArray(e.loc) ? e.loc.slice(1).join('.') : '';
        return field ? `${field}: ${e.msg}` : e.msg;
      })
      .join(' · ');
  }
  return `Request failed (${status})`;
}

let refreshing = null;

async function doRefresh() {
  const rt = tokens.refresh;
  if (!rt) throw new ApiError(ERROR_MESSAGES.SESSION_EXPIRED, 401);

  // NOTE: the backend declares `refresh_token` as a bare query param,
  // so it must go in the query string, not the JSON body.
  const res = await fetchWithTimeout(
    `${BASE}/auth/refresh?refresh_token=${encodeURIComponent(rt)}`,
    { method: 'POST' },
  );
  if (!res.ok) {
    tokens.clear();
    throw new ApiError(ERROR_MESSAGES.SESSION_EXPIRED, 401);
  }
  const data = await res.json();
  tokens.set(data);
  return data.access_token;
}

async function refreshOnce() {
  if (!refreshing) {
    refreshing = doRefresh().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

async function fetchWithTimeout(url, options = {}, timeoutMs = REQUEST_TIMEOUT_MS) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw new ApiError(ERROR_MESSAGES.TIMEOUT, 0, null, 'TIMEOUT');
    }
    if (navigator.onLine === false) {
      throw new ApiError(ERROR_MESSAGES.OFFLINE, 0, null, 'NETWORK_ERROR');
    }
    throw new ApiError(ERROR_MESSAGES.NETWORK, 0, null, 'NETWORK_ERROR');
  } finally {
    clearTimeout(timeout);
  }
}

async function waitUntilOnline() {
  if (navigator.onLine !== false) return;
  await new Promise((resolve) => {
    window.addEventListener('online', resolve, { once: true });
  });
}

async function raw(path, { method = 'GET', body, params, auth = true } = {}) {
  let url = `${BASE}${path}`;
  if (params) {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== null),
    ).toString();
    if (qs) url += `?${qs}`;
  }

  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (auth && tokens.access) headers.Authorization = `Bearer ${tokens.access}`;

  const res = await fetchWithTimeout(url, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return res;
}

async function request(path, opts = {}) {
  const method = opts.method || 'GET';
  const retries =
    opts.retries ?? (['GET', 'HEAD'].includes(String(method).toUpperCase()) ? 2 : 0);

  let res;
  for (let attempt = 0; attempt <= retries; attempt += 1) {
    try {
      await waitUntilOnline();
      res = await raw(path, opts);
      if (attempt > 0) emitConnection('online');
      break;
    } catch (err) {
      if (!isNetworkError(err) || attempt >= retries) {
        emitConnection('offline', err);
        throw err;
      }
      emitConnection('offline', err);
      await sleep(NETWORK_RETRY_DELAYS[Math.min(attempt, NETWORK_RETRY_DELAYS.length - 1)]);
    }
  }

  if (res.status === 401 && opts.auth !== false && tokens.refresh) {
    try {
      await refreshOnce();
      res = await raw(path, opts); // retry once with the fresh token
    } catch (err) {
      if (isNetworkError(err)) {
        emitConnection('offline', err);
        throw err;
      }
      tokens.clear();
      window.dispatchEvent(new CustomEvent('pos:logout'));
      throw new ApiError(ERROR_MESSAGES.SIGN_IN_AGAIN, 401);
    }
  }

  if (res.status === 204) return null;

  let payload = null;
  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    payload = await res.json().catch(() => null);
  }

  if (!res.ok) {
    if (res.status === 401) {
      tokens.clear();
      window.dispatchEvent(new CustomEvent('pos:logout'));
    }
    const code =
      payload?.error && typeof payload.error === 'object'
        ? payload.error.code
        : payload?.error;
    throw new ApiError(readDetail(payload, res.status), res.status, payload, code);
  }
  if (!['GET', 'HEAD'].includes(String(method).toUpperCase())) {
    emitDataChange(path, method);
  }
  return payload;
}

export const api = {
  get: (p, params, opts) => request(p, { ...opts, params }),
  post: (p, body, params, opts) => request(p, { ...opts, method: 'POST', body, params }),
  put: (p, body, opts) => request(p, { ...opts, method: 'PUT', body }),
  patch: (p, body, params, opts) => request(p, { ...opts, method: 'PATCH', body, params }),
  del: (p, opts) => request(p, { ...opts, method: 'DELETE' }),
};

/* ------------------------------------------------------------------ *
 * Typed endpoint wrappers — one per route in pos_api_endpoints.md.
 * Keeping them here means screens never build URLs by hand.
 * ------------------------------------------------------------------ */
export const Auth = {
  login: (employee_code, password) =>
    request('/auth/login', {
      method: 'POST',
      body: { employee_code, password },
      auth: false,
    }),
  me: () => api.get('/auth/me'),
  changePassword: (old_password, new_password) =>
    api.post('/auth/change-password', { old_password, new_password }),
};

export const Staff = {
  list: (params) => api.get('/staff', params),
  get: (id) => api.get(`/staff/${id}`),
  create: (payload) => api.post('/staff', payload),
  update: (id, payload) => api.put(`/staff/${id}`, payload),
  setStatus: (id, is_active) => api.patch(`/staff/${id}/status`, { is_active }),
  resetPassword: (id, new_password) =>
    api.post(`/staff/${id}/reset-password`, undefined, { new_password }),
  report: (id) => api.get(`/staff/${id}/report`),
  remove: (id) => api.del(`/staff/${id}`),
};

export const Catalog = {
  products: (params) => api.get('/products', params),
  product: (id) => api.get(`/products/${id}`),
  scan: (barcode, quantity = 1) =>
    api.get(`/products/barcode/${encodeURIComponent(barcode)}`, { quantity }),
  createProduct: (payload) => api.post('/products', payload),
  updateProduct: (id, payload) => api.put(`/products/${id}`, payload),
  categories: () => api.get('/categories'),
  suppliers: () => api.get('/suppliers'),
  lowStock: () => api.get('/inventory/low-stock'),
  outOfStock: () => api.get('/inventory/out-of-stock'),
  damaged: () => api.get('/inventory/damaged'),
  stockHistory: (id) => api.get(`/products/${id}/quantities`),
  adjustStock: (id, payload) => api.post(`/products/${id}/quantities`, payload),
};

export const Customers = {
  list: () => api.get('/customers'),
  byPhone: (phone) => api.get(`/customers/phone/${encodeURIComponent(phone)}`),
  create: (payload) => api.post('/customers', payload),
  update: (id, payload) => api.put(`/customers/${id}`, payload),
};

export const Billing = {
  startCart: (payload = {}) => api.post('/pos/cart', payload, undefined, { retries: 2 }),
  attachCustomer: (orderId, customer_id) =>
    api.patch(`/pos/cart/${orderId}/customer`, { customer_id }),
  scan: (orderId, barcode, quantity = 1) =>
    api.post(`/pos/cart/${orderId}/scan`, { barcode, quantity }),
  updateLine: (orderId, itemId, { product_id, quantity }) =>
    api.patch(`/pos/cart/${orderId}/items/${itemId}`, undefined, {
      product_id,
      quantity,
    }),
  removeLine: (orderId, itemId) => api.del(`/pos/cart/${orderId}/items/${itemId}`),
  totals: (orderId, inter_state = false) =>
    api.get(`/pos/cart/${orderId}/totals`, { inter_state }),
  checkout: (orderId, payment_method, inter_state = false) =>
    api.post(`/pos/cart/${orderId}/checkout`, { payment_method, inter_state }),
};

export const Invoices = {
  list: (params) => api.get('/invoices', params),
  get: (id) => api.get(`/invoices/${id}`),
  byNumber: (n) => api.get(`/invoices/number/${encodeURIComponent(n)}`),
  payments: (id) => api.get(`/invoices/${id}/payments`),
};

export const Returns = {
  list: (params) => api.get('/returns', params),
  get: (id) => api.get(`/returns/${id}`),
  submit: (payload) => api.post('/returns', payload),
  lookup: (payload) => api.post('/returns/lookup', payload),
  setStatus: (id, status) => api.patch(`/returns/${id}/status`, { status }),
  process: (id, inter_state = false) =>
    api.post(`/returns/${id}/process`, undefined, { inter_state }),
  damageTypes: () => api.get('/returns/damage-types'),
};

export const Reports = {
  bmDashboard: () => api.get('/dashboard/branch-manager'),
  smDashboard: () => api.get('/dashboard/sales-manager'),
  spDashboard: () => api.get('/dashboard/sales-person'),
  revenue: () => api.get('/reports/revenue'),
  payments: () => api.get('/reports/payments'),
  returns: () => api.get('/reports/returns'),
  paymentsSummary: () => api.get('/payments/summary'),
};
