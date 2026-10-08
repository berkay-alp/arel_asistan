import type { ReactNode } from 'react'
import clsx from 'clsx'

export function Card({ title, icon, actions, children, className }: {
  title?: ReactNode
  icon?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section
      className={clsx(
        'rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-arel-800 dark:bg-arel-900/60',
        className,
      )}
    >
      {(title || actions) && (
        <div className="mb-3 flex items-center gap-2">
          {icon && <span className="text-arel-600 dark:text-gold-400">{icon}</span>}
          {title && <h2 className="text-sm font-bold text-slate-800 dark:text-slate-100">{title}</h2>}
          {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  )
}

export function StatCard({ label, value, hint, icon, accent = 'arel' }: {
  label: string
  value: ReactNode
  hint?: ReactNode
  icon: ReactNode
  accent?: 'arel' | 'gold' | 'emerald' | 'violet'
}) {
  const accents = {
    arel: 'from-arel-700 to-arel-500 text-white',
    gold: 'from-gold-600 to-gold-400 text-white',
    emerald: 'from-emerald-600 to-emerald-400 text-white',
    violet: 'from-violet-600 to-violet-400 text-white',
  }
  return (
    <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-arel-800 dark:bg-arel-900/60">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</p>
          <p className="mt-1.5 text-3xl font-bold tracking-tight text-slate-900 dark:text-white">{value}</p>
        </div>
        <div className={clsx('flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br shadow', accents[accent])}>
          {icon}
        </div>
      </div>
      {hint && <div className="mt-2 text-xs text-slate-500 dark:text-slate-400">{hint}</div>}
    </div>
  )
}
