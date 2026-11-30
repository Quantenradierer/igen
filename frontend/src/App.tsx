import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Navigate, NavLink, Outlet, ScrollRestoration, useLocation } from 'react-router'
import { useRegisterSW } from 'virtual:pwa-register/react'
import ActiveJobs from './components/ActiveJobs'
import Icon, { type IconName } from './components/Icon'
import { t } from './i18n/de'
import { api, ApiError } from './lib/api'

const NAV: { to: string; label: string; icon: IconName; also?: string[] }[] = [
  { to: '/', label: t.nav.create, icon: 'create', also: ['/profi'] },
  { to: '/werkzeuge', label: t.nav.tools, icon: 'tools' },
  { to: '/galerie', label: t.nav.gallery, icon: 'gallery', also: ['/papierkorb', '/bild/'] },
  { to: '/einstellungen', label: t.nav.settings, icon: 'account', also: ['/info'] },
]

export function useMe() {
  return useQuery({ queryKey: ['me'], queryFn: api.me, staleTime: 5 * 60_000 })
}

function useOnline() {
  const [online, setOnline] = useState(navigator.onLine)
  useEffect(() => {
    const update = () => setOnline(navigator.onLine)
    window.addEventListener('online', update)
    window.addEventListener('offline', update)
    return () => {
      window.removeEventListener('online', update)
      window.removeEventListener('offline', update)
    }
  }, [])
  return online
}

/** Keeps --footer-h in sync with the fixed mobile footer (job tray + nav) so sticky bars sit above it. */
function useFooterHeight(mounted: boolean) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(() =>
      document.documentElement.style.setProperty('--footer-h', `${el.getBoundingClientRect().height}px`),
    )
    observer.observe(el)
    return () => {
      observer.disconnect()
      document.documentElement.style.removeProperty('--footer-h')
    }
  }, [mounted])
  return ref
}

function Banners() {
  const online = useOnline()
  const { needRefresh: [needRefresh], updateServiceWorker } = useRegisterSW()
  if (online && !needRefresh) return null
  return (
    <div className="sticky top-0 z-40 flex flex-col pt-[env(safe-area-inset-top)]" role="status">
      {!online && <div className="bg-amber-500/90 px-4 py-2 text-sm text-black">{t.common.offline}</div>}
      {needRefresh && (
        <div className="flex items-center justify-between gap-3 bg-accent px-4 py-2 text-sm text-black">
          {t.common.update}
          <button className="rounded-md bg-black/80 px-3 py-1.5 font-semibold text-white" onClick={() => updateServiceWorker(true)}>
            {t.common.reload}
          </button>
        </div>
      )}
    </div>
  )
}

/** Browser/PWA task-switcher title per route. */
const TITLES: [string, string][] = [
  ['/profi', t.nav.pro], ['/werkzeuge', t.nav.tools], ['/galerie', t.nav.gallery], ['/papierkorb', t.nav.trash],
  ['/bild/', t.nav.image], ['/info', t.nav.info], ['/einstellungen', t.nav.settings],
]

function useDocumentTitle() {
  const { pathname } = useLocation()
  useEffect(() => {
    const label = TITLES.find(([p]) => pathname.startsWith(p))?.[1] ?? t.nav.create
    document.title = `${label} – ${t.appName}`
  }, [pathname])
}

const isActive = (n: (typeof NAV)[number], path: string) =>
  (n.to === '/' ? path === '/' : path.startsWith(n.to)) || Boolean(n.also?.some((p) => path.startsWith(p)))

function NavItem({ n, mobile }: { n: (typeof NAV)[number]; mobile: boolean }) {
  const { pathname } = useLocation()
  return (
    <NavLink
      to={n.to}
      end={n.to === '/'}
      className={({ isActive: exact }) => {
        const active = exact || isActive(n, pathname)
        return mobile
          ? `flex min-h-14 flex-col items-center justify-center gap-0.5 text-xs ${active ? 'text-accent' : 'text-muted'}`
          : `flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${active ? 'bg-panel text-accent' : 'text-muted hover:text-white'}`
      }}
    >
      <Icon name={n.icon} className={mobile ? 'h-6 w-6' : 'h-5 w-5'} />
      {n.label}
    </NavLink>
  )
}

export default function App() {
  const me = useMe()
  const footer = useFooterHeight(me.isSuccess)
  const location = useLocation()
  useDocumentTitle()
  if (me.isPending) return <div className="p-8 text-muted" aria-busy="true">{t.common.loading}</div>
  if (me.error instanceof ApiError && me.error.status === 401) {
    // Come back here after logging in (e.g. a shared /bild/… link or a reopened PWA tab).
    return <Navigate to="/anmelden" replace state={{ from: location.pathname + location.search }} />
  }
  if (me.isError) {
    return (
      <div className="flex flex-col items-start gap-3 p-8">
        <p className="text-red-400">{me.error.message}</p>
        <button className="btn" onClick={() => me.refetch()}>{t.common.retry}</button>
      </div>
    )
  }

  return (
    <>
      <ScrollRestoration />
      <Banners />
      <div className="mx-auto flex min-h-screen max-w-7xl flex-col md:flex-row">
        <nav aria-label={t.nav.main} className="sticky top-0 z-20 hidden h-screen w-48 shrink-0 flex-col gap-1 border-r border-line p-4 md:flex">
          <div className="mb-4 text-xl font-bold text-accent">{t.appName}</div>
          {NAV.map((n) => <NavItem key={n.to} n={n} mobile={false} />)}
          <div className="mt-auto text-xs text-muted">{me.data.username}</div>
        </nav>

        <main className="flex-1 px-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[calc(var(--footer-h,0px)+1.5rem)] md:px-8 lg:pb-8">
          <Outlet />
        </main>

        <aside className="hidden w-80 shrink-0 border-l border-line p-4 lg:block">
          <div className="sticky top-4">
            <ActiveJobs />
          </div>
        </aside>

        <div ref={footer} className="fixed inset-x-0 bottom-0 z-30 lg:hidden">
          <ActiveJobs compact />
          <nav aria-label={t.nav.main} className="grid grid-cols-4 border-t border-line bg-bg/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden">
            {NAV.map((n) => <NavItem key={n.to} n={n} mobile />)}
          </nav>
        </div>
      </div>
    </>
  )
}
