import { ExternalLink, FileText } from 'lucide-react'
import type { Source } from '../../api/types'
import { TypeBadge } from '../TypeBadge'

function locator(source: Source): string | null {
  if (source.article_no) {
    const no = source.article_no.startsWith('Geçici') || source.article_no.startsWith('Ek')
      ? source.article_no.replace(' ', ' Madde ')
      : `Madde ${source.article_no}`
    return source.article_title ? `${no} – ${source.article_title}` : no
  }
  if (source.page) return `Sayfa ${source.page}`
  return null
}

interface Props {
  source: Source
  onOpen: (source: Source) => void
}

/** Cevabın altındaki tıklanabilir kaynak kartı. */
export function SourceCard({ source, onOpen }: Props) {
  const loc = locator(source)
  return (
    <div className="group relative flex flex-col gap-1.5 rounded-xl border border-slate-200 bg-white p-3 text-left shadow-sm transition hover:-translate-y-0.5 hover:border-gold-400 hover:shadow-md dark:border-arel-800 dark:bg-arel-900/70 dark:hover:border-gold-500/60">
      <button
        type="button"
        onClick={() => onOpen(source)}
        className="absolute inset-0 rounded-xl focus:outline-none focus-visible:ring-2 focus-visible:ring-gold-400"
        aria-label={`${source.short_title} kaynağını aç`}
      />
      <div className="flex items-center gap-2">
        <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-arel-700 text-[10px] font-bold text-white dark:bg-gold-500 dark:text-arel-950">
          {source.index}
        </span>
        <TypeBadge type={source.source_type} />
        {source.date && <span className="ml-auto text-[11px] text-slate-500 dark:text-slate-400">{source.date}</span>}
      </div>
      <div className="flex items-start gap-1.5">
        <FileText size={14} className="mt-0.5 shrink-0 text-arel-500 dark:text-gold-400" />
        <p className="line-clamp-2 text-[13px] font-semibold leading-snug text-slate-800 dark:text-slate-100">
          {source.short_title}
        </p>
      </div>
      {loc && <p className="line-clamp-1 text-xs font-medium text-arel-600 dark:text-gold-300">{loc}</p>}
      <p className="line-clamp-2 text-xs text-slate-500 dark:text-slate-400">{source.quote}</p>
      {source.url && (
        <a
          href={source.url}
          target="_blank"
          rel="noreferrer"
          className="relative z-10 mt-0.5 inline-flex w-fit items-center gap-1 text-[11px] font-medium text-arel-600 hover:underline dark:text-gold-300"
          onClick={(e) => e.stopPropagation()}
        >
          Orijinal belge <ExternalLink size={11} />
        </a>
      )}
    </div>
  )
}
