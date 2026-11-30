import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { t } from '../i18n/de'
import { api } from '../lib/api'

export default function LoginPage() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const qc = useQueryClient()
  const navigate = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from
  // Only same-app paths: never navigate to another origin.
  const target = from && from.startsWith('/') && !from.startsWith('//') && !from.startsWith('/anmelden') ? from : '/'

  useEffect(() => { document.title = `${t.login.title} – ${t.appName}` }, [])

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      qc.setQueryData(['me'], await api.login(username, password))
      navigate(target, { replace: true })
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="card flex w-full max-w-sm flex-col gap-4">
        <h1 className="text-2xl font-bold text-accent">{t.appName}</h1>
        <label>
          <span className="label">{t.login.username}</span>
          <input className="input" autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false} value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
        </label>
        <label>
          <span className="label">{t.login.password}</span>
          <input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <p className="text-sm text-red-400" role="alert">{error}</p>}
        <button className="btn-primary" disabled={busy || !username || !password}>{t.login.submit}</button>
        <p className="text-xs text-muted">{t.login.hint}</p>
      </form>
    </div>
  )
}
