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
import { emitDataChange } from './sync';

const BASE = `${API_CONFIG.baseUrl}${API_CONFIG.versionPath}`;
const REQUEST_TIMEOUT_MS = API_CONFIG.requestTimeoutMs;
const CHECKOUT_TIMEOUT_MS = 90_000;
const NETWORK_RETRY_DELAYS = [600, 1400, 3000];

const KEY_ACCESS = 'pos.access';
const KEY_REFRESH = 'pos.refresh';
const KEY_TERMINAL = 'pos.terminal_id';
const KEY_TERMINAL_SECRET = 'pos.terminal_secret';

function makeTerminalId() {
  const random =
    typeof crypto !== 'undefined' && crypto.randomUUID
      ? crypto.randomUUID().replace(/-/g, '').slice(0, 8)
      : `${Date.now().toString(36)}${Math.random().toString(16).slice(2, 6)}`;
  return `TERM-${random.toUpperCase()}`;
}

export const terminal = {
  get id() {
    if (typeof localStorage === 'undefined') return 'default';
    let id = localStorage.getItem(KEY_TERMINAL);
    if (!id) {
      id = makeTerminalId();
      localStorage.setItem(KEY_TERMINAL, id);
    }
    return id;
  },
  get secret() {
    if (typeof localStorage === 'undefined') return '';
    return localStorage.getItem(KEY_TERMINAL_SECRET) || '';
  },
  setSecret(secret) {
    if (typeof localStorage === 'undefined') return;
    if (secret) localStorage.setItem(KEY_TERMINAL_SECRET, secret);
    else localStorage.removeItem(KEY_TERMINAL_SECRET);
  },
};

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

/**
 * FastAPI returns `{detail: "..."}` for HTTPException and our AppError handler,
 * but `{detail: [{loc, msg, type}, ...]}` for pydantic validation failures.
 * Flatten both into one readable string.
 */
function readDetail(body, status) {
  if (!body) return `Request failed (${status})`;
  const d = body.details ?? body.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) {
    const message = d
      .map((e) => {
        const field = Array.isArray(e.loc) ? e.loc.slice(1).join('.') : '';
        return field ? `${field}: ${e.msg}` : e.msg;
      })
      .join(' · ');
    if (message) return message;
  }
  if (typeof body.message === 'string') return body.message;
  if (body.error && typeof body.error.message === 'string') return body.error.message;
  return `Request failed (${status})`;
}

let refreshing = null;

async function doRefresh() {
  const rt = tokens.refresh;
  if (!rt) throw new ApiError(ERROR_MESSAGES.SESSION_EXPIRED, 401);

  const res = await fetchWithTimeout(
    `${BASE}/auth/refresh`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: rt }),
    },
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

function requestId(prefix) {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function terminalHeaders(extra = {}) {
  return {
    'X-Terminal-Id': terminal.id,
    ...(terminal.secret ? { 'X-Terminal-Secret': terminal.secret } : {}),
    ...extra,
  };
}

async function raw(
  path,
  { method = 'GET', body, params, auth = true, headers: extraHeaders, timeoutMs } = {},
) {
  let url = `${BASE}${path}`;
  if (params) {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== null),
    ).toString();
    if (qs) url += `?${qs}`;
  }

  const headers = { ...(extraHeaders || {}) };
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData;
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json';
  if (auth && tokens.access) headers.Authorization = `Bearer ${tokens.access}`;

  const res = await fetchWithTimeout(
    url,
    {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    },
    timeoutMs ?? REQUEST_TIMEOUT_MS,
  );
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
  upload: (p, file, opts) => {
    const form = new FormData();
    form.append('file', file);
    return request(p, { ...opts, method: 'POST', body: form });
  },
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
  me: (opts) => api.get('/auth/me', undefined, opts),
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
    api.post(`/staff/${id}/reset-password`, { new_password }),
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

const checkoutAttempts = new Map();

