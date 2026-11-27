import { type FormEvent, type Ref, useRef, useState } from 'react'
import { useReport } from './Contest'
import { ParticipantIcon } from './ParticipantIcon'
import ui from './Participant.module.css'
import styles from './Program.module.css'
import help from './Support.module.css'
import { api, ApiError, post, submitAction } from './session'

type Access = { actor: number; csrf: string; onExpired(): void }
type Question = {
  id: number
  question: string
  created_at: string
  answer: string | null
  answered_at?: string | null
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
  participant = false,
  fieldRef,
}: {
  access: Access
  path: string
  label: string
  button: string
  onSaved(): void
  participant?: boolean
  fieldRef?: Ref<HTMLTextAreaElement>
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
    <form className={participant ? help.form : styles.editor} onSubmit={send} aria-busy={saving}>
      <label>
        {label}
        <textarea
          ref={fieldRef}
          rows={3}
          required
          maxLength={2000}
          disabled={saving}
          placeholder={participant ? 'Например, после сканирования не появились коины.' : undefined}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      <button
        className={participant ? ui.primaryLink : styles.primary}
        type="submit"
        disabled={saving || !draft.trim()}
      >
        {saving ? 'Отправляем…' : button}
      </button>
    </form>
  )
}

function CommonQuestions({ onAsk }: { onAsk(): void }) {
  return (
    <section className={help.common} aria-labelledby="common-questions">
      <div className={help.commonHead}>
        <h2 id="common-questions">Общие вопросы</h2>
        <button type="button" className={help.askLink} aria-haspopup="dialog" aria-controls="ask-dialog" onClick={onAsk}>
          Задать вопрос
        </button>
      </div>
      <div className={help.faqItem}>
        <h3>Как получить коины на форуме?</h3>
        <p>
          После выступления подойдите к волонтёру, сканируйте QR-код и подтвердите получение. За одно и то же
          действие коины начисляются один раз.
        </p>
        <a href="#scan">Открыть сканер</a>
      </div>
      <div className={help.faqItem}>
        <h3>Когда придут коины за публикацию?</h3>
        <p>
          Отправьте ссылку на клип или сторис ВКонтакте с отметкой форума. После проверки результат появится в
          истории начислений.
        </p>
        <a href="#wallet/post">Отправить публикацию</a>
      </div>
      <div className={help.faqItem}>
        <h3>Что делать, если код не читается?</h3>
        <p>Попросите волонтёра показать код ещё раз или дать ссылку. Её можно вставить в сканере.</p>
      </div>
    </section>
  )
}

function ParticipantQuestion({ item }: { item: Question }) {
  return (
    <article className={help.thread}>
      <div className={help.meta}>
        <time dateTime={item.created_at}>{date.format(new Date(item.created_at))} МСК</time>
        <span className={help.status} data-answered={Boolean(item.answer)}>
          {item.answer ? 'Есть ответ' : 'Ожидает ответа'}
        </span>
      </div>
      <p className={help.question}>{item.question}</p>
      {item.answer && (
        <div className={help.answer}>
          <strong>Ответ организаторов</strong>
          <p>{item.answer}</p>
          {item.answered_at && (
            <time dateTime={item.answered_at}>{date.format(new Date(item.answered_at))} МСК</time>
          )}
        </div>
      )}
    </article>
  )
}

export function Questions({ access, staff = false }: { access: Access; staff?: boolean }) {
  const [answered, setAnswered] = useState(false)
  const [trail, setTrail] = useState<number[]>([])
  const [notice, setNotice] = useState('')
  const inboxHeading = useRef<HTMLHeadingElement>(null)
  const questionDialog = useRef<HTMLDialogElement>(null)
  const questionField = useRef<HTMLTextAreaElement>(null)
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

  const questions = (
    <>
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
        <p className={staff ? undefined : help.empty}>
          {staff ? (answered ? 'Ответов пока нет.' : 'Новых вопросов нет.') : 'Вы ещё не задали вопрос.'}
        </p>
      )}
      {data?.slice(0, pageSize).map((item) =>
        staff ? (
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
            ) : (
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
            )}
          </article>
        ) : (
          <ParticipantQuestion key={item.id} item={item} />
        ),
      )}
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
    </>
  )

  if (staff)
    return (
      <div className={styles.list}>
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
        {notice && <p role="status">{notice}</p>}
        {questions}
      </div>
    )

  return (
    <div className={help.layout}>
      <CommonQuestions
        onAsk={() => {
          questionDialog.current?.showModal()
          questionField.current?.focus({ preventScroll: true })
        }}
      />
      <section className={help.inbox} aria-labelledby="my-questions">
        <h2 id="my-questions" ref={inboxHeading} tabIndex={-1}>
          Мои вопросы
        </h2>
        {notice && (
          <p className={help.receipt} role="status">
            <ParticipantIcon name="check" />
            {notice}
          </p>
        )}
        {questions}
      </section>
      <dialog
        ref={questionDialog}
        id="ask-dialog"
        className={help.dialog}
        aria-labelledby="ask-heading"
        aria-describedby="ask-intro"
        onClick={(event) => {
          if (event.target === event.currentTarget) event.currentTarget.close()
        }}
      >
        <div className={help.dialogBody}>
          <div className={help.dialogHead}>
            <h2 id="ask-heading">Задать вопрос</h2>
            <button type="button" className={help.close} aria-label="Закрыть" onClick={() => questionDialog.current?.close()}>
              <ParticipantIcon name="close" />
            </button>
          </div>
          <p id="ask-intro" className={help.intro}>
            {import.meta.env.MODE === 'participant-preview'
              ? 'В демоверсии обращение сохранится только в этой вкладке.'
              : 'Ответ организаторов появится в разделе «Мои вопросы».'}
          </p>
          <MessageForm
            participant
            fieldRef={questionField}
            access={access}
            path={base}
            label="Ваш вопрос"
            button="Отправить вопрос"
            onSaved={() => {
              setTrail([])
              setNotice(
                import.meta.env.MODE === 'participant-preview'
                  ? 'Вопрос сохранён в демоверсии.'
                  : 'Вопрос отправлен организаторам.',
              )
              if (questionDialog.current?.open) {
                questionDialog.current.close()
                inboxHeading.current?.focus()
              }
              refresh()
            }}
          />
        </div>
      </dialog>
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
