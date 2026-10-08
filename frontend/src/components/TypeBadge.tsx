import clsx from 'clsx'

// Belge türü rozetleri: her tür kendi rengiyle (Yönetmelik lacivert, Yönerge altın, Duyuru yeşil...).
const STYLES: Record<string, string> = {
  yonetmelik: 'bg-arel-100 text-arel-800 ring-arel-200 dark:bg-arel-800/60 dark:text-arel-100 dark:ring-arel-600',
  yonerge: 'bg-gold-100 text-gold-700 ring-gold-200 dark:bg-gold-700/30 dark:text-gold-200 dark:ring-gold-600/50',
  prosedur: 'bg-slate-100 text-slate-700 ring-slate-200 dark:bg-slate-700/40 dark:text-slate-200 dark:ring-slate-600',
  ilke: 'bg-indigo-100 text-indigo-700 ring-indigo-200 dark:bg-indigo-900/40 dark:text-indigo-200 dark:ring-indigo-700',
  el_kitabi: 'bg-teal-100 text-teal-700 ring-teal-200 dark:bg-teal-900/40 dark:text-teal-200 dark:ring-teal-700',
  sayfa: 'bg-zinc-100 text-zinc-700 ring-zinc-200 dark:bg-zinc-800 dark:text-zinc-200 dark:ring-zinc-600',
  duyuru: 'bg-emerald-100 text-emerald-700 ring-emerald-200 dark:bg-emerald-900/40 dark:text-emerald-200 dark:ring-emerald-700',
  akademik_takvim: 'bg-violet-100 text-violet-700 ring-violet-200 dark:bg-violet-900/40 dark:text-violet-200 dark:ring-violet-700',
}

const LABELS: Record<string, string> = {
  yonetmelik: 'Yönetmelik',
  yonerge: 'Yönerge',
  prosedur: 'Prosedür',
  ilke: 'İlke',
  el_kitabi: 'El Kitabı',
  sayfa: 'Sayfa',
  duyuru: 'Duyuru',
  akademik_takvim: 'Akademik Takvim',
}

export function typeLabel(type: string | null | undefined): string {
  return (type && LABELS[type]) || type || 'Belge'
}

export function TypeBadge({ type, className }: { type: string | null | undefined; className?: string }) {
  return (
    <span
      className={clsx(
        'inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset',
        STYLES[type ?? ''] ?? STYLES.sayfa,
        className,
      )}
    >
      {typeLabel(type)}
    </span>
  )
}

const STATUS_STYLES: Record<string, string> = {
  aktif: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-200',
  kaldirildi: 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-200',
  hata: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200',
  completed: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-200',
  running: 'bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-200',
  failed: 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-200',
}
const STATUS_LABELS: Record<string, string> = {
  aktif: 'Aktif',
  kaldirildi: 'Kaldırıldı',
  hata: 'Hata',
  completed: 'Tamamlandı',
  running: 'Çalışıyor',
  failed: 'Başarısız',
}

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={clsx('inline-flex rounded-md px-2 py-0.5 text-xs font-medium', STATUS_STYLES[status] ?? STATUS_STYLES.hata)}>
      {STATUS_LABELS[status] ?? status}
    </span>
  )
}
