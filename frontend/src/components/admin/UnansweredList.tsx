import { SearchX, ShieldAlert, ThumbsDown } from 'lucide-react'
import type { UnansweredData } from '../../api/types'
import { formatDateTime, relativeTime } from '../../lib/format'

/** Önizleme için Markdown işaretlerini ve kaynak etiketlerini atar. */
const plain = (text: string) =>
  text.replace(/\[[^\]]{3,200}\]/g, '').replace(/[*_#`>]/g, '').replace(/\s+/g, ' ').trim()

/** "Bilgi bulamadım" denen sorular ve 👎 alan cevaplar: hangi belgelerin eksik olduğunu gösterir. */
export function UnansweredList({ data }: { data: UnansweredData | null }) {
  if (!data) return <p className="text-sm text-slate-500">Yükleniyor…</p>
  const topics = Object.entries(data.not_found_by_topic)
  return (
    <div className="flex flex-col gap-5">
      <section>
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <SearchX size={16} className="text-gold-600 dark:text-gold-400" />
          <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">
            Belgelerde bulunamayan sorular <span className="font-normal text-slate-500">(son {data.days} gün)</span>
          </h3>
        </div>
        {topics.length > 0 && (
          <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
            Konulara göre:{' '}
            {topics.map(([topic, count], i) => (
              <span key={topic}>
                {i > 0 && ' · '}
                {topic} <b className="text-slate-700 dark:text-slate-200">{count}</b>
              </span>
            ))}
          </p>
        )}
        {data.not_found.length === 0 ? (
          <p className="text-sm text-slate-500">Bu dönemde cevapsız kalan soru yok. 🎉</p>
        ) : (
          <div className="thin-scroll overflow-x-auto rounded-xl border border-slate-200 dark:border-arel-800">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500 dark:bg-arel-900 dark:text-slate-400">
                <tr>
                  <th className="px-3 py-2">Soru</th>
                  <th className="px-3 py-2">Konu</th>
                  <th className="px-3 py-2 text-right">Kaç kez</th>
                  <th className="px-3 py-2">Son</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-arel-800">
                {data.not_found.map((item) => (
                  <tr key={item.question}>
                    <td className="px-3 py-2 text-slate-800 dark:text-slate-100">{item.question}</td>
                    <td className="px-3 py-2 text-xs text-slate-500 dark:text-slate-400">{item.topic}</td>
                    <td className="px-3 py-2 text-right font-semibold" style={{ fontVariantNumeric: 'tabular-nums' }}>
                      {item.count}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-xs text-slate-500" title={formatDateTime(item.last_asked)}>
                      {relativeTime(item.last_asked)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-2 text-[11.5px] text-slate-400">
          Sık sorulup cevapsız kalan konular, sisteme eklenmesi gereken belgeleri veya Öğrenci İşleri'nin hazırlayabileceği
          yeni duyuruları işaret eder.
        </p>
      </section>

      <section>
        <div className="mb-2 flex items-center gap-2">
          <ThumbsDown size={16} className="text-gold-600 dark:text-gold-400" />
          <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">Olumsuz değerlendirilen cevaplar</h3>
        </div>
        {data.negative_feedback.length === 0 ? (
          <p className="text-sm text-slate-500">Bu dönemde 👎 alan cevap yok.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {data.negative_feedback.map((item) => (
              <li key={item.id} className="rounded-xl border border-slate-200 p-3 text-sm dark:border-arel-800">
                <p className="font-medium text-slate-800 dark:text-slate-100">{item.question ?? '(soru bulunamadı)'}</p>
                {item.comment && (
                  <p className="mt-1 rounded-lg bg-rose-50 px-2 py-1 text-xs text-rose-700 dark:bg-rose-900/30 dark:text-rose-200">
                    “{item.comment}”
                  </p>
                )}
                <p className="mt-1 line-clamp-2 text-xs text-slate-500 dark:text-slate-400">{plain(item.answer)}</p>
                <p className="mt-1 text-[11px] text-slate-400">{formatDateTime(item.created_at)}</p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <div className="mb-2 flex items-center gap-2">
          <ShieldAlert size={16} className="text-gold-600 dark:text-gold-400" />
          <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">Engellenen saldırı denemeleri</h3>
        </div>
        {!data.blocked?.length ? (
          <p className="text-sm text-slate-500">Bu dönemde engellenen istem enjeksiyonu denemesi yok.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {data.blocked.map((item) => (
              <li key={`${item.created_at}-${item.question}`} className="rounded-xl border border-slate-200 p-3 text-sm dark:border-arel-800">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800 dark:bg-amber-900/40 dark:text-amber-200">
                    {item.category_label}
                  </span>
                  <span className="text-[11px] text-slate-400" title={formatDateTime(item.created_at)}>
                    {relativeTime(item.created_at)}
                  </span>
                </div>
                <p className="mt-1 break-words font-mono text-[12.5px] text-slate-700 dark:text-slate-200">{item.question}</p>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-[11.5px] text-slate-400">
          Bu istekler yapay zekâya iletilmeden reddedildi; "Talimat sızıntısı" olanlarda modelin cevabı öğrenciye
          ulaşmadan güvenli bir metinle değiştirildi.
        </p>
      </section>
    </div>
  )
}
