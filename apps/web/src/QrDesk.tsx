import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from './session'
import { qrAction, states, windowTime, type QrCode } from './qr'
import form from './Program.module.css'
import styles from './QrDesk.module.css'

type Choice = { id: number; title: string }
type Mode = 'show' | 'assign' | 'start' | 'schedule'
type StaffQrCode = QrCode & { program_title: string | null }

function QrTitle({ qr }: { qr: StaffQrCode }) {
  return (
    <>
      <h3>{qr.title ?? 'Запасной QR'}</h3>
      {qr.program_title && qr.program_title !== qr.title && <p>{qr.program_title}</p>}
    </>
  )
}

function Assignment({ points, entries }: { points: Choice[]; entries: Choice[] }) {
  const [create, setCreate] = useState(!points.length)
  return (
    <>
      <label>
        Назначение
        <select
          name="target"
          value={create ? 'new' : 'existing'}
          onChange={(e) => setCreate(e.target.value === 'new')}
        >
          {points.length > 0 && <option value="existing">Существующий пункт</option>}
          <option value="new">Новый пункт</option>
        </select>
      </label>
      {create ? (
        <>
          <label>
            Название
            <input name="title" maxLength={250} required />
          </label>
          <label>
            Описание
            <textarea name="description" maxLength={5000} required />
          </label>
          <label>
            Тип
            <select name="kind">
              <option value="visit">Посещение</option>
              <option value="question">Вопрос</option>
              <option value="npk">Секция НПК</option>
              <option value="tour">Экскурсия</option>
            </select>
          </label>
          <label>
            Награда, коинов
            <input type="number" min="1" step="1" max={Number.MAX_SAFE_INTEGER} name="reward" required />
          </label>
          <label>
            Запись программы
            <select name="entry">
              <option value="">Самостоятельный пункт</option>
              {entries.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.title} · №{e.id}
                </option>
              ))}
            </select>
          </label>
        </>
      ) : (
        <label>
          Пункт
          <select name="point" required>
            {points.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} · №{p.id}
              </option>
            ))}
          </select>
        </label>
      )}
      <p>После назначения код навсегда останется за выбранным пунктом.</p>
    </>
  )
}

