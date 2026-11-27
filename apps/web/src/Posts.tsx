import { type FormEvent, useEffect, useState } from 'react'
import { api, ApiError, submitAction } from './session'
import styles from './Program.module.css'
import ui from './Participant.module.css'

export const kinds = { clip: 'ВК Клип', story: 'Сторис ВКонтакте' }
type Kind = keyof typeof kinds
export interface Draft {
  previous_id?: number
  kind: Kind
  url: string
}
interface Access {
  actor: number
  csrf: string
  onExpired(): void
}
interface PostResult {
  id: number
  status: string
  reward: number
  reason: string | null
}
interface QueueEntry extends PostResult {
  kind: Kind
  full_name: string
  telegram_id: number
  submitted_at: string
  url: string
  publication_key: string
  previous_id: number | null
}
interface Window {
  starts_at: string
  clip_ends_at: string
  story_ends_at: string
  ends_at: string
}
const date = new Intl.DateTimeFormat('ru-RU', {
  dateStyle: 'short',
  timeStyle: 'short',
  timeZone: 'Europe/Moscow',
})
const statusNames: Record<string, string> = {
  approved: 'Одобрено',
  duplicate: 'Уже засчитано',
  rejected: 'Отклонено',
  cancelled: 'Аннулировано',
}
function failure(e: unknown, onExpired: () => void) {
  if (e instanceof ApiError) {
    if (e.status === 401) onExpired()
    return e.message
  }
  return 'Не удалось получить ответ. Повторите попытку.'
}

export function PostForm({
  actor,
  csrf,
  onExpired,
  draft,
  onSaved,
  onClose,
}: Access & { draft: Draft; onSaved(id: number): void; onClose(): void }) {
  const [windows, setWindows] = useState<Window[] | null>(null)
  const [windowError, setWindowError] = useState('')
  const [windowAttempt, setWindowAttempt] = useState(0)
  const [kind, setKind] = useState<Kind>(draft.kind)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    setWindowError('')
    api('/me/posts/windows')
      .then((r) => r.json())
      .then((data) => {
        if (active) setWindows(data)
      })
      .catch((e) => {
        if (active) setWindowError(failure(e, onExpired))
      })
    return () => {
      active = false
    }
  }, [onExpired, windowAttempt])
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      const post = await submitAction<PostResult>(actor, csrf, '/me/posts', {
        kind: fields.get('kind'),
        url: String(fields.get('url')).trim(),
        previous_id: draft.previous_id,
      })
      onSaved(post.id)
    } catch (e) {
      setError(failure(e, onExpired))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className={ui.postForm} onSubmit={submit}>
      {draft.previous_id && <p>Исправление заявки №{draft.previous_id}</p>}
      <fieldset disabled={busy} className={ui.postFields}>
        <legend>Тип публикации</legend>
        <div className={ui.kindOptions}>
          {(['clip', 'story'] as const).map((item) => (
            <label key={item}>
              <input
                type="radio"
                name="kind"
                value={item}
                checked={kind === item}
                onChange={() => setKind(item)}
              />
              <span>{item === 'clip' ? 'Клип' : 'Сторис'}</span>
              <b>+{item === 'clip' ? 5 : 1} PR</b>
            </label>
          ))}
        </div>
        <label className={ui.inputLabel}>
          Ссылка ВКонтакте
          <input
            type="url"
            name="url"
            required
            maxLength={2048}
            defaultValue={draft.url}
            placeholder="https://vk.com/…"
            autoCapitalize="none"
            spellCheck={false}
          />
        </label>
        <p>
          {kind === 'clip' && 'Можно прислать ссылку на клип или пост ВКонтакте. '}
          Добавьте отметку форума в публикацию.
          {kind === 'story' &&
            ' Сторис должна быть доступна во время проверки. За форум засчитывается до пяти сторис.'}
        </p>
        {error && <p role="alert">{error}</p>}
        <div className={ui.formActions}>
          <button type="submit" className={ui.primaryLink}>
            {busy ? 'Отправляем…' : 'Отправить на проверку'}
          </button>
          <button type="button" onClick={onClose}>
            Отмена
          </button>
        </div>
      </fieldset>
      {windows &&
        (windows.length ? (
          <details>
            <summary>Сроки подачи и проверки · МСК</summary>
            <ul>
              {windows.map((w) => {
                const deadline = kind === 'story' ? w.story_ends_at : w.clip_ends_at
                return (
                  <li key={w.starts_at}>
                    {date.format(new Date(w.starts_at))} — {date.format(new Date(w.ends_at))}
                    {deadline !== w.ends_at && (
                      <>
                        {' '}
                        · подача {kind === 'story' ? 'сторис' : 'клипов'} до {date.format(new Date(deadline))}
                      </>
                    )}
                  </li>
                )
              })}
            </ul>
          </details>
        ) : (
          <p>Окна приёма пока не назначены.</p>
        ))}
      {windowError && (
        <div>
          <p role="alert">{windowError}</p>
          <button type="button" onClick={() => setWindowAttempt((n) => n + 1)}>
            Обновить сроки
          </button>
        </div>
      )}
    </form>
  )
}

