import { useEffect, useRef, type ReactNode } from 'react'
import { ParticipantIcon } from './ParticipantIcon'
import type { Profile } from './session'
import ui from './Participant.module.css'

const tabs = { wallet: 'Мои коины', program: 'Программа', top: 'Рейтинг' } as const
type Tab = keyof typeof tabs

export function ParticipantLayout({
  profile,
  active,
  page,
  title,
  intro,
  back,
  children,
}: {
  profile?: Profile
  active?: Tab
  page: string
  title: string
  intro?: string
  back?: Tab
  children: ReactNode
}) {
  const heading = useRef<HTMLHeadingElement>(null)
  const previous = useRef(page)
  useEffect(() => {
    if (previous.current !== page) {
      heading.current?.focus({ preventScroll: true })
      window.scrollTo(0, 0)
    }
    previous.current = page
    document.title = title + ' · PRКИТ 2026'
  }, [page, title])
  const name = profile?.full_name?.trim() ?? ''
  const initials = name
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => word.charAt(0))
    .join('')
  const wordmark = (
    <>
      <span className={ui.brandMark} aria-hidden="true" />
      <span className={ui.brandName}>PRКИТ</span>
      <span className={ui.brandYear}>2026</span>
    </>
  )
  return (
    <div className={ui.frame}>
      <header className={ui.header}>
        <div className={ui.headerInner}>
          {active ? (
            <a href="#wallet" className={ui.brand} aria-label="PRКИТ 2026, мои коины">
              {wordmark}
            </a>
          ) : (
            <div className={ui.brand}>{wordmark}</div>
          )}
          {active && (
            <nav className={ui.nav} aria-label="Разделы участника">
              {(Object.keys(tabs) as Tab[]).map((key) => (
                <a key={key} href={'#' + key} aria-current={active === key ? 'page' : undefined}>
                  <ParticipantIcon name={key} />
                  <span>{tabs[key]}</span>
                </a>
              ))}
            </nav>
          )}
          {active && (
            <div className={ui.account}>
              <a
                className={ui.help}
                href="#help"
                aria-label="Помощь"
                aria-current={page === 'help' ? 'page' : undefined}
              >
                <ParticipantIcon name="help" />
                <span>Помощь</span>
              </a>
              {name && (
                <span className={ui.avatar} title={name} aria-label={name} role="img">
                  {initials}
                </span>
              )}
            </div>
          )}
        </div>
      </header>
      <main className={ui.main} data-narrow={Boolean(back) || !active} data-tabs={Boolean(active)}>
        {back && (
          <a href={'#' + back} className={ui.back}>
            <ParticipantIcon name="back" />
            {tabs[back]}
          </a>
        )}
        <div className={ui.pageHeader}>
          <div>
            <h1 ref={heading} tabIndex={-1}>
              {title}
            </h1>
            {intro && <p>{intro}</p>}
          </div>
          {page === 'wallet' && profile?.registered_at && (
            <span className={ui.eventDates}>
              <ParticipantIcon name="program" />
              28 ноября — 1 декабря
            </span>
          )}
        </div>
        {children}
      </main>
    </div>
  )
}

export function ParticipantHelp({ children }: { children: ReactNode }) {
  return (
    <div className={ui.helpList}>
      {children}
      <section>
        <h2>Как получить коины на форуме?</h2>
        <p>
          После выступления подойдите к волонтёру, сканируйте QR-код и подтвердите получение. За одно и то же
          действие коины начисляются один раз.
        </p>
        <a href="#scan">Открыть сканер</a>
      </section>
      <section>
        <h2>Когда придут коины за публикацию?</h2>
        <p>
          Отправьте ссылку на клип или сторис ВКонтакте с отметкой форума. После проверки результат появится в
          истории начислений.
        </p>
        <a href="#wallet/post">Отправить публикацию</a>
      </section>
      <section>
        <h2>Что делать, если код не читается?</h2>
        <p>Попросите волонтёра показать код ещё раз или дать ссылку. Её можно вставить в сканере.</p>
      </section>
    </div>
  )
}
