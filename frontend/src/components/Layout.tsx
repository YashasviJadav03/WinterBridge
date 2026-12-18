import { useEffect, useState, type ReactNode } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/amplify';

export function Layout({ title, children }: { title: string; children: ReactNode }) {
  const { role, email, logout } = useAuth();
  const navigate = useNavigate();
  const [online, setOnline] = useState(navigator.onLine);

  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener('online', on);
    window.addEventListener('offline', off);
    return () => {
      window.removeEventListener('online', on);
      window.removeEventListener('offline', off);
    };
  }, []);

  const navItems =
    role === 'coordinator'
      ? [
          { to: '/overview', label: 'Overview' },
          { to: '/dispatch', label: 'Dispatch' },
          { to: '/network', label: 'Network' },
          { to: '/events', label: 'Events' },
        ]
      : role === 'viewer'
        ? [
            { to: '/overview', label: 'Overview' },
            { to: '/dispatch', label: 'Dispatch' },
            { to: '/events', label: 'Events' },
          ]
        : [
            { to: '/volunteer', label: 'Volunteer' },
            { to: '/overview', label: 'Overview' },
          ];

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-[#F5F7FA]">
      <aside className="bg-[#14283E] text-white md:w-56 flex-shrink-0">
        <div className="p-4 border-b border-white/10">
          <div className="text-lg font-semibold tracking-tight">WinterBridge</div>
          <div className="text-xs text-slate-300 mt-1">
            {role ? `${role.toUpperCase()} · ${email ?? ''}` : 'Relief Command'}
          </div>
        </div>
        <nav aria-label="Main navigation" className="flex md:flex-col p-2 gap-1 overflow-x-auto">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                `px-3 py-2.5 rounded text-sm font-medium min-h-[44px] flex items-center ${
                  isActive ? 'bg-[#245D9C] text-white' : 'text-slate-200 hover:bg-white/10'
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="p-3 border-t border-white/10 hidden md:block">
          <button
            type="button"
            onClick={async () => {
              await logout();
              navigate('/login');
            }}
            className="w-full px-3 py-2 rounded text-sm bg-white/10 hover:bg-white/20 text-left min-h-[44px]"
          >
            Sign out
          </button>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="bg-white border-b border-slate-200 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-xl md:text-2xl font-semibold text-[#182B3A]">{title}</h1>
          <div className="flex items-center gap-3">
            <span
              className="text-xs font-medium px-2.5 py-1 rounded bg-slate-100 text-[#182B3A] border border-slate-300"
              aria-label="Synthetic demo data indicator"
            >
              Synthetic demo data
            </span>
            <button
              type="button"
              onClick={async () => {
                await logout();
                navigate('/login');
              }}
              className="md:hidden text-xs px-3 py-2 rounded border border-slate-300 min-h-[44px]"
            >
              Sign out
            </button>
          </div>
        </header>

        {!online && (
          <div
            role="alert"
            className="bg-[#FEE4E2] text-[#B42318] px-4 py-2 text-sm font-medium border-b border-red-200"
          >
            Offline: network connection lost. Changes will not sync until reconnected.
          </div>
        )}

        <main className="p-4 md:p-6 flex-1 max-w-7xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