export const Billing = {
  activeCart: (inter_state = false) =>
    api.get('/pos/cart/active', { inter_state }, { headers: terminalHeaders(), retries: 0 }),
  renewLease: (orderId) =>
    api.post(`/pos/cart/${orderId}/lease/renew`, undefined, undefined, {
      headers: terminalHeaders(),
    }),
  startCart: (payload = {}) =>
    api.post('/pos/cart', payload, undefined, { headers: terminalHeaders() }),
  cancelCart: (orderId) =>
    api.post(`/pos/cart/${orderId}/cancel`, undefined, undefined, { headers: terminalHeaders() }),
  voidCart: (orderId) =>
    api.post(`/pos/cart/${orderId}/void`, undefined, undefined, { headers: terminalHeaders() }),
  cleanupExpiredCarts: () =>
    api.post('/pos/cart/cleanup', undefined, undefined, { headers: terminalHeaders() }),
  attachCustomer: (orderId, customer_id) =>
    api.patch(`/pos/cart/${orderId}/customer`, { customer_id }, undefined, {
      headers: terminalHeaders(),
    }),
  scan: (orderId, barcode, quantity = 1) =>
    api.post(`/pos/cart/${orderId}/scan`, { barcode, quantity }, undefined, {
      headers: terminalHeaders(),
    }),
  updateLine: (orderId, itemId, { product_id, quantity }) =>
    api.patch(`/pos/cart/${orderId}/items/${itemId}`, {
      product_id,
      quantity,
    }, undefined, {
      headers: terminalHeaders(),
    }),
  removeLine: (orderId, itemId) =>
    api.del(`/pos/cart/${orderId}/items/${itemId}`, { headers: terminalHeaders() }),
  totals: (orderId, inter_state = false) =>
    api.get(`/pos/cart/${orderId}/totals`, { inter_state }, { headers: terminalHeaders() }),
  checkout: (orderId, payloadOrMethod, inter_state = false) => {
    const payload =
      typeof payloadOrMethod === 'string'
        ? { payment_method: payloadOrMethod, inter_state }
        : { ...(payloadOrMethod || {}), inter_state: payloadOrMethod?.inter_state ?? inter_state };
    let idempotencyKey = checkoutAttempts.get(orderId);
    if (!idempotencyKey) {
      idempotencyKey = requestId(`pos-checkout-${orderId}`);
      checkoutAttempts.set(orderId, idempotencyKey);
    }
    return api.post(`/pos/cart/${orderId}/checkout`, payload, undefined, {
      headers: terminalHeaders({ 'Idempotency-Key': idempotencyKey }),
      timeoutMs: CHECKOUT_TIMEOUT_MS,
    }).then(
      (result) => {
        checkoutAttempts.delete(orderId);
        return result;
      },
      (error) => {
        // Preserve the key when delivery is uncertain, preventing duplicate invoices on retry.
        if (!isNetworkError(error) && error?.status !== 409) checkoutAttempts.delete(orderId);
        throw error;
      },
    );
  },
  clearCheckoutAttempt: (orderId) => checkoutAttempts.delete(orderId),
};

export const EnterprisePOS = {
  timeline: (params = {}) => api.get('/pos/enterprise/timeline', params, { headers: terminalHeaders() }),
  approvals: (params = {}) => api.get('/pos/enterprise/approvals', params, { headers: terminalHeaders() }),
  requestApproval: (payload) =>
    api.post('/pos/enterprise/approvals', payload, undefined, { headers: terminalHeaders() }),
  approve: (id, payload = {}) =>
    api.post(`/pos/enterprise/approvals/${id}/approve`, payload, undefined, { headers: terminalHeaders() }),
  reject: (id, payload = {}) =>
    api.post(`/pos/enterprise/approvals/${id}/reject`, payload, undefined, { headers: terminalHeaders() }),
  shifts: () => api.get('/pos/enterprise/shifts', undefined, { headers: terminalHeaders() }),
  activeShift: () => api.get('/pos/enterprise/shifts/active', undefined, { headers: terminalHeaders() }),
  openShift: (payload) =>
    api.post('/pos/enterprise/shifts/open', payload, undefined, { headers: terminalHeaders() }),
  closeShift: (id, payload) =>
    api.post(`/pos/enterprise/shifts/${id}/close`, payload, undefined, { headers: terminalHeaders() }),
  drawerEvent: (payload) =>
    api.post('/pos/enterprise/drawer-events', payload, undefined, { headers: terminalHeaders() }),
  registerTerminal: (payload) =>
    api.post('/pos/enterprise/terminals/register', payload, undefined, {
      headers: terminalHeaders(),
    }).then((result) => {
      if (payload?.secret) terminal.setSecret(payload.secret);
      return result;
    }),
};

