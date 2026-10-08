import { AlertTriangle, Minus, Plus, RefreshCcw } from 'lucide-react'
import clsx from 'clsx'
import type { ChangeItem } from '../../api/types'
import { formatDateTime, relativeTime } from '../../lib/format'
import { StatusNote, SummaryText } from '../ChangeSummary'
import { TypeBadge } from '../TypeBadge'

const STYLES = {
  eklendi: { icon: Plus, dot: 'bg-emerald-500', label: 'Eklendi' },
  guncellendi: { icon: RefreshCcw, dot: 'bg-sky-500', label: 'Güncellendi' },
  kaldirildi: { icon: Minus, dot: 'bg-rose-500', label: 'Kaldırıldı' },
  hata: { icon: AlertTriangle, dot: 'bg-amber-500', label: 'Hata' },
} as const

/** Değişiklik geçmişi zaman çizelgesi (change_log). */
export function ChangeTimeline({ items }: { items: ChangeItem[] }) {
  if (!items.length) return <p className="text-sm text-slate-500">Henüz değişiklik kaydı yok.</p>
  return (
    <ol className="relative ml-3 border-l-2 border-slate-200 dark:border-arel-800">
      {items.map((item) => {
        const style = STYLES[item.change_type] ?? STYLES.hata
        const Icon = style.icon
        return (
          <li key={item.id} className="relative mb-4 pl-6 last:mb-0">
            <span className={clsx('absolute -left-[11px] top-0.5 flex h-5 w-5 items-center justify-center rounded-full text-white ring-4 ring-white dark:ring-arel-950', style.dot)}>
              <Icon size={11} strokeWidth={3} />
            </span>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">{style.label}</span>
              {item.source_type && <TypeBadge type={item.source_type} />}
              <span className="text-[11px] text-slate-400" title={formatDateTime(item.created_at)}>
                {relativeTime(item.created_at)}
              </span>
            </div>
            <a href={item.url} target="_blank" rel="noreferrer" className="mt-0.5 block text-sm font-medium text-slate-800 hover:text-arel-600 hover:underline dark:text-slate-100 dark:hover:text-gold-300">
              {item.title || item.url}
            </a>
            {item.detail && <p className="text-xs text-slate-500 dark:text-slate-400">{item.detail}</p>}
            {item.summary && (
              <div className="mt-1.5 rounded-lg border border-gold-200 bg-gold-50/60 px-2.5 py-1.5 dark:border-gold-700/40 dark:bg-gold-700/10">
                <StatusNote item={{ status: item.summary_status ?? 'otomatik', simulated: Boolean(item.simulated) }} />
                <SummaryText text={item.summary} className="mt-0.5 text-[12.5px] leading-snug text-slate-700 dark:text-slate-200" />
              </div>
            )}
          </li>
        )
      })}
    </ol>
  )
}
