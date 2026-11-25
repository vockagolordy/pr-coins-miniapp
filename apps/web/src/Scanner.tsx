import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ApiError } from './session'
import { qrAction, scannedCode, states, validCode, windowTime, type QrCode } from './qr'
import { coinLabel, ParticipantIcon } from './ParticipantIcon'
import ui from './Participant.module.css'

function nativeScanner() {
  const sdk = window.Telegram?.WebApp
  return sdk?.showScanQrPopup && sdk.isVersionAtLeast?.('6.4') ? sdk : undefined
}

export function ScanLink({ className }: { className: string }) {
  const open = useRef(false)
  useEffect(
    () => () => {
      if (open.current) window.Telegram?.WebApp?.closeScanQrPopup?.()
    },
    [],
  )
  return (
    <a
      href="#scan"
      className={className}
      onClick={(event) => {
        const sdk = nativeScanner()
        if (!sdk || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
        event.preventDefault()
        try {
          open.current = true
          sdk.showScanQrPopup?.({ text: 'Наведите камеру на QR-код волонтёра' }, (raw) => {
            if (open.current) location.hash = 'scan/' + (scannedCode(raw) ?? '!')
            open.current = false
            return true
          })
        } catch {
          open.current = false
          location.hash = 'scan'
        }
      }}
    >
      <ParticipantIcon name="scan" />
      Сканировать QR-код
    </a>
  )
}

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
  const sdk = nativeScanner()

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
    <section className={ui.scanPanel}>
      {code === null ? (
        <>
          {sdk && (
            <button type="button" className={ui.primaryLink} onClick={openScanner}>
              <ParticipantIcon name="scan" />
              Открыть камеру
            </button>
          )}
          <form onSubmit={manual}>
            <label className={ui.inputLabel}>
              Ссылка или код от волонтёра
              <input
                name="code"
                required
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
                placeholder="Вставьте ссылку или код"
              />
            </label>
            <button type="submit" className={sdk ? ui.neutralButton : ui.primaryLink}>
              Открыть пункт
            </button>
          </form>
          {import.meta.env.MODE === 'participant-preview' && (
            <a className={ui.sampleLink} href="#scan/PRKIT26">
              Попробовать на примере QR-кода
            </a>
          )}
        </>
      ) : result ? (
        <div className={ui.claimResult} role="status">
          <span className={ui.resultIcon}>
            <ParticipantIcon name={result.outcome === 'cancelled' ? 'help' : 'check'} />
          </span>
          <h2>
            {
              {
                awarded: 'Коины начислены',
                already_awarded: 'Вы уже получили эти коины',
                cancelled: 'Начисление аннулировано',
              }[result.outcome]
            }
          </h2>
          <p>{preview?.title}</p>
          {result.outcome === 'awarded' && (
            <strong className={ui.resultAmount}>+{result.transaction.amount} PR</strong>
          )}
          {result.transaction.cancel_reason && <p>{result.transaction.cancel_reason}</p>}
          <p>
            Ваш баланс · {result.balance} {coinLabel(result.balance)}
          </p>
          <a className={ui.primaryLink} href="#wallet">
            К моим коинам
          </a>
        </div>
      ) : (
        <>
          {preview && (
            <>
              <p className={ui.stateText}>{states[preview.status]}</p>
              <h2>{preview.title ?? 'Свободный код'}</h2>
              {preview.reward !== null && <strong className={ui.resultAmount}>+{preview.reward} PR</strong>}
              {windowTime(preview) && <p>{windowTime(preview)}</p>}
              {preview.activity_id && (
                <button
                  type="button"
                  className={ui.primaryLink}
                  onClick={claim}
                  disabled={busy || remaining > 0}
                >
                  {remaining
                    ? 'Повторить через ' + remaining + ' с'
                    : busy
                      ? 'Проверяем…'
                      : preview.status === 'open'
                        ? 'Получить коины'
                        : 'Проверить начисление'}
                </button>
              )}
            </>
          )}
          {!preview && !error && <p role="status">Загружаем пункт…</p>}
          {error && !preview && validCode(code) && (
            <button type="button" onClick={() => setRetry((n) => n + 1)}>
              Повторить загрузку
            </button>
          )}
          <a className={ui.sampleLink} href="#scan">
            Другой QR-код
          </a>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  )
}