export const Invoices = {
  list: (params) => api.get('/invoices', params),
  get: (id) => api.get(`/invoices/${id}`),
  byNumber: (n) => api.get(`/invoices/number/${encodeURIComponent(n)}`),
  payments: (id) => api.get(`/invoices/${id}/payments`),
  notifications: (id) => api.get(`/invoices/${id}/notifications`),
  resendNotification: (id, channel) =>
    api.post(`/invoices/${id}/notifications/resend`, { channel }),
};

export const Returns = {
  list: (params) => api.get('/returns', params),
  get: (id) => api.get(`/returns/${id}`),
  submit: (payload) => api.post('/returns', payload),
  lookup: (payload) => api.post('/returns/lookup', payload),
  setStatus: (id, status) => api.patch(`/returns/${id}/status`, { status }),
  process: (id, inter_state = false) =>
    api.post(`/returns/${id}/process`, undefined, { inter_state }),
  evidenceLink: (id, api_base) =>
    api.post(`/returns/${id}/evidence-link`, undefined, api_base ? { api_base } : undefined),
  evidence: (id) => api.get(`/returns/${id}/evidence`),
  damageTypes: () => api.get('/returns/damage-types'),
};

export const PublicReturnEvidence = {
  info: (token) =>
    request(`/returns/public/evidence/${encodeURIComponent(token)}`, {
      auth: false,
      retries: 0,
    }),
  upload: (token, file, note) => {
    const form = new FormData();
    form.append('file', file);
    if (note) form.append('note', note);
    return request(`/returns/public/evidence/${encodeURIComponent(token)}`, {
      method: 'POST',
      body: form,
      auth: false,
      retries: 0,
    });
  },
};

export const Settings = {
  invoiceBranding: () => api.get('/settings/invoice-branding'),
  updateInvoiceBranding: (payload) => api.put('/settings/invoice-branding', payload),
};

export const Reports = {
  bmDashboard: () => api.get('/dashboard/branch-manager'),
  smDashboard: () => api.get('/dashboard/sales-manager'),
  spDashboard: () => api.get('/dashboard/sales-person'),
  revenue: () => api.get('/reports/revenue'),
  payments: () => api.get('/reports/payments'),
  returns: () => api.get('/reports/returns'),
  returnSummary: (params) => api.get('/reports/returns/summary', params),
  returnTrends: (params) => api.get('/reports/returns/trends', params),
  returnBreakdowns: (params) => api.get('/reports/returns/breakdowns', params),
  returnTable: (params) => api.get('/reports/returns/table', params),
  returnInsights: (params) => api.get('/reports/returns/insights', params),
  returnProductHealth: (params) => api.get('/reports/returns/product-health', params),
  returnSuppliers: (params) => api.get('/reports/returns/supplier', params),
  returnCustomers: (params) => api.get('/reports/returns/customer', params),
  returnEmployees: (params) => api.get('/reports/returns/employee', params),
  returnInventory: (params) => api.get('/reports/returns/inventory', params),
  productInsights: (params) => api.get('/reports/products/insights', params),
  paymentsSummary: () => api.get('/payments/summary'),
  notificationAnalytics: () => api.get('/reports/notifications'),
};

export const PublicInvoices = {
  get: (token) =>
    request(`/public/invoices/${encodeURIComponent(token)}`, {
      auth: false,
    }),
};
