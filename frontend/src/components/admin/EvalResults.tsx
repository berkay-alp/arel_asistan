import type { EvalResponse } from '../../api/types'
import { api } from '../../api/client'
import { Markdown } from '../Markdown'

/** eval/run_eval.py çıktıları: karşılaştırma tabloları ve grafikler. */
export function EvalResults({ data }: { data: EvalResponse | null }) {
  if (!data) return <p className="text-sm text-slate-500">Yükleniyor…</p>
  if (!data.available) {
    return <p className="text-sm text-slate-500">{data.message ?? 'Değerlendirme sonucu yok.'}</p>
  }
  return (
    <div className="flex flex-col gap-4">
      {data.markdown && (
        <div className="thin-scroll overflow-x-auto rounded-xl border border-slate-200 p-4 dark:border-arel-800">
          <Markdown text={data.markdown} className="prose-sm prose-table:text-xs prose-th:px-2 prose-td:px-2" />
        </div>
      )}
      {data.images && data.images.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2">
          {data.images.map((name) => (
            <figure key={name} className="overflow-hidden rounded-xl border border-slate-200 bg-white p-2 dark:border-arel-800">
              <img src={api.evalFileUrl(name)} alt={name} className="w-full" loading="lazy" />
              <figcaption className="mt-1 text-center text-[11px] text-slate-500">{name}</figcaption>
            </figure>
          ))}
        </div>
      )}
    </div>
  )
}
