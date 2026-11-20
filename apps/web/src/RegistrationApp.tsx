import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { menus, roles, sections } from './navigation'
import { api, ApiError, launchData, post, qrEntry, session } from './session'
import styles from './App.module.css'
import { Program } from './Program'

type Session = Awaited<ReturnType<typeof session>>
const bot = import.meta.env.VITE_BOT_USERNAME
const botLink = typeof bot === 'string' && /^[a-zA-Z0-9_]+$/.test(bot) ? 'https://t.me/' + bot : null
const draftKey = (id: number) => 'prcoins.registration.' + id

export function RegistrationApp() {
  const [current, setCurrent] = useState<Session | null>(null)
  const [phase, setPhase] = useState<'loading' | 'guest' | 'ready' | 'error'>('loading')
  const [error, setError] = useState('')
  const [attempt, retry] = useState(0)
  const [name, setName] = useState('')
  const [saving, setSaving] = useState(false)
  const [rescan, setRescan] = useState(false)
  const [hash, setHash] = useState(location.hash.slice(1))
  const [points, setPoints] = useState<number | null>(null)
  const [balanceError, setBalanceError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const reauthenticate = useCallback(() => retry(n => n + 1), [])
  const profile = current?.profile
  const staff = profile?.role === 'admin' || profile?.role === 'organizer'
  const menu = profile?.registered_at ? menus[profile.role] : []
  const active = menu.find(key => key === hash) ?? menu[0]
  const denied = Boolean(hash && !hash.includes('=') && !menu.some(key => key === hash))
  const qrPoint = qrEntry && !rescan && profile?.role === 'participant' && !hash

  useEffect(() => {
    const change = () => {
      if (/(?:^#|&)(tgWebAppData|demoData)=/.test(location.hash)) location.reload()
      else setHash(location.hash.slice(1))
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])

  useEffect(() => {
    let cancelled = false
    let timer: number
    setPhase('loading')
    setError('')
    async function load() {
      try {
        const health = await fetch('/health/ready', { cache: 'no-store', signal: AbortSignal.timeout(6000) })
        if (!health.ok || (await health.json()).status !== 'ready') throw new Error('Сервис пока недоступен.')
        const isLaunch = /(?:^#|&)(tgWebAppData|demoData)=/.test(location.hash)
        const data = await launchData()
        let response
        if (data && isLaunch) {
          response = await api('/auth/telegram', post({ initData: data }))
        } else {
          try { response = await api('/me') }
          catch (e) {
            if (!(e instanceof ApiError) || e.status !== 401 || !data) throw e
            response = await api('/auth/telegram', post({ initData: data }))
          }
        }
        const next = await session(response)
        if (cancelled) return
        if (isLaunch) {
          history.replaceState(null, '', location.pathname + location.search)
          setHash('')
        }
        setCurrent(next)
        setError('')
        setName(sessionStorage.getItem(draftKey(next.profile.id)) ?? '')
        setPhase('ready')
      } catch (e) {
        if (cancelled) return
        setCurrent(null)
        if (e instanceof ApiError && e.status === 401) {
          setPhase('guest')
          if (await launchData()) setError('Откройте Mini App заново из Telegram.')
        } else {
          setPhase('error')
          setError(e instanceof ApiError ? e.message : 'Не удалось подключиться. Проверяем связь…')
          timer = window.setTimeout(load, 5000)
        }
      }
    }
    void load()
    return () => { cancelled = true; clearTimeout(timer) }
  }, [attempt])

  useEffect(() => {
    if (phase !== 'ready' || active !== 'wallet' || !profile?.registered_at) return
    let cancelled = false
    setPoints(null)
    setBalanceError('')
    api('/me/balance').then(r => r.json()).then(data => {
      if (!cancelled) setPoints(data.balance)
    }).catch(e => {
      if (cancelled) return
      if (e instanceof ApiError && e.status === 401) retry(n => n + 1)
      else setBalanceError('Не удалось загрузить баланс.')
    })
    return () => { cancelled = true }
  }, [active, profile?.id, profile?.registered_at, phase, refresh])

  async function register(event: FormEvent) {
    event.preventDefault()
    if (!current || saving || !name.trim()) return
    setSaving(true)
    setError('')
    try {
      const next = await session(await api('/me/registration', post({ full_name: name.trim() }, current.csrf)))
      sessionStorage.removeItem(draftKey(next.profile.id))
      setCurrent(next)
      setRescan(next.profile.role === 'participant')
      location.hash = menus[next.profile.role][0]
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 409)) retry(n => n + 1)
      else setError(e instanceof ApiError ? e.message : 'Не удалось сохранить ФИО. Повторите попытку.')
    } finally { setSaving(false) }
  }

  return <div className={styles.shell}>
    <header className={styles.header}><span className={styles.coin} aria-hidden="true">₽</span>Пиар-коины</header>
    <main className={styles.content}>
      {phase === 'loading' && <p role="status">Открываем профиль…</p>}
      {phase === 'error' && <button onClick={() => retry(n => n + 1)}>Проверить связь</button>}
      {phase === 'guest' && <><h1>Вход через Telegram</h1>
        <p>{qrEntry ? 'Для получения баллов зарегистрируйтесь, затем повторно отсканируйте QR-код.' : 'Откройте Mini App из личного чата с ботом форума.'}</p>
        {botLink && <a href={botLink}>Открыть бота</a>}</>}
      {error && <p role="alert">{error}</p>}
      {phase === 'ready' && profile && !profile.registered_at && <>
        <h1>Регистрация</h1><p>{qrEntry ? 'Чтобы получить баллы, зарегистрируйтесь и повторно отсканируйте QR-код.' : 'Укажите ФИО для участия в форуме.'}</p>
        <form onSubmit={register}><label className={styles.picker}>ФИО
          <input autoComplete="name" maxLength={200} required value={name} onChange={e => {
            setName(e.target.value)
            sessionStorage.setItem(draftKey(profile.id), e.target.value)
          }} /></label>
          <button disabled={!name.trim() || saving}>{saving ? 'Сохраняем…' : 'Завершить регистрацию'}</button>
        </form></>}
      {phase === 'ready' && active && profile && <>
        <small>{roles[profile.role]} · {profile.full_name}</small>
        {rescan && <p role="status">Регистрация завершена. Если вы пришли по QR, повторно отсканируйте код у волонтёра.</p>}
        {denied && <p role="alert">Этот раздел недоступен.</p>}
        <h1>{qrPoint ? 'Пункт выдачи' : sections[active][0]}</h1>
        {qrPoint ? <p>Переход по QR получен. Выдача баллов будет доступна после подключения пунктов.</p>
          : active === 'wallet' ? <div className={styles.balance}>{points === null ? balanceError || 'Загружаем баланс…' : <>Ваш баланс <strong>{points}</strong> коинов</>}
            {balanceError && <button onClick={() => setRefresh(n => n + 1)}>Повторить</button>}</div>
          : active === 'program' || (active === 'points' && staff) ? <Program key={active} view={active} staff={staff} csrf={current.csrf} onExpired={reauthenticate} />
          : <p>{sections[active][1]}</p>}
      </>}
    </main>
    {phase === 'ready' && active && <nav aria-label="Разделы">{menu.map(key =>
      <a key={key} href={'#' + key} aria-current={!qrPoint && key === active ? 'page' : undefined}>{sections[key][0]}</a>)}</nav>}
  </div>
}
