import { MessageSquareText, Plus, Trash2, X } from 'lucide-react'
import clsx from 'clsx'
import type { Conversation } from '../../hooks/useChat'
import { relativeTime } from '../../lib/format'

interface Props {
  conversations: Conversation[]
  activeId: string | null
  open: boolean
  onClose: () => void
  onNew: () => void
  onSelect: (id: string) => void
  onDelete: (id: string) => void
}

/** Önceki sohbetler: masaüstünde solda sabit, mobilde açılır çekmece. Geçmiş yalnızca bu tarayıcıda saklanır. */
export function ConversationSidebar({ conversations, activeId, open, onClose, onNew, onSelect, onDelete }: Props) {
  const content = (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 p-3">
        <button
          type="button"
          onClick={() => {
            onNew()
            onClose()
          }}
          className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-arel-700 px-3 py-2 text-sm font-semibold text-white transition hover:bg-arel-600 dark:bg-gold-500 dark:text-arel-950 dark:hover:bg-gold-400"
        >
          <Plus size={16} /> Yeni sohbet
        </button>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 lg:hidden dark:text-slate-300 dark:hover:bg-arel-800"
          aria-label="Geçmişi kapat"
        >
          <X size={18} />
        </button>
      </div>
      <p className="px-4 pb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-500">
        Önceki sohbetler
      </p>
      <nav className="thin-scroll flex-1 overflow-y-auto px-2 pb-3" aria-label="Önceki sohbetler">
        {conversations.length === 0 ? (
          <p className="px-2 py-3 text-xs text-slate-500">Henüz sohbet yok. Sorduğunuz sorular burada listelenir.</p>
        ) : (
          <ul className="flex flex-col gap-0.5">
            {conversations.map((conversation) => (
              <li key={conversation.id} className="group relative">
                <button
                  type="button"
                  onClick={() => {
                    onSelect(conversation.id)
                    onClose()
                  }}
                  className={clsx(
                    'flex w-full items-start gap-2 rounded-lg px-2.5 py-2 pr-8 text-left transition',
                    conversation.id === activeId
                      ? 'bg-arel-50 text-arel-800 dark:bg-arel-800/70 dark:text-white'
                      : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-arel-800/40',
                  )}
                  aria-current={conversation.id === activeId ? 'true' : undefined}
                >
                  <MessageSquareText size={15} className="mt-0.5 shrink-0 text-slate-500" />
                  <span className="min-w-0">
                    <span className="block truncate text-[13px] font-medium">{conversation.title}</span>
                    <span className="block text-[11px] text-slate-600 dark:text-slate-400">
                      {relativeTime(new Date(conversation.updatedAt).toISOString())}
                    </span>
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => onDelete(conversation.id)}
                  className="absolute right-1.5 top-2 rounded-md p-1 text-slate-500 opacity-0 transition hover:bg-rose-50 hover:text-rose-600 focus:opacity-100 group-hover:opacity-100 dark:hover:bg-rose-900/30"
                  aria-label={`"${conversation.title}" sohbetini sil`}
                  title="Sohbeti sil"
                >
                  <Trash2 size={14} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </nav>
      <p className="border-t border-slate-200 px-4 py-2 text-[10.5px] leading-snug text-slate-500 dark:border-arel-800">
        Sohbet geçmişi yalnızca bu tarayıcıda saklanır.
      </p>
    </div>
  )

  return (
    <>
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white/70 lg:block dark:border-arel-800 dark:bg-arel-950/60">
        {content}
      </aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Önceki sohbetler">
          <button type="button" className="absolute inset-0 bg-arel-950/40" onClick={onClose} aria-label="Kapat" />
          <aside className="fade-in relative h-full w-72 max-w-[85%] bg-white shadow-2xl dark:bg-arel-900">{content}</aside>
        </div>
      )}
    </>
  )
}
