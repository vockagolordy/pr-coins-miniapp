import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ApiError } from './session'
import { qrAction, scannedCode, states, validCode, windowTime, type QrCode } from './qr'
import styles from './Program.module.css'

interface Result {
  outcome: 'awarded' | 'already_awarded' | 'cancelled'
  transaction: { amount: number; cancel_reason: string | null }
  balance: number
}
export function Scanner({
  code,
  userId,
  csrf,
  onExpired,
}: {
  code: string | null
  userId: number
  csrf: string
  onExpired(): void
}) {
  const [preview, setPreview] = useState<QrCode | null>(null)
  const [result, setResult] = useState<Result | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [retry, setRetry] = useState(0)
  const [remaining, setRemaining] = useState(0)
  const [deadline, setDeadline] = useState(0)
  const alive = useRef(true)
  const scanning = useRef(false)
  const sdk = window.Telegram?.WebApp
  const native = sdk?.showScanQrPopup && sdk.isVersionAtLeast?.('6.4')

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
      if (scanning.current) window.Telegram?.WebApp?.closeScanQrPopup?.()
    }
  }, [])

  useEffect(() => {
    if (!deadline) return
    function update() {
      setRemaining(Math.max(0, Math.ceil((deadline - Date.now()) / 1000)))
    }
    update()
    const timer = window.setInterval(() => {
      update()
      if (Date.now() >= deadline) window.clearInterval(timer)
    }, 250)
    return () => clearInterval(timer)
  }, [deadline])

  useEffect(() => {
    if (code === null || result) return
    if (!validCode(code)) {
      setError('Некорректный QR-код.')
      return
    }
    let active = true
    let timer: number
    async function load(first: boolean) {
      try {
        const row: QrCode = await (await api('/qr/' + code)).json()
        if (active) {
          setPreview(row)
          timer = window.setTimeout(() => void load(false), 5000)
        }
      } catch (e) {
        if (!active) return
        if (e instanceof ApiError && e.status === 401) onExpired()
        else if (first) setError(e instanceof ApiError ? e.message : 'Не удалось загрузить пункт.')
        else timer = window.setTimeout(() => void load(false), 5000)
      }
    }
    setError('')
    void load(true)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [code, retry, result, onExpired])

  function read(raw: string) {
    const value = scannedCode(raw)
    if (!value) {
      setError('Это не QR-код пункта форума.')
      return
    }
    location.hash = 'scan/' + value
  }
  function openScanner() {
    try {
      scanning.current = true
      sdk?.showScanQrPopup?.({ text: 'Наведите камеру на QR пункта выдачи' }, (raw) => {
        scanning.current = false
        if (alive.current) read(raw)
        return true
      })
    } catch {
      scanning.current = false
      setError('Сканер недоступен. Вставьте ссылку с QR.')
    }
  }
  function manual(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    read(String(new FormData(event.currentTarget).get('code')))
  }
  async function claim() {
    setBusy(true)
    setError('')
    try {
      const reply = await qrAction<Result>(userId, csrf, '/qr/' + code + '/claim')
      if (alive.current) setResult(reply)
    } catch (e) {
      if (!alive.current) return
      if (e instanceof ApiError && e.status === 401) onExpired()
      else {
        setError(e instanceof ApiError ? e.message : 'Ответ не получен. Повторите подтверждение.')
        if (e instanceof ApiError && e.retryAfter) setDeadline(Date.now() + e.retryAfter * 1000)
      }
    } finally {
      if (alive.current) setBusy(false)
    }
  }
  return (
    <section className={styles.list}>
      {code === null ? (
        <>
          {native && (
            <button type="button" className={styles.primary} onClick={openScanner}>
              Сканировать QR
            </button>
          )}
          <form className={styles.editor} onSubmit={manual}>
            <label>
              Ссылка или код пункта
              <input name="code" required autoComplete="off" />
            </label>
            <button type="submit">Открыть пункт</button>
          </form>
        </>
      ) : (
        <>
          {preview && (
            <article>
              <small>{states[preview.status]}</small>
              <h3>{preview.title ?? 'Свободный код'}</h3>
              {preview.reward !== null && <strong>Награда · {preview.reward} коинов</strong>}
              <p>{windowTime(preview)}</p>
              {!result && preview.activity_id && (
                <button
                  type="button"
                  className={styles.primary}
                  onClick={claim}
                  disabled={busy || remaining > 0}
                >
                  {remaining ? 'Повторить через ' + remaining + ' с' : busy ? 'Проверяем…' : 'Получить баллы'}
                </button>
              )}
            </article>
          )}
          {!preview && !error && <p role="status">Загружаем пункт…</p>}
          {result && (
            <article role="status">
              <h3>
                {
                  {
                    awarded: 'Баллы начислены',
                    already_awarded: 'Баллы уже начислены',
                    cancelled: 'Начисление аннулировано',
                  }[result.outcome]
                }
              </h3>
              <p>Сумма · {result.transaction.amount}</p>
              {result.transaction.cancel_reason && <p>{result.transaction.cancel_reason}</p>}
              <strong>Ваш баланс · {result.balance}</strong>
              <a href="#wallet">Перейти в «Баллы»</a>
            </article>
          )}
          {error && !preview && validCode(code) && (
            <button type="button" onClick={() => setRetry((n) => n + 1)}>
              Повторить загрузку
            </button>
          )}
          <a href="#scan">Другой QR-код</a>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  )
}
