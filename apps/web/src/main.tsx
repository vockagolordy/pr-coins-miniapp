import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import styles from './App.module.css'

function App() {
  const [status, setStatus] = useState('Проверяем подключение…')
  useEffect(() => {
    const controller = new AbortController()
    async function check() {
      try {
        const response = await fetch('/health/ready', { signal: controller.signal })
        const data = await response.json()
        setStatus(response.ok && data.status === 'ready' ? 'API и база данных доступны' : 'Сервис не готов')
      } catch {
        if (!controller.signal.aborted) setStatus('Не удалось проверить подключение')
      }
    }
    void check()
    return () => controller.abort()
  }, [])
  return <main className={styles.panel}><h1>Пиар-коины</h1><p role="status">{status}</p></main>
}

createRoot(document.getElementById('root')!).render(<App />)
