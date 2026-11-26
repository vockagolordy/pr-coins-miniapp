import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ApiError } from './session'
import styles from './Program.module.css'
import ui from './Participant.module.css'
import { coinLabel, ParticipantIcon } from './ParticipantIcon'

interface Point {
  id: number
  title: string
  description: string
  kind: string
  reward: number
  program_item_id: number | null
}
interface Entry {
  id: number
  title: string
  description: string
  location: string
  speaker: string | null
  starts_at: string
  ends_at: string | null
  date_only: boolean
  activities: Point[]
}
type Editor = { kind: 'entry'; row?: Entry } | { kind: 'point'; row?: Point }
const day = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  timeZone: 'Europe/Moscow',
})
const clock = new Intl.DateTimeFormat('ru-RU', {
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Europe/Moscow',
})
const kinds: Record<string, string> = {
  visit: 'Посещение',
  question: 'Вопрос',
  npk: 'Секция НПК',
  tour: 'Экскурсия',
}

function timeRange(entry: Entry) {
  if (entry.date_only) return 'Время уточняется'
  const start = new Date(entry.starts_at)
  if (!entry.ends_at) return clock.format(start) + ' МСК'
  const end = new Date(entry.ends_at)
  const endDay = day.format(start) === day.format(end) ? '' : day.format(end) + ', '
  return clock.format(start) + ' – ' + endDay + clock.format(end) + ' МСК'
}

const shortDay = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric',
  month: 'long',
  timeZone: 'Europe/Moscow',
})
const searchText = (value: string) => value.toLocaleLowerCase('ru').replaceAll('ё', 'е').trim()

