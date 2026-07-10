import { useNavigate } from 'react-router-dom';
import { useAuth, ROLES } from '../lib/auth';
import { Reports, Catalog, Staff } from '../lib/api';
import { useAsync } from '../lib/useAsync';
import { rupees, compactRupees, money, stockOnHand, methodLabel } from '../lib/format';
import { Page } from '../components/Shell';
import {
  Panel,
  Pill,
  Avatar,
  Loading,
  ErrorBox,
  Empty,
  EndpointBar,
  Button,
} from '../components/ui';

export default function DashboardPage() {
  const { user } = useAuth();
  if (user.role === ROLES.BM) return <BranchManager />;
  if (user.role === ROLES.SM) return <SalesManager />;
  return <SalesPerson />;
}

/* ------------------------------------------------------------------ cards */
function Stat({ label, value, sub, accent = 'amber' }) {
  const bar = {
    amber: 'bg-amber',
    ok: 'bg-ok',
    danger: 'bg-danger',
    violet: 'bg-violet',
    info: 'bg-info',
  }[accent];
  const text = {
    amber: 'text-amber',
    ok: 'text-ok',
    danger: 'text-danger',
    violet: 'text-violet',
    info: 'text-info',
  }[accent];
  return (
    <Panel className="relative overflow-hidden p-5">
      <span className={`absolute inset-y-0 left-0 w-[3px] opacity-70 ${bar}`} />
      <p className="text-[10px] font-semibold tracking-[0.11em] text-mute">{label}</p>
      <p className="mt-2 font-mono text-[28px] font-bold leading-none text-bone">{value}</p>
      {sub && <p className={`mt-2 text-[10.5px] ${text}`}>{sub}</p>}
    </Panel>
  );
}

/* -------------------------------------------------------- branch manager */
function BranchManager() {
  const dash = useAsync(() => Reports.bmDashboard(), []);
  const rev = useAsync(() => Reports.revenue(), []);
  const pay = useAsync(() => Reports.paymentsSummary(), []);
  const low = useAsync(() => Catalog.lowStock(), []);

  if (dash.loading && !dash.data) return <Page title="Branch Dashboard"><Loading /></Page>;

  const d = dash.data;

  return (
    <Page title="Branch Dashboard" subtitle="Main Branch · Live">
      {dash.error && <ErrorBox error={dash.error} onRetry={dash.reload} />}

      {d && (
        <>
          <div className="grid grid-cols-2 gap-5 lg:grid-cols-4">
            <Stat
              label="TODAY'S REVENUE"
              value={compactRupees(d.today_revenue)}
              sub={`${d.today_sales} bills issued`}
              accent="amber"
            />
            <Stat label="PRODUCTS" value={d.products} sub={`${d.customers} customers`} accent="ok" />
            <Stat
              label="LOW STOCK"
              value={d.low_stock}
              sub={d.low_stock ? 'needs reorder' : 'all healthy'}
              accent={d.low_stock ? 'danger' : 'ok'}
            />
            <Stat
              label="TEAM"
              value={`${d.sales_managers}/${d.sales_persons}`}
              sub="managers / sales persons"
              accent="violet"
            />
          </div>
          <EndpointBar className="mt-3" tags={[{ method: 'GET', path: '/dashboard/branch-manager' }]} />
        </>
      )}

      <div className="mt-6 grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="min-w-0 space-y-3">
          <RevenueByStaff data={rev.data} loading={rev.loading} error={rev.error} onRetry={rev.reload} />
          <EndpointBar tags={[{ method: 'GET', path: '/reports/revenue' }]} />
        </div>

        <div className="space-y-5">
          <div className="space-y-3">
            <PaymentSplit data={pay.data} loading={pay.loading} />
            <EndpointBar tags={[{ method: 'GET', path: '/payments/summary' }]} />
          </div>
          <div className="space-y-3">
            <LowStock data={low.data} loading={low.loading} />
            <EndpointBar tags={[{ method: 'GET', path: '/inventory/low-stock' }]} />
          </div>
        </div>
      </div>
    </Page>
  );
}