export function QrDesk({
  staff,
  actor,
  csrf,
  onExpired,
}: {
  staff: boolean
  actor: number
  csrf: string
  onExpired(): void
}) {
  const [codes, setCodes] = useState<StaffQrCode[] | null>(null)
  const [points, setPoints] = useState<Choice[]>([])
  const [entries, setEntries] = useState<Choice[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [mode, setMode] = useState<Mode>('show')
  const [refresh, setRefresh] = useState(0)
  const [busy, setBusy] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [imageError, setImageError] = useState(false)
  const [imageVersion, setImageVersion] = useState(0)
  const qr = codes?.find((c) => c.code === selected)
  const path = '/staff/qr/' + selected
  useEffect(() => {
    let active = true
    let timer: number
    async function load() {
      try {
        const list: StaffQrCode[] = await (await api('/staff/qr')).json()
        if (active) {
          setCodes(list)
          setLoadError('')
        }
      } catch (e) {
        if (active) {
          if (e instanceof ApiError && e.status === 401) onExpired()
          else setLoadError(e instanceof ApiError ? e.message : 'Не удалось обновить список кодов.')
        }
      } finally {
        if (active) timer = window.setTimeout(load, 5000)
      }
    }
    void load()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [refresh, onExpired])

  async function edit(code: string, action: Mode) {
    setError('')
    setNotice('')
    setImageError(false)
    if (action === 'assign') {
      setBusy(true)
      try {
        const [activities, program] = await Promise.all(
          ['/staff/activities', '/staff/program'].map(async (url) => (await api(url)).json()),
        )
        setPoints(activities)
        setEntries(program)
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) onExpired()
        else setError('Не удалось загрузить пункты. Повторите попытку.')
        return
      } finally {
        setBusy(false)
      }
    }
    setSelected(code)
    setMode(action)
    window.scrollTo(0, 0)
  }
  async function change(url: string, data: object, success: string, method = 'POST') {
    if (busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const updated = await qrAction<StaffQrCode>(actor, csrf, url, data, method)
      setCodes((prev) => [...(prev ?? []).filter((c) => c.code !== updated.code), updated])
      setMode('show')
      setSelected(updated.code)
      setImageError(false)
      setNotice(success)
      setRefresh((n) => n + 1)
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onExpired()
      else setError(e instanceof ApiError ? e.message : 'Ответ не получен. Повторите действие.')
    } finally {
      setBusy(false)
    }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const val = (key: string) => String(data.get(key) ?? '').trim()
    if (mode === 'assign') {
      const payload =
        val('target') === 'existing'
          ? { activity_id: Number(val('point')) }
          : {
              new_activity: {
                title: val('title'),
                description: val('description'),
                kind: val('kind'),
                reward: Number(val('reward')),
                program_item_id: val('entry') ? Number(val('entry')) : null,
              },
            }
      void change(path + '/assign', payload, 'Код назначен пункту.')
    } else if (mode === 'schedule') {
      if (val('end') <= val('start')) {
        setError('Окончание должно быть позже начала.')
        return
      }
      void change(
        path + '/schedule',
        { starts_at: val('start') + '+03:00', ends_at: val('end') + '+03:00' },
        'Расписание сохранено.',
        qr?.status === 'scheduled' ? 'PATCH' : 'POST',
      )
    } else if (mode === 'start')
      void change(path + '/start', { seconds: Number(val('seconds')) }, 'Выдача открыта.')
  }
  const image = path + '/image'
  const unavailable = new Set(codes?.map((c) => c.activity_id))
  return (
    <section className={form.list}>
      {loadError && (
        <div role="alert">
          {loadError}{' '}
          <button type="button" onClick={() => setRefresh((n) => n + 1)}>
            Обновить
          </button>
        </div>
      )}
      {!codes && !loadError && <p role="status">Загружаем QR-коды…</p>}
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      {qr ? (
        <>
          <article>
            <small>{states[qr.status]}</small>
            <QrTitle qr={qr} />
            {qr.reward !== null && <strong>Награда · {qr.reward} коинов</strong>}
            <p>{windowTime(qr)}</p>
            {mode === 'show' && (
              <>
                <img
                  className={styles.code}
                  key={imageVersion}
                  src={'/api/v1' + image + '?v=' + imageVersion}
                  alt={'QR для показа: ' + (qr.title ?? 'запасной код')}
                  onError={() => setImageError(true)}
                />
                {imageError && (
                  <button
                    type="button"
                    onClick={() => {
                      setImageError(false)
                      setImageVersion((n) => n + 1)
                    }}
                  >
                    Повторить загрузку QR
                  </button>
                )}
                <a href={'/api/v1' + image} download={'pr-coins-' + qr.code + '.png'}>
                  Скачать PNG
                </a>
                <label className={styles.url}>
                  Ссылка для передачи
                  <input readOnly value={qr.url} onFocus={(e) => e.target.select()} />
                </label>
              </>
            )}
          </article>
          {staff &&
            (mode === 'show' ? (
              <fieldset className={styles.actions} disabled={busy}>
                {qr.status === 'free' ? (
                  <button type="button" onClick={() => void edit(qr.code, 'assign')}>
                    Назначить пункту
                  </button>
                ) : qr.status === 'open' ? (
                  <button
                    type="button"
                    onClick={() => void change(path + '/stop', {}, 'Выдача остановлена.')}
                  >
                    Остановить выдачу
                  </button>
                ) : (
                  <>
                    <button type="button" onClick={() => void edit(qr.code, 'start')}>
                      Открыть выдачу
                    </button>
                    <button type="button" onClick={() => void edit(qr.code, 'schedule')}>
                      {qr.status === 'scheduled' ? 'Изменить расписание' : 'Запланировать'}
                    </button>
                    {qr.status === 'scheduled' && (
                      <button
                        type="button"
                        onClick={() => void change(path + '/schedule/cancel', {}, 'Расписание отменено.')}
                      >
                        Отменить расписание
                      </button>
                    )}
                  </>
                )}
              </fieldset>
            ) : (
              <form className={form.editor} key={mode + selected} onSubmit={submit}>
                <fieldset disabled={busy}>
                  {mode === 'assign' && (
                    <Assignment points={points.filter((p) => !unavailable.has(p.id))} entries={entries} />
                  )}
                  {mode === 'start' && (
                    <>
                      <label>
                        Длительность, секунд
                        <input type="number" name="seconds" min="1" max="2147483647" required />
                      </label>
                      {qr.status === 'scheduled' && (
                        <p>При запуске сейчас запланированное окно будет отменено.</p>
                      )}
                    </>
                  )}
                  {mode === 'schedule' && (
                    <>
                      <label>
                        Начало, МСК
                        <input
                          name="start"
                          type="datetime-local"
                          step="1"
                          defaultValue={qr.status === 'scheduled' ? qr.starts_at?.slice(0, 19) : ''}
                          required
                        />
                      </label>
                      <label>
                        Конец, МСК
                        <input
                          name="end"
                          type="datetime-local"
                          step="1"
                          defaultValue={qr.status === 'scheduled' ? qr.ends_at?.slice(0, 19) : ''}
                          required
                        />
                      </label>
                    </>
                  )}
                  <button type="submit" className={form.primary}>
                    {mode === 'assign'
                      ? 'Назначить'
                      : mode === 'start'
                        ? 'Запустить'
                        : 'Сохранить расписание'}
                  </button>{' '}
                  <button
                    type="button"
                    onClick={() => {
                      setMode('show')
                      setError('')
                    }}
                  >
                    Назад
                  </button>
                </fieldset>
              </form>
            ))}
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setSelected(null)
              setError('')
              setNotice('')
            }}
          >
            К списку QR
          </button>
        </>
      ) : (
        codes && (
          <>
            {staff && (
              <button
                type="button"
                disabled={busy}
                className={form.primary}
                onClick={() => void change('/staff/qr', {}, 'Запасной QR создан.')}
              >
                Создать запасной QR
              </button>
            )}
            {!codes.length && <p>Доступных кодов пока нет.</p>}
            {codes.map((c) => (
              <article key={c.code}>
                <small>{states[c.status]}</small>
                <QrTitle qr={c} />
                {c.activity_id === null && <small>{c.code}</small>}
                <p>{windowTime(c)}</p>
                <button type="button" onClick={() => void edit(c.code, 'show')}>
                  Показать QR
                </button>
              </article>
            ))}
          </>
        )
      )}
    </section>
  )
}
