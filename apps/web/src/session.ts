import { roles, type Role } from './navigation'

export interface Profile {
  id: number
  role: Role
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
    )
  }
  return result
}

export async function session(response: Response) {
  const profile: Profile = await response.json()
  const csrf = response.headers.get('X-CSRF-Token')
  if (!csrf || !Object.hasOwn(roles, profile.role)) throw new Error('Некорректный ответ сервера.')
  return { profile, csrf }
}

export const post = (body: object, csrf?: string): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json', ...(csrf ? { 'X-CSRF-Token': csrf } : {}) },
  body: JSON.stringify(body),
})
