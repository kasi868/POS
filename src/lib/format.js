/**
 * The API serialises Decimal as a *string* ("1876.44"). Never do float math
 * on money here — the backend is the source of truth. These helpers only
 * format for display.
 */

const inr = new Intl.NumberFormat('en-IN', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** "1876.44" -> "1,876.44"  (no symbol) */
export function money(v) {
  if (v === null || v === undefined || v === '') return '0.00';
  const n = typeof v === 'string' ? Number(v) : v;
  if (!Number.isFinite(n)) return String(v);
  return inr.format(n);
}

/** "1876.44" -> "₹1,876.44" */
export function rupees(v) {
  const s = money(v);
  return s.startsWith('-') ? `-₹${s.slice(1)}` : `₹${s}`;
}

/** Compact for KPI cards: 233650 -> "₹2.34L" */
export function compactRupees(v) {
  const n = Number(v) || 0;
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)}Cr`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(2)}L`;
  if (n >= 1e3) return `₹${(n / 1e3).toFixed(1)}k`;
  return rupees(n);
}

/** Strip trailing zeros from a quantity: "2.000" -> "2" */
export function qty(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v ?? '');
  return String(Number(n.toFixed(3)));
}

export function pct(v) {
  const n = Number(v) || 0;
  return `${Number(n.toFixed(2))}%`;
}

export function dateStr(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(+d)) return String(iso);
  return d.toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

export function timeStr(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(+d)) return '—';
  return d.toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

export function initials(name = '') {
  const parts = String(name).trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return '??';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

/** Grand total from an invoice payload (taxable + all GST components). */
export function invoiceTotal(inv) {
  if (!inv) return 0;
  return (
    Number(inv.taxable_value || 0) +
    Number(inv.cgst || 0) +
    Number(inv.sgst || 0) +
    Number(inv.igst || 0)
  );
}

export function stockOnHand(p) {
  return Number(p.qty_bought || 0) - Number(p.qty_sold || 0) - Number(p.damaged_qty || 0);
}

/** Payment method display names. `capitalize` would render "upi" as "Upi". */
const METHOD_LABELS = {
  cash: 'Cash',
  upi: 'UPI',
  card: 'Card',
  wallet: 'Wallet',
};

export function methodLabel(m) {
  if (!m) return '—';
  return METHOD_LABELS[String(m).toLowerCase()] ?? String(m);
}
