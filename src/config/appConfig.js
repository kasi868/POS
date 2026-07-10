export const APP_NAME = import.meta.env.VITE_APP_NAME || 'Point of Sale';

export const CURRENCY = {
  code: import.meta.env.VITE_CURRENCY_CODE || 'INR',
  locale: import.meta.env.VITE_LOCALE || 'en-IN',
  symbol: import.meta.env.VITE_CURRENCY_SYMBOL || 'INR',
};

export const DATE_FORMAT = {
  locale: import.meta.env.VITE_LOCALE || 'en-IN',
  date: {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  },
  time: {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  },
};

export const DEFAULT_LANGUAGE = import.meta.env.VITE_DEFAULT_LANGUAGE || 'en';

export const API_CONFIG = {
  baseUrl: import.meta.env.VITE_API_URL || '',
  versionPath: import.meta.env.VITE_API_VERSION_PATH || '/api/v1',
  requestTimeoutMs: Number(import.meta.env.VITE_REQUEST_TIMEOUT_MS || 15000),
};

export const STORE = {
  name: import.meta.env.VITE_STORE_NAME || APP_NAME,
  branch: import.meta.env.VITE_STORE_BRANCH || '',
  register: import.meta.env.VITE_REGISTER_NAME || '',
  address: import.meta.env.VITE_STORE_ADDRESS || '',
  city: import.meta.env.VITE_STORE_CITY || '',
  gstin: import.meta.env.VITE_STORE_GSTIN || '',
  receiptFooter:
    import.meta.env.VITE_RECEIPT_FOOTER ||
    'Please retain this invoice for returns, exchanges, and warranty claims.',
};

export function compactLabel(parts, separator = ' · ') {
  return parts.filter(Boolean).join(separator);
}

export const APP_CONFIG = {
  name: APP_NAME,
  version: import.meta.env.VITE_APP_VERSION || '0.0.0',
  company: import.meta.env.VITE_COMPANY_NAME || '',
  supportEmail: import.meta.env.VITE_SUPPORT_EMAIL || '',
};
