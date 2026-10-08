import { AlertTriangle, Search, Sparkles, UserRound } from 'lucide-react'
import clsx from 'clsx'
import type { Source } from '../../api/types'
import type { UiMessage } from '../../hooks/useChat'
import { Markdown } from '../Markdown'
import { FeedbackButtons } from './FeedbackButtons'
import { SourceCard } from './SourceCard'
import { Logo } from '../Logo'

interface Props {
  message: UiMessage
  sessionId: string | null
  onOpenSource: (source: Source) => void
}

const PROVIDER_LABELS: Record<string, string> = {
  extractive: 'alıntı modu',
  esik: 'eşik',
  sohbet: 'sohbet',
}

export function MessageBubble({ message, sessionId, onOpenSource }: Props) {
  if (message.role === 'user') {
    return (
      <div className="fade-in flex justify-end gap-2">
        <div className="max-w-[85%] rounded-2xl rounded-tr-md bg-arel-700 px-4 py-2.5 text-[15px] text-white shadow-sm dark:bg-arel-600">
          {message.content}
        </div>
        <div className="mt-0.5 hidden h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gold-100 text-gold-700 sm:flex dark:bg-gold-700/30 dark:text-gold-200">
          <UserRound size={16} />
        </div>
      </div>
    )
  }

  const streaming = message.status === 'streaming'
  const rewritten =
    message.meta && message.meta.rewrite_method.startsWith('llm_condense') && message.meta.standalone_query
  const provider = message.done?.provider
  return (
    <div className="fade-in flex gap-2">
      <div className="mt-0.5 hidden shrink-0 sm:block">
        <Logo size={32} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="rounded-2xl rounded-tl-md border border-slate-200 bg-white px-4 py-3 shadow-sm dark:border-arel-800 dark:bg-arel-900/60">
          {rewritten && (
            <div className="mb-2 flex items-start gap-1.5 text-xs text-slate-500 dark:text-slate-400">
              <Search size={13} className="mt-0.5 shrink-0" />
              <span>
                Aranan: <span className="italic">{message.meta?.standalone_query}</span>
              </span>
            </div>
          )}
          {streaming && !message.content ? (
            <div className="flex items-center gap-2 py-1 text-sm text-slate-500 dark:text-slate-400">
              <Sparkles size={15} className="animate-pulse text-gold-500" />
              {message.meta ? 'Cevap hazırlanıyor…' : 'Yönetmelik ve yönergelerde aranıyor…'}
            </div>
          ) : (
            <div className={clsx(streaming && 'typing-cursor')}>
              <Markdown text={message.content} />
            </div>
          )}
          {message.status === 'error' && (
            <div className="mt-2 flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-900/30 dark:text-rose-200">
              <AlertTriangle size={15} /> {message.error ?? 'Bir hata oluştu.'}
            </div>
          )}
        </div>

        {message.sources && message.sources.length > 0 && (
          <div className="mt-3">
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Kaynaklar
            </p>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {message.sources.map((source) => (
                <SourceCard key={source.chunk_id} source={source} onOpen={onOpenSource} />
              ))}
            </div>
          </div>
        )}

        {message.status === 'done' && message.content && (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <FeedbackButtons messageId={message.done?.message_id} sessionId={sessionId} />
            {provider && (
              <span className="text-[11px] text-slate-400">
                {PROVIDER_LABELS[provider] ?? provider}
                {message.done?.latency_ms ? ` · ${(message.done.latency_ms / 1000).toFixed(1)} sn` : ''}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
