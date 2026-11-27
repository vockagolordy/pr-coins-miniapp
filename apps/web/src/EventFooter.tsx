import styles from './EventFooter.module.css'

export function EventFooter() {
  return (
    <footer className={styles.footer} aria-label="О форуме PRКИТ">
      <div className={styles.inner}>
        <div className={styles.event}>
          <a href="https://prkitspb.ru/" target="_blank" rel="noopener noreferrer" aria-label="PRКИТ 2026 — сайт форума">
            PRКИТ 2026
          </a>
          <span>28 ноября — 1 декабря</span>
        </div>
        <div className={styles.resources}>
          <a href="https://t.me/forum_prkit" target="_blank" rel="noopener noreferrer" aria-label="Telegram форума">
            Telegram
          </a>
          <span>
            Разработка:{' '}
            <a href="https://github.com/vockagolordy" target="_blank" rel="noopener noreferrer">
              vockagolordy
            </a>
          </span>
        </div>
      </div>
    </footer>
  )
}
