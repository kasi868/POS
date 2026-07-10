import { useCallback, useEffect, useRef, useState } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import JsBarcode from 'jsbarcode';
import { Billing, Customers, ApiError } from '../lib/api';
import { money, rupees, qty as fmtQty, methodLabel } from '../lib/format';
import { useToast } from '../components/Toast';
import { Page } from '../components/Shell';
import { useAuth } from '../lib/auth';
import {
  Panel,
  Button,
  Input,
  Pill,
  Avatar,
  Spinner,
  Empty,
  EndpointBar,
  ErrorBox,
} from '../components/ui';

const METHODS = [
  ['cash', 'Cash'],
  ['upi', 'UPI'],
  ['card', 'Card'],
  ['wallet', 'Wallet'],
];

const EMPTY_TOTALS = {
  subtotal: '0.00',
  discount: '0.00',
  taxable_value: '0.00',
  cgst: '0.00',
  sgst: '0.00',
  igst: '0.00',
  grand_total: '0.00',
};

const STORE_INFO = {
  name: 'POS - Demo Retail',
  branch: 'Main Branch · Register 02',
  address: 'Main Branch, Kukatpally, Hyderabad',
  gstin: 'GSTIN: 27AAAAA0000A1Z5',
};

export default function BillingPage() {
  const toast = useToast();
  const { authReady, hasToken } = useAuth();
  const scanRef = useRef(null);
  const retryTimerRef = useRef(null);
  const startupRef = useRef(false);

  const [order, setOrder] = useState(null);       // {order_id, order_number}
  const [cart, setCart] = useState(null);         // CartView from /totals
  const [barcode, setBarcode] = useState('');
  const [interState, setInterState] = useState(false);
  const [method, setMethod] = useState('cash');
  const [customer, setCustomer] = useState(null);
  const [phone, setPhone] = useState('');

  const [starting, setStarting] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [busyLine, setBusyLine] = useState(null);  // order_item_id being mutated
  const [checkingOut, setCheckingOut] = useState(false);
  const [receipt, setReceipt] = useState(null);    // invoice after checkout
  const [initError, setInitError] = useState(null);
  const [retryingIn, setRetryingIn] = useState(null);

  const lines = cart?.lines ?? [];
  const totals = cart?.totals ?? EMPTY_TOTALS;

  /* ---------------------------------------------------------------- cart */
  const refreshTotals = useCallback(
    async (orderId, inter = interState) => {
      const view = await Billing.totals(orderId, inter);
      setCart(view);
      return view;
    },
    [interState],
  );

  const newCart = useCallback(
    async (customerId = null, { quiet = false } = {}) => {
      if (!authReady || !hasToken || startupRef.current) return null;
      startupRef.current = true;
      if (!cart) setStarting(true);
      setInitError(null);
      setRetryingIn(null);
      try {
        const o = await Billing.startCart(
          customerId ? { customer_id: customerId } : {},
        );
        setOrder(o);
        setReceipt(null);
        await refreshTotals(o.order_id);
        setTimeout(() => scanRef.current?.focus(), 40);
        return o;
      } catch (e) {
        setInitError(e);
        if (!quiet) toast.error(e.message);
        return null;
      } finally {
        startupRef.current = false;
        setStarting(false);
      }
    },
    [authReady, cart, hasToken, refreshTotals, toast],
  );

  useEffect(() => {
    if (!authReady || order || receipt) return undefined;
    let cancelled = false;
    const delays = [1000, 2000, 4000, 8000, 12000];

    async function startWithBackoff() {
      let attempt = 0;
      while (!cancelled && !order && !receipt) {
        const started = await newCart(customer?.id ?? null, { quiet: attempt > 0 });
        if (started || cancelled) return;

        const wait = delays[Math.min(attempt, delays.length - 1)];
        attempt += 1;
        setRetryingIn(Math.ceil(wait / 1000));
        await new Promise((resolve) => {
          retryTimerRef.current = window.setTimeout(resolve, wait);
        });
      }
    }

    startWithBackoff();
    return () => {
      cancelled = true;
      if (retryTimerRef.current) window.clearTimeout(retryTimerRef.current);
    };
  }, [authReady, customer?.id, newCart, order, receipt]);

  useEffect(() => {
    const retry = () => {
      if (authReady && !order && !receipt) newCart(customer?.id ?? null, { quiet: true });
    };
    window.addEventListener('online', retry);
    window.addEventListener('pos:network-restored', retry);
    return () => {
      window.removeEventListener('online', retry);
      window.removeEventListener('pos:network-restored', retry);
    };
  }, [authReady, customer?.id, newCart, order, receipt]);

  // Re-price when the inter-state toggle flips.
  useEffect(() => {
    if (order && !receipt) refreshTotals(order.order_id, interState).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [interState]);

  /* ---------------------------------------------------------------- scan */
  async function onScan(e) {
    e.preventDefault();
    const code = barcode.trim();
    if (!code || !order || scanning) return;

    setScanning(true);
    try {
      await Billing.scan(order.order_id, code, 1);
      setBarcode('');
      await refreshTotals(order.order_id);
    } catch (err) {
      toast.error(err.message);
      // keep the value so a typo can be corrected, but select it for overwrite
      scanRef.current?.select();
    } finally {
      setScanning(false);
      scanRef.current?.focus();
    }
  }

  async function changeQty(line, delta) {
    if (!order || busyLine) return;
    const next = Number(line.quantity) + delta;

    if (next <= 0) return removeLine(line);

    setBusyLine(line.order_item_id);
    try {
      await Billing.updateLine(order.order_id, line.order_item_id, { quantity: next });
      await refreshTotals(order.order_id);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusyLine(null);
    }
  }

  async function removeLine(line) {
    if (!order) return;
    setBusyLine(line.order_item_id);
    try {
      await Billing.removeLine(order.order_id, line.order_item_id);
      await refreshTotals(order.order_id);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusyLine(null);
    }
  }

  /* ------------------------------------------------------------ customer */
  async function lookupCustomer(e) {
    e.preventDefault();
    const p = phone.trim();
    if (!p) return;
    try {
      const c = await Customers.byPhone(p);
      setCustomer(c);
      toast.ok(`${c.name || 'Customer'} attached`);
      // A cart's customer is fixed at creation, so start a fresh one.
      if (lines.length === 0) await newCart(c.id);
      else toast.info('Applies to the next bill — this cart already has lines');
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        toast.error('No customer with that phone');
      } else toast.error(err.message);
    }
  }

  /* ------------------------------------------------------------ checkout */
  async function doCheckout() {
    if (!order || !lines.length || checkingOut) return;
    setCheckingOut(true);
    try {
      const inv = await Billing.checkout(order.order_id, method, interState);
      setReceipt(inv);
      toast.ok(`Invoice ${inv.invoice_number} · ${rupees(totals.grand_total)}`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setCheckingOut(false);
    }
  }

  /* ----------------------------------------------------------- shortcuts */
  useEffect(() => {
    function onKey(e) {
      if (e.key === 'F9') {
        e.preventDefault();
        if (!receipt) doCheckout();
      }
      if (e.key === 'Escape' && !checkingOut) {
        e.preventDefault();
        newCart(customer?.id ?? null);
      }
      if (e.key === 'F2') {
        e.preventDefault();
        scanRef.current?.focus();
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  return (
    <Page
      title="Billing Counter"
      subtitle="Main Branch · Register 02"
      chip={order?.order_number}
    >
      <div className="hidden" aria-hidden="true">
        {receipt && (
          <PrintableInvoice
            invoice={receipt}
            lines={lines}
            totals={totals}
            customer={customer}
          />
        )}
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_484px]">
        {/* ------------------------------------------------- left column */}
        <div className="min-w-0 space-y-3">
          {initError && !order && (
            <ErrorBox
              error={{
                ...initError,
                message: retryingIn
                  ? `${initError.message} Retrying in ${retryingIn}s.`
                  : initError.message,
              }}
              onRetry={() => newCart(customer?.id ?? null)}
            />
          )}

          {!order && !initError && (
            <Panel className="p-4">
              <div className="flex items-center gap-3 text-mute">
                <Spinner className="h-5 w-5" />
                <span className="text-sm">Preparing billing counter…</span>
              </div>
            </Panel>
          )}

          <form onSubmit={onScan}>
            <div className="flex h-[62px] items-center gap-4 rounded-card border-[1.5px] border-amber bg-amber/[0.05] px-5">
              <span className="text-2xl text-amber">⌷</span>
              <input
                ref={scanRef}
                value={barcode}
                onChange={(e) => setBarcode(e.target.value)}
                disabled={!!receipt || starting}
                placeholder="Scan or type barcode"
                autoComplete="off"
                className="flex-1 bg-transparent font-mono text-[17px] text-bone caret-amber outline-none placeholder:font-sans placeholder:text-[13px] placeholder:text-mute disabled:opacity-40"
              />
              {scanning ? (
                <Spinner className="h-5 w-5 text-amber" />
              ) : (
                <kbd className="hidden rounded border border-hair bg-raised px-2.5 py-1.5 font-mono text-[11px] text-dim sm:block">
                  F2 Search
                </kbd>
              )}
            </div>
          </form>
          <EndpointBar
            tags={[{ method: 'POST', path: '/pos/cart/{id}/scan' }]}
          />

          <Panel className="overflow-hidden">
            <div className="flex items-center gap-3 px-5 pb-3 pt-4">
              <span className="text-[11px] font-semibold tracking-[0.12em] text-mute">
                CART
              </span>
              <span className="font-mono text-[11px] font-semibold text-amber">
                {lines.length} {lines.length === 1 ? 'item' : 'items'}
              </span>
            </div>

            <div className="border-t border-hairsoft">
              {starting ? (
                <div className="flex justify-center py-16">
                  <Spinner className="h-6 w-6 text-mute" />
                </div>
              ) : lines.length === 0 ? (
                <Empty
                  icon="⌷"
                  title="Cart is empty"
                  sub="Scan a barcode to add the first item."
                />
              ) : (
                <table className="w-full">
                  <thead>
                    <tr className="text-[9.5px] font-semibold tracking-wider text-mute">
                      <th className="px-5 py-3 text-left">ITEM</th>
                      <th className="py-3 text-center">QTY</th>
                      <th className="py-3 text-right">RATE</th>
                      <th className="py-3 text-right">DISC</th>
                      <th className="py-3 text-right">GST</th>
                      <th className="px-5 py-3 text-right">AMOUNT</th>
                    </tr>
                  </thead>
                  <tbody>
                    {lines.map((l, i) => {
                      const busy = busyLine === l.order_item_id;
                      return (
                        <tr
                          key={l.order_item_id}
                          className={`group border-t border-hairsoft ${
                            i % 2 ? 'bg-raised/40' : ''
                          } ${busy ? 'opacity-50' : ''}`}
                        >
                          <td className="px-5 py-3">
                            <p className="text-[13.5px] font-medium text-bone">
                              {l.product_name}
                            </p>
                            <p className="font-mono text-[10.5px] text-mute">
                              #{l.product_id}
                            </p>
                          </td>
                          <td className="py-3">
                            <div className="mx-auto flex w-[74px] items-center justify-between rounded-md border border-hair bg-raised px-1">
                              <button
                                onClick={() => changeQty(l, -1)}
                                disabled={busy || !!receipt}
                                className="h-6 w-6 text-mute hover:text-bone disabled:opacity-40"
                                aria-label="Decrease"
                              >
                                −
                              </button>
                              <span className="font-mono text-[13px] font-semibold text-bone">
                                {fmtQty(l.quantity)}
                              </span>
                              <button
                                onClick={() => changeQty(l, 1)}
                                disabled={busy || !!receipt}
                                className="h-6 w-6 text-mute hover:text-bone disabled:opacity-40"
                                aria-label="Increase"
                              >
                                +
                              </button>
                            </div>
                          </td>
                          <td className="py-3 text-right font-mono text-[13px] text-dim">
                            {money(l.rate)}
                          </td>
                          <td
                            className={`py-3 text-right font-mono text-[13px] ${
                              Number(l.discount_pct) > 0 ? 'text-amber' : 'text-mute'
                            }`}
                          >
                            {fmtQty(l.discount_pct)}%
                          </td>
                          <td className="py-3 text-right font-mono text-[12.5px] text-mute">
                            {fmtQty(l.gst_rate)}%
                          </td>
                          <td className="px-5 py-3 text-right">
                            <span className="font-mono text-[14px] font-semibold text-bone">
                              {money(l.line_total)}
                            </span>
                            {!receipt && (
                              <button
                                onClick={() => removeLine(l)}
                                disabled={busy}
                                className="ml-3 text-mute opacity-0 transition group-hover:opacity-100 hover:text-danger"
                                aria-label="Remove line"
                              >
                                ✕
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>
          </Panel>

          <EndpointBar
            tags={[
              { method: 'PATCH', path: '/pos/cart/{id}/items/{item_id}' },
              { method: 'DELETE', path: '/pos/cart/{id}/items/{item_id}' },
            ]}
          />
        </div>

        {/* ------------------------------------------------ right column */}
        <div className="space-y-3">
          <Panel className="p-5">
            {receipt ? (
              <ReceiptDone
                invoice={receipt}
                total={totals.grand_total}
                totals={totals}
                lines={lines}
                customer={customer}
                onNew={() => newCart(customer?.id ?? null)}
              />
            ) : (
              <>
                {/* customer */}
                <p className="text-[10px] font-semibold tracking-[0.12em] text-mute">
                  CUSTOMER
                </p>
                {customer ? (
                  <div className="mt-3 flex items-center gap-3 rounded-ctl border border-hair bg-raised p-3">
                    <Avatar name={customer.name || 'Walk in'} size={36} tone="dim" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13.5px] font-medium text-bone">
                        {customer.name || 'Unnamed'}
                      </p>
                      <p className="font-mono text-[11px] text-mute">{customer.phone}</p>
                    </div>
                    {customer.purchase_count > 0 && <Pill tone="ok">LOYAL</Pill>}
                    <button
                      onClick={() => {
                        setCustomer(null);
                        setPhone('');
                      }}
                      className="text-mute hover:text-bone"
                      aria-label="Detach customer"
                    >
                      ✕
                    </button>
                  </div>
                ) : (
                  <form onSubmit={lookupCustomer} className="mt-3 flex gap-2">
                    <Input
                      mono
                      placeholder="Phone number"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                    />
                    <Button variant="secondary" type="submit" className="px-4">
                      Find
                    </Button>
                  </form>
                )}

                <div className="my-4 border-t border-hairsoft" />

                {/* totals */}
                <Row label="Subtotal" value={money(totals.subtotal)} />
                <Row
                  label="Discount"
                  value={`−${money(totals.discount)}`}
                  tone={Number(totals.discount) > 0 ? 'amber' : 'dim'}
                />
                <Row label="Taxable Value" value={money(totals.taxable_value)} />

                <div className="my-3 border-t border-dashed border-hairsoft" />

                <button
                  onClick={() => setInterState((v) => !v)}
                  className="mb-2 flex w-full items-center justify-between rounded-ctl border border-hair bg-raised px-3 py-2 text-left transition hover:border-amber/40"
                >
                  <span className="text-[11px] text-dim">
                    {interState ? 'Inter-state (IGST)' : 'Intra-state (CGST + SGST)'}
                  </span>
                  <span
                    className={`relative h-4 w-8 rounded-full transition ${
                      interState ? 'bg-amber' : 'bg-hair'
                    }`}
                  >
                    <span
                      className={`absolute top-0.5 h-3 w-3 rounded-full bg-ground transition-all ${
                        interState ? 'left-[18px]' : 'left-0.5'
                      }`}
                    />
                  </span>
                </button>

                <Row label="CGST" value={money(totals.cgst)} faded={interState} />
                <Row label="SGST" value={money(totals.sgst)} faded={interState} />
                <Row label="IGST" value={money(totals.igst)} faded={!interState} />

                {/* grand total */}
                <div className="mt-4 rounded-card border border-amber/35 bg-amber/10 px-5 py-4">
                  <div className="flex items-end justify-between">
                    <div>
                      <p className="text-[10.5px] font-semibold tracking-[0.12em] text-amber">
                        GRAND TOTAL
                      </p>
                      <p className="mt-0.5 text-[10.5px] text-mute">
                        {lines.length} {lines.length === 1 ? 'line' : 'lines'} · incl. all tax
                      </p>
                    </div>
                    <p className="font-mono text-[30px] font-bold leading-none text-amber">
                      {rupees(totals.grand_total)}
                    </p>
                  </div>
                </div>

                {/* tender */}
                <p className="mt-5 text-[10px] font-semibold tracking-[0.12em] text-mute">
                  PAYMENT METHOD
                </p>
                <div className="mt-2 grid grid-cols-4 gap-2">
                  {METHODS.map(([value, label]) => (
                    <button
                      key={value}
                      onClick={() => setMethod(value)}
                      className={`rounded-ctl border py-2.5 text-[12.5px] transition ${
                        method === value
                          ? 'border-amber bg-amber/15 font-semibold text-amber'
                          : 'border-hair bg-raised text-dim hover:text-bone'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                <Button
                  onClick={doCheckout}
                  loading={checkingOut}
                  disabled={!lines.length}
                  className="mt-5 w-full py-3.5 text-[15px]"
                >
                  {checkingOut
                    ? 'Processing…'
                    : `CHECKOUT · ${rupees(totals.grand_total)}`}
                </Button>

                <p className="mt-3 text-center font-mono text-[10.5px] text-mute">
                  F9 Checkout · ESC Void Bill
                </p>
              </>
            )}
          </Panel>

          <EndpointBar
            tags={[
              { method: 'GET', path: '/pos/cart/{id}/totals' },
              { method: 'POST', path: '/pos/cart/{id}/checkout' },
            ]}
          />
        </div>
      </div>
    </Page>
  );
}

function Row({ label, value, tone = 'dim', faded }) {
  const colors = { dim: 'text-dim', amber: 'text-amber' };
  return (
    <div className={`flex items-center justify-between py-1.5 ${faded ? 'opacity-40' : ''}`}>
      <span className="text-[12.5px] text-mute">{label}</span>
      <span className={`font-mono text-[13px] ${colors[tone]}`}>{value}</span>
    </div>
  );
}

function ReceiptDone({ invoice, total, totals, lines, customer, onNew }) {
  async function onPrint() {
    await printInvoice({
      invoice,
      lines,
      totals,
      customer,
    });
  }

  return (
    <div className="py-4 text-center">
      <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full border border-ok/40 bg-ok/10 text-2xl text-ok">
        ✓
      </div>
      <p className="mt-4 text-[15px] font-semibold text-bone">Payment complete</p>
      <p className="mt-1 font-mono text-[12px] text-mute">{invoice.invoice_number}</p>

      <p className="mt-5 font-mono text-[32px] font-bold text-amber">{rupees(total)}</p>
      <p className="mt-1 text-[11px] text-mute">via {methodLabel(invoice.payment_method)}</p>

      <div className="mt-6 flex gap-2">
        <Button variant="secondary" className="flex-1 py-2.5" onClick={onPrint}>
          Print
        </Button>
        <Button className="flex-1 py-2.5" onClick={onNew}>
          New Bill
        </Button>
      </div>
      <p className="mt-4 font-mono text-[10px] text-mute">
        invoice is immutable · returns issue a reversal
      </p>
    </div>
  );
}

function printDateTime(invoice) {
  const raw = invoice?.created_at || invoice?.date || new Date().toISOString();
  const d = new Date(raw);
  const safe = Number.isNaN(+d) ? new Date() : d;
  return {
    date: safe.toLocaleDateString('en-IN', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    }),
    time: safe.toLocaleTimeString('en-IN', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }),
  };
}

function barcodeValue(line) {
  return String(line?.barcode || line?.product_barcode || line?.sku || line?.product_id || '');
}

function invoiceCustomer(invoice, customer) {
  const name = customer?.name || invoice?.party_name || 'Walk-in Customer';
  return {
    name: name.trim() || 'Walk-in Customer',
    phone: customer?.phone || '—',
  };
}

function printStyles() {
  return `
    @page { size: A4; margin: 12mm; }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: #fff;
      color: #111;
      font-family: Arial, Helvetica, sans-serif;
      font-size: 11px;
      line-height: 1.35;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }
    .invoice {
      width: 100%;
      max-width: 190mm;
      margin: 0 auto;
      background: #fff;
    }
    .invoice-header {
      display: grid;
      grid-template-columns: 1.25fr 0.75fr;
      gap: 16px;
      border: 1px solid #111;
      padding: 14px 16px;
    }
    .store-name {
      margin: 0;
      font-size: 22px;
      font-weight: 800;
      letter-spacing: 0;
    }
    .store-meta, .invoice-meta, .customer-box, .footer {
      color: #222;
    }
    .store-meta p, .invoice-meta p, .customer-box p {
      margin: 2px 0;
    }
    .invoice-title {
      margin: 0 0 7px;
      font-size: 15px;
      font-weight: 800;
      text-align: right;
      text-transform: uppercase;
    }
    .invoice-meta {
      text-align: right;
      font-family: "Courier New", monospace;
    }
    .section-title {
      margin: 14px 0 6px;
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
    }
    .customer-box {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      border: 1px solid #111;
      padding: 8px 10px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      table-layout: fixed;
    }
    thead { display: table-header-group; }
    tfoot { display: table-footer-group; }
    th, td {
      border: 1px solid #111;
      padding: 5px 6px;
      vertical-align: top;
      word-break: break-word;
    }
    th {
      background: #f1f1f1;
      font-size: 9px;
      text-align: left;
      text-transform: uppercase;
    }
    tbody tr { page-break-inside: avoid; break-inside: avoid; }
    .num, .money, .pct {
      text-align: right;
      font-family: "Courier New", monospace;
      white-space: nowrap;
    }
    .center { text-align: center; }
    .product-name {
      font-weight: 700;
      margin-bottom: 2px;
    }
    .product-code {
      font-family: "Courier New", monospace;
      font-size: 9px;
      color: #333;
    }
    .barcode-cell {
      text-align: center;
      padding: 3px;
    }
    .invoice-barcode {
      display: block;
      width: 108px;
      height: 38px;
      margin: 0 auto;
    }
    .totals-wrap {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 74mm;
      gap: 14px;
      margin-top: 14px;
      align-items: start;
    }
    .tax-note {
      border: 1px solid #111;
      min-height: 72px;
      padding: 10px;
      color: #222;
    }
    .totals-table td {
      padding: 6px 8px;
    }
    .totals-table .label {
      font-weight: 700;
      text-transform: uppercase;
    }
    .grand-total td {
      background: #111;
      color: #fff;
      font-size: 14px;
      font-weight: 800;
    }
    .footer {
      margin-top: 16px;
      border-top: 1px solid #111;
      padding-top: 10px;
      text-align: center;
      font-size: 10px;
    }
    .footer strong {
      display: block;
      margin-bottom: 3px;
      font-size: 12px;
    }
    @media print {
      html, body { width: 210mm; min-height: 297mm; }
      .invoice { max-width: none; }
    }
  `;
}

async function printInvoice({ invoice, lines, totals, customer }) {
  const printWindow = window.open('', '_blank', 'width=980,height=720');
  if (!printWindow) return;

  const invoiceHtml = renderToStaticMarkup(
    <PrintableInvoice
      invoice={invoice}
      lines={lines}
      totals={totals}
      customer={customer}
    />,
  );

  printWindow.document.open();
  printWindow.document.write(`
    <!doctype html>
    <html>
      <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>${invoice?.invoice_number || 'Invoice'}</title>
        <style>${printStyles()}</style>
      </head>
      <body>${invoiceHtml}</body>
    </html>
  `);
  printWindow.document.close();

  await new Promise((resolve) => {
    if (printWindow.document.readyState === 'complete') resolve();
    else printWindow.addEventListener('load', resolve, { once: true });
  });

  const barcodeNodes = Array.from(printWindow.document.querySelectorAll('.invoice-barcode'));
  await Promise.resolve();
  barcodeNodes.forEach((node) => {
    const value = node.getAttribute('data-barcode-value') || '';
    try {
      JsBarcode(node, value, {
        format: 'CODE128',
        width: 1.25,
        height: 28,
        displayValue: true,
        font: 'monospace',
        fontSize: 8,
        margin: 0,
      });
    } catch {
      const fallback = printWindow.document.createElement('div');
      fallback.textContent = value;
      fallback.style.fontFamily = '"Courier New", monospace';
      fallback.style.fontSize = '10px';
      node.replaceWith(fallback);
    }
  });

  await printWindow.document.fonts?.ready;
  await new Promise((resolve) => printWindow.setTimeout(resolve, 150));
  printWindow.focus();
  printWindow.print();
  printWindow.onafterprint = () => printWindow.close();
}

function PrintableInvoice({ invoice, lines = [], totals = EMPTY_TOTALS, customer }) {
  const issued = printDateTime(invoice);
  const billedTo = invoiceCustomer(invoice, customer);
  const grandTotal =
    totals?.grand_total ??
    Number(invoice?.taxable_value || 0) +
      Number(invoice?.cgst || 0) +
      Number(invoice?.sgst || 0) +
      Number(invoice?.igst || 0);

  return (
    <main className="invoice">
      <header className="invoice-header">
        <section>
          <h1 className="store-name">{STORE_INFO.name}</h1>
          <div className="store-meta">
            <p>{STORE_INFO.branch}</p>
            <p>{STORE_INFO.address}</p>
            <p>{STORE_INFO.gstin}</p>
          </div>
        </section>
        <section className="invoice-meta">
          <h2 className="invoice-title">Tax Invoice</h2>
          <p><strong>Invoice:</strong> {invoice?.invoice_number || '—'}</p>
          <p><strong>Date:</strong> {issued.date}</p>
          <p><strong>Time:</strong> {issued.time}</p>
          <p><strong>Payment:</strong> {methodLabel(invoice?.payment_method)}</p>
        </section>
      </header>

      <h3 className="section-title">Customer</h3>
      <section className="customer-box">
        <p><strong>Name:</strong> {billedTo.name}</p>
        <p><strong>Phone:</strong> {billedTo.phone}</p>
      </section>

      <h3 className="section-title">Purchased Products</h3>
      <table>
        <thead>
          <tr>
            <th style={{ width: '8mm' }} className="center">#</th>
            <th style={{ width: '42mm' }}>Product</th>
            <th style={{ width: '20mm' }}>Product ID</th>
            <th style={{ width: '32mm' }}>Barcode</th>
            <th style={{ width: '14mm' }} className="num">Qty</th>
            <th style={{ width: '22mm' }} className="money">Unit Price</th>
            <th style={{ width: '16mm' }} className="pct">Disc %</th>
            <th style={{ width: '14mm' }} className="pct">GST %</th>
            <th style={{ width: '24mm' }} className="money">Line Total</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line, index) => {
            const code = barcodeValue(line);
            return (
              <tr key={line.order_item_id || `${line.product_id}-${index}`}>
                <td className="center">{index + 1}</td>
                <td>
                  <div className="product-name">{line.product_name || 'Product'}</div>
                  <div className="product-code">Code: {code}</div>
                </td>
                <td className="product-code">{line.product_id || '—'}</td>
                <td className="barcode-cell">
                  <svg className="invoice-barcode" data-barcode-value={code} />
                </td>
                <td className="num">{fmtQty(line.quantity)}</td>
                <td className="money">{money(line.rate)}</td>
                <td className="pct">{fmtQty(line.discount_pct)}%</td>
                <td className="pct">{fmtQty(line.gst_rate)}%</td>
                <td className="money">{money(line.line_total)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>

      <section className="totals-wrap">
        <div className="tax-note">
          <strong>Return / Exchange Note</strong>
          <p>Returns or exchanges are accepted as per store policy with the original invoice and intact barcode labels.</p>
        </div>
        <table className="totals-table">
          <tbody>
            <tr><td className="label">Subtotal</td><td className="money">{money(totals?.subtotal)}</td></tr>
            <tr><td className="label">Discount</td><td className="money">{money(totals?.discount)}</td></tr>
            <tr><td className="label">Taxable Value</td><td className="money">{money(totals?.taxable_value ?? invoice?.taxable_value)}</td></tr>
            <tr><td className="label">CGST</td><td className="money">{money(totals?.cgst ?? invoice?.cgst)}</td></tr>
            <tr><td className="label">SGST</td><td className="money">{money(totals?.sgst ?? invoice?.sgst)}</td></tr>
            <tr><td className="label">IGST</td><td className="money">{money(totals?.igst ?? invoice?.igst)}</td></tr>
            <tr className="grand-total"><td>Grand Total</td><td className="money">{rupees(grandTotal)}</td></tr>
          </tbody>
        </table>
      </section>

      <footer className="footer">
        <strong>Thank you for shopping with us.</strong>
        <div>Computer Generated Invoice</div>
        <div>Please retain this invoice for returns, exchanges, and warranty claims.</div>
      </footer>
    </main>
  );
}
