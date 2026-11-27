import { coinLabel, ParticipantIcon } from './ParticipantIcon'
import ui from './Participant.module.css'
import { ScanLink } from './Scanner'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ApiError, type Profile, submitAction } from './session'
import form from './Program.module.css'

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
const shortDate = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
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
  onRefresh,
}: {
  path: string
  onRefresh?: () => void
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
    <section className={onRefresh ? ui.history : form.list} aria-label="История начислений">
      <div className={onRefresh ? ui.sectionHeading : undefined}>
        <h2>{onRefresh ? 'История' : 'История начислений'}</h2>
        {onRefresh && (
          <button type="button" className={ui.textButton} onClick={onRefresh} disabled={loading}>
            <ParticipantIcon name="refresh" />
            Обновить
          </button>
        )}
      </div>
      <div className={onRefresh ? ui.historyList : form.list}>
        {rows.map((row) => {
          const completed = row.status === 'completed'
          const label = row.kind ? kinds[row.kind] : (row.activity_name_snapshot ?? titles[row.source])
          const hasDetails = Boolean(
            row.previous_id ||
              row.url ||
              row.reason ||
              row.cancelled_at ||
              (!onRefresh && row.post_request_id),
          )
          const details = (
            <>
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
              {row.reason && (
                <p>
                  {row.source === 'post' ? 'Причина решения' : 'Причина выдачи'} · {row.reason}
                </p>
              )}
              {row.cancelled_at && (
                <p>
                  Аннулировано {date.format(new Date(row.cancelled_at))} МСК · {row.cancel_reason}
                </p>
              )}
            </>
          )
          return (
            <article key={row.id} className={onRefresh ? ui.historyRow : undefined}>
              {onRefresh && (
                <span className={ui.rowIcon} data-kind={row.status === 'pending' ? 'waiting' : row.source}>
                  <ParticipantIcon
                    name={row.source === 'post' ? 'post' : row.source === 'qr' ? 'scan' : 'ticket'}
                  />
                </span>
              )}
              <div className={ui.historyText}>
                <h3>{label}</h3>
                <small>
                  {(onRefresh ? shortDate : date).format(new Date(row.created_at))} МСК
                  {onRefresh && row.post_request_id && !hasDetails && ' · №' + row.post_request_id}
                </small>
              </div>
              <div className={onRefresh ? ui.historyAmount : undefined} data-status={row.status}>
                <strong>
                  {completed ? '+' : ''}
                  {row.amount.toLocaleString('ru-RU')} {onRefresh ? 'PR' : coinLabel(row.amount)}
                </strong>
                <small>{completed ? 'Начислено' : historyStatuses[row.status]}</small>
              </div>
              {hasDetails &&
                (onRefresh ? (
                  <details className={ui.rowDetails}>
                    <summary>Подробнее</summary>
                    {details}
                  </details>
                ) : (
                  details
                ))}
              {onCorrect &&
                row.post_request_id &&
                row.kind &&
                row.url &&
                ['cancelled', 'rejected', 'duplicate'].includes(row.status) && (
                  <button
                    className={ui.rowFoot}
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
              {onCancel && completed && (
                <button type="button" onClick={() => onCancel(row)}>
                  Аннулировать
                </button>
              )}
            </article>
          )
        })}
        {!rows.length &&
          !loading &&
          !error &&
          (onRefresh ? (
            <div className={ui.empty}>
              <span className={ui.emptyIcon}>
                <ParticipantIcon name="coins" />
              </span>
              <div>
                <h3>Начислений пока нет</h3>
                <p>После первого сканирования здесь появятся событие и сумма.</p>
              </div>
            </div>
          ) : (
            <p>Начислений пока нет.</p>
          ))}
      </div>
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

export function Wallet({
  profile,
  csrf,
  onExpired,
  publication,
}: {
  profile: Profile
  csrf: string
  onExpired(): void
  publication: boolean
}) {
  const [draft, setDraft] = useState<Draft>({ kind: 'clip', url: '' })
  const [notice, setNotice] = useState('')
  const [balance, setBalance] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const pass = useRef<HTMLElement>(null)
  const [showScanBar, setShowScanBar] = useState(false)
  useEffect(() => {
    if (publication || !pass.current || !('IntersectionObserver' in window)) return
    const observer = new IntersectionObserver(([entry]) =>
      setShowScanBar(entry.boundingClientRect.bottom <= 0),
    )
    observer.observe(pass.current)
    return () => observer.disconnect()
  }, [publication])
  const refresh = () => setRevision((n) => n + 1)
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    api('/me/balance', { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(7000)]) })
      .then((r) => r.json())
      .then((data) => {
        if (!controller.signal.aborted) setBalance(data.balance)
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(message(e, 'Не удалось загрузить баланс.', onExpired))
      })
    return () => controller.abort()
  }, [profile.id, revision, onExpired])
  function startPost(next: Draft) {
    setNotice('')
    setDraft(next)
    location.hash = 'wallet/post'
  }
  if (publication)
    return (
      <PostForm
        actor={profile.id}
        csrf={csrf}
        onExpired={onExpired}
        draft={draft}
        onClose={() => {
          location.hash = 'wallet'
        }}
        onSaved={(id) => {
          setNotice('Заявка №' + id + ' отправлена на проверку.')
          setDraft({ kind: 'clip', url: '' })
          refresh()
          location.hash = 'wallet'
        }}
      />
    )
  return (
    <>
      <div className={ui.walletGrid}>
        <section className={ui.pass} ref={pass} aria-label="Баланс участника">
          <div className={ui.passFace}>
            <div className={ui.passText}>
              <div className={ui.balanceLabel}>
                <ParticipantIcon name="wallet" />
                Ваш баланс
              </div>
              {balance !== null ? (
                <div className={ui.amount}>
                  <strong data-long={String(balance).length > 5}>{balance.toLocaleString('ru-RU')}</strong>
                  <span>PR-{coinLabel(balance)}</span>
                </div>
              ) : (
                !error && <p role="status">Загружаем баланс…</p>
              )}
              {error && (
                <p className={ui.balanceError} role="alert">
                  {error}{' '}
                  <button type="button" onClick={refresh}>
                    Повторить
                  </button>
                </p>
              )}
            </div>
            <div className={ui.coinArt} aria-hidden="true">
              <div className={ui.coin}>
                <span className={ui.coinFace}>
                  <i className={ui.coinStamp} />
                </span>
              </div>
              <i className={ui.mintStar} />
            </div>
          </div>
          <div className={ui.stub}>
            <ScanLink className={ui.scanAction} />
            <span className={ui.passId}>
              {import.meta.env.MODE === 'participant-preview' ? 'Демопрофиль' : 'Участник'}{' '}
              <b>№ {String(profile.id).padStart(4, '0')}</b>
            </span>
          </div>
        </section>
        <section className={ui.earn}>
          <h2>Как заработать</h2>
          <a className={ui.actionRow} href="#program">
            <span className={ui.actionIcon}>
              <ParticipantIcon name="ticket" />
            </span>
            <span>
              <strong>Посетить событие</strong>
              <small>Выбрать в программе форума</small>
            </span>
            <ParticipantIcon name="next" />
          </a>
          <button className={ui.actionRow} type="button" onClick={() => startPost({ kind: 'clip', url: '' })}>
            <span className={ui.actionIcon} data-kind="post">
              <ParticipantIcon name="post" />
            </span>
            <span>
              <strong>Отправить публикацию</strong>
              <small>Клип — 5 коинов, сторис — 1</small>
            </span>
            <ParticipantIcon name="next" />
          </button>
        </section>
      </div>
      {showScanBar && (
        <div className={ui.scanBar}>
          <span>{balance === null ? 'Мои коины' : balance.toLocaleString('ru-RU') + ' PR'}</span>
          <ScanLink className={ui.scanAction} />
        </div>
      )}
      {notice && (
        <p className={ui.notice} role="status">
          <ParticipantIcon name="check" />
          {notice}
        </p>
      )}
      <History
        key={revision}
        path="/me/history"
        onExpired={onExpired}
        onCorrect={startPost}
        onRefresh={refresh}
      />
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

function ResetRoleForm({
  actorId,
  userId,
  csrf,
  onDone,
  onClose,
  onExpired,
}: {
  actorId: number
  userId: number
  csrf: string
  onDone(): void
  onClose(): void
  onExpired(): void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const reason = String(new FormData(event.currentTarget).get('reason') ?? '').trim()
    if (!reason) {
      setError('Укажите причину.')
      return
    }
    setBusy(true)
    setError('')
    try {
      await submitAction<{ user_id: number }>(
        actorId,
        csrf,
        `/staff/participants/${userId}/reset-role`,
        { reason },
        'POST',
        'prcoins.role-reset',
      )
      onDone()
    } catch (e) {
      setError(message(e, 'Не удалось подтвердить сброс. Повторите отправку.', onExpired))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className={form.editor} onSubmit={submit}>
      <h2>Вернуть к выбору роли</h2>
      <p>
        Регистрация и роль участника будут сброшены, активные сессии завершатся. При следующем входе человек
        сможет зарегистрироваться заново или подать заявку в команду. История сохранится.
      </p>
      <fieldset disabled={busy}>
        <label>
          Причина
          <textarea name="reason" required maxLength={5000} />
        </label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" className={form.primary}>
          {busy ? 'Сохраняем…' : 'Подтвердить сброс'}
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
  admin,
  csrf,
  onExpired,
}: {
  actorId: number
  admin: boolean
  csrf: string
  onExpired(): void
}) {
  const [recipient, setRecipient] = useState<ContestParticipant | null>(null)
  const [notice, setNotice] = useState('')
  const [version, setVersion] = useState(0)
  const [editor, setEditor] = useState<'issue' | 'block' | 'reset' | Entry | null>(null)
  if (!recipient)
    return (
      <>
        {notice && <p role="status">{notice}</p>}
        <ParticipantSearch
          includeUnregistered={admin}
          onExpired={onExpired}
          onSelect={(person) => {
            setRecipient(person)
            setNotice('')
          }}
        />
      </>
    )
  return (
    <section className={form.list}>
      <h2>
        {recipient.full_name ?? 'Регистрация не завершена'} · №{recipient.id}
      </h2>
      <p>
        {recipient.registered ? `Баланс · ${recipient.balance} коинов` : 'Роль участника назначена'}
        {recipient.blocked && ' · Заблокирован'}
      </p>
      {editor === 'reset' ? (
        <ResetRoleForm
          actorId={actorId}
          userId={recipient.id}
          csrf={csrf}
          onExpired={onExpired}
          onClose={() => setEditor(null)}
          onDone={() => {
            setEditor(null)
            setRecipient(null)
            setNotice(`Профиль №${recipient.id} возвращён к выбору роли.`)
          }}
        />
      ) : editor === 'block' ? (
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
            {recipient.registered && (
              <>
                <button
                  type="button"
                  disabled={recipient.blocked}
                  className={form.primary}
                  onClick={() => setEditor('issue')}
                >
                  Выдать баллы
                </button>{' '}
              </>
            )}
            {admin && recipient.registered && (
              <>
                <button type="button" onClick={() => setEditor('block')}>
                  {recipient.blocked ? 'Снять блокировку' : 'Заблокировать'}
                </button>{' '}
              </>
            )}
            {admin && !recipient.blocked && (
              <>
                <button type="button" onClick={() => setEditor('reset')}>
                  Вернуть к выбору роли
                </button>{' '}
              </>
            )}
            <button type="button" onClick={() => setRecipient(null)}>
              Сменить участника
            </button>
          </div>
          {recipient.registered && (
            <History
              key={version}
              path={'/staff/participants/' + recipient.id + '/history'}
              onCancel={setEditor}
              onExpired={onExpired}
            />
          )}
        </>
      )}
    </section>
  )
}
