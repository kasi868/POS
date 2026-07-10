import { useState } from 'react';
import { Catalog } from '../lib/api';
import { useAuth, ROLES } from '../lib/auth';
import { useAsync, useDebounced } from '../lib/useAsync';
import { money, rupees, stockOnHand } from '../lib/format';
import { Page } from '../components/Shell';
import {
  Panel,
  Input,
  Pill,
  Loading,
  ErrorBox,
  Empty,
  EndpointBar,
} from '../components/ui';

export default function ProductsPage() {
  const { user } = useAuth();
  const [q, setQ] = useState('');
  const dq = useDebounced(q, 300);

  const list = useAsync(() => Catalog.products({ q: dq || undefined, limit: 100 }), [dq]);
  const low = useAsync(() => (user.role !== ROLES.SP ? Catalog.lowStock() : Promise.resolve([])), []);

  const lowIds = new Set((low.data ?? []).map((p) => p.id));

  return (
    <Page title="Products" subtitle="Catalog & inventory">
      <div className="mb-4 flex items-center gap-3">
        <Input
          className="max-w-sm"
          placeholder="Search by name or SKU…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        {list.loading && <span className="text-[11px] text-mute">searching…</span>}
      </div>

      {list.error ? (
        <ErrorBox error={list.error} onRetry={list.reload} />
      ) : list.loading && !list.data ? (
        <Loading label="Loading products…" />
      ) : !(list.data ?? []).length ? (
        <Panel>
          <Empty icon="◫" title="No products" sub={q ? `Nothing matches "${q}".` : 'Catalog is empty.'} />
        </Panel>
      ) : (
        <div className="space-y-3">
          <Panel className="overflow-hidden">
            <table className="w-full">
              <thead>
                <tr className="text-[9.5px] font-semibold tracking-wider text-mute">
                  <th className="px-5 py-3.5 text-left">PRODUCT</th>
                  <th className="py-3.5 text-left">BARCODE</th>
                  <th className="py-3.5 text-right">MRP</th>
                  <th className="py-3.5 text-right">SELL</th>
                  <th className="py-3.5 text-right">GST</th>
                  <th className="py-3.5 text-right">STOCK</th>
                  <th className="px-5 py-3.5 text-right">STATUS</th>
                </tr>
              </thead>
              <tbody>
                {list.data.map((p, i) => {
                  const soh = stockOnHand(p);
                  const isLow = lowIds.has(p.id) || soh <= Number(p.reorder_level);
                  const out = soh <= 0;
                  return (
                    <tr
                      key={p.id}
                      className={`border-t border-hairsoft ${i % 2 ? 'bg-raised/40' : ''}`}
                    >
                      <td className="px-5 py-3.5">
                        <p className="text-[13.5px] font-medium text-bone">{p.name}</p>
                        <p className="font-mono text-[10.5px] text-mute">{p.sku}</p>
                      </td>
                      <td className="py-3.5 font-mono text-[11.5px] text-mute">
                        {p.barcode || '—'}
                      </td>
                      <td className="py-3.5 text-right font-mono text-[12.5px] text-mute">
                        {money(p.mrp)}
                      </td>
                      <td className="py-3.5 text-right font-mono text-[13px] font-semibold text-bone">
                        {rupees(p.sell_price)}
                      </td>
                      <td className="py-3.5 text-right font-mono text-[12px] text-mute">
                        {Number(p.gst_rate)}%
                      </td>
                      <td
                        className={`py-3.5 text-right font-mono text-[14px] font-semibold ${
                          out ? 'text-danger' : isLow ? 'text-amber' : 'text-dim'
                        }`}
                      >
                        {soh}
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        {!p.is_active ? (
                          <Pill tone="mute">INACTIVE</Pill>
                        ) : out ? (
                          <Pill tone="danger">OUT OF STOCK</Pill>
                        ) : isLow ? (
                          <Pill tone="amber">LOW</Pill>
                        ) : (
                          <Pill tone="ok">IN STOCK</Pill>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Panel>
          <EndpointBar
            tags={[
              { method: 'GET', path: '/products' },
              { method: 'GET', path: '/inventory/low-stock' },
            ]}
          />
        </div>
      )}
    </Page>
  );
}
