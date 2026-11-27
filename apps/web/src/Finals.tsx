import { useEffect, useState } from 'react'
import { api, ApiError, submitAction } from './session'
import styles from './Program.module.css'

type Candidate = { id: number; full_name: string; balance: number }
type StaffFinal = {
  recorded_at: string
  recorded_by: number
  published_at: string | null
  winners: { place: number; winner: Candidate }[]
}
type PublicFinal = {
  published_at: string
  winners: { place: number; name: string; balance: number; own: boolean }[]
}
const date = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Europe/Moscow',
  dateStyle: 'short',
  timeStyle: 'short',
})
const time = (value: string) => date.format(new Date(value)) + ' МСК'

function useFinal<T>(path: string, onExpired: () => void) {
  const [result, setResult] = useState<T | null>()
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await api(path, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(7000)]),
        })
        const data: T = await response.json()
        if (!controller.signal.aborted) setResult(data)
      } catch (e) {
        if (controller.signal.aborted) return
        if (e instanceof ApiError && e.status === 401) onExpired()
        else if (e instanceof ApiError && e.status === 404) setResult(null)
        else setError(e instanceof ApiError ? e.message : 'Не удалось загрузить итоги.')
      }
    }
    void load()
    return () => controller.abort()
  }, [path, onExpired, version])
  function refresh() {
    setError('')
    setResult(undefined)
    setVersion((v) => v + 1)
  }
  return { result, setResult, error, setError, refresh }
}

function Loading({ error, refresh }: { error: string; refresh(): void }) {
  return error ? (
    <>
      <p role="alert">{error}</p>
      <button type="button" onClick={refresh}>
        Повторить загрузку
      </button>
    </>
  ) : (
    <p role="status">Загружаем итоги…</p>
  )
}

export function ParticipantFinals({ onExpired }: { onExpired(): void }) {
  const { result, error, refresh } = useFinal<PublicFinal>('/me/finals', onExpired)
  if (result === undefined) return <Loading error={error} refresh={refresh} />
  if (result === null)
    return (
      <section className={styles.list}>
        <p>Итоги ещё не объявлены.</p>
        <button type="button" onClick={refresh}>
          Проверить итоги
        </button>
      </section>
    )
  return (
    <section className={styles.list}>
      <small>Объявлены {time(result.published_at)}</small>
      {result.winners.length === 0 && <p>В списке нет участников.</p>}
      {result.winners.map((row) => (
        <article key={row.place}>
          <small>{row.place}-е место</small>
          <h2>{row.name}</h2>
          <p>PR-коины: {row.balance}</p>
          {row.own && <strong>Вы</strong>}
        </article>
      ))}
    </section>
  )
}

export function StaffFinals({ actor, csrf, onExpired }: { actor: number; csrf: string; onExpired(): void }) {
  const { result, setResult, error, setError, refresh } = useFinal<StaffFinal>('/staff/finals', onExpired)
  const [confirmDraw, setConfirmDraw] = useState(false)
  const [busy, setBusy] = useState(false)
  const [confirmPublish, setConfirmPublish] = useState(false)
  async function save() {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      if (result && confirmPublish) {
        const publication = await submitAction<{ published_at: string }>(
          actor,
          csrf,
          '/staff/finals/publish',
          {},
          'POST',
          'prcoins.finals',
        )
        setResult({ ...result, ...publication })
        setConfirmPublish(false)
      } else if (result === null && confirmDraw) {
        const draw = await submitAction<StaffFinal>(
          actor,
          csrf,
          '/staff/finals',
          {},
          'POST',
          'prcoins.finals',
        )
        setResult(draw)
        setConfirmDraw(false)
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onExpired()
      else if (e instanceof ApiError && e.status === 409) {
        setConfirmDraw(false)
        setConfirmPublish(false)
        refresh()
      } else setError(e instanceof ApiError ? e.message : 'Ответ не получен. Повторите запрос.')
    } finally {
      setBusy(false)
    }
  }
  if (result === undefined) return <Loading error={error} refresh={refresh} />
  if (result === null)
    return (
      <section className={styles.list}>
        {confirmDraw ? (
          <article>
            <h2>Зафиксировать топ-10?</h2>
            <p>
              Итоги фиксируются один раз по текущим балансам. При равенстве баллов места распределяются
              случайно.
            </p>
            <button type="button" className={styles.primary} disabled={busy} onClick={save}>
              Подтвердить фиксацию
            </button>{' '}
            <button type="button" disabled={busy} onClick={() => setConfirmDraw(false)}>
              Назад
            </button>
          </article>
        ) : (
          <button type="button" className={styles.primary} onClick={() => setConfirmDraw(true)}>
            Зафиксировать топ-10
          </button>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
    )
  return (
    <section className={styles.list}>
      <small>
        Зафиксированы {time(result.recorded_at)} · Сотрудник №{result.recorded_by}
      </small>
      <p>
        {result.published_at
          ? 'Опубликованы ' + time(result.published_at)
          : 'Итоги видны только сотрудникам.'}
      </p>
      {result.winners.length === 0 && <p>В списке нет участников.</p>}
      {result.winners.map((row) => (
        <article key={row.place}>
          <small>{row.place}-е место</small>
          <h2>{row.winner.full_name}</h2>
          <p>
            №{row.winner.id} · PR-коины: {row.winner.balance}
          </p>
        </article>
      ))}
      <a href="/api/v1/staff/finals/export.xlsx" download="pr-coins-finals.xlsx">
        Скачать итоги в XLSX
      </a>
      {!result.published_at &&
        (confirmPublish ? (
          <article>
            <h2>Опубликовать итоги?</h2>
            <p>Все участники увидят зафиксированный топ-10.</p>
            <button type="button" disabled={busy} onClick={save} className={styles.primary}>
              Подтвердить публикацию
            </button>{' '}
            <button type="button" disabled={busy} onClick={() => setConfirmPublish(false)}>
              Назад
            </button>
          </article>
        ) : (
          <button type="button" onClick={() => setConfirmPublish(true)}>
            Опубликовать итоги
          </button>
        ))}
      {error && <p role="alert">{error}</p>}
    </section>
  )
}
