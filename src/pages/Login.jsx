import { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { useAuth, homeFor } from '../lib/auth';
import { Button, Input, Field, ErrorBox, Loading } from '../components/ui';

const DEMO = [
  { code: 'BM001', pw: 'bm123', label: 'Branch Manager', tone: 'text-amber' },
  { code: 'SM001', pw: 'sm123', label: 'Sales Manager', tone: 'text-info' },
  { code: 'SP001', pw: 'sp123', label: 'Sales Person', tone: 'text-ok' },
];

export default function Login() {
  const { user, booting, bootMessage, login } = useAuth();
  const nav = useNavigate();
  const [code, setCode] = useState('');
  const [pw, setPw] = useState('');
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);

  if (booting) return <Loading label={bootMessage} />;
  if (user) return <Navigate to={homeFor(user.role)} replace />;

  async function submit(e) {
    e.preventDefault();
    setErr(null);
    setBusy(true);
    try {
      const me = await login(code.trim(), pw);
      nav(homeFor(me.role), { replace: true });
    } catch (e2) {
      setErr(e2);
    } finally {
      setBusy(false);
    }
  }

  function fill(d) {
    setCode(d.code);
    setPw(d.pw);
    setErr(null);
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-ground px-4">
      <div className="w-full max-w-[880px] overflow-hidden rounded-panel border border-hair bg-surface md:grid md:grid-cols-[1.1fr_1fr]">
        {/* left: brand */}
        <div className="relative hidden flex-col justify-between border-r border-hair bg-[#171410] p-10 md:flex">
          <div>
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-amber text-lg font-bold text-[#1A1206]">
              P
            </div>
            <h1 className="mt-8 text-[26px] font-semibold leading-tight text-bone">
              Point of Sale
            </h1>
            <p className="mt-2 max-w-xs text-[13px] leading-relaxed text-mute">
              Scan, bill, and settle at the counter. Returns generate reversal
              invoices — the original is never touched.
            </p>
          </div>

          <div>
            <p className="text-[10px] font-semibold tracking-[0.12em] text-mute">
              DEMO ACCOUNTS
            </p>
            <div className="mt-3 space-y-2">
              {DEMO.map((d) => (
                <button
                  key={d.code}
                  type="button"
                  onClick={() => fill(d)}
                  className="flex w-full items-center justify-between rounded-ctl border border-hair bg-raised px-3 py-2 text-left transition hover:border-amber/40"
                >
                  <span className={`font-mono text-[12px] ${d.tone}`}>{d.code}</span>
                  <span className="text-[11px] text-mute">{d.label}</span>
                </button>
              ))}
            </div>
            <p className="mt-3 font-mono text-[10px] text-mute/70">
              click to autofill · seeded by scripts/seed.py
            </p>
          </div>
        </div>

        {/* right: form */}
        <div className="p-8 md:p-10">
          <h2 className="text-[19px] font-semibold text-bone">Sign in</h2>
          <p className="mt-1 text-[12px] text-mute">Use your employee code.</p>

          <form onSubmit={submit} className="mt-7 space-y-4">
            <Field label="EMPLOYEE CODE">
              <Input
                mono
                autoFocus
                autoComplete="username"
                placeholder="BM001"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                required
              />
            </Field>
            <Field label="PASSWORD">
              <Input
                type="password"
                autoComplete="current-password"
                placeholder="••••••"
                value={pw}
                onChange={(e) => setPw(e.target.value)}
                required
              />
            </Field>

            {err && <ErrorBox error={err} />}

            <Button type="submit" loading={busy} className="w-full py-3">
              {busy ? 'Signing in…' : 'Sign in'}
            </Button>
          </form>

          <p className="mt-6 text-center font-mono text-[10px] text-mute/70">
            POST /api/v1/auth/login
          </p>
        </div>
      </div>
    </div>
  );
}
