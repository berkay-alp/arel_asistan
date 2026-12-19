import { useMemo, useState } from 'react'
import { ExternalLink, FlaskConical, Search, Undo2 } from 'lucide-react'
import type { DocumentItem } from '../../api/types'
import { relativeTime, formatDateTime } from '../../lib/format'
import { typeLabel } from '../../lib/docTypes'
import { StatusBadge, TypeBadge } from '../TypeBadge'

interface Props {
  items: DocumentItem[]
  onSimulate?: (doc: DocumentItem, action: 'apply' | 'revert') => void
  simulateDisabled?: boolean
}

/** Belge tablosu: ad, tür, katman, durum, son güncelleme, URL; arama ve filtreleme. */
export function DocumentsTable({ items, onSimulate, simulateDisabled }: Props) {
  const [query, setQuery] = useState('')
  const [type, setType] = useState('')
  const [status, setStatus] = useState('')
  const [tier, setTier] = useState('')
  const [limit, setLimit] = useState(50)

  const types = useMemo(() => Array.from(new Set(items.map((i) => i.source_type))).sort(), [items])
  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase('tr')
    return items.filter(
      (i) =>
        (!q || i.title.toLocaleLowerCase('tr').includes(q) || i.display_url.toLocaleLowerCase('tr').includes(q)) &&
        (!type || i.source_type === type) &&
        (!status || i.status === status) &&
        (!tier || String(i.tier) === tier),
    )
  }, [items, query, type, status, tier])

  const select = 'rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm dark:border-arel-700 dark:bg-arel-900'
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex min-w-[200px] flex-1 items-center gap-2 rounded-lg border border-slate-300 px-2.5 dark:border-arel-700">
          <Search size={15} className="text-slate-500" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Belge adı veya URL ara…"
            className="w-full bg-transparent py-1.5 text-sm outline-none"
          />
        </div>
        <select value={type} onChange={(e) => setType(e.target.value)} className={select}>
          <option value="">Tüm türler</option>
          {types.map((t) => (
            <option key={t} value={t}>
              {typeLabel(t)}
            </option>
          ))}
        </select>
        <select value={tier} onChange={(e) => setTier(e.target.value)} className={select}>
          <option value="">Tüm katmanlar</option>
          {[1, 2, 3, 4].map((t) => (
            <option key={t} value={t}>
              Katman {t}
            </option>
          ))}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className={select}>
          <option value="">Tüm durumlar</option>
          <option value="aktif">Aktif</option>
          <option value="kaldirildi">Kaldırıldı</option>
          <option value="hata">Hata</option>
        </select>
        <span className="text-xs text-slate-500">{filtered.length} belge</span>
      </div>
      <div className="thin-scroll overflow-x-auto rounded-xl border border-slate-200 dark:border-arel-800">
        <table className="w-full min-w-[760px] text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500 dark:bg-arel-900 dark:text-slate-400">
            <tr>
              <th className="px-3 py-2">Belge</th>
              <th className="px-3 py-2">Tür</th>
              <th className="px-3 py-2">Katman</th>
              <th className="px-3 py-2">Durum</th>
              <th className="px-3 py-2">Chunk</th>
              <th className="px-3 py-2">Son değişiklik</th>
              {onSimulate && <th className="px-3 py-2 text-right">Demo</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-arel-800">
            {filtered.slice(0, limit).map((doc) => (
              <tr key={doc.id} className="hover:bg-slate-50/70 dark:hover:bg-arel-800/30">
                <td className="max-w-[420px] px-3 py-2">
                  <a href={doc.url} target="_blank" rel="noreferrer" className="group inline-flex items-start gap-1 font-medium text-slate-800 hover:text-arel-600 dark:text-slate-100 dark:hover:text-gold-300">
                    <span className="line-clamp-2">{doc.title}</span>
                    <ExternalLink size={12} className="mt-1 shrink-0 opacity-40 group-hover:opacity-100" />
                  </a>
                  {doc.error && <p className="line-clamp-1 text-[11px] text-amber-600">{doc.error}</p>}
                </td>
                <td className="px-3 py-2"><TypeBadge type={doc.source_type} /></td>
                <td className="px-3 py-2 text-slate-600 dark:text-slate-300">{doc.tier}</td>
                <td className="px-3 py-2"><StatusBadge status={doc.status} /></td>
                <td className="px-3 py-2 tabular-nums text-slate-600 dark:text-slate-300">{doc.chunk_count}</td>
                <td className="whitespace-nowrap px-3 py-2 text-xs text-slate-500" title={formatDateTime(doc.last_changed_at)}>
                  {relativeTime(doc.last_changed_at)}
                </td>
                {onSimulate && (
                  <td className="whitespace-nowrap px-3 py-2 text-right">
                    {doc.status === 'aktif' && (
                      <div className="inline-flex gap-1">
                        <button
                          type="button"
                          disabled={simulateDisabled}
                          onClick={() => onSimulate(doc, 'apply')}
                          className="inline-flex items-center gap-1 rounded-md border border-violet-300 px-2 py-1 text-[11px] font-semibold text-violet-700 hover:bg-violet-50 disabled:opacity-40 dark:border-violet-700 dark:text-violet-200 dark:hover:bg-violet-900/30"
                          title="Belgede içerik değişikliği simüle et ve yalnızca bu belgeyi yeniden tara"
                        >
                          <FlaskConical size={12} /> Değiştir
                        </button>
                        <button
                          type="button"
                          disabled={simulateDisabled}
                          onClick={() => onSimulate(doc, 'revert')}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-40 dark:border-arel-700 dark:text-slate-300 dark:hover:bg-arel-800"
                          title="Simülasyonu geri al"
                        >
                          <Undo2 size={12} /> Geri al
                        </button>
                      </div>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {filtered.length > limit && (
        <button type="button" onClick={() => setLimit((l) => l + 100)} className="mt-2 text-sm font-medium text-arel-600 hover:underline dark:text-gold-300">
          Daha fazla göster ({filtered.length - limit} belge daha)
        </button>
      )}
    </div>
  )
}
