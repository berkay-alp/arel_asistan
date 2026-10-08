import { useCallback, useEffect, useRef, useState } from 'react'
import { Info, RotateCcw } from 'lucide-react'
import type { Source } from '../api/types'
import { useChat } from '../hooks/useChat'
import { ChatInput } from '../components/chat/ChatInput'
import { ExampleQuestions } from '../components/chat/ExampleQuestions'
import { MessageBubble } from '../components/chat/MessageBubble'
import { SourcePanel } from '../components/chat/SourcePanel'

export function ChatPage() {
  const { messages, sessionId, busy, send, stop, reset } = useChat()
  const [openSource, setOpenSource] = useState<Source | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages])

  const closePanel = useCallback(() => setOpenSource(null), [])

  return (
    <div className="flex h-[calc(100dvh-3.5rem)] flex-col">
      <main className="thin-scroll flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-4xl px-3 py-4 sm:px-6">
          {messages.length === 0 ? (
            <ExampleQuestions onPick={(q) => void send(q)} />
          ) : (
            <div className="flex flex-col gap-6 pb-4">
              {messages.map((message) => (
                <MessageBubble key={message.id} message={message} sessionId={sessionId} onOpenSource={setOpenSource} />
              ))}
              <div ref={bottomRef} />
            </div>
          )}
        </div>
      </main>

      <div className="border-t border-slate-200 bg-slate-50/90 backdrop-blur dark:border-arel-800 dark:bg-arel-950/90">
        <div className="mx-auto w-full max-w-4xl px-3 pb-3 pt-3 sm:px-6">
          <div className="flex items-end gap-2">
            {messages.length > 0 && (
              <button
                type="button"
                onClick={reset}
                className="mb-1 hidden h-10 shrink-0 items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 text-sm font-medium text-slate-600 transition hover:border-gold-400 hover:text-arel-700 sm:inline-flex dark:border-arel-700 dark:bg-arel-900 dark:text-slate-300"
                title="Yeni sohbet"
              >
                <RotateCcw size={15} /> Yeni
              </button>
            )}
            <div className="flex-1">
              <ChatInput busy={busy} onSend={(t) => void send(t)} onStop={stop} />
            </div>
          </div>
          <p className="mt-2 flex items-start justify-center gap-1.5 text-center text-[11.5px] leading-snug text-slate-500 dark:text-slate-400">
            <Info size={13} className="mt-px shrink-0" />
            Bu asistan resmi belgelere dayanarak bilgi verir ancak resmi bir onay niteliği taşımaz. Kesin bilgi için
            Öğrenci İşleri Ofisi'ne başvurunuz.
          </p>
        </div>
      </div>

      <SourcePanel source={openSource} onClose={closePanel} />
    </div>
  )
}
