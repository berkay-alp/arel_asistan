// Not ortalaması ve devamsızlık hesapları (kurallar /api/tools/rules'tan gelir).

export interface CourseRow {
  id: number
  name: string
  akts: string
  grade: string
  /** Ders tekrar ediliyorsa önceki harf notu (genel ortalamadan çıkarılır). */
  previous: string
}

export interface GpaResult {
  termCredits: number
  termAverage: number | null
  cumulative: number | null
  totalCredits: number | null
  /** Hedef hesabı için: tekrarlar çıkarıldıktan sonra önceki puan ve kredi. */
  basePoints: number | null
  baseCredits: number | null
  plannedCredits: number
  hasNA: boolean
}

/** "2,85" veya "2.85" gibi girişleri sayıya çevirir; boş/geçersizse null. */
export function parseNumber(value: string): number | null {
  const trimmed = value.trim()
  if (!trimmed) return null
  const n = Number(trimmed.replace(',', '.'))
  return Number.isFinite(n) ? n : null
}

/** Yönetmelikteki gibi virgülden sonra iki basamak. */
export function round2(value: number): number {
  return Math.round(value * 100 + 1e-9) / 100
}

export function formatTr(value: number, digits = 2): string {
  return value.toFixed(digits).replace('.', ',')
}

/**
 * Dönem ortalaması (YNO) ve yeni genel ortalama (GNO): Σ(AKTS × katsayı) / Σ AKTS.
 * Tekrar edilen derste eski not önceki toplamdan çıkarılır, en son alınan not geçerli olur.
 */
export function computeGpa(
  rows: CourseRow[],
  coefficients: Record<string, number>,
  previousGpa: string,
  previousCredits: string,
): GpaResult {
  let termPoints = 0
  let termCredits = 0
  let plannedCredits = 0
  let removedPoints = 0
  let removedCredits = 0
  let hasNA = false
  for (const row of rows) {
    const akts = parseNumber(row.akts)
    if (akts === null || akts <= 0) continue
    plannedCredits += akts
    const coef = coefficients[row.grade]
    if (coef !== undefined) {
      termPoints += akts * coef
      termCredits += akts
      if (row.grade === 'NA') hasNA = true
    }
    const old = coefficients[row.previous]
    if (old !== undefined) {
      removedPoints += akts * old
      removedCredits += akts
    }
  }
  const gpa = parseNumber(previousGpa)
  const credits = parseNumber(previousCredits)
  const hasPrevious = gpa !== null && credits !== null && credits > 0 && gpa >= 0 && gpa <= 4
  const basePoints = hasPrevious ? gpa * credits - removedPoints : null
  const baseCredits = hasPrevious ? Math.max(credits - removedCredits, 0) : null
  const termAverage = termCredits > 0 ? round2(termPoints / termCredits) : null
  let cumulative: number | null = null
  let totalCredits: number | null = null
  if (basePoints !== null && baseCredits !== null && baseCredits + termCredits > 0) {
    totalCredits = baseCredits + termCredits
    cumulative = round2(Math.max(basePoints + termPoints, 0) / totalCredits)
  }
  return { termCredits, termAverage, cumulative, totalCredits, basePoints, baseCredits, plannedCredits, hasNA }
}

/** Hedef genel ortalamaya ulaşmak için bu dönem gereken ortalama (null: hesaplanamaz). */
export function requiredTermAverage(result: GpaResult, target: number): number | null {
  if (result.basePoints === null || result.baseCredits === null || result.plannedCredits <= 0) return null
  return (target * (result.baseCredits + result.plannedCredits) - result.basePoints) / result.plannedCredits
}

export interface AttendanceResult {
  totalHours: number
  minAttendHours: number
  allowedAbsence: number
  used: number
  remaining: number
  /** Kalan hak kaç haftalık derse denk geliyor. */
  remainingWeeks: number
  status: 'ok' | 'warning' | 'over'
}

/** En az %minPct devam şartıyla izin verilen devamsızlık: toplam saatin (100 - minPct)%'i, aşağı yuvarlanır. */
export function computeAttendance(weeklyHours: number, weeks: number, minPct: number, used: number): AttendanceResult {
  const totalHours = weeklyHours * weeks
  const minAttendHours = Math.ceil((totalHours * minPct) / 100 - 1e-9)
  const allowedAbsence = Math.max(totalHours - minAttendHours, 0)
  const remaining = allowedAbsence - used
  const status = remaining < 0 ? 'over' : allowedAbsence > 0 && used / allowedAbsence >= 0.75 ? 'warning' : 'ok'
  return {
    totalHours,
    minAttendHours,
    allowedAbsence,
    used,
    remaining,
    remainingWeeks: weeklyHours > 0 ? Math.floor(Math.max(remaining, 0) / weeklyHours) : 0,
    status,
  }
}
