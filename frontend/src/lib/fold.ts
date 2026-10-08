// Türkçe karakterlerden bağımsız arama ve vurgulama (backend'deki ascii_fold ile aynı kural).

const MAP: Record<string, string> = {
  İ: 'i', I: 'i', ı: 'i', Ş: 's', ş: 's', Ğ: 'g', ğ: 'g', Ü: 'u', ü: 'u', Ö: 'o', ö: 'o', Ç: 'c', ç: 'c',
  Â: 'a', â: 'a', Î: 'i', î: 'i', Û: 'u', û: 'u',
}

/** Küçük harfe çevirip Türkçe karakterleri ASCII'ye katlar; uzunluk korunur (eşleşme konumları metne aynen uyar). */
export function foldTr(text: string): string {
  let out = ''
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    const mapped = MAP[ch]
    if (mapped) {
      out += mapped
    } else {
      const lower = ch.toLowerCase()
      out += lower.length === 1 ? lower : ch
    }
  }
  return out
}

/** "25" -> "madde-25", "Geçici 1" -> "madde-gecici-1" (kütüphanedeki madde bağlantıları). */
export function articleKey(number: string): string {
  return `madde-${foldTr(number).replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')}`
}

export function queryTerms(query: string): string[] {
  return foldTr(query)
    .split(/[^a-z0-9]+/)
    .filter((t) => t.length >= 2)
}

/** Çok kelimeli aramada ifade metinde aynen geçiyorsa yalnızca ifadeyi, geçmiyorsa kelimeleri vurgula. */
export function phraseOrWords(text: string, terms: string[]): string[] {
  const phrase = terms.join(' ')
  return terms.length > 1 && foldTr(text).includes(phrase) ? [phrase] : terms
}

export interface Segment {
  text: string
  match: boolean
}

/** Metni arama terimlerinin geçtiği yerlerden parçalara böler (vurgulamak için). */
export function highlight(text: string, terms: string[]): Segment[] {
  if (!terms.length || !text) return [{ text, match: false }]
  const folded = foldTr(text)
  const ranges: [number, number][] = []
  for (const term of terms) {
    for (let i = folded.indexOf(term); i !== -1; i = folded.indexOf(term, i + term.length)) {
      ranges.push([i, i + term.length])
    }
  }
  if (!ranges.length) return [{ text, match: false }]
  ranges.sort((a, b) => a[0] - b[0])
  const merged: [number, number][] = []
  for (const range of ranges) {
    const last = merged[merged.length - 1]
    if (last && range[0] <= last[1]) last[1] = Math.max(last[1], range[1])
    else merged.push([...range])
  }
  const segments: Segment[] = []
  let position = 0
  for (const [start, end] of merged) {
    if (start > position) segments.push({ text: text.slice(position, start), match: false })
    segments.push({ text: text.slice(start, end), match: true })
    position = end
  }
  if (position < text.length) segments.push({ text: text.slice(position), match: false })
  return segments
}
