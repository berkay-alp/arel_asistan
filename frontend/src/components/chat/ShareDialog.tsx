import { useEffect, useState } from 'react'
import { Check, Copy, ExternalLink, Share2, X } from 'lucide-react'
import { api } from '../../api/client'
import type { ShareResult } from '../../api/types'
import { formatDate } from '../../lib/format'

interface Props {
  sessionId: string
  onClose: () => void
}

/** Sohbeti paylaşma penceresi: salt okunur bağlantı, kopyalama ve telefonla okutulacak QR kodu. */
export function ShareDialog({ sessionId, onClose }: Props) {
  const [result, setResult] = useState<ShareResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    let cancelled = false
    api
      .share(sessionId)
      .then((data) => !cancelled && setResult(data))
      .catch((err) => !cancelled && setError(err instanceof Error ? err.message : 'Bağlantı oluşturulamadı.'))
    return () => {
      cancelled = true
    }
  }, [sessionId])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const copy = async () => {
    if (!result) return
    try {
      await navigator.clipboard.writeText(result.url)
    } catch {
      const area = document.createElement('textarea')
      area.value = result.url
      document.body.appendChild(area)
      area.select()
      document.execCommand('copy')
      area.remove()
    }
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-3" role="dialog" aria-modal="true" aria-labelledby="paylas-baslik">
      <button type="button" className="absolute inset-0 bg-arel-950/40 backdrop-blur-[2px]" onClick={onClose} aria-label="Kapat" />
      <div className="fade-in relative w-full max-w-md rounded-2xl bg-white p-5 shadow-2xl dark:bg-arel-900">
        <div className="flex items-center gap-2">
          <Share2 size={18} className="text-gold-600 dark:text-gold-400" />
          <h2 id="paylas-baslik" className="text-base font-bold text-slate-900 dark:text-white">Sohbeti paylaş</h2>
          <button
            type="button"
            onClick={onClose}
            className="ml-auto rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-arel-800"
            aria-label="Paylaşım penceresini kapat"
          >
            <X size={18} />
          </button>
        </div>

        {error ? (
          <p className="mt-4 rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-900/30 dark:text-rose-200">{error}</p>
        ) : !result ? (
          <p className="mt-4 text-sm text-slate-500">Bağlantı hazırlanıyor…</p>
        ) : (
          <>
            <p className="mt-2 text-[13px] text-slate-600 dark:text-slate-300">
              Bu bağlantıyı alan herkes sohbetin şu anki hâlini, kaynaklarıyla birlikte salt okunur olarak görebilir.
              Sonradan yazdıklarınız eklenmez.
            </p>
            <div className="mt-3 flex gap-2">
              <input
                readOnly
                value={result.url}
                onFocus={(e) => e.target.select()}
                className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[13px] text-slate-700 dark:border-arel-700 dark:bg-arel-950/60 dark:text-slate-200"
                aria-label="Paylaşım bağlantısı"
              />
              <button
                type="button"
                onClick={() => void copy()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-arel-700 px-3 py-1.5 text-[13px] font-semibold text-white transition hover:bg-arel-600 dark:bg-gold-500 dark:text-arel-950 dark:hover:bg-gold-400"
              >
                {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? 'Kopyalandı' : 'Kopyala'}
              </button>
            </div>
            <div className="mt-4 flex items-center gap-4">
              {result.qr_svg && (
                <img
                  src={`data:image/svg+xml;utf8,${encodeURIComponent(result.qr_svg)}`}
                  alt="Paylaşım bağlantısının QR kodu"
                  className="h-32 w-32 shrink-0 rounded-lg bg-white p-1 ring-1 ring-slate-200"
                />
              )}
              <div className="text-[12.5px] text-slate-600 dark:text-slate-300">
                <p>Telefonun kamerasıyla QR kodu okutarak açabilirsiniz.</p>
                {!result.lan && (
                  <p className="mt-1 text-[11.5px] text-slate-500 dark:text-slate-400">
                    Telefondan açmak için telefon aynı Wi-Fi'de olmalı ve "Telefondan erişim" açık olmalı.
                  </p>
                )}
                {result.expires_at && (
                  <p className="mt-1 text-[11.5px] text-slate-500 dark:text-slate-400">
                    Bağlantı {formatDate(result.expires_at)} tarihine kadar geçerli.
                  </p>
                )}
                <a
                  href={result.path}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-2 inline-flex items-center gap-1 font-semibold text-arel-700 hover:underline dark:text-gold-300"
                >
                  Paylaşılan sayfayı aç <ExternalLink size={12} />
                </a>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
