import { useQuery } from '@tanstack/react-query'
import { Navigate, NavLink, Outlet } from 'react-router'
import ActiveJobs from './components/ActiveJobs'
import { t } from './i18n/de'
import { api, ApiError } from './lib/api'

const NAV = [
  { to: '/', label: t.nav.create, icon: '✦' },
  { to: '/werkzeuge', label: t.nav.tools, icon: '⚒' },
  { to: '/galerie', label: t.nav.gallery, icon: '▦' },
  { to: '/info', label: t.nav.info, icon: 'ⓘ' },
  { to: '/einstellungen', label: t.nav.settings, icon: '⚙' },
]

export function useMe() {
  return useQuery({ queryKey: ['me'], queryFn: api.me, staleTime: 5 * 60_000 })
}

export default function App() {
  const me = useMe()
  if (me.isPending) return <div className="p-8 text-muted">…</div>
  if (me.error instanceof ApiError && me.error.status === 401) return <Navigate to="/anmelden" replace />
  if (me.isError) return <div className="p-8 text-red-400">{me.error.message}</div>

  return (
    <div className="mx-auto flex min-h-screen max-w-7xl flex-col md:flex-row">
      <nav className="sticky top-0 z-20 hidden h-screen w-48 shrink-0 flex-col gap-1 border-r border-line p-4 md:flex">
        <div className="mb-4 text-xl font-bold text-accent">{t.appName}</div>
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            end={n.to === '/'}
            className={({ isActive }) =>
              `rounded-lg px-3 py-2 text-sm ${isActive ? 'bg-panel text-accent' : 'text-muted hover:text-white'}`
            }
          >
            <span className="mr-2">{n.icon}</span>
            {n.label}
          </NavLink>
        ))}
        <div className="mt-auto text-xs text-muted">{me.data.username}</div>
      </nav>

      <main className="flex-1 px-4 pt-4 pb-28 md:px-8 md:pb-8">
        <Outlet />
      </main>

      <aside className="hidden w-80 shrink-0 border-l border-line p-4 lg:block">
        <div className="sticky top-4">
          <ActiveJobs />
        </div>
      </aside>

      <div className="fixed inset-x-0 bottom-0 z-30 lg:hidden">
        <ActiveJobs compact />
        <nav className="grid grid-cols-5 border-t border-line bg-bg/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === '/'}
              className={({ isActive }) =>
                `flex flex-col items-center py-2 text-[11px] ${isActive ? 'text-accent' : 'text-muted'}`
              }
            >
              <span className="text-lg leading-none">{n.icon}</span>
              {n.label}
            </NavLink>
          ))}
        </nav>
      </div>
    </div>
  )
}
