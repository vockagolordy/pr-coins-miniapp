import { submitAction } from './session'

export function qrAction<T>(actor: number, csrf: string, path: string, data: object = {}, method = 'POST') {
  return submitAction<T>(actor, csrf, path, data, method, 'prcoins.qr')
}

export interface QrCode {
  code: string
  url: string
  title: string | null
  reward: number | null
  activity_id: number | null
  status: 'free' | 'closed' | 'scheduled' | 'open' | 'expired'
  starts_at: string | null
  ends_at: string | null
}

export const states = {
  free: 'Свободный код',
  scheduled: 'Окно запланировано',
  open: 'Выдача открыта',
  closed: 'Выдача закрыта',
  expired: 'Окно завершилось',
}

const codePattern = /^[A-Za-z0-9_-]{1,128}$/
export function validCode(value: string | null) {
  return value !== null && codePattern.test(value)
}

export function scannedCode(value: string): string | null {
  const raw = value.trim()
  if (validCode(raw)) return raw
  try {
    const url = new URL(raw)
    if (url.origin !== location.origin || url.pathname !== location.pathname) return null
    const code = url.searchParams.get('qr')
    return validCode(code) ? code : null
  } catch {
    return null
  }
}

export function entryCode() {
  const query = new URLSearchParams(location.search)
  const start =
    query.get('tgWebAppStartParam') ??
    new URLSearchParams(window.Telegram?.WebApp?.initData).get('start_param')
  return query.get('qr') ?? (start?.startsWith('qr_') ? start.slice(3) : null)
}

const date = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Europe/Moscow',
  dateStyle: 'short',
  timeStyle: 'medium',
})
export function windowTime(qr: QrCode) {
  return qr.starts_at && qr.ends_at
    ? date.format(new Date(qr.starts_at)) + ' — ' + date.format(new Date(qr.ends_at)) + ' МСК'
    : ''
}
