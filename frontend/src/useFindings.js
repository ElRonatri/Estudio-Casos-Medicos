import { useEffect, useState } from 'react'
import { backend } from './api.js'

// Revisión en vivo (con pausa de 300 ms) de un texto que se está escribiendo.
export function useFindings(text, enabled = true) {
  const [findings, setFindings] = useState([])
  useEffect(() => {
    if (!enabled || !text.trim()) {
      setFindings([])
      return
    }
    let alive = true
    const id = setTimeout(async () => {
      const res = await backend.checkText(text)
      if (alive && res.ok) setFindings(res.findings)
    }, 300)
    return () => {
      alive = false
      clearTimeout(id)
    }
  }, [text, enabled])
  return findings
}
