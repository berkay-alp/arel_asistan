import { useCallback, useEffect, useState } from 'react'
import { Eye, MessageSquarePlus, Share2 } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import type { SharedChat, Source } from '../api/types'
import { MessageBubble } from '../components/chat/MessageBubble'
import { SourcePanel } from '../components/chat/SourcePanel'
import type { UiMessage } from '../hooks/useChat'
import { formatDate } from '../lib/format'

/** Paylaşılan sohbetin salt okunur görünümü (/paylasim/:id). */
export function SharedChatPage() {
  const { id } = useParams()
  const [chat, setChat] = useState<SharedChat | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [openSource, setOpenSource] = useState<Source | null>(null)
  const closePanel = useCallback(() => setOpenSource(null), [])

  useEffect(() => {
    let cancelled = false
    api
      .sharedChat(id ?? '')
      .then((data) => !cancelled && setChat(data))
      .catch((err) => !cancelled && setError(err instanceof ApiError && err.status === 404
        ? 'Bu paylaşım bulunamadı veya süresi doldu.' : 'Paylaşılan sohbet yüklenemedi.'))
    return () => {
      cancelled = true
    }
  }, [id])

  const messages: UiMessage[] = (chat?.messages ?? []).map((m, i) => ({
    id: `p${i}`,
    role: m.role,
    content: m.content,
    status: 'done',
    sources: m.sources,
    done: m.provider ? { provider: m.provider } : undefined,
  }))

  return (
    <main className="mx-auto w-full max-w-4xl px-3 py-5 sm:px-6">
      <div className="mb-5 rounded-2xl border border-gold-300/60 bg-gold-50/60 px-4 py-3 dark:border-gold-600/40 dark:bg-gold-700/10">
        <p className="flex items-center gap-1.5 text-[11.5px] font-semibold uppercase tracking-wide text-gold-700 dark:text-gold-300">
          <Share2 size={13} /> Paylaşılan sohbet
        </p>
        {chat && (
          <>
            <h1 className="mt-1 text-lg font-bold leading-snug text-arel-800 dark:text-white">{chat.title}</h1>
            <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-slate-500 dark:text-slate-400">
              <span>{formatDate(chat.created_at)} tarihinde AREL Asistan ile yapıldı</span>
              <span className="inline-flex items-center gap-1"><Eye size={12} /> {chat.views} görüntülenme</span>
            </p>
          </>
        )}
        <p className="mt-1.5 text-[12px] text-slate-600 dark:text-slate-300">
          Cevaplar İstanbul Arel Üniversitesi'nin resmi belgelerine dayanır; paylaşıldığı andaki hâlidir ve resmi onay
          niteliği taşımaz. Güncel bilgi için kendiniz sorun.
        </p>
      </div>

      {error && <p className="text-center text-sm text-slate-500">{error}</p>}
      {!chat && !error && <p className="text-center text-sm text-slate-500">Yükleniyor…</p>}

      <div className="flex flex-col gap-6">
        {messages.map((message, i) => (
          <MessageBubble
            key={message.id}
            message={message}
            question={message.role === 'assistant' ? messages[i - 1]?.content : undefined}
            sessionId={null}
            isLast={false}
            busy={false}
            onOpenSource={setOpenSource}
            onAsk={() => undefined}
            readOnly
          />
        ))}
      </div>

      {(chat || error) && (
        <div className="mt-8 flex justify-center">
          <Link
            to="/"
            className="inline-flex items-center gap-2 rounded-xl bg-arel-700 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-arel-600 dark:bg-gold-500 dark:text-arel-950 dark:hover:bg-gold-400"
          >
            <MessageSquarePlus size={16} /> Siz de AREL Asistan'a sorun
          </Link>
        </div>
      )}

      <SourcePanel source={openSource} onClose={closePanel} />
    </main>
  )
}
