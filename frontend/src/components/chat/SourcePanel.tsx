import { useEffect } from 'react'
import { ExternalLink, X, Quote } from 'lucide-react'
import type { Source } from '../../api/types'
import { TypeBadge } from '../TypeBadge'

interface Props {
  source: Source | null
  onClose: () => void
  /** Arama sonucu olmayan kaynaklarda (ör. hesaplayıcı kuralları) ilgililik skoru gösterilmez. */
  hideScore?: boolean
}

/** Kaynak kartına tıklanınca ilgili chunk metnini gösteren yan panel. */
export function SourcePanel({ source, onClose, hideScore = false }: Props) {
  useEffect(() => {
    if (!source) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [source, onClose])

  if (!source) return null
  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Kaynak ayrıntısı">
      <button type="button" className="absolute inset-0 bg-arel-950/40 backdrop-blur-[2px]" onClick={onClose} aria-label="Kapat" />
      <aside className="fade-in relative flex h-full w-full flex-col bg-white shadow-2xl sm:w-[520px] dark:bg-arel-900">
        <div className="flex items-start gap-3 border-b border-slate-200 p-4 dark:border-arel-800">
          <div className="min-w-0 flex-1">
            <div className="mb-1.5 flex flex-wrap items-center gap-2">
              <TypeBadge type={source.source_type} />
              {source.date && <span className="text-xs text-slate-500 dark:text-slate-400">{source.date}</span>}
            </div>
            <h2 className="text-base font-bold leading-snug text-slate-900 dark:text-white">{source.title}</h2>
            {source.section && <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{source.section}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-arel-800"
            aria-label="Paneli kapat"
          >
            <X size={18} />
          </button>
        </div>
        <div className="thin-scroll flex-1 overflow-y-auto p-4">
          <div className="mb-3 inline-flex items-center gap-1.5 rounded-lg bg-gold-50 px-2.5 py-1 text-xs font-semibold text-gold-700 dark:bg-gold-700/20 dark:text-gold-200">
            <Quote size={12} /> {source.citation}
          </div>
          <pre className="whitespace-pre-wrap break-words font-sans text-[14px] leading-relaxed text-slate-700 dark:text-slate-200">
            {source.text}
          </pre>
          {!hideScore && <p className="mt-4 text-[11px] text-slate-400">İlgililik skoru: {source.score.toFixed(3)}</p>}
        </div>
        {source.url && (
          <div className="border-t border-slate-200 p-4 dark:border-arel-800">
            <a
              href={source.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-arel-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-arel-600 dark:bg-gold-500 dark:text-arel-950 dark:hover:bg-gold-400"
            >
              Orijinal belgeyi aç <ExternalLink size={15} />
            </a>
          </div>
        )}
      </aside>
    </div>
  )
}
