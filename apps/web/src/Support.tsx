import { type FormEvent, useState } from 'react'
import { useReport } from './Contest'
import ui from './Participant.module.css'
import styles from './Program.module.css'
import { api, ApiError, post, submitAction } from './session'

type Access = { actor: number; csrf: string; onExpired(): void }
type Question = {
  id: number
  question: string
  created_at: string
  answer: string | null
  participant_name?: string
  responder_name?: string | null
}
const date = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Europe/Moscow',
  dateStyle: 'short',
  timeStyle: 'short',
})
const pageSize = 20

function message(error: unknown, onExpired: () => void) {
  if (error instanceof ApiError) {
    if (error.status === 401) onExpired()
    return error.message
  }
  return 'Не удалось связаться с сервером. Повторите попытку.'
}

function MessageForm({
  access,
  path,
  label,
  button,
  onSaved,
}: {
  access: Access
  path: string
  label: string
  button: string
  onSaved(): void
}) {
  const [draft, setDraft] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function send(event: FormEvent) {
    event.preventDefault()
    if (saving || !draft.trim()) return
    setSaving(true)
    setError('')
    try {
      await submitAction<{ id: number }>(
        access.actor,
        access.csrf,
        path,
        { text: draft.trim() },
        'POST',
        'prcoins.questions',
      )
      setDraft('')
      onSaved()
    } catch (e) {
      setError(message(e, access.onExpired))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className={styles.editor} onSubmit={send}>
      <label>
        {label}
        <textarea
          rows={3}
          required
          maxLength={2000}
          disabled={saving}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      <button className={styles.primary} type="submit" disabled={saving || !draft.trim()}>
        {saving ? 'Отправляем…' : button}
      </button>
    </form>
  )
}

export function Questions({ access, staff = false }: { access: Access; staff?: boolean }) {
  const [answered, setAnswered] = useState(false)
  const [trail, setTrail] = useState<number[]>([])
  const [notice, setNotice] = useState('')
  const base = staff ? '/staff/questions' : '/me/questions'
  const query = new URLSearchParams({ limit: String(pageSize + 1) })
  const before = trail.at(-1)
  if (before) query.set('before_id', String(before))
  if (staff) query.set('answered', String(answered))
  const { data, error, refresh } = useReport<Question[]>(base + '?' + query, access.onExpired, 15000)

  function showAnswers(next: boolean) {
    setAnswered(next)
    setTrail([])
    setNotice('')
  }

  return (
    <div className={styles.list}>
      {staff ? (
        <div>
          <button type="button" aria-pressed={!answered} onClick={() => showAnswers(false)}>
            Ждут ответа
          </button>{' '}
          <button type="button" aria-pressed={answered} onClick={() => showAnswers(true)}>
            С ответом
          </button>{' '}
          <button type="button" onClick={refresh}>
            Обновить
          </button>
        </div>
      ) : (
        <>
          <MessageForm
            access={access}
            path={base}
            label="Ваш вопрос"
            button="Задать вопрос"
            onSaved={() => {
              setTrail([])
              setNotice('Вопрос отправлен организаторам.')
              refresh()
            }}
          />
          <h2>Мои вопросы</h2>
        </>
      )}
      {notice && (
        <p className={staff ? undefined : ui.notice} role="status">
          {notice}
        </p>
      )}
      {error && (
        <div>
          <p role="alert">{error}</p>
          <button type="button" onClick={refresh}>
            Повторить
          </button>
        </div>
      )}
      {!data && !error && <p role="status">Загружаем вопросы…</p>}
      {data?.length === 0 && (
        <p>{staff ? (answered ? 'Ответов пока нет.' : 'Новых вопросов нет.') : 'Вы ещё не задали вопрос.'}</p>
      )}
      {data?.slice(0, pageSize).map((item) => (
        <article key={item.id}>
          <small>
            {item.participant_name && <>{item.participant_name} · </>}
            {date.format(new Date(item.created_at))} МСК
          </small>
          <p>{item.question}</p>
          {item.answer ? (
            <div>
              <strong>
                {item.responder_name ? 'Ответ · ' + item.responder_name : 'Ответ организаторов'}
              </strong>
              <p>{item.answer}</p>
            </div>
          ) : staff ? (
            <MessageForm
              access={access}
              path={base + '/' + item.id + '/answer'}
              label="Ответ участнику"
              button="Отправить ответ"
              onSaved={() => {
                setNotice('Ответ отправлен.')
                refresh()
              }}
            />
          ) : (
            <small>Ожидает ответа</small>
          )}
        </article>
      ))}
      {(trail.length > 0 || (data && data.length > pageSize)) && (
        <div>
          {trail.length > 0 && (
            <button type="button" onClick={() => setTrail(trail.slice(0, -1))}>
              Предыдущая страница
            </button>
          )}{' '}
          {data && data.length > pageSize && (
            <button type="button" onClick={() => setTrail([...trail, data[pageSize - 1].id])}>
              Следующая страница
            </button>
          )}
        </div>
      )}
    </div>
  )
}

export function QuestionNotice({ csrf, onExpired }: Omit<Access, 'actor'>) {
  const { data, refresh } = useReport<Question[]>('/me/questions?unread=true&limit=1', onExpired, 15000)
  const [readId, setReadId] = useState(0)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const current = data?.[0]
  if (!current || current.id === readId) return null
  const { id, answer } = current

  async function read() {
    if (saving) return
    setSaving(true)
    setError('')
    try {
      await api('/me/questions/' + id + '/read', post({}, csrf))
      setReadId(id)
      refresh()
    } catch (e) {
      setError(message(e, onExpired))
    } finally {
      setSaving(false)
    }
  }

  return (
    <aside className={ui.notice + ' ' + ui.answerNotice}>
      <div role="status">
        <strong>Ответ на ваш вопрос</strong>
        <p>{answer}</p>
      </div>
      {error && <p role="alert">{error}</p>}
      <button type="button" disabled={saving} onClick={() => void read()}>
        Прочитано
      </button>
    </aside>
  )
}
