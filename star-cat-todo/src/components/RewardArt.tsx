export function RewardArt({ id, emoji }: { id: string; emoji: string }) {
  if (id === 'r-drink') return <DrinkArt />
  if (id === 'r-cake') return <CakeArt />
  if (id === 'r-show') return <SofaArt />
  if (id === 'r-gift') return <GiftArt />
  return <div className="grid h-[72px] place-items-center text-4xl">{emoji}</div>
}

function DrinkArt() {
  return (
    <svg viewBox="0 0 80 80" className="mx-auto h-[72px] w-[72px]" aria-hidden="true">
      <path d="M24 22 H56 L52 68 H28 Z" fill="#F4E2C8" stroke="#E2C7A4" strokeWidth="2" />
      <path d="M27 34 H53 L51 64 H29 Z" fill="#C9844A" />
      <circle cx="36" cy="46" r="3" fill="#6B3E22" />
      <circle cx="46" cy="54" r="3.2" fill="#6B3E22" />
      <circle cx="40" cy="58" r="2.4" fill="#6B3E22" />
      <rect x="22" y="16" width="36" height="8" rx="3" fill="#F7EFE4" stroke="#E2C7A4" />
      <path d="M46 16 L52 6" stroke="#F49AB8" strokeWidth="3" strokeLinecap="round" />
    </svg>
  )
}

function CakeArt() {
  return (
    <svg viewBox="0 0 80 80" className="mx-auto h-[72px] w-[72px]" aria-hidden="true">
      <ellipse cx="40" cy="64" rx="26" ry="6" fill="#F3D7C4" />
      <path d="M16 40 H64 V58 Q40 68 16 58 Z" fill="#FFF4EA" />
      <path d="M16 40 Q40 50 64 40 V48 Q40 58 16 48 Z" fill="#F7B7C8" />
      <path d="M18 30 H62 V42 Q40 50 18 42 Z" fill="#FFE7A8" />
      <circle cx="32" cy="26" r="6" fill="#E23B4A" />
      <circle cx="44" cy="24" r="7" fill="#E23B4A" />
      <path d="M44 18 Q48 12 52 16" fill="none" stroke="#5E9E72" strokeWidth="2" />
    </svg>
  )
}

function SofaArt() {
  return (
    <svg viewBox="0 0 80 80" className="mx-auto h-[72px] w-[72px]" aria-hidden="true">
      <rect x="14" y="34" width="52" height="24" rx="8" fill="#E7C7A4" />
      <rect x="10" y="30" width="12" height="28" rx="6" fill="#D7B08A" />
      <rect x="58" y="30" width="12" height="28" rx="6" fill="#D7B08A" />
      <rect x="22" y="28" width="16" height="14" rx="4" fill="#C9B6E8" />
      <rect x="42" y="28" width="16" height="14" rx="4" fill="#F2D48A" />
      <rect x="18" y="56" width="6" height="8" rx="2" fill="#C4A07A" />
      <rect x="56" y="56" width="6" height="8" rx="2" fill="#C4A07A" />
    </svg>
  )
}

function GiftArt() {
  return (
    <svg viewBox="0 0 80 80" className="mx-auto h-[72px] w-[72px]" aria-hidden="true">
      <rect x="16" y="32" width="48" height="34" rx="6" fill="#F4C6D6" />
      <rect x="36" y="32" width="8" height="34" fill="#F2A0BC" />
      <rect x="14" y="26" width="52" height="12" rx="4" fill="#F7D0DE" />
      <path d="M40 26 C28 10 18 22 32 28" fill="none" stroke="#E7B24A" strokeWidth="4" />
      <path d="M40 26 C52 10 62 22 48 28" fill="none" stroke="#E7B24A" strokeWidth="4" />
    </svg>
  )
}
