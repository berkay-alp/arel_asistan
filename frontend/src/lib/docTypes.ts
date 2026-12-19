// Belge türlerinin arayüzdeki adları (rozetler, filtreler ve tablolar ortak kullanır).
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
