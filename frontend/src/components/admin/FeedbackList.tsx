import { useState } from 'react'
import { ThumbsDown, ThumbsUp } from 'lucide-react'
import clsx from 'clsx'
import type { FeedbackItem } from '../../api/types'
import { relativeTime } from '../../lib/format'

/** Geri bildirimler (özellikle 👎 alanlar). */
export function FeedbackList({ items, summary }: { items: FeedbackItem[]; summary: { up: number; down: number } }) {
  const [filter, setFilter] = useState<'down' | 'up' | 'all'>('down')
  const visible = items.filter((f) => filter === 'all' || (filter === 'down' ? f.rating === -1 : f.rating === 1))
  const tab = (key: typeof filter, label: string) => (
    <button
      type="button"
      onClick={() => setFilter(key)}
      className={clsx(
        'rounded-lg px-3 py-1 text-xs font-semibold transition',
        filter === key ? 'bg-arel-700 text-white dark:bg-gold-500 dark:text-arel-950' : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-arel-800',
      )}
    >
      {label}
    </button>
  )
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {tab('down', `👎 Olumsuz (${summary.down})`)}
        {tab('up', `👍 Olumlu (${summary.up})`)}
        {tab('all', 'Tümü')}
      </div>
      {visible.length === 0 ? (
        <p className="text-sm text-slate-500">Bu filtrede geri bildirim yok.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {visible.map((f) => (
            <li key={f.id} className="rounded-xl border border-slate-200 p-3 dark:border-arel-800">
              <div className="flex items-center gap-2 text-xs text-slate-500">
                {f.rating === 1 ? <ThumbsUp size={14} className="text-emerald-600" /> : <ThumbsDown size={14} className="text-rose-600" />}
                <span>{relativeTime(f.created_at)}</span>
              </div>
              {f.question && <p className="mt-1 text-sm font-semibold text-slate-800 dark:text-slate-100">S: {f.question}</p>}
              {f.answer && <p className="mt-1 line-clamp-3 text-sm text-slate-600 dark:text-slate-300">C: {f.answer}</p>}
              {f.comment && (
                <p className="mt-2 rounded-lg bg-amber-50 px-2.5 py-1.5 text-sm text-amber-900 dark:bg-amber-900/20 dark:text-amber-100">
                  “{f.comment}”
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
