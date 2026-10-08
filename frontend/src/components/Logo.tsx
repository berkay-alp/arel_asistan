// İstanbul Arel Üniversitesi'nin resmi amblemi (yuvarlak mühür) ve üst çubuk için beyaz yazılı tam logo.
export function Logo({ size = 36, className }: { size?: number; className?: string }) {
  return (
    <img
      src="/arel-amblem.png"
      width={size}
      height={size}
      alt=""
      aria-hidden="true"
      draggable={false}
      className={className}
      style={{ width: size, height: size }}
    />
  )
}

/** Koyu zemin (lacivert üst çubuk) için yazılı tam logo. */
export function WordmarkLogo({ height = 34 }: { height?: number }) {
  return (
    <img
      src="/arel-logo-beyaz.png"
      height={height}
      alt="İstanbul Arel Üniversitesi"
      draggable={false}
      style={{ height, width: 'auto' }}
    />
  )
}
