import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { api, ApiError, submitAction } from './session'
import styles from './Program.module.css'
import layout from './Contest.module.css'
import ui from './Participant.module.css'
import { coinLabel, ParticipantIcon } from './ParticipantIcon'

type Expired = { onExpired(): void }
type Place = { place: number; balance: number }
type Top = { top: (Place & { name: string })[]; own: Place | null }
export type ContestParticipant = {
  id: number
  full_name: string | null
  telegram_id: number
  telegram_username: string | null
  balance: number
  blocked: boolean
  registered: boolean
}
type Operation = {
  id: number
  user_id: number
  full_name: string
  author_name: string | null
  source: 'manual' | 'qr' | 'post' | 'attendance'
  amount: number
  status: 'completed' | 'cancelled'
  created_at: string
  activity_name_snapshot: string | null
  qr_id: number | null
  post_request_id: number | null
  publication_url: string | null
  reason: string | null
  cancel_reason: string | null
  cancelled_at: string | null
}
const date = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Europe/Moscow',
  dateStyle: 'short',
  timeStyle: 'short',
})
const pageSize = 25

export function useReport<T>(path: string, onExpired: () => void, pollInterval = 0) {
  const [report, setReport] = useState<{ path: string; data?: T; error?: string }>({ path })
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    let timer: number
    async function load() {
      try {
        const data: T = await (
          await api(path, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(7000)]) })
        ).json()
        if (!controller.signal.aborted) setReport({ path, data })
      } catch (e) {
        if (controller.signal.aborted) return
        if (e instanceof ApiError && e.status === 401) {
          onExpired()
          return
        }
        setReport((old) => ({
          path,
          data: old.path === path ? old.data : undefined,
          error: e instanceof ApiError ? e.message : 'Не удалось обновить данные.',
        }))
      }
      if (pollInterval && !controller.signal.aborted) timer = window.setTimeout(load, pollInterval)
    }
    void load()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [path, onExpired, pollInterval, revision])
  return { ...(report.path === path ? report : {}), refresh: () => setRevision((n) => n + 1) }
}

function Pages<T extends { id: number }>({
  path,
  cursor,
  children,
  empty,
  onExpired,
  poll = false,
}: Expired & {
  path: string
  cursor: 'offset' | 'before_id' | 'after_id'
  children: (rows: T[]) => ReactNode
  empty: string
  poll?: boolean
}) {
  const [trail, setTrail] = useState<number[]>([0])
  const start = trail[trail.length - 1]
  const query = new URLSearchParams({ limit: String(pageSize + 1) })
  if (start) query.set(cursor, String(start))
  const { data, error, refresh } = useReport<T[]>(
    path + (path.includes('?') ? '&' : '?') + query,
    onExpired,
    poll ? 5000 : 0,
  )
  return (
    <section className={styles.list}>
      <div>
        <button type="button" onClick={refresh}>
          Обновить
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {data ? (
        data.length ? (
          children(data.slice(0, pageSize))
        ) : (
          <p>{empty}</p>
        )
      ) : (
        !error && <p role="status">Загружаем данные…</p>
      )}
      <div>
        {trail.length > 1 && (
          <button type="button" onClick={() => setTrail(trail.slice(0, -1))}>
            Предыдущая страница
          </button>
        )}{' '}
        {data && data.length > pageSize && (
          <button
            type="button"
            onClick={() =>
              setTrail([...trail, cursor === 'offset' ? start + pageSize : data[pageSize - 1].id])
            }
          >
            Следующая страница
          </button>
        )}
      </div>
    </section>
  )
}

