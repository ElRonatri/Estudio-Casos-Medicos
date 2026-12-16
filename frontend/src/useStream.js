import { useEffect, useRef, useState } from 'react'
import { backend } from './api.js'

const POLL_MS = 150

// Sigue una respuesta en curso del backend (sondeo encadenado, nunca dos peticiones a la vez).
// onDone(res) recibe el último estado ({ result, error }).
export function useStream() {
  const [pending, setPending] = useState(null) // { id, text }
  const timer = useRef(null)
  const alive = useRef(true)

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
      clearTimeout(timer.current)
    }
  }, [])

  const follow = (id, onDone) => {
    let offset = 0
    let text = ''
    setPending({ id, text: '' })
    clearTimeout(timer.current)
    const tick = async () => {
      const res = await backend.getStream(id, offset)
      if (!alive.current) return
      if (!res.ok) {
        setPending(null)
        onDone({ error: res.error, result: null })
        return
      }
      if (res.text) {
        text += res.text
        offset = res.offset
        setPending({ id, text })
      }
      if (res.done) {
        setPending(null)
        onDone(res)
      } else {
        timer.current = setTimeout(tick, POLL_MS)
      }
    }
    timer.current = setTimeout(tick, POLL_MS)
  }

  const cancel = () => pending && backend.cancelStream(pending.id)
  return { pending, follow, cancel }
}
