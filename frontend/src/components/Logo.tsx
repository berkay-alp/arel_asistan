// Basit, kuruma özgü logo işareti: lacivert daire içinde altın "A".
export function Logo({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <circle cx="24" cy="24" r="23" fill="#00326e" />
      <circle cx="24" cy="24" r="20" fill="none" stroke="#b59556" strokeWidth="1.5" />
      <path d="M24 11 L34.5 36 H29.8 L27.6 30.5 H20.4 L18.2 36 H13.5 Z M22 26.5 H26 L24 21.2 Z" fill="#cdb78d" />
    </svg>
  )
}