function ParticipantProgram({ entries }: { entries: Entry[] }) {
  const [dateFilter, setDateFilter] = useState('')
  const [query, setQuery] = useState('')
  const dayKey = (entry: Entry) => day.format(new Date(entry.starts_at))
  const dates = new Map(entries.map((entry) => [dayKey(entry), shortDay.format(new Date(entry.starts_at))]))
  const matches = entries.filter(
    (entry) =>
      (!dateFilter || dayKey(entry) === dateFilter) &&
      searchText(
        [
          entry.title,
          entry.speaker,
          entry.location,
          entry.description,
          ...entry.activities.map((a) => a.title),
        ].join(' '),
      ).includes(searchText(query)),
  )
  if (!entries.length)
    return (
      <section className={ui.empty}>
        <span className={ui.emptyIcon}>
          <ParticipantIcon name="program" />
        </span>
        <div>
          <h2>Программа появится здесь</h2>
          <p>Организаторы добавят время, площадки и награды за участие.</p>
        </div>
      </section>
    )
  return (
    <div className={ui.program}>
      <div className={ui.programFilters}>
        <label className={ui.searchBox}>
          <ParticipantIcon name="search" />
          <input
            type="search"
            aria-label="Найти событие, спикера или площадку"
            placeholder="Событие, спикер или площадка"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <div className={ui.dayFilters} role="group" aria-label="День форума">
          <button type="button" aria-pressed={!dateFilter} onClick={() => setDateFilter('')}>
            Все дни
          </button>
          {[...dates].map(([key, value]) => (
            <button
              key={key}
              type="button"
              aria-pressed={dateFilter === key}
              onClick={() => setDateFilter(key)}
            >
              {value}
            </button>
          ))}
        </div>
      </div>
      {!matches.length && (
        <div className={ui.empty} role="status">
          <div>
            <h3>Событий не найдено</h3>
            <button
              type="button"
              className={ui.textButton}
              onClick={() => {
                setQuery('')
                setDateFilter('')
              }}
            >
              Сбросить поиск и фильтры
            </button>
          </div>
        </div>
      )}
      {matches.map((entry, index) => (
        <section key={entry.id}>
          {(!index || dayKey(matches[index - 1]) !== dayKey(entry)) && (
            <div className={ui.dayHeading}>
              <h2>{shortDay.format(new Date(entry.starts_at))}</h2>
              <small>Время МСК</small>
            </div>
          )}
          <details className={ui.event}>
            <summary>
              <span className={ui.eventTime}>
                {!entry.date_only && clock.format(new Date(entry.starts_at))}
                {entry.ends_at && (
                  <small>
                    {dayKey(entry) === day.format(new Date(entry.ends_at))
                      ? ''
                      : shortDay.format(new Date(entry.ends_at)) + ' · '}
                    {clock.format(new Date(entry.ends_at))}
                  </small>
                )}
              </span>
              <span className={ui.eventInfo}>
                <strong>{entry.title}</strong>
                <small>
                  {entry.date_only && 'Время уточняется · '}
                  {entry.location}
                  {entry.speaker && ' · ' + entry.speaker}
                </small>
              </span>
              {!!entry.activities.length && (
                <span className={ui.rewardTag}>
                  <ParticipantIcon name="coins" />
                  {entry.activities.length === 1 ? '+' + entry.activities[0].reward + ' PR' : 'За коины'}
                </span>
              )}
              <span className={ui.disclosure}>
                <ParticipantIcon name="next" />
              </span>
            </summary>
            <div className={ui.eventBody}>
              {entry.description && <p className={styles.description}>{entry.description}</p>}
              {entry.activities.length ? (
                <ul>
                  {entry.activities.map((a) => (
                    <li key={a.id}>
                      <span>{a.title}</span>
                      <b>
                        +{a.reward} {coinLabel(a.reward)}
                      </b>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>Без начисления коинов.</p>
              )}
              {entry.activities.some((a) => a.kind === 'npk') && (
                <p>Для всех секций НПК действует один QR. Коины начисляются один раз на участника.</p>
              )}
            </div>
          </details>
        </section>
      ))}
    </div>
  )
}

function RecordEditor({
  editor,
  entries,
  csrf,
  onSaved,
  onCancel,
  onExpired,
}: {
  editor: Editor
  entries: Entry[]
  csrf: string
  onSaved(): void
  onCancel(): void
  onExpired(): void
}) {
  const entry = editor.kind === 'entry' ? editor.row : undefined
  const point = editor.kind === 'point' ? editor.row : undefined
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const attempt = useRef({ body: '', key: '' })
  const initial: Record<string, string> = {
    title: editor.row?.title ?? '',
    description: editor.row?.description ?? '',
    location: entry?.location ?? '',
    speaker: entry?.speaker ?? '',
    date: entry?.starts_at.slice(0, 10) ?? '',
    start_time: entry && !entry.date_only ? entry.starts_at.slice(11, 16) : '',
    ends_at: entry?.ends_at?.slice(0, 16) ?? '',
    kind: point?.kind ?? 'visit',
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving) return
    const fields = new FormData(event.currentTarget)
    const body: Record<string, string | number | boolean | null> = {}
    for (const [key, input] of fields) {
      if (key === 'date' || key === 'start_time') continue
      const value = String(input).trim()
      if (editor.row && value === initial[key]) continue
      const optional =
        ['speaker', 'program_item_id', 'ends_at'].includes(key) ||
        (key === 'description' && editor.kind === 'entry')
      if (!value && !optional) {
        setError('Заполните обязательные поля.')
        return
      }
      if (key === 'ends_at') body[key] = value ? value + ':00+03:00' : null
      else if (key === 'reward' || key === 'program_item_id') body[key] = value ? Number(value) : null
      else if (key === 'description') body[key] = value
      else body[key] = value || null
    }
    if (editor.kind === 'entry') {
      const date = String(fields.get('date'))
      const startTime = String(fields.get('start_time'))
      if (!entry || date !== initial.date || startTime !== initial.start_time) {
        body.starts_at = date + 'T' + (startTime || '00:00') + ':00+03:00'
        body.date_only = !startTime
      }
      const end = Object.hasOwn(body, 'ends_at') ? body.ends_at : entry?.ends_at
      if (end && !startTime) {
        setError('Для окончания укажите время начала.')
        return
      }
      if (end && new Date(String(end)) <= new Date(String(body.starts_at ?? entry?.starts_at))) {
        setError('Окончание должно быть позже начала.')
        return
      }
    }
    if (!Object.keys(body).length) {
      onCancel()
      return
    }
    const json = JSON.stringify(body)
    if (attempt.current.body !== json) attempt.current = { body: json, key: crypto.randomUUID() }
    setSaving(true)
    setError('')
    try {
      const path = editor.kind === 'entry' ? '/staff/program' : '/staff/activities'
      await api(path + (editor.row ? '/' + editor.row.id : ''), {
        method: editor.row ? 'PATCH' : 'POST',
        body: json,
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrf,
          'Idempotency-Key': attempt.current.key,
        },
      })
      onSaved()
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onExpired()
      else setError(e instanceof ApiError ? e.message : 'Ответ сервера не получен. Повторите сохранение.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className={styles.editor} onSubmit={submit}>
      <h2>
        {editor.row ? 'Редактирование' : 'Создание'} {editor.kind === 'entry' ? 'записи' : 'пункта'}
      </h2>
      <fieldset disabled={saving}>
        <label>
          Название
          <input name="title" required maxLength={250} defaultValue={initial.title} />
        </label>
        <label>
          Описание
          <textarea
            name="description"
            required={editor.kind === 'point'}
            maxLength={5000}
            defaultValue={initial.description}
          />
        </label>
        {editor.kind === 'entry' ? (
          <>
            <label>
              Место
              <input name="location" required maxLength={250} defaultValue={initial.location} />
            </label>
            <label>
              Спикер (при наличии)
              <input name="speaker" maxLength={250} defaultValue={initial.speaker} />
            </label>
            <label>
              Дата
              <input type="date" name="date" required defaultValue={initial.date} />
            </label>
            <label>
              Начало, МСК (если известно)
              <input type="time" name="start_time" defaultValue={initial.start_time} />
            </label>
            <label>
              Окончание, МСК (если известно)
              <input type="datetime-local" name="ends_at" defaultValue={initial.ends_at} />
            </label>
          </>
        ) : (
          <>
            <label>
              Тип пункта
              <select name="kind" defaultValue={initial.kind}>
                {point && !Object.hasOwn(kinds, point.kind) && <option>{point.kind}</option>}
                {Object.entries(kinds).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            {point ? (
              <p>
                Награда: {point.reward} ·{' '}
                {entries.find((e) => e.id === point.program_item_id)?.title ?? 'Самостоятельный пункт'}
              </p>
            ) : (
              <>
                <label>
                  Награда, коинов
                  <input
                    name="reward"
                    type="number"
                    min="1"
                    max={Number.MAX_SAFE_INTEGER}
                    step="1"
                    required
                  />
                </label>
                <label>
                  Запись программы
                  <select name="program_item_id" defaultValue="">
                    <option value="">Самостоятельный пункт</option>
                    {entries.map((e) => (
                      <option key={e.id} value={e.id}>
                        {day.format(new Date(e.starts_at))} · {timeRange(e)} · {e.title}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <button type="submit" className={styles.primary}>
          {saving ? 'Сохраняем…' : 'Сохранить'}
        </button>{' '}
        <button type="button" onClick={onCancel}>
          Отмена
        </button>
      </fieldset>
    </form>
  )
}

export function Program({
  view,
  staff,
  csrf,
  onExpired,
}: {
  view: 'program' | 'points'
  staff: boolean
  csrf: string
  onExpired(): void
}) {
  const [data, setData] = useState<{ entries: Entry[]; points: Point[] } | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [version, setVersion] = useState(0)
  const [editor, setEditor] = useState<Editor | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(7000)])
    setError('')
    setData(null)
    Promise.all([
      api(staff ? '/staff/program' : '/program', { signal }).then((r) => r.json() as Promise<Entry[]>),
      view === 'points' ? api('/staff/activities', { signal }).then((r) => r.json() as Promise<Point[]>) : [],
    ])
      .then(([entries, points]) => {
        if (!controller.signal.aborted) setData({ entries, points })
      })
      .catch((e) => {
        if (controller.signal.aborted) return
        if (e instanceof ApiError && e.status === 401) onExpired()
        else setError(e instanceof ApiError ? e.message : 'Не удалось загрузить данные.')
      })
    return () => controller.abort()
  }, [view, staff, version, onExpired])

  if (error)
    return (
      <div>
        <p role="alert">{error}</p>
        <button type="button" onClick={() => setVersion((v) => v + 1)}>
          Повторить
        </button>
      </div>
    )
  if (!data) return <p role="status">Загружаем данные…</p>
  if (!staff && view === 'program') return <ParticipantProgram entries={data.entries} />
  if (editor)
    return (
      <RecordEditor
        editor={editor}
        entries={data.entries}
        csrf={csrf}
        onExpired={onExpired}
        onSaved={() => {
          setEditor(null)
          setNotice('Изменения сохранены.')
          setVersion((v) => v + 1)
        }}
        onCancel={() => setEditor(null)}
      />
    )
  function open(next: Editor) {
    setNotice('')
    setEditor(next)
    window.scrollTo(0, 0)
  }
  return (
    <section className={styles.list}>
      {notice && <p role="status">{notice}</p>}
      {staff && (
        <button
          type="button"
          className={styles.primary}
          onClick={() => open({ kind: view === 'program' ? 'entry' : 'point' })}
        >
          {view === 'program' ? 'Добавить запись' : 'Добавить пункт'}
        </button>
      )}
      {view === 'program' ? (
        <>
          {!data.entries.length && <p>Программа пока пуста.</p>}
          {data.entries.map((entry, i) => (
            <div key={entry.id}>
              {(i === 0 || entry.starts_at.slice(0, 10) !== data.entries[i - 1].starts_at.slice(0, 10)) && (
                <h2>{day.format(new Date(entry.starts_at))}</h2>
              )}
              <article>
                <small>
                  {timeRange(entry)} · {entry.location}
                </small>
                <h3>{entry.title}</h3>
                {entry.speaker && <p>Спикер · {entry.speaker}</p>}
                {entry.description && <p className={styles.description}>{entry.description}</p>}
                {entry.activities.length ? (
                  <ul>
                    {entry.activities.map((a) => (
                      <li key={a.id}>
                        {a.title}
                        <strong>+{a.reward}</strong>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <small>Без начисления баллов</small>
                )}
                {entry.activities.some((a) => a.kind === 'npk') && (
                  <p>Для всех секций НПК действует один QR. Коины начисляются один раз на участника.</p>
                )}
                {staff && (
                  <button type="button" onClick={() => open({ kind: 'entry', row: entry })}>
                    Редактировать запись
                  </button>
                )}
              </article>
            </div>
          ))}
        </>
      ) : (
        <>
          {!data.points.length && <p>Пунктов выдачи пока нет.</p>}
          {data.points.map((point) => (
            <article key={point.id}>
              <small>
                {kinds[point.kind] ?? point.kind} ·{' '}
                {data.entries.find((e) => e.id === point.program_item_id)?.title ?? 'Самостоятельный пункт'}
              </small>
              <h3>{point.title}</h3>
              <p>{point.description}</p>
              <strong>Награда · {point.reward}</strong>
              <div>
                <button type="button" onClick={() => open({ kind: 'point', row: point })}>
                  Редактировать пункт
                </button>
              </div>
            </article>
          ))}
        </>
      )}
    </section>
  )
}
