import { useEffect, useRef } from 'react'

// Llama a `fn` cada `ms` y al volver a la ventana (casos recién exportados por la otra app).
export function usePolling(fn, ms) {
  const ref = useRef(fn)
  ref.current = fn
  useEffect(() => {
    const tick = () => {
      if (document.visibilityState === 'visible') ref.current()
    }
    const id = setInterval(tick, ms)
    window.addEventListener('focus', tick)
    return () => {
      clearInterval(id)
      window.removeEventListener('focus', tick)
    }
  }, [ms])
}

export function errorText(t, res) {
  const code = res?.error ?? 'generic'
  const text = t(`errors.${code}`)
  return text === `errors.${code}` ? t('errors.generic') : text
}
