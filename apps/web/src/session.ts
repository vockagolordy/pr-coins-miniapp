import { roles, type Role } from './navigation'

export interface Profile {
  id: number
  role: Role | null
  full_name: string | null
  registered_at: string | null
}

interface WebApp {
  initData: string
  ready(): void
  isVersionAtLeast?(version: string): boolean
  showScanQrPopup?(params: { text: string }, callback: (value: string) => boolean): void
  closeScanQrPopup?(): void
}
declare global {
  interface Window {
    Telegram?: { WebApp?: WebApp }
  }
}

const initialHash = new URLSearchParams(location.hash.slice(1))
const demo =
  import.meta.env.DEV &&
  import.meta.env.MODE === 'local-test' &&
  ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
let launch: Promise<string> | undefined

async function loadLaunchData() {
  if (import.meta.env.MODE === 'participant-preview') return ''
  if (demo && new URLSearchParams(location.search).has('telegram')) {
    return initialHash.get('demoData') ?? ''
  }
  if (initialHash.has('tgWebAppData')) sessionStorage.setItem('prcoins.telegram.launch', '1')
  if (!window.Telegram?.WebApp && sessionStorage.getItem('prcoins.telegram.launch') === '1') {
    await new Promise<void>((resolve, reject) => {
      const script = document.createElement('script')
      script.src = 'https://telegram.org/js/telegram-web-app.js'
      script.onload = () => resolve()
      script.onerror = () => reject(new Error('Не удалось загрузить Telegram. Повторите попытку.'))
      document.head.append(script)
    })
  }
  const app = window.Telegram?.WebApp
  app?.ready()
  return app?.initData ?? ''
}

export function launchData() {
  launch ??= loadLaunchData().catch((error) => {
    launch = undefined
    throw error
  })
  return launch
}

export const qrEntry =
  new URLSearchParams(location.search).has('qr') ||
  new URLSearchParams(location.search).get('tgWebAppStartParam')?.startsWith('qr_') === true

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public retryAfter?: number,
    public detail?: { post?: { status: string; reason?: string; cancel_reason?: string } },
  ) {
    super(message)
  }
}

export async function api(path: string, options: RequestInit = {}) {
  const result = await fetch('/api/v1' + path, {
    ...options,
    credentials: 'same-origin',
    cache: 'no-store',
    signal: options.signal ?? AbortSignal.timeout(7000),
  })
  if (!result.ok) {
    const body = await result.json().catch(() => null)
    throw new ApiError(
      result.status,
      body?.detail?.message ?? 'Не удалось выполнить запрос.',
      body?.detail?.retry_after,
      body?.detail,
    )
  }
  return result
}

export async function session(response: Response) {
  const profile: Profile = await response.json()
  const csrf = response.headers.get('X-CSRF-Token')
  if (!csrf || (profile.role !== null && !Object.hasOwn(roles, profile.role)))
    throw new Error('Некорректный ответ сервера.')
  return { profile, csrf }
}

export const post = (body: object, csrf?: string): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json', ...(csrf ? { 'X-CSRF-Token': csrf } : {}) },
  body: JSON.stringify(body),
})

export async function submitAction<T>(
  actor: number,
  csrf: string,
  path: string,
  data: object = {},
  method = 'POST',
  namespace = 'prcoins.posts',
): Promise<T> {
  const body = JSON.stringify(data)
  const slot = [namespace, actor, method, path].join(':')
  const stored = sessionStorage.getItem(slot)
  const pending = stored ? JSON.parse(stored) : null
  const key = pending?.body === body ? pending.key : crypto.randomUUID()
  sessionStorage.setItem(slot, JSON.stringify({ body, key }))
  const response = await api(path, {
    method,
    body,
    headers: {
      'Content-Type': 'application/json',
      'X-CSRF-Token': csrf,
      'Idempotency-Key': key,
    },
  })
  const result = await response.json()
  sessionStorage.removeItem(slot)
  return result
}
