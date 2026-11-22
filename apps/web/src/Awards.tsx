import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError, type Profile } from './session'
import form from './Program.module.css'
import styles from './App.module.css'

import { PostForm, kinds, type Draft } from './Posts'

import { BlockForm, ParticipantSearch, type ContestParticipant } from './Contest'

interface Entry {
  id: number
  amount: number
  source: 'manual' | 'qr' | 'post' | 'attendance'
  status: 'completed' | 'cancelled' | 'pending' | 'rejected' | 'duplicate'
  kind: Draft['kind'] | null
  url: string | null
  post_request_id: number | null
  previous_id: number | null
  activity_name_snapshot: string | null
  reason: string | null
  cancel_reason: string | null
  created_at: string
  cancelled_at: string | null
}
interface Point {
  id: number
  title: string
}
const date = new Intl.DateTimeFormat('ru-RU', {
  dateStyle: 'short',
  timeStyle: 'short',
  timeZone: 'Europe/Moscow',
})
const historyStatuses = {
  completed: 'Успешно',
  cancelled: 'Аннулировано',
  pending: 'На проверке',
  rejected: 'Отклонено',
  duplicate: 'Уже засчитано',
}
const pageSize = 25
const titles = {
  attendance: 'Посещение за вопрос',
  manual: 'Ручное начисление',
  qr: 'Начисление по QR',
  post: 'Публикация',
}

function message(e: unknown, fallback: string, onExpired: () => void) {
  if (e instanceof ApiError) {
    if (e.status === 401) onExpired()
    return e.message
  }
  return fallback
}

function History({
  path,
  onCancel,
  onCorrect,
  onExpired,
}: {
  path: string
  onCorrect?: (draft: Draft) => void
  onCancel?: (entry: Entry) => void
  onExpired(): void
}) {
  const [rows, setRows] = useState<Entry[]>([])
  const [before, setBefore] = useState<number | null>(null)
  const [more, setMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    const query = '?limit=' + pageSize + (before === null ? '' : '&before_id=' + before)
    api(path + query, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(7000)]) })
      .then((r) => r.json())
      .then((page: Entry[]) => {
        if (controller.signal.aborted) return
        setRows((prev) => (before === null ? page : [...prev, ...page]))
        setMore(page.length === pageSize)
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(message(e, 'Не удалось загрузить историю.', onExpired))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [path, before, retry, onExpired])
  return (
    <section className={form.list}>
      <h2>История начислений</h2>
      {rows.map((row) => (
        <article key={row.id}>
          <small>
            {date.format(new Date(row.created_at))} МСК · {historyStatuses[row.status]}
          </small>
          <h3>{row.kind ? kinds[row.kind] : (row.activity_name_snapshot ?? titles[row.source])}</h3>
          {row.post_request_id && (
            <p>
              Заявка №{row.post_request_id}
              {row.previous_id && ' · Исправление заявки №' + row.previous_id}
            </p>
          )}
          {row.url && (
            <p>
              <a href={row.url} target="_blank" rel="noopener noreferrer">
                Открыть публикацию ВКонтакте
              </a>
            </p>
          )}

          <strong>
            {row.status === 'completed' ? '+' : row.source === 'post' ? 'Награда по заявке · ' : ''}
            {row.amount} коинов
          </strong>
          {row.reason && (
            <p>
              {row.source === 'post' ? 'Причина решения' : 'Причина выдачи'} · {row.reason}
            </p>
          )}
          {onCorrect &&
            row.post_request_id &&
            row.kind &&
            row.url &&
            ['cancelled', 'rejected', 'duplicate'].includes(row.status) && (
              <button
                type="button"
                onClick={() =>
                  onCorrect({
                    previous_id: row.post_request_id ?? undefined,
                    kind: row.kind ?? 'clip',
                    url: row.url ?? '',
                  })
                }
              >
                Исправить и подать снова
              </button>
            )}
          {row.cancelled_at && (
            <p>
              Аннулировано {date.format(new Date(row.cancelled_at))} МСК · {row.cancel_reason}
            </p>
          )}
          {onCancel && row.status === 'completed' && (
            <button type="button" onClick={() => onCancel(row)}>
              Аннулировать
            </button>
          )}
        </article>
      ))}
      {!rows.length && !loading && !error && <p>Начислений пока нет.</p>}
      {loading && <p role="status">Загружаем историю…</p>}
      {error && (
        <div>
          <p role="alert">{error}</p>
          <button type="button" onClick={() => setRetry((n) => n + 1)}>
            Повторить
          </button>
        </div>
      )}
      {more && !loading && !error && (
        <button type="button" onClick={() => setBefore(rows[rows.length - 1].id)}>
          Показать ещё
        </button>
      )}
    </section>
  )
}