function Review({
  item,
  actor,
  csrf,
  onExpired,
  onDone,
}: Access & { item: QueueEntry; onDone(id: number, notice: string): void }) {
  const [reject, setReject] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const wallPost = item.publication_key.startsWith('wall')
  async function decide(decision: 'approve' | 'reject') {
    if (busy || (decision === 'reject' && !reason.trim())) return
    setBusy(true)
    setError('')
    try {
      const result = await submitAction<PostResult>(
        actor,
        csrf,
        '/staff/posts/' + item.id + '/decision',
        decision === 'approve' ? { decision } : { decision, reason: reason.trim() },
      )
      onDone(
        item.id,
        [
          statusNames[result.status],
          result.status === 'approved' ? 'Начислено коинов: ' + result.reward : result.reason,
        ]
          .filter(Boolean)
          .join('. '),
      )
    } catch (e) {
      const current = e instanceof ApiError && e.status === 409 && e.detail?.post
      if (current)
        onDone(
          item.id,
          ['Заявка уже обработана', statusNames[current.status], current.cancel_reason ?? current.reason]
            .filter(Boolean)
            .join('. '),
        )
      else setError(failure(e, onExpired))
    } finally {
      setBusy(false)
    }
  }
  return (
    <article>
      <small>
        №{item.id} · На проверке · {date.format(new Date(item.submitted_at))} МСК
      </small>
      <h3>
        {wallPost ? 'Пост ВКонтакте' : kinds[item.kind]} · {item.reward} коинов
      </h3>
      <p>
        {item.full_name} · Telegram ID {item.telegram_id}
      </p>
      {item.previous_id && <p>Исправление заявки №{item.previous_id}</p>}
      <p>
        <a href={item.url} target="_blank" rel="noopener noreferrer">
          Открыть публикацию ВКонтакте
        </a>
      </p>
      {wallPost && <p>Проверьте, что клип из этого поста ещё не засчитан отдельной заявкой.</p>}
      {error && <p role="alert">{error}</p>}
      {reject ? (
        <form
          className={styles.editor}
          onSubmit={(e) => {
            e.preventDefault()
            void decide('reject')
          }}
        >
          <fieldset disabled={busy}>
            <label>
              Причина отказа
              <textarea
                required
                maxLength={5000}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </label>
            <button type="submit" disabled={!reason.trim()}>
              Подтвердить отказ
            </button>{' '}
            <button type="button" onClick={() => setReject(false)}>
              Назад
            </button>
          </fieldset>
        </form>
      ) : (
        <fieldset disabled={busy}>
          <button type="button" className={styles.primary} onClick={() => void decide('approve')}>
            Одобрить
          </button>{' '}
          <button type="button" onClick={() => setReject(true)}>
            Отклонить
          </button>{' '}
          {item.kind === 'story' && (
            <button
              type="button"
              onClick={() => {
                setReason('Сторис недоступна по ссылке.')
                setReject(true)
              }}
            >
              Сторис недоступна
            </button>
          )}
        </fieldset>
      )}
    </article>
  )
}

export function Moderation(access: Access) {
  const [rows, setRows] = useState<QueueEntry[]>([])
  const [after, setAfter] = useState(0)
  const [next, setNext] = useState<number | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const { onExpired } = access
  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    api('/staff/posts?limit=25' + (after ? '&after_id=' + after : ''))
      .then((r) => r.json())
      .then((page: QueueEntry[]) => {
        if (!active) return
        setRows(page)
        setNext(page.length === 25 ? page[page.length - 1].id : null)
      })
      .catch((e) => {
        if (active) setError(failure(e, onExpired))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [after, refresh, onExpired])
  return (
    <section className={styles.list}>
      <button
        type="button"
        disabled={loading}
        onClick={() => {
          setAfter(0)
          setRefresh((n) => n + 1)
        }}
      >
        Обновить очередь
      </button>
      {notice && <p role="status">{notice}</p>}
      {loading ? (
        <p role="status">Загружаем заявки…</p>
      ) : error ? (
        <p role="alert">{error}</p>
      ) : (
        <>
          {!rows.length && <p>На этой странице нет заявок на проверку.</p>}
          {rows.map((item) => (
            <Review
              key={item.id}
              {...access}
              item={item}
              onDone={(id, text) => {
                setRows((old) => old.filter((p) => p.id !== id))
                setNotice('Заявка №' + id + '. ' + text)
              }}
            />
          ))}
          {next && (
            <button type="button" onClick={() => setAfter(next)}>
              Следующие заявки
            </button>
          )}
        </>
      )}
    </section>
  )
}
