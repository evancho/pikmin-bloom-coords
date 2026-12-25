import { characterAssets } from '../config/characterAssets'
import type { Pose, ThemeId } from '../types'

interface Props {
  themeId: ThemeId
  pose?: Pose
  size?: number
  className?: string
}

export function CatArt({ themeId, pose = 'idle', size = 96, className }: Props) {
  const src = characterAssets[themeId][pose]
  if (src) {
    return (
      <img
        src={src}
        alt=""
        width={size}
        height={size}
        className={className}
        draggable={false}
      />
    )
  }
  return <CatSvg themeId={themeId} pose={pose} size={size} className={className} />
}

function CatSvg({ themeId, pose, size, className }: Required<Pick<Props, 'themeId' | 'pose' | 'size'>> & { className?: string }) {
  const jump = pose === 'celebrate'
  const bodyY = jump ? 78 : 86
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 160 160"
      className={className}
      aria-hidden="true"
    >
      {themeId === 'star' && <StarCat bodyY={bodyY} jump={jump} />}
      {themeId === 'adventure' && <AdventureCat bodyY={bodyY} jump={jump} />}
      {themeId === 'calico' && <CalicoCat bodyY={bodyY} jump={jump} />}
      {themeId === 'ragdoll' && <RagdollCat bodyY={bodyY} jump={jump} />}
    </svg>
  )
}

function Face({
  cx,
  cy,
  eye,
  blush,
}: {
  cx: number
  cy: number
  eye: string
  blush: string
}) {
  return (
    <g>
      <ellipse cx={cx - 12} cy={cy} rx="4.2" ry="5.2" fill={eye} />
      <ellipse cx={cx + 12} cy={cy} rx="4.2" ry="5.2" fill={eye} />
      <circle cx={cx - 10.6} cy={cy - 1.4} r="1.3" fill="#fff" />
      <circle cx={cx + 13.4} cy={cy - 1.4} r="1.3" fill="#fff" />
      <ellipse cx={cx - 22} cy={cy + 10} rx="6" ry="3.4" fill={blush} opacity="0.85" />
      <ellipse cx={cx + 22} cy={cy + 10} rx="6" ry="3.4" fill={blush} opacity="0.85" />
      <path d={`M${cx - 4} ${cy + 8} Q${cx} ${cy + 12} ${cx + 4} ${cy + 8}`} fill="none" stroke="#5A463C" strokeWidth="1.6" strokeLinecap="round" />
      <path d={`M${cx} ${cy + 6} L${cx - 2.2} ${cy + 9} L${cx + 2.2} ${cy + 9} Z`} fill="#E38AA8" />
    </g>
  )
}

function StarCat({ bodyY, jump }: { bodyY: number; jump: boolean }) {
  const arm = jump ? -18 : 0
  return (
    <g>
      <ellipse cx="80" cy="148" rx="34" ry="6" fill="#9E87DB" opacity="0.18" />
      <path d="M46 62 L38 28 L62 52 Z" fill="#2C2438" />
      <path d="M114 62 L122 28 L98 52 Z" fill="#2C2438" />
      <path d="M48 58 L42 36 L60 52 Z" fill="#F2A6C8" />
      <path d="M112 58 L118 36 L100 52 Z" fill="#F2A6C8" />
      <ellipse cx="80" cy="78" rx="40" ry="36" fill="#2C2438" />
      <ellipse cx="80" cy={bodyY + 18} rx="32" ry="28" fill="#2C2438" />
      <path d="M48 70 Q80 46 112 70 L104 58 Q80 40 56 58 Z" fill="#9E87DB" />
      <path d="M40 72 Q80 62 120 72 L116 78 Q80 68 44 78 Z" fill="#7C68C4" />
      <circle cx="104" cy="52" r="4" fill="#FFD166" />
      <path d="M104 44 L105.4 48.2 L110 48.4 L106.4 51 L107.6 55.4 L104 52.8 L100.4 55.4 L101.6 51 L98 48.4 L102.6 48.2 Z" fill="#FFD166" />
      <Face cx={80} cy={76} eye="#FFD166" blush="#F2A6C8" />
      <path d={`M50 ${bodyY + 8} Q${36 + arm} ${bodyY - 8} ${48} ${bodyY - 22}`} fill="none" stroke="#2C2438" strokeWidth="10" strokeLinecap="round" />
      <path d={`M110 ${bodyY + 8} Q${124 - arm} ${bodyY - 8} ${112} ${bodyY - 22}`} fill="none" stroke="#2C2438" strokeWidth="10" strokeLinecap="round" />
      {jump && (
        <g fill="#FFD166">
          <circle cx="28" cy="36" r="3" />
          <circle cx="132" cy="30" r="2.4" />
          <circle cx="124" cy="58" r="2" />
        </g>
      )}
    </g>
  )
}

