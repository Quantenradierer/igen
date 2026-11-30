import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import Icon from '../components/Icon'
import { t } from '../i18n/de'
import { api } from '../lib/api'

/** MJ /info embed → rows of [label, value]. */
function parseInfo(text: string): [string, string][] {
  return text
    .split('\n')
    .map((line) => line.match(/^\*\*(.+?)\*\*:\s*(.*)$/))
    .filter((m): m is RegExpMatchArray => Boolean(m))
    .map((m) => [m[1], m[2].replace(/<t:(\d+)>/g, (_, s) => new Date(Number(s) * 1000).toLocaleDateString('de-DE'))])
}

export default function InfoPage() {
  const qc = useQueryClient()
  const info = useQuery({
    queryKey: ['info'],
    queryFn: api.info,
    refetchInterval: (q) => (q.state.data?.refreshing || q.state.data?.personalize_refreshing ? 2000 : false),
  })
  const refresh = useMutation({
    mutationFn: api.refreshInfo,
    onSuccess: (data) => { qc.setQueryData(['info'], data); qc.invalidateQueries({ queryKey: ['jobs'] }) },
  })
  const personalize = useMutation({
    mutationFn: api.refreshPersonalize,
    onSuccess: (data) => { qc.setQueryData(['info'], data); qc.invalidateQueries({ queryKey: ['jobs'] }) },
  })
  const data = info.data
  const personalizeBusy = personalize.isPending || data?.personalize_refreshing
  const busy = refresh.isPending || data?.refreshing

  return (
    <div className="mx-auto flex max-w-xl flex-col gap-4">
      <Link to="/einstellungen" className="btn btn-sm self-start"><Icon name="back" className="h-4 w-4" /> {t.nav.settings}</Link>
      <div className="card">
        <div className="mb-3 flex items-center justify-between">
          <h1 className="text-lg font-semibold">{t.info.title}</h1>
          <button className="btn" disabled={busy} onClick={() => refresh.mutate()}>
            {busy ? t.info.refreshing : t.info.refresh}
          </button>
        </div>
        {data?.text ? (
          <>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
              {parseInfo(data.text).map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-muted">{k}</dt>
                  <dd className={k.startsWith('Fast Time') ? 'font-semibold text-accent' : ''}>{v}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-3 text-xs text-muted">
              {t.info.fetched}: {new Date(data.fetched_at!).toLocaleString('de-DE')}
            </p>
          </>
        ) : (
          <p className="text-sm text-muted">{info.isPending ? t.common.loading : t.info.never}</p>
        )}
        {refresh.error && <p className="mt-2 text-sm text-red-400">{refresh.error.message}</p>}
      </div>
      <div className="card">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="font-semibold">{t.info.personalize}</h2>
          <button className="btn" disabled={personalizeBusy} onClick={() => personalize.mutate()}>
            {personalizeBusy ? t.info.refreshing : t.info.personalizeLoad}
          </button>
        </div>
        {data?.personalize_text ? (
          <>
            <p className="text-sm whitespace-pre-wrap">{data.personalize_text}</p>
            <p className="mt-2 text-xs text-muted">
              {t.info.fetched}: {new Date(data.personalize_fetched_at!).toLocaleString('de-DE')} · {t.info.personalizeHint}
            </p>
          </>
        ) : (
          <p className="text-sm text-muted">{t.info.never}</p>
        )}
        {personalize.error && <p className="mt-2 text-sm text-red-400">{personalize.error.message}</p>}
      </div>
      {info.isError && (
        <div className="flex items-center gap-3">
          <p className="text-sm text-red-400" role="alert">{info.error.message}</p>
          <button className="btn btn-sm" onClick={() => info.refetch()}>{t.common.retry}</button>
        </div>
      )}
      {data && <p className="text-sm text-muted">igen: {t.info.queue(data.active_jobs, data.queued_jobs)}</p>}
    </div>
  )
}