export function Wallet({ profile, csrf, onExpired }: { profile: Profile; csrf: string; onExpired(): void }) {
  const [draft, setDraft] = useState<Draft | null>(null)
  const [notice, setNotice] = useState('')
  const [balance, setBalance] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    let active = true
    setError('')
    api('/me/balance')
      .then((r) => r.json())
      .then((data) => {
        if (active) setBalance(data.balance)
      })
      .catch((e) => {
        if (active) setError(message(e, 'Не удалось загрузить баланс.', onExpired))
      })
    return () => {
      active = false
    }
  }, [profile.id, retry, onExpired])
  if (draft)
    return (
      <PostForm
        actor={profile.id}
        csrf={csrf}
        onExpired={onExpired}
        draft={draft}
        onClose={() => setDraft(null)}
        onSaved={(id) => {
          setDraft(null)
          setNotice('Заявка №' + id + ' отправлена на проверку.')
          setRetry((n) => n + 1)
        }}
      />
    )
  return (
    <>
      <div className={styles.balance}>
        Ваш баланс
        {error ? (
          <div role="alert">
            {error}{' '}
            <button type="button" onClick={() => setRetry((n) => n + 1)}>
              Повторить
            </button>
          </div>
        ) : balance === null ? (
          <p>Загружаем…</p>
        ) : (
          <>
            <strong>{balance}</strong> коинов
          </>
        )}
      </div>
      <small>ID участника · {profile.id}</small>
      <button type="button" className={form.primary} onClick={() => setDraft({ kind: 'clip', url: '' })}>
        Подать публикацию
      </button>
      <button type="button" onClick={() => setRetry((n) => n + 1)}>
        Обновить баллы и историю
      </button>
      {notice && <p role="status">{notice}</p>}
      <History key={retry} path="/me/history" onExpired={onExpired} onCorrect={setDraft} />
    </>
  )
}

function AwardForm({
  recipient,
  entry,
  actorId,
  csrf,
  onSaved,
  onClose,
  onExpired,
}: {
  recipient: ContestParticipant
  entry: Entry | null
  actorId: number
  csrf: string
  onSaved(balance: number): void
  onClose(): void
  onExpired(): void
}) {
  const [points, setPoints] = useState<Point[] | null>(null)
  const [retry, setRetry] = useState(0)
  const [loadError, setLoadError] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const pendingKey = ['prcoins.award', actorId, recipient.id, entry?.id ?? 'issue'].join('.')
  useEffect(() => {
    if (entry) return
    let active = true
    setLoadError('')
    api('/staff/activities')
      .then((r) => r.json())
      .then((data) => {
        if (active) setPoints(data)
      })
      .catch((e) => {
        if (active) setLoadError(message(e, 'Не удалось загрузить пункты.', onExpired))
      })
    return () => {
      active = false
    }
  }, [entry, retry, onExpired])
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving) return
    const fields = new FormData(event.currentTarget)
    const reason = String(fields.get('reason') ?? '').trim()
    if (!reason) {
      setError('Введите причину.')
      return
    }
    const amount = Number(fields.get('amount'))
    if (!entry && (!Number.isSafeInteger(amount) || amount < 1)) {
      setError('Введите положительную целую сумму.')
      return
    }
    const body = JSON.stringify(
      entry
        ? { reason }
        : {
            reason,
            user_id: recipient.id,
            amount,
            activity_id: fields.get('activity') ? Number(fields.get('activity')) : null,
          },
    )
    setSaving(true)
    setError('')
    try {
      const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(body))
      const fingerprint = Array.from(new Uint8Array(digest), (byte) =>
        byte.toString(16).padStart(2, '0'),
      ).join('')
      const [previous, savedKey] = (sessionStorage.getItem(pendingKey) ?? '').split(':')
      const key = previous === fingerprint && savedKey ? savedKey : crypto.randomUUID()
      sessionStorage.setItem(pendingKey, fingerprint + ':' + key)
      const url = '/staff/transactions' + (entry ? '/' + entry.id + '/cancel' : '')
      const response = await api(url, {
        method: 'POST',
        body,
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrf,
          'Idempotency-Key': key,
        },
      })
      const { balance } = await response.json()
      sessionStorage.removeItem(pendingKey)
      onSaved(balance)
    } catch (e) {
      setError(message(e, 'Подтверждение не получено. Повторите отправку этой формы.', onExpired))
    } finally {
      setSaving(false)
    }
  }
  return (
    <form className={form.editor} onSubmit={submit}>
      <h2>{entry ? 'Аннулирование начисления' : 'Ручное начисление'}</h2>
      {entry && (
        <p>
          {entry.activity_name_snapshot ?? titles[entry.source]} · {entry.amount} коинов ·{' '}
          {date.format(new Date(entry.created_at))} МСК
        </p>
      )}
      <fieldset disabled={saving}>
        {!entry && (
          <>
            <label>
              Сумма, коинов
              <input type="number" name="amount" min="1" step="1" max={Number.MAX_SAFE_INTEGER} required />
            </label>
            <label>
              Пункт выдачи
              <select name="activity" defaultValue="" disabled={!points}>
                <option value="">Без пункта</option>
                {points?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title} · №{p.id}
                  </option>
                ))}
              </select>
            </label>
            {loadError && (
              <p role="alert">
                {loadError}{' '}
                <button type="button" onClick={() => setRetry((n) => n + 1)}>
                  Повторить
                </button>
              </p>
            )}
            {!points && !loadError && <p role="status">Загружаем пункты…</p>}
          </>
        )}
        <label>
          {entry ? 'Причина аннулирования' : 'Причина выдачи'}
          <textarea name="reason" required maxLength={5000} />
        </label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" className={form.primary} disabled={!entry && !points}>
          {saving ? 'Сохраняем…' : entry ? 'Подтвердить аннулирование' : 'Начислить'}
        </button>{' '}
        <button type="button" onClick={onClose}>
          Назад
        </button>
      </fieldset>
    </form>
  )
}

