import { useCallback, useEffect, useRef, useState } from 'react'
import { History, Info, RotateCcw, Share2 } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import type { Source } from '../api/types'
import { useChat } from '../hooks/useChat'
import { useProgram } from '../hooks/useProgram'
import { ChatInput } from '../components/chat/ChatInput'
import { ConversationSidebar } from '../components/chat/ConversationSidebar'
import { HomeScreen } from '../components/chat/HomeScreen'
import { MessageBubble } from '../components/chat/MessageBubble'
import { ProgramSelect } from '../components/chat/ProgramSelect'
import { ShareDialog } from '../components/chat/ShareDialog'
import { SourcePanel } from '../components/chat/SourcePanel'
import { stopSpeaking } from '../lib/speech'

export function ChatPage() {
  const { program, setProgram } = useProgram()
  const { conversations, activeId, messages, sessionId, busy, send, stop, newChat, selectChat, deleteChat } =
    useChat(program)
  const [openSource, setOpenSource] = useState<Source | null>(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [shareOpen, setShareOpen] = useState(false)
  const closeShare = useCallback(() => setShareOpen(false), [])
  const bottomRef = useRef<HTMLDivElement>(null)
  const [params, setParams] = useSearchParams()
  const pendingQuestion = useRef(params.get('soru'))

  // Kütüphaneden "Asistana sor" ile gelen soru (/?soru=...) yeni bir sohbette bir kez sorulur
  useEffect(() => {
    const question = pendingQuestion.current
    if (!question) return
    pendingQuestion.current = null
    setParams({}, { replace: true })
    void send(question, { fresh: true })
  }, [send, setParams])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages])

  useEffect(() => stopSpeaking, [activeId]) // sohbet değişince sesli okumayı durdur

  const closePanel = useCallback(() => setOpenSource(null), [])
  const ask = useCallback((question: string) => void send(question), [send])
  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')?.id

  return (
    <div className="flex h-[calc(100dvh-3.5rem)]">
      <ConversationSidebar
        conversations={conversations}
        activeId={activeId}
        open={historyOpen}
        onClose={() => setHistoryOpen(false)}
        onNew={newChat}
        onSelect={selectChat}
        onDelete={deleteChat}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <main className="thin-scroll flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-4xl px-3 py-4 sm:px-6">
            {messages.length === 0 ? (
              <HomeScreen program={program} onProgramChange={setProgram} onAsk={ask} />
            ) : (
              <div className="flex flex-col gap-6 pb-4">
                {messages.map((message, i) => (
                  <MessageBubble
                    key={message.id}
                    message={message}
                    question={message.role === 'assistant' ? messages[i - 1]?.content : undefined}
                    sessionId={sessionId}
                    isLast={message.id === lastAssistant}
                    busy={busy}
                    onOpenSource={setOpenSource}
                    onAsk={ask}
                  />
                ))}
                <div ref={bottomRef} />
              </div>
            )}
          </div>
        </main>

        <div className="border-t border-slate-200 bg-slate-50/90 backdrop-blur dark:border-arel-800 dark:bg-arel-950/90">
          <div className="mx-auto w-full max-w-4xl px-3 pb-3 pt-2 sm:px-6">
            <div className="mb-2 flex items-center gap-2">
              <button
                type="button"
                onClick={() => setHistoryOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-600 shadow-sm lg:hidden dark:border-arel-700 dark:bg-arel-900 dark:text-slate-300"
                aria-label="Önceki sohbetler"
              >
                <History size={14} /> Geçmiş
              </button>
              <ProgramSelect program={program} onChange={setProgram} />
              {messages.length > 0 && (
                <div className="ml-auto flex items-center gap-2">
                  {sessionId && !busy && (
                    <button
                      type="button"
                      onClick={() => setShareOpen(true)}
                      className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 shadow-sm transition hover:border-gold-400 hover:text-arel-700 sm:py-1 dark:border-arel-700 dark:bg-arel-900 dark:text-slate-300"
                      title="Bu sohbeti bağlantı veya QR kodla paylaş"
                      aria-label="Paylaş"
                    >
                      {/* Dar ekranda yalnızca simge: program seçimiyle aynı satıra sığsın */}
                      <Share2 size={13} /> <span className="hidden sm:inline">Paylaş</span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={newChat}
                    className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 shadow-sm transition hover:border-gold-400 hover:text-arel-700 sm:py-1 dark:border-arel-700 dark:bg-arel-900 dark:text-slate-300"
                    title="Yeni sohbet"
                    aria-label="Yeni sohbet"
                  >
                    <RotateCcw size={13} /> <span className="hidden sm:inline">Yeni sohbet</span>
                  </button>
                </div>
              )}
            </div>
            <ChatInput busy={busy} onSend={ask} onStop={stop} />
            <p className="mt-2 flex items-start justify-center gap-1.5 text-center text-[11.5px] leading-snug text-slate-500 dark:text-slate-400">
              <Info size={13} className="mt-px shrink-0" />
              Bu asistan resmi belgelere dayanarak bilgi verir ancak resmi bir onay niteliği taşımaz. Kesin bilgi için
              Öğrenci İşleri Ofisi'ne başvurunuz.
            </p>
          </div>
        </div>
      </div>

      <SourcePanel source={openSource} onClose={closePanel} />
      {shareOpen && sessionId && <ShareDialog sessionId={sessionId} onClose={closeShare} />}
    </div>
  )
}
