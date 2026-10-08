// Tarayıcının ses özellikleri: konuşarak soru sorma (SpeechRecognition) ve cevabı sesli okuma (speechSynthesis).
// Chrome ve Edge'de çalışır; mikrofon yalnızca güvenli bağlamda (https veya localhost) kullanılabilir.

export interface RecognitionResultLike {
  isFinal: boolean
  0: { transcript: string }
}
export interface RecognitionEventLike {
  resultIndex: number
  results: ArrayLike<RecognitionResultLike>
}
export interface RecognitionLike {
  lang: string
  interimResults: boolean
  continuous: boolean
  onresult: ((event: RecognitionEventLike) => void) | null
  onend: (() => void) | null
  onerror: ((event: { error: string }) => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}
type RecognitionCtor = new () => RecognitionLike

export function recognitionConstructor(): RecognitionCtor | null {
  if (typeof window === 'undefined' || !window.isSecureContext) return null
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

export const canSpeak = typeof window !== 'undefined' && 'speechSynthesis' in window

/** Markdown cevabı sesli okunacak düz metne çevirir (kaynak numaraları, biçim işaretleri ve bağlantılar atılır). */
export function toSpeechText(markdown: string): string {
  return markdown
    .replace(/\[(\d+)\]\(#kaynak-\d+\)/g, '')
    .replace(/`⟦[^`]*⟧`/g, '')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/[*_`#>|]/g, '')
    .replace(/%(\d+)/g, 'yüzde $1')
    .replace(/\s+/g, ' ')
    .trim()
}

let current: SpeechSynthesisUtterance | null = null

export function speak(text: string, language: 'tr' | 'en', onEnd: () => void): void {
  if (!canSpeak) return
  window.speechSynthesis.cancel()
  const utterance = new SpeechSynthesisUtterance(text)
  const lang = language === 'en' ? 'en-US' : 'tr-TR'
  utterance.lang = lang
  const voice = window.speechSynthesis.getVoices().find((v) => v.lang.replace('_', '-').startsWith(lang.slice(0, 2)))
  if (voice) utterance.voice = voice
  utterance.rate = 1.03
  utterance.onend = utterance.onerror = () => {
    if (current === utterance) current = null
    onEnd()
  }
  current = utterance
  window.speechSynthesis.speak(utterance)
}

export function stopSpeaking(): void {
  if (canSpeak) window.speechSynthesis.cancel()
  current = null
}
