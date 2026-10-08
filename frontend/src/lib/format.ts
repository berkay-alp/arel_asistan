// Tarih ve metin biçimlendirme yardımcıları (Türkçe).

const dateTimeFormatter = new Intl.DateTimeFormat('tr-TR', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})
const dateFormatter = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' })
const relativeFormatter = new Intl.RelativeTimeFormat('tr', { numeric: 'auto' })

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : dateTimeFormatter.format(date)
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : dateFormatter.format(date)
}

/** "3 dakika önce", "2 saat sonra" gibi göreli zaman. */
export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const diff = (date.getTime() - Date.now()) / 1000
  const abs = Math.abs(diff)
  if (abs < 45) return diff < 0 ? 'az önce' : 'birazdan'
  if (abs < 3600) return relativeFormatter.format(Math.round(diff / 60), 'minute')
  if (abs < 86400) return relativeFormatter.format(Math.round(diff / 3600), 'hour')
  if (abs < 86400 * 30) return relativeFormatter.format(Math.round(diff / 86400), 'day')
  if (abs < 86400 * 365) return relativeFormatter.format(Math.round(diff / (86400 * 30)), 'month')
  return relativeFormatter.format(Math.round(diff / (86400 * 365)), 'year')
}

export function formatNumber(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : new Intl.NumberFormat('tr-TR').format(value)
}
