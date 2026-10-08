import { useCallback, useEffect, useRef, useState } from 'react'
import { streamChat } from '../api/client'
import type { ChatDone, ChatMeta, Source } from '../api/types'

export interface UiMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: 'streaming' | 'done' | 'error'
  sources?: Source[]
  meta?: ChatMeta
  done?: ChatDone
  error?: string
}

const STORAGE_KEY = 'arel-asistan-chat'

interface Stored {
  sessionId: string | null
  messages: UiMessage[]
}

function load(): Stored {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as Stored
      // Yarım kalmış akışları hata olarak işaretle
      parsed.messages = parsed.messages.map((m) =>
        m.status === 'streaming' ? { ...m, status: 'error', error: 'Bağlantı kesildi.' } : m,
      )
      return parsed
    }
  } catch {
    /* yoksay */
  }
  return { sessionId: null, messages: [] }
}

const newId = () => Math.random().toString(36).slice(2, 10)

/** Sohbet durumunu ve SSE akışını yönetir. */
export function useChat() {
  const initial = useRef(load())
  const [messages, setMessages] = useState<UiMessage[]>(initial.current.messages)
  const [sessionId, setSessionId] = useState<string | null>(initial.current.sessionId)
  const [busy, setBusy] = useState(false)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ sessionId, messages }))
    } catch {
      /* depolama dolu/erişilemez */
    }
  }, [sessionId, messages])

  const update = useCallback((id: string, patch: (m: UiMessage) => UiMessage) => {
    setMessages((list) => list.map((m) => (m.id === id ? patch(m) : m)))
  }, [])

  const send = useCallback(
    async (question: string) => {
      const text = question.trim()
      if (!text || busy) return
      const assistantId = newId()
      setMessages((list) => [
        ...list,
        { id: newId(), role: 'user', content: text, status: 'done' },
        { id: assistantId, role: 'assistant', content: '', status: 'streaming' },
      ])
      setBusy(true)
      const controller = new AbortController()
      abortRef.current = controller
      try {
        await streamChat(
          text,
          sessionId,
          {
            onSession: (sid) => setSessionId(sid),
            onMeta: (meta) => update(assistantId, (m) => ({ ...m, meta })),
            onToken: (chunk) => update(assistantId, (m) => ({ ...m, content: m.content + chunk })),
            onSources: (sources) => update(assistantId, (m) => ({ ...m, sources })),
            onDone: (done) => update(assistantId, (m) => ({ ...m, done, status: 'done' })),
            onError: (error) => update(assistantId, (m) => ({ ...m, error, status: 'error' })),
          },
          controller.signal,
        )
        update(assistantId, (m) => (m.status === 'streaming' ? { ...m, status: 'done' } : m))
      } catch (err) {
        const aborted = err instanceof DOMException && err.name === 'AbortError'
        update(assistantId, (m) => ({
          ...m,
          status: aborted ? 'done' : 'error',
          error: aborted ? undefined : 'Sunucuya ulaşılamadı. Lütfen biraz sonra tekrar deneyin.',
          content: aborted && !m.content ? '_(Cevap durduruldu.)_' : m.content,
        }))
      } finally {
        setBusy(false)
        abortRef.current = null
      }
    },
    [busy, sessionId, update],
  )

  const stop = useCallback(() => abortRef.current?.abort(), [])

  const reset = useCallback(() => {
    abortRef.current?.abort()
    setMessages([])
    setSessionId(null)
  }, [])

  return { messages, sessionId, busy, send, stop, reset }
}
