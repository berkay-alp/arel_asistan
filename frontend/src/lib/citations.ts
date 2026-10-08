// Cevaptaki [Belge adı, Madde X] kaynak etiketlerini numaralı atıflara (¹ ²) çevirir ve kaynakları belge bazında
// gruplar. Numara, belgenin cevapta ilk anıldığı sıraya göre verilir; aynı belgenin farklı maddeleri tek satırda toplanır.

import type { Source } from '../api/types'

export interface SourceGroup {
  n: number
  key: string
  title: string
  url: string | null
  date: string | null
  /** Bu belgeden gelen parçalar; cevapta anılanlar önce. */
  sources: Source[]
  /** Cevapta anılan madde/sayfa etiketleri ("Madde 25", "s. 18"). */
  locators: string[]
}

// [metin] — Markdown bağlantıları ([metin](url)) ve onay kutuları hariç
const CITATION_RE = /\[([^[\]\n`]{3,300})\](?!\()/g

export function fold(text: string): string {
  return text
    .toLocaleLowerCase('tr-TR')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/ı/g, 'i')
    .replace(/[^a-z0-9\s]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

const groupKey = (s: Source) => String(s.document_id ?? s.url ?? s.short_title)

export function locatorOf(source: Source): string | null {
  if (source.article_no) {
    const no = source.article_no
    return no.startsWith('Geçici') || no.startsWith('Ek') ? no.replace(' ', ' Madde ') : `Madde ${no}`
  }
  if (source.page) return `s. ${source.page}`
  return null
}

function titleMatches(sourceTitle: string, cited: string): boolean {
  if (!cited) return false
  if (sourceTitle.includes(cited) || cited.includes(sourceTitle)) return true
  const a = new Set(sourceTitle.split(' '))
  const words = cited.split(' ').filter((w) => w.length > 2)
  if (!words.length) return false
  return words.filter((w) => a.has(w)).length / words.length >= 0.7
}

/** Tek bir kaynak gösterimini ("Belge, Madde 25") en uygun kaynak parçasıyla eşleştirir. */
export function matchCitation(ref: string, sources: Source[]): Source | null {
  const folded = fold(ref)
  if (!folded) return null
  const exact = sources.find((s) => fold(s.citation) === folded)
  if (exact) return exact
  const [titlePart] = ref.split(',')
  const cited = fold(titlePart)
  const candidates = sources.filter((s) => titleMatches(fold(s.short_title), cited) || titleMatches(fold(s.title), cited))
  if (!candidates.length) return null
  const article = folded.match(/madde (\d+)/)?.[1]
  if (article) {
    const byArticle = candidates.find((s) => (s.article_no ?? '').replace(/\D+/g, ' ').trim().split(' ').includes(article))
    if (byArticle) return byArticle
  }
  return candidates[0]
}

export interface NumberedAnswer {
  /** Etiketleri [n](#kaynak-<index>) bağlantılarına çevrilmiş Markdown. */
  markdown: string
  /** Cevapta anılan belgeler (anılma sırasıyla); hiç etiket yoksa tüm belgeler. */
  groups: SourceGroup[]
}

export function numberCitations(text: string, sources: Source[] | undefined): NumberedAnswer {
  if (!sources?.length) return { markdown: text.replace(CITATION_RE, '`⟦$1⟧`'), groups: [] }
  const order: string[] = []
  const cited = new Map<string, Set<string>>()

  const markdown = text.replace(CITATION_RE, (_match, inner: string) => {
    const marks: string[] = []
    for (const ref of inner.split(/\s*;\s*/)) {
      const source = matchCitation(ref, sources)
      if (!source) continue
      const key = groupKey(source)
      if (!order.includes(key)) order.push(key)
      if (!cited.has(key)) cited.set(key, new Set())
      cited.get(key)!.add(source.chunk_id)
      const mark = `[${order.indexOf(key) + 1}](#kaynak-${source.index})`
      if (!marks.includes(mark)) marks.push(mark)
    }
    // Eşleşmeyen etiket (modelin uydurduğu ya da biçimi bozuk) silik bir etiket olarak kalır
    return marks.length ? marks.join('') : '`⟦' + inner + '⟧`'
  })

  // Ardışık atıflar arasındaki ayraçları kaldır: "[1], [2]" -> rozetler yan yana
  const compact = markdown.replace(/(\]\(#kaynak-\d+\))\s*[,;]\s*(?=\[\d+\]\(#kaynak-)/g, '$1')

  const keys = order.length ? order : [...new Set(sources.map(groupKey))]
  const groups = keys.map((key, i) => {
    const members = sources.filter((s) => groupKey(s) === key)
    const citedIds = cited.get(key) ?? new Set(members.map((s) => s.chunk_id))
    const ordered = [...members.filter((s) => citedIds.has(s.chunk_id)), ...members.filter((s) => !citedIds.has(s.chunk_id))]
    const locators = [...new Set(ordered.filter((s) => citedIds.has(s.chunk_id)).map(locatorOf).filter(Boolean) as string[])]
    const first = ordered[0]
    return { n: i + 1, key, title: first.short_title, url: first.url, date: first.date, sources: ordered, locators }
  })
  return { markdown: compact, groups }
}

/** Kopyalama/yazdırma için düz metin: etiketler [n] olur, sonuna kaynak listesi eklenir. */
export function plainTextWithSources(markdown: string, groups: SourceGroup[]): string {
  const body = markdown
    .replace(/\[(\d+)\]\(#kaynak-\d+\)/g, '[$1]')
    .replace(/`⟦([^`]*)⟧`/g, '[$1]')
    .replace(/\*\*|__/g, '')
    .replace(/^#+\s*/gm, '')
    .trim()
  if (!groups.length) return body
  const list = groups.map((g) => {
    const where = g.locators.length ? `, ${g.locators.join(', ')}` : g.date ? `, ${g.date}` : ''
    return `[${g.n}] ${g.title}${where}${g.url ? ` — ${g.url}` : ''}`
  })
  return `${body}\n\nKaynaklar:\n${list.join('\n')}`
}
