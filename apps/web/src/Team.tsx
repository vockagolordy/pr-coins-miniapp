import { useEffect, useState, type FormEvent } from 'react'
import { type Role, roles } from './navigation'
import { ApiError, api, post, submitAction } from './session'
import ui from './Team.module.css'

type TeamRole = 'volunteer' | 'organizer'
export interface Ticket {
  code: string
  requested_role: TeamRole
  full_name: string
  status: 'pending' | 'approved' | 'rejected' | 'withdrawn'
}
interface Member {
  id: number
  full_name: string | null
  role: TeamRole
  code: string | null
  disabled: boolean
  telegram_username?: string | null
}
function message(e: unknown) {
  return e instanceof ApiError ? e.message : 'Не удалось подтвердить операцию. Обновите данные.'
}

export function TeamApplication({
  csrf,
  ticket,
  assigned,
  onTicket,
  onRefresh,
  onBack,
}: {
  csrf: string
  ticket: Ticket | null
  assigned: boolean
  onTicket: (t: Ticket) => void
  onRefresh: () => void
  onBack: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = new FormData(event.currentTarget)
    const pending = ticket?.status === 'pending'
    const path = pending ? '/me/team-request/' + ticket.code + '/withdraw' : '/me/team-request'
    setBusy(true)
    setError('')
    try {
      const response = await api(
        path,
        post(pending ? {} : { full_name: form.get('name'), requested_role: form.get('role') }, csrf),
      )
      onTicket(await response.json())
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 409)) onRefresh()
      else setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className={ui.panel}>
      {assigned ? (
        <p>Этому профилю уже назначена роль участника. Обратитесь к администратору форума.</p>
      ) : ticket?.status === 'pending' ? (
        <>
          <p role="status">Заявка на роль «{roles[ticket.requested_role]}» ожидает подтверждения.</p>
          <p>Сообщите номер ответственному лично или через ваш рабочий контакт.</p>
          <strong className={ui.code}>{ticket.code}</strong>
          <button type="button" onClick={onRefresh}>
            Проверить статус
          </button>
          <form onSubmit={send}>
            <button type="submit" disabled={busy}>
              Отозвать заявку
            </button>
          </form>
        </>
      ) : (
        <form onSubmit={send} className={ui.panel}>
          {ticket?.status === 'rejected' && <p role="status">Предыдущая заявка отклонена.</p>}
          <label>
            Ваше имя
            <input
              name="name"
              autoComplete="name"
              required
              maxLength={200}
              defaultValue={ticket?.full_name}
            />
          </label>
          <label>
            Запрашиваемая роль
            <select name="role" defaultValue={ticket?.requested_role ?? 'volunteer'}>
              <option value="volunteer">Волонтёр</option>
              <option value="organizer">Организатор</option>
            </select>
          </label>
          <button type="submit" disabled={busy}>
            Отправить заявку
          </button>
        </form>
      )}
      {ticket?.status !== 'pending' && (
        <button type="button" onClick={onBack}>
          {assigned ? 'Вернуться к профилю' : 'К регистрации участника'}
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}

export function TeamDesk({
  actor,
  role,
  csrf,
  botLink,
  onExpired,
}: {
  actor: number
  role: Exclude<Role, 'participant'>
  csrf: string
  botLink: string | null
  onExpired: () => void
}) {
  const admin = role === 'admin'
  const canReview = role !== 'volunteer'
  const [view, setView] = useState<'pending' | 'members'>(canReview ? 'pending' : 'members')
  const [page, setPage] = useState(0)
  const [next, setNext] = useState<number | null>(null)
  const [items, setItems] = useState<Member[]>([])
  const [revision, refresh] = useState(0)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const invite = botLink ? botLink + '?startapp=team' : location.origin + location.pathname + '?team=1'
  useEffect(() => {
    let live = true
    setLoading(true)
    setItems([])
    setNext(null)
    setError('')
    async function load() {
      try {
        const data = await (await api('/staff/team?view=' + view + '&after_id=' + page)).json()
        if (live) {
          setItems(data.items)
          setNext(data.next)
        }
      } catch (e) {
        if (live) {
          if (e instanceof ApiError && e.status === 401) onExpired()
          else setError(message(e))
        }
      } finally {
        if (live) setLoading(false)
      }
    }
    void load()
    return () => {
      live = false
    }
  }, [view, page, revision, onExpired])
  async function save(event: FormEvent<HTMLFormElement>, member: Member) {
    event.preventDefault()
    if (busy) return
    const form = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    setNotice('')
    try {
      if (member.code) {
        await api(
          '/staff/team/requests/' + member.code + '/decision',
          post({ result: form.get('result') }, csrf),
        )
      } else {
        await submitAction(
          actor,
          csrf,
          '/staff/team/members/' + member.id + '/access',
          { disabled: !member.disabled, reason: form.get('reason') },
          'POST',
          'prcoins.team',
        )
      }
      setNotice('Изменение сохранено.')
      refresh((n) => n + 1)
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onExpired()
      else setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(invite)
      setNotice('Ссылка скопирована.')
    } catch {
      setNotice('Выделите и скопируйте ссылку в поле.')
    }
  }
  return (
    <div className={ui.panel}>
      {canReview && (
        <>
          <label>
            Ссылка для команды
            <input readOnly value={invite} onFocus={(e) => e.target.select()} />
          </label>
          <button type="button" onClick={copy}>
            Скопировать ссылку
          </button>
          <div className={ui.switches}>
            {(['pending', 'members'] as const).map((key) => (
              <button
                key={key}
                type="button"
                aria-pressed={view === key}
                onClick={() => {
                  setPage(0)
                  setView(key)
                  setNotice('')
                  refresh((n) => n + 1)
                }}
              >
                {key === 'pending' ? 'Заявки' : 'Сотрудники'}
              </button>
            ))}
          </div>
        </>
      )}
      {loading ? (
        <p role="status">Загружаем…</p>
      ) : (
        !error &&
        !items.length && <p>{view === 'pending' ? 'Ожидающих заявок нет.' : 'Список сотрудников пуст.'}</p>
      )}
      {items.map((member) => (
        <div key={member.id + ':' + view + ':' + member.disabled} className={ui.card}>
          <strong>{member.full_name ?? 'Профиль №' + member.id}</strong>
          <p>
            {roles[member.role]}
            {!member.code && (member.disabled ? ' · Доступ отключён' : ' · Доступ действует')}
          </p>
          {member.code && canReview && (
            <form onSubmit={(e) => save(e, member)} className={ui.panel}>
              {member.telegram_username && <p>@{member.telegram_username}</p>}
              <p>
                Номер заявки <b className={ui.code}>{member.code}</b>
              </p>
              <label>
                Решение
                <select name="result" defaultValue="" required>
                  <option value="" disabled>
                    Выберите решение
                  </option>
                  <option value="volunteer">Одобрить волонтёра</option>
                  {admin && <option value="organizer">Одобрить организатора</option>}
                  <option value="reject">Отклонить</option>
                </select>
              </label>
              <p>Перед одобрением сверьте номер с человеком по известному контакту.</p>
              <button disabled={busy} type="submit">
                Сохранить решение
              </button>
            </form>
          )}
          {!member.code && admin && (
            <form onSubmit={(e) => save(e, member)} className={ui.panel}>
              <label>
                Причина
                <input name="reason" required maxLength={500} />
              </label>
              <button disabled={busy} type="submit">
                {member.disabled ? 'Восстановить доступ' : 'Отключить на всех устройствах'}
              </button>
            </form>
          )}
        </div>
      ))}
      {next !== null && (
        <button type="button" onClick={() => setPage(next)}>
          Следующая страница
        </button>
      )}
      {page > 0 && (
        <button type="button" onClick={() => setPage(0)}>
          В начало списка
        </button>
      )}
      <button type="button" onClick={() => refresh((n) => n + 1)}>
        Обновить
      </button>
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