function AdventureCat({ bodyY, jump }: { bodyY: number; jump: boolean }) {
  return (
    <g>
      <ellipse cx="80" cy="148" rx="34" ry="6" fill="#F79B5C" opacity="0.2" />
      <path d="M48 60 L40 26 L64 50 Z" fill="#F0A15A" />
      <path d="M112 60 L120 26 L96 50 Z" fill="#F0A15A" />
      <ellipse cx="80" cy="76" rx="40" ry="36" fill="#F6B06A" />
      <ellipse cx="80" cy={bodyY + 20} rx="34" ry="28" fill="#F6B06A" />
      <path d="M54 92 Q80 78 106 92 L100 108 Q80 98 60 108 Z" fill="#E23B3B" />
      <rect x="108" y={bodyY + 8} width="18" height="22" rx="4" fill="#8B5A2B" />
      <Face cx={80} cy={74} eye="#3D6B4F" blush="#F2A6C8" />
      <path d={`M118 ${jump ? 48 : 70} L128 ${jump ? 18 : 40}`} stroke="#C9A227" strokeWidth="3" />
      <path d={`M128 ${jump ? 18 : 40} L122 ${jump ? 22 : 44} L130 ${jump ? 28 : 50} Z`} fill="#FFD166" />
    </g>
  )
}

function CalicoCat({ bodyY, jump }: { bodyY: number; jump: boolean }) {
  return (
    <g>
      <ellipse cx="80" cy="148" rx="34" ry="6" fill="#78C29B" opacity="0.2" />
      <path d="M48 60 L42 28 L64 52 Z" fill="#F4E6C8" />
      <path d="M112 60 L118 28 L96 52 Z" fill="#3E3552" />
      <ellipse cx="80" cy="76" rx="40" ry="36" fill="#FFF6E4" />
      <ellipse cx="58" cy="70" rx="14" ry="12" fill="#F0A15A" />
      <ellipse cx="104" cy="68" rx="13" ry="12" fill="#3E3552" />
      <ellipse cx="80" cy={bodyY + 20} rx="34" ry="28" fill="#FFF6E4" />
      <ellipse cx="62" cy={bodyY + 16} rx="12" ry="10" fill="#F0A15A" />
      <path d="M78 28 Q80 16 86 28" fill="none" stroke="#5E9E72" strokeWidth="3" />
      <ellipse cx="84" cy="18" rx="6" ry="3.5" fill="#78C29B" transform="rotate(-20 84 18)" />
      <Face cx={80} cy={76} eye="#4A3F35" blush="#FF9E9D" />
      {jump && <circle cx="80" cy="118" r="8" fill="#FFD166" />}
    </g>
  )
}

function RagdollCat({ bodyY, jump }: { bodyY: number; jump: boolean }) {
  return (
    <g>
      <ellipse cx="80" cy="148" rx="36" ry="6" fill="#F49AB8" opacity="0.22" />
      <path d="M50 58 L46 30 L66 52 Z" fill="#E7D3C4" />
      <path d="M110 58 L114 30 L94 52 Z" fill="#C4A48A" />
      <ellipse cx="80" cy="78" rx="42" ry="36" fill="#F7EFE8" />
      <ellipse cx="80" cy="86" rx="22" ry="16" fill="#EFE0D4" />
      <ellipse cx="80" cy={bodyY + 22} rx="36" ry="28" fill="#F7EFE8" />
      <path d="M58 96 Q80 88 102 96 L98 104 Q80 98 62 104 Z" fill="#F49AB8" />
      <circle cx="80" cy="100" r="4" fill="#FFD778" />
      <Face cx={80} cy={74} eye="#5B8FBF" blush="#F49AB8" />
      {jump && (
        <g fill="#F49AB8">
          <circle cx="30" cy="40" r="3" />
          <circle cx="130" cy="36" r="2.5" />
        </g>
      )}
    </g>
  )
}
