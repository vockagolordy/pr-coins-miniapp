import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { EventFooter } from './EventFooter'
import styles from './App.module.css'

import { menus, roles, sections, type Role } from './navigation'
import { RegistrationApp } from './RegistrationApp'
const local =
  import.meta.env.DEV &&
  import.meta.env.MODE === 'local-test' &&
  ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)

function readRole(data: unknown): Role {
  if (
    data &&
    typeof data === 'object' &&
    'role' in data &&
    typeof data.role === 'string' &&
    Object.hasOwn(roles, data.role)
  )
    return data.role as Role
  throw new Error('Не удалось прочитать профиль API.')
}

function App() {
  const [role, setRole] = useState<Role | null>(null)
  const [status, setStatus] = useState('Проверяем подключение…')
  const [ready, setReady] = useState(false)
  const [error, setError] = useState('')
  const [switchError, setSwitchError] = useState('')
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [hash, setHash] = useState(location.hash.slice(1))
  const menu = role ? menus[role] : []
  const active = menu.find((key) => key === hash) ?? menu[0]

  useEffect(() => {
    const onChange = () => setHash(location.hash.slice(1))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])

  useEffect(() => {
    if (busy) return
    const controller = new AbortController()
    let timer: number
    async function check() {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(5000)])
      try {
        const response = await fetch('/health/ready', { signal, cache: 'no-store' })
        if (response.status === 503) throw new Error('Сервис не готов')
        if (!response.ok || (await response.json()).status !== 'ready') throw new Error()
        let current: Role | null = null
        let sessionError = ''
        if (local) {
          const me = await fetch('/api/v1/local/me', { signal, cache: 'no-store' })
          if (me.ok) current = readRole(await me.json())
          else if (me.status === 404 || me.status === 403)
            sessionError = 'Тестовые сессии недоступны. Проверьте настройки API.'
          else if (me.status !== 401) throw new Error()
        }
        if (controller.signal.aborted) return
        setReady(true)
        setStatus('API и база данных доступны')
        setRole(current)
        setError(sessionError)
      } catch (reason) {
        if (controller.signal.aborted) return
        setReady(false)
        setRole(null)
        setError('')
        setStatus(
          reason instanceof Error && reason.message === 'Сервис не готов'
            ? reason.message
            : 'Нет связи с API',
        )
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(check, 5000)
      }
    }
    void check()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [attempt, busy])

  async function selectRole(next: Role) {
    setBusy(true)
    setSwitchError('')
    setError('')
    try {
      const response = await fetch('/api/v1/local/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Local-Demo': '1' },
        body: JSON.stringify({ role: next }),
        signal: AbortSignal.timeout(5000),
      })
      if (!response.ok || readRole(await response.json()) !== next) throw new Error()
      location.hash = menus[next][0]
    } catch {
      setSwitchError('Не удалось открыть профиль. Повторите попытку.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <span className={styles.logo} aria-hidden="true" />
        Пиар-коины
      </header>
      <main>
        <div className={styles.connection} role="status">
          <i data-ready={ready} />
          {status}
        </div>
        {!ready && (
          <button type="button" onClick={() => setAttempt((n) => n + 1)}>
            Проверить связь
          </button>
        )}
        {local && (
          <label className={styles.picker}>
            Тестовый профиль
            <select
              value={role ?? ''}
              disabled={busy || !ready}
              onChange={(e) => void selectRole(e.target.value as Role)}
            >
              <option value="" disabled>
                Выберите роль
              </option>
              {Object.entries(roles).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        )}
        {(error || switchError) && <p role="alert">{error || switchError}</p>}
        {active && (
          <section className={styles.content}>
            <h1>{sections[active][0]}</h1>
            <p>{sections[active][1]}</p>
          </section>
        )}
      </main>
      <EventFooter />
      {active && (
        <nav aria-label="Разделы">
          {menu.map((key) => (
            <a key={key} href={'#' + key} aria-current={key === active ? 'page' : undefined}>
              {sections[key][0]}
            </a>
          ))}
        </nav>
      )}
    </div>
  )
}
const root = document.getElementById('root')
if (!root) throw new Error('Missing app root')
createRoot(root).render(
  local &&
    !new URLSearchParams(location.search).has('telegram') &&
    !new URLSearchParams(location.search).has('team') &&
    !new URLSearchParams(location.search).has('qr') ? (
    <App />
  ) : (
    <RegistrationApp />
  ),
)
