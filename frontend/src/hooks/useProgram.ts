import { useCallback, useState } from 'react'
import type { Program } from '../api/types'

const STORAGE_KEY = 'arel-asistan-program'

export const PROGRAM_OPTIONS: { value: Program; label: string; short: string }[] = [
  { value: 'onlisans_lisans', label: 'Ön lisans / Lisans', short: 'Ön lisans / Lisans' },
  { value: 'lisansustu', label: 'Lisansüstü (Yüksek lisans / Doktora)', short: 'Lisansüstü' },
  { value: 'hazirlik', label: 'Yabancı Dil Hazırlık', short: 'Hazırlık' },
  { value: 'tip', label: 'Tıp Fakültesi', short: 'Tıp Fakültesi' },
]

function load(): Program | null {
  try {
    const value = localStorage.getItem(STORAGE_KEY)
    return PROGRAM_OPTIONS.some((o) => o.value === value) ? (value as Program) : null
  } catch {
    return null
  }
}

/** Öğrencinin seçtiği program (cevaplar bu programın yönetmeliğine odaklanır); tarayıcıda saklanır. */
export function useProgram() {
  const [program, setProgramState] = useState<Program | null>(load)
  const setProgram = useCallback((value: Program | null) => {
    setProgramState(value)
    try {
      if (value) localStorage.setItem(STORAGE_KEY, value)
      else localStorage.removeItem(STORAGE_KEY)
    } catch {
      /* depolama kapalı */
    }
  }, [])
  return { program, setProgram }
}