function RevenueByStaff({ data, loading, error, onRetry }) {
  if (error) return <ErrorBox error={error} onRetry={onRetry} />;
  if (loading && !data) return <Panel className="p-6"><Loading /></Panel>;

  const rows = (data ?? []).filter((r) => r.staff_id != null);
  if (!rows.length) {
    return (
      <Panel>
        <Empty icon="◪" title="No revenue yet" sub="Complete a sale to see it here." />
      </Panel>
    );
  }
  const max = Math.max(...rows.map((r) => r.revenue), 1);

  return (
    <Panel className="p-5">
      <div className="flex items-baseline justify-between">
        <span className="text-[10.5px] font-semibold tracking-[0.12em] text-mute">
          REVENUE BY SALES PERSON
        </span>
        <span className="font-mono text-[10px] text-mute">all time</span>
      </div>

      <div className="mt-6 space-y-5">
        {rows.map((r) => (
          <div key={r.staff_id}>
            <div className="flex items-baseline justify-between">
              <span className="font-mono text-[12px] text-dim">staff #{r.staff_id}</span>
              <div className="flex items-baseline gap-3">
                <span className="font-mono text-[11px] text-mute">{r.invoices} bills</span>
                <span className="font-mono text-[14px] font-semibold text-bone">
                  {rupees(r.revenue)}
                </span>
              </div>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-raised">
              <div
                className="h-full rounded-full bg-amber transition-all duration-500"
                style={{ width: `${Math.max((r.revenue / max) * 100, 2)}%` }}
              />
            </div>
          </div>
        ))}
      </div>
    </Panel>
  );
}

const PAY_COLORS = { cash: 'bg-amber', upi: 'bg-ok', card: 'bg-info', wallet: 'bg-violet' };

function PaymentSplit({ data, loading }) {
  if (loading && !data) return <Panel className="p-6"><Loading /></Panel>;
  const rows = data ?? [];
  const total = rows.reduce((s, r) => s + Number(r.total), 0);

  return (
    <Panel className="p-5">
      <span className="text-[10.5px] font-semibold tracking-[0.12em] text-mute">
        COLLECTION BY METHOD
      </span>

      {!rows.length ? (
        <p className="mt-6 text-center text-[12px] text-mute">No payments recorded yet.</p>
      ) : (
        <>
          <div className="mt-4 flex h-3 overflow-hidden rounded-full">
            {rows.map((r) => (
              <div
                key={r.method}
                className={PAY_COLORS[r.method] ?? 'bg-mute'}
                style={{ width: `${(Number(r.total) / total) * 100}%` }}
                title={r.method}
              />
            ))}
          </div>
          <div className="mt-4 space-y-2.5">
            {rows.map((r) => (
              <div key={r.method} className="flex items-center gap-3">
                <span className={`h-2 w-2 rounded-full ${PAY_COLORS[r.method] ?? 'bg-mute'}`} />
                <span className="flex-1 text-[12px] text-dim">{methodLabel(r.method)}</span>
                <span className="font-mono text-[11px] text-mute">
                  {Math.round((Number(r.total) / total) * 100)}%
                </span>
                <span className="w-24 text-right font-mono text-[12.5px] font-semibold text-bone">
                  {rupees(r.total)}
                </span>
              </div>
            ))}
          </div>
        </>
      )}
    </Panel>
  );
}

