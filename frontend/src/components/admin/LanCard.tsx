import { Smartphone } from 'lucide-react'
import type { LanInfo } from '../../api/types'
import { Card } from './Card'

/** Telefondan erişim: aynı Wi-Fi'deki telefonların okutacağı adres ve QR kodu. */
export function LanCard({ info }: { info: LanInfo | null }) {
  return (
    <Card title="Telefondan erişim" icon={<Smartphone size={16} />}>
      {!info ? (
        <p className="text-sm text-slate-500">Yükleniyor…</p>
      ) : info.enabled && info.urls.length ? (
        <div className="flex items-center gap-4">
          {info.qr_svg && (
            <img
              src={`data:image/svg+xml;utf8,${encodeURIComponent(info.qr_svg)}`}
              alt={`${info.urls[0]} adresinin QR kodu`}
              className="h-32 w-32 shrink-0 rounded-lg bg-white p-1"
            />
          )}
          <div className="min-w-0 text-sm">
            <p className="text-slate-600 dark:text-slate-300">Aynı Wi-Fi'deki telefonun kamerasıyla QR kodu okutun:</p>
            {info.urls.map((url) => (
              <p key={url} className="mt-1 break-all font-semibold text-arel-700 dark:text-gold-200">{url}</p>
            ))}
            <p className="mt-2 text-[11.5px] text-slate-400">
              Bazı kampüs ağları cihazların birbirini görmesini engeller; o durumda telefonun mobil erişim noktasına
              bağlanın.
            </p>
          </div>
        </div>
      ) : (
        <div className="text-sm text-slate-600 dark:text-slate-300">
          <p>Şu an yalnızca bu bilgisayardan erişilebilir.</p>
          <p className="mt-1.5 text-[12.5px] text-slate-500 dark:text-slate-400">
            Açmak için masaüstündeki <b>“AREL Asistan - Telefondan Erişim”</b> kısayolunu çalıştırın (yönetici onayı
            ister). Ardından burada telefonla okutulacak QR kodu görünür.
          </p>
        </div>
      )}
    </Card>
  )
}