function Places({ rows }: { rows: (Place & { name: string })[] }) {
  return (
    <table className={layout.table}>
      <thead>
        <tr>
          <th scope="col">Место</th>
          <th scope="col">Участник</th>
          <th scope="col">Баллы</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, index) => (
          <tr key={[row.place, row.name, index].join('-')}>
            <td>{row.place}</td>
            <td>{row.name}</td>
            <td>{row.balance}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export function TopRanking({ onExpired }: Expired) {
  const { data, error, refresh } = useReport<Top>('/me/ranking', onExpired)
  return (
    <section className={ui.ranking}>
      {data && (
        <>
          <div className={ui.rankSummary}>
            <span className={ui.rankIcon}>
              <ParticipantIcon name="top" />
            </span>
            {data.own ? (
              <>
                <div>
                  <small>Ваше место</small>
                  <strong>{data.own.place.toLocaleString('ru-RU')}</strong>
                </div>
                <div className={ui.rankBalance}>
                  <small>Ваш баланс</small>
                  <b>
                    {data.own.balance} {coinLabel(data.own.balance)}
                  </b>
                </div>
              </>
            ) : (
              <p>Вы исключены из рейтинга на время блокировки.</p>
            )}
          </div>
          <div className={ui.sectionHeading}>
            <h2>Лидеры</h2>
            <button className={ui.textButton} type="button" onClick={refresh}>
              <ParticipantIcon name="refresh" />
              Обновить
            </button>
          </div>
          {data.top.length ? (
            <div className={ui.leaders}>
              <Places rows={data.top} />
            </div>
          ) : (
            <p className={ui.empty}>В рейтинге пока нет участников.</p>
          )}
          <a className={ui.resultsLink} href="#finals">
            Итоги форума <ParticipantIcon name="next" />
          </a>
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">Загружаем рейтинг…</p>}
      {error && (
        <button type="button" onClick={refresh}>
          Повторить загрузку
        </button>
      )}
    </section>
  )
}

export function StaffRanking({ onExpired }: Expired) {
  return (
    <Pages<Place & { id: number; full_name: string }>
      path="/staff/ranking"
      cursor="offset"
      onExpired={onExpired}
      empty="В рейтинге пока нет участников."
    >
      {(rows) => <Places rows={rows.map((row) => ({ ...row, name: row.full_name }))} />}
    </Pages>
  )
}

export function ActivityStats({ onExpired }: Expired) {
  return (
    <Pages<{ id: number; title: string; participants: number }>
      path="/staff/statistics/activities"
      cursor="after_id"
      onExpired={onExpired}
      empty="Пункты пока не созданы."
    >
      {(rows) => (
        <table className={layout.table}>
          <thead>
            <tr>
              <th scope="col">Пункт выдачи</th>
              <th scope="col">Участники</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{row.title}</td>
                <td>{row.participants}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Pages>
  )
}

export function Operations({ onExpired }: Expired) {
  return (
    <Pages<Operation>
      path="/staff/transactions"
      cursor="before_id"
      onExpired={onExpired}
      empty="Операций пока нет."
      poll
    >
      {(rows) =>
        rows.map((row) => (
          <article key={row.id}>
            <small>
              {date.format(new Date(row.created_at))} МСК ·{' '}
              {row.status === 'completed' ? 'Успешно' : 'Аннулировано'}
            </small>
            <h3>
              {row.full_name} · №{row.user_id}
            </h3>
            <strong>{row.amount} коинов</strong>
            <p>
              {
                {
                  attendance: 'Посещение за вопрос',
                  qr: 'Выдача по QR',
                  manual: 'Ручное начисление',
                  post: 'Публикация',
                }[row.source]
              }
              {row.activity_name_snapshot && ' · ' + row.activity_name_snapshot}
              {row.qr_id && ' · QR №' + row.qr_id}
            </p>
            {row.publication_url && (
              <a href={row.publication_url} target="_blank" rel="noopener noreferrer">
                Публикация по заявке №{row.post_request_id}
              </a>
            )}
            {row.author_name && <p>Автор · {row.author_name}</p>}
            {row.reason && <p>{row.reason}</p>}
            {row.cancelled_at && (
              <p>
                Аннулировано {date.format(new Date(row.cancelled_at))} МСК · {row.cancel_reason}
              </p>
            )}
          </article>
        ))
      }
    </Pages>
  )
}

export function ParticipantSearch({
  includeUnregistered,
  onExpired,
  onSelect,
}: Expired & { includeUnregistered: boolean; onSelect: (row: ContestParticipant) => void }) {
  const [query, setQuery] = useState('')
  const draftFilter = includeUnregistered ? '&include_unregistered=true' : ''
  function find(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setQuery(String(new FormData(e.currentTarget).get('participant')).trim())
  }
  return (
    <>
      <form className={styles.editor} onSubmit={find}>
        <label>
          ФИО, ID участника, Telegram ID или @ник
          <input required name="participant" maxLength={200} type="search" autoCapitalize="none" />
        </label>
        <button className={styles.primary} type="submit">
          Найти участника
        </button>
      </form>
      {query && (
        <Pages<ContestParticipant>
          key={query}
          path={`/staff/participants?q=${encodeURIComponent(query)}${draftFilter}`}
          cursor="after_id"
          empty="Участники не найдены."
          onExpired={onExpired}
        >
          {(rows) =>
            rows.map((row) => (
              <article key={row.id}>
                <h3>{row.full_name ?? 'Регистрация не завершена'}</h3>
                <p>
                  №{row.id} · Telegram ID {row.telegram_id}
                  {row.telegram_username && ` · @${row.telegram_username}`}
                </p>
                <p>
                  {row.registered ? `${row.balance} коинов` : 'Роль участника назначена'}
                  {row.blocked && ' · Заблокирован'}
                </p>
                <button type="button" onClick={() => onSelect(row)}>
                  Открыть участника
                </button>
              </article>
            ))
          }
        </Pages>
      )}
    </>
  )
}

export function BlockForm({
  actor,
  csrf,
  person,
  onDone,
  onClose,
  onExpired,
}: Expired & {
  actor: number
  csrf: string
  person: ContestParticipant
  onDone(blocked: boolean): void
  onClose(): void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (busy) return
    const reason = String(new FormData(e.currentTarget).get('reason')).trim()
    if (!reason) {
      setError('Укажите причину.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const result = await submitAction<{ blocked: boolean }>(
        actor,
        csrf,
        '/staff/participants/' + person.id + '/block',
        { blocked: !person.blocked, reason },
        'POST',
        'prcoins.block',
      )
      onDone(result.blocked)
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onExpired()
      setError(e instanceof ApiError ? e.message : 'Ответ не получен. Повторите отправку.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className={styles.editor} onSubmit={submit}>
      <h2>{person.blocked ? 'Снятие блокировки' : 'Блокировка участника'}</h2>
      <p>
        {person.blocked
          ? 'Участник вернётся в рейтинг и сможет получать баллы.'
          : 'Участник сохранит баланс и историю. Блокировка исключит его из рейтинга и розыгрыша и закроет новые заявки и начисления.'}
      </p>
      <fieldset disabled={busy}>
        <label>
          Причина
          <textarea name="reason" required maxLength={5000} />
        </label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" className={styles.primary}>
          Подтвердить
        </button>{' '}
        <button type="button" onClick={onClose}>
          Назад
        </button>
      </fieldset>
    </form>
  )
}