function LowStock({ data, loading }) {
  if (loading && !data) return <Panel className="p-6"><Loading /></Panel>;
  const rows = data ?? [];

  return (
    <Panel className="p-5">
      <div className="flex items-center gap-3">
        <span className="text-[10.5px] font-semibold tracking-[0.12em] text-mute">LOW STOCK</span>
        {rows.length > 0 && <Pill tone="danger">{rows.length} ALERTS</Pill>}
      </div>

      {!rows.length ? (
        <p className="mt-6 text-center text-[12px] text-ok">All products above reorder level.</p>
      ) : (
        <div className="mt-4 space-y-3">
          {rows.slice(0, 5).map((p) => (
            <div key={p.id} className="flex items-center gap-3">
              <span className="h-2 w-2 shrink-0 rounded-full bg-danger" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-[12.5px] font-medium text-bone">{p.name}</p>
                <p className="font-mono text-[10px] text-mute">{p.sku}</p>
              </div>
              <div className="text-right">
                <p className="font-mono text-[15px] font-bold text-danger">{stockOnHand(p)}</p>
                <p className="font-mono text-[9.5px] text-mute">
                  reorder {money(p.reorder_level).replace('.00', '')}
                </p>
              </div>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

/* --------------------------------------------------------- sales manager */
function SalesManager() {
  const dash = useAsync(() => Reports.smDashboard(), []);
  const team = useAsync(() => Staff.list({ limit: 50 }), []);

  if (dash.loading && !dash.data) return <Page title="Team Dashboard"><Loading /></Page>;
  const d = dash.data;

  return (
    <Page title="Team Dashboard" subtitle="Your Sales Persons">
      {dash.error && <ErrorBox error={dash.error} onRetry={dash.reload} />}

      {d && (
        <>
          <div className="grid grid-cols-2 gap-5 lg:grid-cols-4">
            <Stat
              label="TODAY'S REVENUE"
              value={compactRupees(d.today_revenue)}
              sub={`${d.today_invoices} invoices`}
              accent="amber"
            />
            <Stat
              label="THIS MONTH"
              value={compactRupees(d.monthly_revenue)}
              sub={`${d.monthly_invoices} invoices`}
              accent="ok"
            />
            <Stat
              label="TEAM"
              value={`${d.active_sales_persons}/${d.total_sales_persons}`}
              sub="active / total"
              accent="info"
            />
            <Stat label="RETURNS" value={d.returns} sub="team total" accent="danger" />
          </div>
          <EndpointBar className="mt-3" tags={[{ method: 'GET', path: '/dashboard/sales-manager' }]} />
        </>
      )}

      <div className="mt-6 space-y-3">
        <TeamTable rows={team.data} loading={team.loading} />
        <EndpointBar tags={[{ method: 'GET', path: '/staff' }]} />
      </div>
    </Page>
  );
}

function TeamTable({ rows, loading }) {
  if (loading && !rows) return <Panel className="p-6"><Loading /></Panel>;
  const list = rows ?? [];
  if (!list.length) {
    return <Panel><Empty icon="◎" title="No team members" sub="Create a Sales Person to begin." /></Panel>;
  }
  return (
    <Panel className="overflow-hidden">
      <div className="px-5 py-4 text-[10.5px] font-semibold tracking-[0.12em] text-mute">
        YOUR SALES PERSONS
      </div>
      <table className="w-full border-t border-hairsoft">
        <tbody>
          {list.map((s, i) => (
            <tr key={s.id} className={`border-t border-hairsoft ${i % 2 ? 'bg-raised/40' : ''}`}>
              <td className="px-5 py-3.5">
                <div className="flex items-center gap-3">
                  <Avatar name={s.full_name} size={32} tone="dim" />
                  <div>
                    <p className="text-[13px] font-medium text-bone">{s.full_name}</p>
                    <p className="font-mono text-[10.5px] text-mute">{s.employee_code}</p>
                  </div>
                </div>
              </td>
              <td className="px-5 py-3.5 text-right">
                <Pill tone={s.is_active ? 'ok' : 'mute'}>
                  {s.is_active ? 'ACTIVE' : 'INACTIVE'}
                </Pill>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

/* ---------------------------------------------------------- sales person */
function SalesPerson() {
  const nav = useNavigate();
  const dash = useAsync(() => Reports.spDashboard(), []);
  if (dash.loading && !dash.data) return <Page title="My Day"><Loading /></Page>;
  const d = dash.data;

  return (
    <Page title="My Day" subtitle="Your counter performance">
      {dash.error && <ErrorBox error={dash.error} onRetry={dash.reload} />}
      {d && (
        <>
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-3">
            <Stat label="TODAY'S BILLS" value={d.today_bills} accent="ok" />
            <Stat label="TODAY'S REVENUE" value={compactRupees(d.today_revenue)} accent="amber" />
            <Stat label="LIFETIME INVOICES" value={d.invoice_count} accent="info" />
          </div>
          <EndpointBar className="mt-3" tags={[{ method: 'GET', path: '/dashboard/sales-person' }]} />

          <Panel className="mt-6 p-8 text-center">
            <p className="text-[15px] font-medium text-bone">Ready for the next customer</p>
            <p className="mt-1 text-[12px] text-mute">Head to the counter to start a bill.</p>
            <Button className="mt-5 px-6 py-2.5" onClick={() => nav('/billing')}>
              Open Billing Counter
            </Button>
          </Panel>
        </>
      )}
    </Page>
  );
}
