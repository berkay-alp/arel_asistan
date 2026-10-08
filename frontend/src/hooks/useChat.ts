import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { streamChat } from '../api/client'
import type { ChatDone, ChatMeta, Program, Source } from '../api/types'

export interface UiMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: 'streaming' | 'done' | 'error'
  sources?: Source[]
  suggestions?: string[]
  meta?: ChatMeta
  done?: ChatDone
  error?: string
}

export interface Conversation {
  id: string
  title: string
  sessionId: string | null
  messages: UiMessage[]
  updatedAt: number
}

interface Stored {
  activeId: string | null
  conversations: Conversation[]
}

// Sohbet geçmişi yalnızca bu tarayıcıda saklanır (sunucudaki oturum kimliğiyle takip soruları sürer)
const STORAGE_KEY = 'arel-asistan-sohbetler'
const MAX_CONVERSATIONS = 30

const newId = () => Math.random().toString(36).slice(2, 10)

function load(): Stored {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as Stored
      // Yarım kalmış akışları hata olarak işaretle
      parsed.conversations = parsed.conversations.map((c) => ({
        ...c,
        messages: c.messages.map((m) =>
          m.status === 'streaming' ? { ...m, status: 'error' as const, error: 'Bağlantı kesildi.' } : m,
        ),
      }))
      return parsed
    }
  } catch {
    /* bozuk kayıt: sıfırdan başla */
  }
  return { activeId: null, conversations: [] }
}

function save(state: Stored): void {
  let conversations = state.conversations.filter((c) => c.messages.length > 0).slice(0, MAX_CONVERSATIONS)
  // Depolama dolarsa en eski sohbetlerden başlayarak sil
  while (conversations.length) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ activeId: state.activeId, conversations }))
      return
    } catch {
      conversations = conversations.slice(0, -1)
    }
  }
}

const titleOf = (question: string) => (question.length > 60 ? `${question.slice(0, 57).trimEnd()}…` : question)

/** Sohbet geçmişini (birden çok sohbet) ve SSE akışını yönetir. */
export function useChat(program: Program | null) {
  const [initial] = useState(load) // kayıt yalnızca ilk çizimde okunur
  const [conversations, setConversations] = useState<Conversation[]>(initial.conversations)
  const [activeId, setActiveId] = useState<string | null>(initial.activeId)
  const [busy, setBusy] = useState(false)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    save({ activeId, conversations })
  }, [activeId, conversations])

  const active = useMemo(() => conversations.find((c) => c.id === activeId) ?? null, [conversations, activeId])

  const patchConversation = useCallback((id: string, patch: (c: Conversation) => Conversation) => {
    setConversations((list) => list.map((c) => (c.id === id ? patch(c) : c)))
  }, [])

  const updateMessage = useCallback(
    (conversationId: string, messageId: string, patch: (m: UiMessage) => UiMessage) => {
      patchConversation(conversationId, (c) => ({
        ...c,
        messages: c.messages.map((m) => (m.id === messageId ? patch(m) : m)),
      }))
    },
    [patchConversation],
  )

  const send = useCallback(
    /** `fresh`: açık sohbete eklemek yerine yeni bir sohbet başlatır (ör. kütüphaneden "Asistana sor"). */
    async (question: string, options: { fresh?: boolean } = {}) => {
      const text = question.trim()
      if (!text || busy) return
      let conversationId = activeId
      let sessionId = active?.sessionId ?? null
      if (!active || options.fresh) {
        conversationId = newId()
        sessionId = null
        const conversation: Conversation = {
          id: conversationId, title: titleOf(text), sessionId: null, messages: [], updatedAt: Date.now(),
        }
        setConversations((list) => [conversation, ...list])
        setActiveId(conversationId)
      }
      const cid = conversationId as string
      const assistantId = newId()
      setConversations((list) => {
        const target = list.find((c) => c.id === cid)
        if (!target) return list
        const updated: Conversation = {
          ...target,
          title: target.messages.length ? target.title : titleOf(text),
          updatedAt: Date.now(),
          messages: [
            ...target.messages,
            { id: newId(), role: 'user', content: text, status: 'done' },
            { id: assistantId, role: 'assistant', content: '', status: 'streaming' },
          ],
        }
        return [updated, ...list.filter((c) => c.id !== cid)] // en son kullanılan sohbet en üstte
      })
      setBusy(true)
      const controller = new AbortController()
      abortRef.current = controller
      const update = (patch: (m: UiMessage) => UiMessage) => updateMessage(cid, assistantId, patch)
      try {
        await streamChat(
          text,
          sessionId,
          program,
          {
            onSession: (sid) => patchConversation(cid, (c) => ({ ...c, sessionId: sid })),
            onMeta: (meta) => update((m) => ({ ...m, meta })),
            onToken: (chunk) => update((m) => ({ ...m, content: m.content + chunk })),
            onReplace: (text) => update((m) => ({ ...m, content: text, sources: [], suggestions: [] })),
            onSources: (sources) => update((m) => ({ ...m, sources })),
            onSuggestions: (suggestions) => update((m) => ({ ...m, suggestions })),
            onDone: (done) => update((m) => ({ ...m, done, status: 'done' })),
            onError: (error) => update((m) => ({ ...m, error, status: 'error' })),
          },
          controller.signal,
        )
        update((m) => (m.status === 'streaming' ? { ...m, status: 'done' } : m))
      } catch (err) {
        const aborted = err instanceof DOMException && err.name === 'AbortError'
        update((m) => ({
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
    [active, activeId, busy, patchConversation, program, updateMessage],
  )

  const stop = useCallback(() => abortRef.current?.abort(), [])

  const newChat = useCallback(() => {
    abortRef.current?.abort()
    setActiveId(null)
  }, [])

  const selectChat = useCallback((id: string) => {
    abortRef.current?.abort()
    setActiveId(id)
  }, [])

  const deleteChat = useCallback(
    (id: string) => {
      if (id === activeId) {
        abortRef.current?.abort()
        setActiveId(null)
      }
      setConversations((list) => list.filter((c) => c.id !== id))
    },
    [activeId],
  )

  return {
    conversations: conversations.filter((c) => c.messages.length > 0),
    activeId,
    messages: active?.messages ?? [],
    sessionId: active?.sessionId ?? null,
    busy,
    send,
    stop,
    newChat,
    selectChat,
    deleteChat,
  }
}
