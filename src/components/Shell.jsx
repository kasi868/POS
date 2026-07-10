import { NavLink, useNavigate } from 'react-router-dom';
import { useEffect, useRef, useState } from 'react';
import { useAuth, ROLES, ROLE_LABEL } from '../lib/auth';
import { Avatar } from './ui';

const NAV = [
  { to: '/billing', label: 'Billing', glyph: '▤', roles: [ROLES.SP] },
  { to: '/returns', label: 'Returns', glyph: '↺', roles: [ROLES.BM, ROLES.SM, ROLES.SP] },
  { to: '/products', label: 'Products', glyph: '◫', roles: [ROLES.BM, ROLES.SM, ROLES.SP] },
  { to: '/staff', label: 'Staff', glyph: '◎', roles: [ROLES.BM, ROLES.SM] },
  { to: '/invoices', label: 'Invoices', glyph: '⎘', roles: [ROLES.BM, ROLES.SM, ROLES.SP] },
  { to: '/dashboard', label: 'Reports', glyph: '◪', roles: [ROLES.BM, ROLES.SM, ROLES.SP] },
];

function Sidebar() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const profileRef = useRef(null);
  const [profileOpen, setProfileOpen] = useState(false);
  const items = NAV.filter((n) => n.roles.includes(user?.role));

  useEffect(() => {
    if (!profileOpen) return undefined;

    function onMouseDown(e) {
      if (!profileRef.current?.contains(e.target)) setProfileOpen(false);
    }

    function onKeyDown(e) {
      if (e.key === 'Escape') setProfileOpen(false);
    }

    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [profileOpen]);

  function signOut() {
    setProfileOpen(false);
    logout();
    nav('/login', { replace: true });
  }

  return (
    <aside className="fixed inset-y-0 left-0 z-20 flex w-[84px] flex-col items-center border-r border-hair bg-surface">
      <div className="mt-6 flex h-8 w-8 items-center justify-center rounded-lg bg-amber font-bold text-[#1A1206]">
        P
      </div>

      <nav className="mt-8 flex flex-1 flex-col gap-2">
        {items.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            onClick={() => setProfileOpen(false)}
            className={({ isActive }) =>
              `relative flex h-[52px] w-14 flex-col items-center justify-center rounded-[11px] transition ${
                isActive ? 'bg-raised text-amber' : 'text-mute hover:text-dim'
              }`
            }
          >
            {({ isActive }) => (
              <>
                {isActive && (
                  <span className="absolute -left-[14px] top-1/2 h-8 w-[3px] -translate-y-1/2 rounded bg-amber" />
                )}
                <span className="text-[19px] leading-none">{n.glyph}</span>
                <span className="mt-1 text-[7.4px] font-semibold tracking-wide">
                  {n.label.toUpperCase()}
                </span>
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <div ref={profileRef} className="relative mb-6">
        <button
          onClick={() => setProfileOpen((v) => !v)}
          title="Profile"
          aria-label="Open profile menu"
          aria-expanded={profileOpen}
          aria-haspopup="menu"
          className={`rounded-full transition hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber/60 ${
            profileOpen ? 'ring-2 ring-amber/50' : ''
          }`}
        >
          <Avatar name={user?.full_name || 'User'} size={32} />
        </button>

        <div
          role="menu"
          className={`absolute bottom-full left-0 z-50 mb-3 max-h-[calc(100vh-96px)] w-56 overflow-y-auto rounded-2xl border border-hair bg-surface p-4 shadow-2xl transition-all duration-200 ${
            profileOpen
              ? 'pointer-events-auto translate-y-0 scale-100 opacity-100'
              : 'pointer-events-none translate-y-2 scale-95 opacity-0'
          }`}
        >
          <div className="flex flex-col items-center text-center">
            <Avatar name={user?.full_name || 'User'} size={48} />
            <p className="mt-3 max-w-full truncate text-[14px] font-semibold text-bone">
              {user?.full_name || 'User'}
            </p>
            <p className="mt-1 text-[11px] text-mute">
              {ROLE_LABEL[user?.role] ?? 'POS User'}
            </p>

            <p className="mt-4 text-[9.5px] font-semibold uppercase tracking-[0.12em] text-mute">
              Employee ID
            </p>
            <span className="mt-1 rounded-md border border-amber/30 bg-amber/10 px-2.5 py-1 font-mono text-[11px] font-semibold text-amber">
              {user?.employee_code || '—'}
            </span>
          </div>

          <div className="mt-4 border-t border-hair pt-3">
            <button
              role="menuitem"
              onClick={signOut}
              className="flex h-[42px] w-full items-center justify-center rounded-xl bg-red-600 px-3 text-[13px] font-semibold text-white transition hover:bg-red-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-400"
            >
              Sign Out
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
}

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 15_000);
    return () => clearInterval(t);
  }, []);
  return (
    <>
      <div className="rounded-md border border-hair bg-raised px-3 py-1.5">
        <span className="font-mono text-[11px] text-dim">
          {now.toLocaleDateString('en-IN', {
            day: '2-digit',
            month: 'short',
            year: 'numeric',
          })}
        </span>
      </div>
      <span className="font-mono text-[13px] font-semibold text-amber">
        {now.toLocaleTimeString('en-IN', {
          hour: '2-digit',
          minute: '2-digit',
          hour12: false,
        })}
      </span>
    </>
  );
}

export function Topbar({ title, subtitle, chip }) {
  const { user } = useAuth();
  return (
    <header className="sticky top-0 z-10 flex h-[66px] items-center gap-6 border-b border-hair bg-surface px-8">
      <div className="min-w-0">
        <h1 className="truncate text-[17px] font-semibold text-bone">{title}</h1>
        {subtitle && <p className="truncate text-[11.5px] text-mute">{subtitle}</p>}
      </div>

      {chip && (
        <div className="hidden shrink-0 rounded-md border border-hair bg-raised px-3 py-1.5 lg:block">
          <span className="font-mono text-[11.5px] text-dim">{chip}</span>
        </div>
      )}

      <div className="ml-auto flex items-center gap-4">
        <div className="hidden text-right sm:block">
          <p className="text-[10.5px] tracking-wide text-mute">
            {ROLE_LABEL[user?.role] ?? ''}
          </p>
          <p className="text-[12.5px] font-medium text-bone">
            {user?.full_name} · {user?.employee_code}
          </p>
        </div>
        <Avatar name={user?.full_name || 'User'} size={32} />
        <div className="hidden items-center gap-4 md:flex">
          <Clock />
        </div>
      </div>
    </header>
  );
}

export function Shell({ children }) {
  return (
    <div className="min-h-screen bg-ground text-bone">
      <Sidebar />
      <div className="pl-[84px]">{children}</div>
    </div>
  );
}

export function Page({ title, subtitle, chip, children }) {
  return (
    <>
      <Topbar title={title} subtitle={subtitle} chip={chip} />
      <main className="px-8 py-6">{children}</main>
    </>
  );
}
