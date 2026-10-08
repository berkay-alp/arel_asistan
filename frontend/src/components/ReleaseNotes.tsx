import { useEffect } from 'react'
import { Sparkles, X } from 'lucide-react'
import clsx from 'clsx'
import { APP_VERSION, RELEASES } from '../version'

/** Sürüm notları: her sürümde eklenenler, en yenisi üstte. */
export function ReleaseNotes({ open, onClose }: { open: boolean; onClose: () => void }) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center p-3 sm:items-center" role="dialog" aria-modal="true" aria-labelledby="surum-notlari">
      <button type="button" className="absolute inset-0 bg-arel-950/40 backdrop-blur-[2px]" onClick={onClose} aria-label="Kapat" />
      <div className="fade-in relative flex max-h-[85dvh] w-full max-w-lg flex-col overflow-hidden rounded-2xl bg-white shadow-2xl dark:bg-arel-900">
        <div className="flex items-center gap-2 border-b border-slate-200 px-4 py-3 dark:border-arel-800">
          <Sparkles size={17} className="text-gold-500" />
          <h2 id="surum-notlari" className="text-base font-bold text-slate-900 dark:text-white">Sürüm notları</h2>
          <button
            type="button"
            onClick={onClose}
            className="ml-auto rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-arel-800"
            aria-label="Sürüm notlarını kapat"
          >
            <X size={18} />
          </button>
        </div>
        <ol className="thin-scroll flex flex-col gap-4 overflow-y-auto px-4 py-4">
          {RELEASES.map((release) => {
            const current = release.version === APP_VERSION
            return (
              <li key={release.version} className="flex gap-3">
                <span
                  className={clsx(
                    'mt-0.5 inline-flex h-7 min-w-9 shrink-0 items-center justify-center rounded-full px-2 text-xs font-bold',
                    current
                      ? 'bg-arel-700 text-white dark:bg-gold-500 dark:text-arel-950'
                      : 'bg-slate-100 text-slate-600 dark:bg-arel-800 dark:text-slate-300',
                  )}
                >
                  {release.version}
                </span>
                <div className="min-w-0">
                  <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">
                    {release.title}
                    {current && <span className="ml-2 text-[11px] font-semibold text-gold-600 dark:text-gold-300">bu sürüm</span>}
                  </h3>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[13px] leading-snug text-slate-600 marker:text-gold-500 dark:text-slate-300">
                    {release.items.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
              </li>
            )
          })}
        </ol>
      </div>
    </div>
  )
}
