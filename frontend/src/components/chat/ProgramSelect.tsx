import { GraduationCap } from 'lucide-react'
import clsx from 'clsx'
import type { Program } from '../../api/types'
import { PROGRAM_OPTIONS } from '../../hooks/useProgram'

interface Props {
  program: Program | null
  onChange: (program: Program | null) => void
  className?: string
}

/** Giriş kutusunun üstündeki küçük "Programım" seçici: cevaplar seçilen programın yönetmeliğine odaklanır. */
export function ProgramSelect({ program, onChange, className }: Props) {
  return (
    <label
      className={clsx(
        'inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white py-1 pl-2.5 pr-1 text-xs text-slate-600 shadow-sm dark:border-arel-700 dark:bg-arel-900 dark:text-slate-300',
        className,
      )}
      title="Cevaplar seçtiğiniz programın kurallarına göre verilir"
    >
      <GraduationCap size={14} className="text-gold-600 dark:text-gold-400" />
      <span className="hidden sm:inline">Programım:</span>
      <select
        value={program ?? ''}
        onChange={(e) => onChange((e.target.value || null) as Program | null)}
        className="cursor-pointer rounded-full bg-transparent py-0.5 pr-1 font-semibold text-arel-700 outline-none dark:text-gold-200"
        aria-label="Programım"
      >
        <option value="">Belirtmedim</option>
        {PROGRAM_OPTIONS.map((option) => (
          <option key={option.value} value={option.value}>
            {option.short}
          </option>
        ))}
      </select>
    </label>
  )
}

/** Karşılama ekranındaki büyük program seçimi. */
export function ProgramChips({ program, onChange }: Props) {
  return (
    <div className="flex flex-col items-center gap-2">
      <p className="text-sm font-medium text-slate-600 dark:text-slate-300">Hangi programda okuyorsunuz?</p>
      <div className="flex flex-wrap justify-center gap-2" role="radiogroup" aria-label="Programınız">
        {PROGRAM_OPTIONS.map((option) => {
          const active = program === option.value
          return (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => onChange(active ? null : option.value)}
              className={clsx(
                'rounded-full border px-3.5 py-1.5 text-sm font-medium transition',
                active
                  ? 'border-arel-700 bg-arel-700 text-white dark:border-gold-500 dark:bg-gold-500 dark:text-arel-950'
                  : 'border-slate-200 bg-white text-slate-600 hover:border-gold-400 dark:border-arel-700 dark:bg-arel-900/60 dark:text-slate-300',
              )}
            >
              {option.short}
            </button>
          )
        })}
      </div>
    </div>
  )
}
