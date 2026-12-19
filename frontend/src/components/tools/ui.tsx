import type { ReactNode } from 'react'
import { BookOpenText } from 'lucide-react'
import clsx from 'clsx'
import type { Source } from '../../api/types'

const fieldBase =
  'w-full rounded-lg border border-slate-200 bg-white py-1.5 text-sm text-slate-800 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-arel-400 focus:ring-2 focus:ring-arel-100 dark:border-arel-700 dark:bg-arel-950/60 dark:text-slate-100 dark:focus:border-gold-500 dark:focus:ring-gold-700/30'

export const inputClass = `${fieldBase} px-2.5`
/** Dar ekranda "BA (3,50)" gibi seçenekler kesilmesin diye daha az iç boşluk. */
export const selectClass = `${fieldBase} px-1.5 sm:px-2.5`

export const panelClass =
  'rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-arel-800 dark:bg-arel-900/60'

/** Kuralın dayandığı madde; tıklayınca maddenin tam metni kaynak panelinde açılır. */
export function RuleSource({ source, onOpen, label }: {
  source: Source | null | undefined
  onOpen: (source: Source) => void
  label?: string
}) {
  if (!source) return null
  return (
    <button
      type="button"
      onClick={() => onOpen(source)}
      className="inline-flex items-center gap-1 rounded-full border border-gold-300/70 bg-gold-50 px-2 py-0.5 text-[11.5px] font-semibold text-gold-700 transition hover:border-gold-500 dark:border-gold-600/50 dark:bg-gold-700/20 dark:text-gold-200"
      title={`${source.short_title} — maddenin tamamını oku`}
    >
      <BookOpenText size={12} /> {label ?? (source.article_no ? `Madde ${source.article_no}` : source.short_title)}
    </button>
  )
}

/** Etiketli giriş alanı. */
export function Field({ label, hint, children, className }: {
  label: string
  hint?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <label className={clsx('flex flex-col gap-1', className)}>
      <span className="text-xs font-semibold text-slate-600 dark:text-slate-300">{label}</span>
      {children}
      {hint && <span className="text-[11px] text-slate-500 dark:text-slate-400">{hint}</span>}
    </label>
  )
}

/** Kuralın yönetmelikteki ifadesi (kısa alıntı) ve maddesi. */
export function RuleQuote({ source, onOpen, children }: {
  source: Source | null | undefined
  onOpen: (source: Source) => void
  children?: ReactNode
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 text-[12.5px] leading-relaxed text-slate-600 dark:border-arel-800 dark:bg-arel-950/40 dark:text-slate-300">
      {children}
      {source && (
        <>
          <p className="mt-1 italic text-slate-500 dark:text-slate-400">“{source.quote}”</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <RuleSource source={source} onOpen={onOpen} />
            <span className="text-[11px] text-slate-500">{source.short_title}</span>
          </div>
        </>
      )}
    </div>
  )
}