export function StaffAwards({
  actorId,
  csrf,
  onExpired,
}: {
  actorId: number
  csrf: string
  onExpired(): void
}) {
  const [recipient, setRecipient] = useState<ContestParticipant | null>(null)
  const [notice, setNotice] = useState('')
  const [version, setVersion] = useState(0)
  const [editor, setEditor] = useState<'issue' | 'block' | Entry | null>(null)
  if (!recipient)
    return (
      <ParticipantSearch
        onExpired={onExpired}
        onSelect={(person) => {
          setRecipient(person)
          setNotice('')
        }}
      />
    )
  return (
    <section className={form.list}>
      <h2>
        {recipient.full_name} · №{recipient.id}
      </h2>
      <p>
        Баланс · {recipient.balance} коинов{recipient.blocked && ' · Заблокирован'}
      </p>
      {editor === 'block' ? (
        <BlockForm
          actor={actorId}
          csrf={csrf}
          person={recipient}
          onExpired={onExpired}
          onClose={() => setEditor(null)}
          onDone={(blocked) => {
            setRecipient({ ...recipient, blocked })
            setNotice(blocked ? 'Участник заблокирован.' : 'Блокировка снята.')
            setEditor(null)
          }}
        />
      ) : editor ? (
        <AwardForm
          actorId={actorId}
          recipient={recipient}
          entry={editor === 'issue' ? null : editor}
          csrf={csrf}
          onExpired={onExpired}
          onClose={() => setEditor(null)}
          onSaved={(balance) => {
            setRecipient({ ...recipient, balance })
            setNotice(
              (editor === 'issue' ? 'Баллы начислены.' : 'Начисление аннулировано.') +
                ' Баланс после операции: ' +
                balance +
                '.',
            )
            setEditor(null)
            setVersion((n) => n + 1)
          }}
        />
      ) : (
        <>
          {notice && <p role="status">{notice}</p>}
          <div>
            <button
              type="button"
              disabled={recipient.blocked}
              className={form.primary}
              onClick={() => setEditor('issue')}
            >
              Выдать баллы
            </button>{' '}
            <button type="button" onClick={() => setEditor('block')}>
              {recipient.blocked ? 'Снять блокировку' : 'Заблокировать'}
            </button>{' '}
            <button type="button" onClick={() => setRecipient(null)}>
              Сменить участника
            </button>
          </div>
          <History
            key={version}
            path={'/staff/participants/' + recipient.id + '/history'}
            onCancel={setEditor}
            onExpired={onExpired}
          />
        </>
      )}
    </section>
  )
}
