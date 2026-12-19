import { ArrowRight, FileDiff, FlaskConical, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import clsx from 'clsx'
import type { ChangeSummaryItem } from '../api/types'
import { formatDateTime, relativeTime } from '../lib/format'

/** "- ..." satırlarından oluşan özeti madde işaretli listeye, tek cümlelik özeti paragrafa çevirir. */
export function SummaryText({ text, className }: { text: string; className?: string }) {
  const lines = text.split('\n').map((l) => l.replace(/^\s*[-*•]\s*/, '').trim()).filter(Boolean)
  if (lines.length <= 1) return <p className={className}>{lines[0] ?? text}</p>
  return (
    <ul className={clsx('list-disc space-y-0.5 pl-4 marker:text-gold-500', className)}>
      {lines.map((line, i) => (
        <li key={i}>{line}</li>
      ))}
    </ul>
  )
}

export function StatusNote({ item }: { item: Pick<ChangeSummaryItem, 'status' | 'simulated'> }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {item.simulated && (
        <span className="inline-flex items-center gap-1 rounded-full bg-violet-100 px-2 py-0.5 text-[10.5px] font-semibold text-violet-700 dark:bg-violet-900/40 dark:text-violet-200">
          <FlaskConical size={11} /> Test değişikliği
        </span>
      )}
      {item.status === 'hazir' ? (
        <span className="inline-flex items-center gap-1 text-[10.5px] font-medium text-slate-600">
          <Sparkles size={11} /> yapay zekâ özeti
        </span>
      ) : item.status === 'bekliyor' ? (
        <span className="text-[10.5px] text-slate-500">özet hazırlanıyor…</span>
      ) : (
        <span className="text-[10.5px] text-slate-500">otomatik özet</span>
      )}
    </span>
  )
}

/** Bir değişikliğin kartı: belge, tarih, sade özet ve değişen maddeye bağlantı. */
export function ChangeSummaryCard({ item, compact = false }: { item: ChangeSummaryItem; compact?: boolean }) {
  const first = item.sections.find((s) => s.key && s.kind !== 'removed')
  const link = `/kutuphane/${item.document_id}${first?.key ? `#${first.key}` : ''}`
  return (
    <div className="flex gap-2.5 rounded-xl p-1.5">
      <FileDiff size={16} className="mt-0.5 shrink-0 text-gold-600 dark:text-gold-400" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Link to={link} className="text-[13px] font-semibold leading-snug text-slate-800 hover:text-arel-700 dark:text-slate-100 dark:hover:text-gold-200">
            {item.short_title}
          </Link>
          <span className="text-[11.5px] text-slate-600 dark:text-slate-400" title={formatDateTime(item.created_at)}>
            {relativeTime(item.created_at)}
          </span>
          <StatusNote item={item} />
        </div>
        <SummaryText
          text={item.summary}
          className={clsx('mt-1 text-[12.5px] leading-snug text-slate-600 dark:text-slate-300', compact && 'line-clamp-3')}
        />
        {!compact && first?.key && (
          <Link to={link} className="mt-1 inline-flex items-center gap-1 text-[11.5px] font-semibold text-arel-700 hover:underline dark:text-gold-300">
            Belgede gör · {first.label} <ArrowRight size={12} />
          </Link>
        )}
      </div>
    </div>
  )
}
