import { ParticipantLayout } from './ParticipantLayout'
import { EventFooter } from './EventFooter'
import ui from './Participant.module.css'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { menus, roles, sections } from './navigation'
import { api, ApiError, launchData, post, qrEntry, session } from './session'
import styles from './App.module.css'
import { Program } from './Program'
import { StaffAwards, Wallet } from './Awards'
import { Moderation } from './Posts'
import { ParticipantFinals, StaffFinals } from './Finals'
import { TopRanking, StaffRanking, ActivityStats, Operations } from './Contest'
import { Scanner } from './Scanner'
import { QrDesk } from './QrDesk'
import { entryCode, validCode } from './qr'
import { TeamApplication, TeamDesk, type Ticket } from './Team'
import { QuestionNotice, Questions } from './Support'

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
  const [teamEntry, setTeamEntry] = useState(
    new URLSearchParams(location.search).has('team') ||
      new URLSearchParams(location.search).get('tgWebAppStartParam') === 'team',
  )
  const [ticket, setTicket] = useState<Ticket | null>(null)
  const reauthenticate = useCallback(() => retry((n) => n + 1), [])
  const profile = current?.profile
  const staff = profile?.role === 'admin' || profile?.role === 'organizer'
  const menu = profile?.registered_at && profile.role ? menus[profile.role] : []
  const scanRoute = hash.startsWith('scan/') && profile?.role === 'participant'
  const publication = profile?.role === 'participant' && hash === 'wallet/post'
  const active = scanRoute ? 'scan' : publication ? 'wallet' : (menu.find((key) => key === hash) ?? menu[0])
  const denied = Boolean(
    hash && !scanRoute && !publication && !hash.includes('=') && !menu.some((key) => key === hash),
  )
  const participant = profile?.role === 'participant'
  const selectedTab =
    active === 'program' ? 'program' : active === 'top' || active === 'finals' ? 'top' : 'wallet'
  const launchCode = entryCode()
  const qrPoint = launchCode !== null && !rescan && profile?.role === 'participant' && !hash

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
        let response: Response
        if (data && isLaunch) {
          response = await api('/auth/telegram', post({ initData: data }))
        } else {
          try {
            response = await api('/me')
          } catch (e) {
            if (!(e instanceof ApiError) || e.status !== 401 || !data) throw e
            response = await api('/auth/telegram', post({ initData: data }))
          }
        }
        const next = await session(response)
        const application: Ticket | null =
          next.profile.role === null ? await (await api('/me/team-request')).json() : null
        if (cancelled) return
        setTicket(application)
        if (application?.status === 'pending' || new URLSearchParams(data).get('start_param') === 'team')
          setTeamEntry(true)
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
        } else if (e instanceof ApiError && e.status === 403) {
          setPhase('guest')
          setError(e.message)
        } else {
          setPhase('error')
          setError(e instanceof ApiError ? e.message : 'Не удалось подключиться. Проверяем связь…')
          timer = window.setTimeout(load, 5000)
        }
      }
    }
    void load()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [attempt])

  async function register(event: FormEvent) {
    event.preventDefault()
    if (!current || saving || !name.trim()) return
    setSaving(true)
    setError('')
    try {
      const next = await session(
        await api('/me/registration', post({ full_name: name.trim() }, current.csrf)),
      )
      sessionStorage.removeItem(draftKey(next.profile.id))
      setCurrent(next)
      setRescan(next.profile.role === 'participant')
      if (next.profile.role) location.hash = menus[next.profile.role][0]
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 409)) retry((n) => n + 1)
      else setError(e instanceof ApiError ? e.message : 'Не удалось сохранить ФИО. Повторите попытку.')
    } finally {
      setSaving(false)
    }
  }

  if (
    phase !== 'ready' ||
    !profile ||
    !current ||
    !profile.registered_at ||
    !profile.role ||
    (teamEntry && participant)
  ) {
    const titles = {
      guest: 'Вход через Telegram',
      loading: 'Пиар-коины',
      error: 'Нет связи',
      ready: teamEntry ? 'Вход в команду' : 'Регистрация',
    }
    return (
      <ParticipantLayout page={phase} title={titles[phase]}>
        <section className={ui.entryPanel}>
          {phase === 'loading' && <p role="status">Открываем профиль…</p>}
          {phase === 'error' && (
            <button type="button" onClick={reauthenticate}>
              Проверить связь
            </button>
          )}
          {phase === 'guest' && (
            <>
              <p>
                {qrEntry
                  ? 'Войдите через бота форума, затем снова отсканируйте QR-код у волонтёра.'
                  : 'Откройте мини-приложение из чата с ботом форума PRКИТ.'}
              </p>
              {botLink && (
                <a
                  className={ui.primaryLink}
                  href={
                    botLink +
                    (teamEntry
                      ? '?startapp=team'
                      : launchCode && validCode(launchCode)
                        ? '?startapp=qr_' + launchCode
                        : '?start=register')
                  }
                >
                  Открыть в Telegram
                </a>
              )}
            </>
          )}
          {phase === 'ready' && current && teamEntry && (profile?.role === null || participant) ? (
            <TeamApplication
              csrf={current.csrf}
              ticket={ticket}
              assigned={participant}
              onTicket={setTicket}
              onRefresh={reauthenticate}
              onBack={() => setTeamEntry(false)}
            />
          ) : (
            phase === 'ready' &&
            profile && (
              <>
                <p>
                  {qrEntry
                    ? 'Укажите ФИО, затем снова отсканируйте QR-код у волонтёра.'
                    : 'Укажите ФИО, чтобы получать коины и участвовать в рейтинге.'}
                </p>
                <form onSubmit={register}>
                  <label className={ui.inputLabel}>
                    Фамилия, имя и отчество
                    <input
                      autoComplete="name"
                      maxLength={200}
                      required
                      value={name}
                      onChange={(e) => {
                        setName(e.target.value)
                        sessionStorage.setItem(draftKey(profile.id), e.target.value)
                      }}
                    />
                  </label>
                  <button className={ui.primaryLink} type="submit" disabled={!name.trim() || saving}>
                    {saving
                      ? 'Сохраняем…'
                      : profile.role
                        ? 'Завершить регистрацию'
                        : 'Участвовать в конкурсе'}
                  </button>
                </form>
                {profile.role === null && (
                  <button type="button" onClick={() => setTeamEntry(true)}>
                    Войти в команду
                  </button>
                )}
              </>
            )
          )}
          {error && <p role="alert">{error}</p>}
        </section>
      </ParticipantLayout>
    )
  }

  const questionAccess = { actor: profile.id, csrf: current.csrf, onExpired: reauthenticate }

  if (participant) {
    const page = qrPoint || scanRoute ? 'scan' : publication ? 'publication' : (active ?? 'wallet')
    const pages = {
      wallet: ['Мои коины', 'Собирайте PR-коины за участие в событиях форума.'],
      program: ['Программа', 'Выберите событие и посмотрите, за что начисляют коины.'],
      top: ['Рейтинг', 'Сравните свой результат с лидерами форума.'],
      scan: ['Сканер', 'Используйте QR-код, который показывает волонтёр на площадке.'],
      publication: ['Публикация', 'Коины за клип или сторис ВКонтакте начислят после проверки.'],
      help: ['Помощь', ''],
      finals: ['Итоги форума', ''],
    }
    const [title, intro] = pages[page as keyof typeof pages] ?? pages.wallet
    const back =
      page === 'finals' ? 'top' : ['scan', 'help', 'publication'].includes(page) ? 'wallet' : undefined
    return (
      <ParticipantLayout
        profile={profile}
        active={selectedTab}
        page={page}
        title={title}
        intro={intro}
        back={back}
      >
        {rescan && page === 'wallet' && (
          <p className={ui.notice} role="status">
            Регистрация завершена.{qrEntry && ' Чтобы получить коины, снова отсканируйте QR-код у волонтёра.'}
          </p>
        )}
        <QuestionNotice key={profile.id} csrf={current.csrf} onExpired={reauthenticate} />
        {denied && <p role="alert">Этот раздел недоступен.</p>}
        {page === 'scan' ? (
          <Scanner
            key={qrPoint ? launchCode : hash}
            code={qrPoint ? launchCode : scanRoute ? hash.slice(5) : null}
            userId={profile.id}
            csrf={current.csrf}
            onExpired={reauthenticate}
          />
        ) : active === 'program' ? (
          <Program view="program" staff={false} csrf={current.csrf} onExpired={reauthenticate} />
        ) : active === 'top' ? (
          <TopRanking onExpired={reauthenticate} />
        ) : active === 'finals' ? (
          <ParticipantFinals onExpired={reauthenticate} />
        ) : active === 'help' ? (
          <Questions access={questionAccess} />
        ) : (
          <Wallet
            csrf={current.csrf}
            profile={profile}
            onExpired={reauthenticate}
            publication={publication}
          />
        )}
      </ParticipantLayout>
    )
  }

  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <span className={styles.logo} aria-hidden="true" />
        Пиар-коины
      </header>
      <main className={styles.content}>
        <small className={styles.identity}>
          {roles[profile.role]} · {profile.full_name}
        </small>
        {denied && <p role="alert">Этот раздел недоступен.</p>}
        {active && (
          <>
            <h1>{sections[active][0]}</h1>
            {active === 'team' && profile.role !== 'participant' ? (
              <TeamDesk
                actor={profile.id}
                role={profile.role}
                csrf={current.csrf}
                botLink={botLink}
                onExpired={reauthenticate}
              />
            ) : active === 'qr' || (active === 'points' && profile.role === 'volunteer') ? (
              <QrDesk staff={staff} actor={profile.id} csrf={current.csrf} onExpired={reauthenticate} />
            ) : active === 'posts' && staff ? (
              <Moderation actor={profile.id} csrf={current.csrf} onExpired={reauthenticate} />
            ) : active === 'questions' && staff ? (
              <Questions access={questionAccess} staff />
            ) : active === 'finals' && staff ? (
              <StaffFinals actor={profile.id} csrf={current.csrf} onExpired={reauthenticate} />
            ) : active === 'ranking' && staff ? (
              <StaffRanking onExpired={reauthenticate} />
            ) : active === 'statistics' && staff ? (
              <ActivityStats onExpired={reauthenticate} />
            ) : active === 'operations' && staff ? (
              <Operations onExpired={reauthenticate} />
            ) : active === 'overview' && staff ? (
              <StaffAwards
                actorId={profile.id}
                admin={profile.role === 'admin'}
                csrf={current.csrf}
                onExpired={reauthenticate}
              />
            ) : active === 'program' || (active === 'points' && staff) ? (
              <Program
                key={active}
                view={active}
                staff={staff}
                csrf={current.csrf}
                onExpired={reauthenticate}
              />
            ) : (
              <p>{sections[active][1]}</p>
            )}
          </>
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
