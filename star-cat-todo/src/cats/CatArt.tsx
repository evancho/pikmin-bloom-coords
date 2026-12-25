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
        style={{ width: size, height: size, objectFit: 'contain' }}
      />
    )
  }
  return <CatSvg themeId={themeId} pose={pose} size={size} className={className} />
}

function CatSvg({
  themeId,
  pose,
  size,
  className,
}: {
  themeId: ThemeId
  pose: Pose
  size: number
  className?: string
}) {
  return (
    <svg width={size} height={size} viewBox="0 0 200 200" className={className} aria-hidden="true">
      {themeId === 'star' && <StarCat pose={pose} />}
      {themeId === 'adventure' && <AdventureCat pose={pose} />}
      {themeId === 'calico' && <CalicoCat pose={pose} />}
      {themeId === 'ragdoll' && <RagdollCat pose={pose} />}
    </svg>
  )
}

function Eyes({ cx, cy, fill, happy }: { cx: number; cy: number; fill: string; happy?: boolean }) {
  if (happy) {
    return (
      <g fill="none" stroke={fill} strokeWidth="3.2" strokeLinecap="round">
        <path d={`M${cx - 18} ${cy + 2} Q${cx - 12} ${cy - 6} ${cx - 6} ${cy + 2}`} />
        <path d={`M${cx + 6} ${cy + 2} Q${cx + 12} ${cy - 6} ${cx + 18} ${cy + 2}`} />
      </g>
    )
  }
  return (
    <g>
      <ellipse cx={cx - 13} cy={cy} rx="6.2" ry="7.4" fill={fill} />
      <ellipse cx={cx + 13} cy={cy} rx="6.2" ry="7.4" fill={fill} />
      <circle cx={cx - 11} cy={cy - 2.2} r="2" fill="#fff" />
      <circle cx={cx + 15} cy={cy - 2.2} r="2" fill="#fff" />
    </g>
  )
}

function Smile({ cx, cy, open }: { cx: number; cy: number; open?: boolean }) {
  return (
    <g>
      <path d={`M${cx} ${cy} L${cx - 3.2} ${cy + 4} L${cx + 3.2} ${cy + 4} Z`} fill="#F0A0B4" />
      {open ? (
        <ellipse cx={cx} cy={cy + 10} rx="6" ry="4.5" fill="#E27D96" />
      ) : (
        <path d={`M${cx - 7} ${cy + 8} Q${cx} ${cy + 14} ${cx + 7} ${cy + 8}`} fill="none" stroke="#6A4A42" strokeWidth="1.8" strokeLinecap="round" />
      )}
    </g>
  )
}

function StarCat({ pose }: { pose: Pose }) {
  const jump = pose === 'celebrate'
  return (
    <g>
      <ellipse cx="100" cy="184" rx="46" ry="8" fill="#9E87DB" opacity="0.16" />
      <path d="M58 78 L46 34 L84 66 Z" fill="#241C30" />
      <path d="M142 78 L154 34 L116 66 Z" fill="#241C30" />
      <path d="M62 72 L54 44 L80 64 Z" fill="#F2A6C8" />
      <path d="M138 72 L146 44 L120 64 Z" fill="#F2A6C8" />
      <ellipse cx="100" cy="98" rx="52" ry="46" fill="#2A2236" />
      <ellipse cx="100" cy={jump ? 142 : 150} rx="40" ry="32" fill="#2A2236" />
      <path d="M48 86 Q100 48 152 86 L140 70 Q100 42 60 70 Z" fill="#9E87DB" />
      <path d="M40 88 Q100 74 160 88 L154 98 Q100 84 46 98 Z" fill="#7D67C7" />
      <path d="M132 58 L136 70 L148 70 L138 78 L142 90 L132 82 L122 90 L126 78 L116 70 L128 70 Z" fill="#FFD166" />
      <Eyes cx={100} cy={96} fill="#FFD166" happy={jump} />
      <ellipse cx="74" cy="112" rx="8" ry="4.5" fill="#F2A6C8" opacity="0.9" />
      <ellipse cx="126" cy="112" rx="8" ry="4.5" fill="#F2A6C8" opacity="0.9" />
      <Smile cx={100} cy={108} open={jump} />
      <path d="M78 128 Q100 142 122 128 L116 136 Q100 146 84 136 Z" fill="#7D67C7" />
      <circle cx="100" cy="136" r="5" fill="#FFD166" />
      {jump ? (
        <>
          <path d="M62 132 Q40 108 58 92" fill="none" stroke="#2A2236" strokeWidth="12" strokeLinecap="round" />
          <path d="M138 132 Q168 100 150 84" fill="none" stroke="#2A2236" strokeWidth="12" strokeLinecap="round" />
          <path d="M168 70 L172 80 L182 80 L174 86 L177 96 L168 90 L159 96 L162 86 L154 80 L164 80 Z" fill="#FFD166" />
        </>
      ) : (
        <>
          <ellipse cx="68" cy="158" rx="12" ry="8" fill="#2A2236" />
          <ellipse cx="132" cy="158" rx="12" ry="8" fill="#2A2236" />
        </>
      )}
    </g>
  )
}

function AdventureCat({ pose }: { pose: Pose }) {
  const jump = pose === 'celebrate'
  return (
    <g>
      <ellipse cx="100" cy="184" rx="48" ry="8" fill="#F79B5C" opacity="0.18" />
      <path d="M56 74 L48 28 L86 62 Z" fill="#F0A15A" />
      <path d="M144 74 L152 28 L114 62 Z" fill="#F0A15A" />
      <path d="M62 68 L56 42 L80 60 Z" fill="#FFD7B0" />
      <path d="M138 68 L144 42 L120 60 Z" fill="#FFD7B0" />
      <ellipse cx="100" cy="96" rx="54" ry="48" fill="#F6B56E" />
      <path d="M70 58 Q78 78 72 96" fill="none" stroke="#E08945" strokeWidth="4" strokeLinecap="round" />
      <path d="M100 52 Q100 74 100 92" fill="none" stroke="#E08945" strokeWidth="4" strokeLinecap="round" />
      <path d="M130 58 Q122 78 128 96" fill="none" stroke="#E08945" strokeWidth="4" strokeLinecap="round" />
      <ellipse cx="100" cy={jump ? 146 : 154} rx="42" ry="30" fill="#F6B56E" />
      <rect x="128" y={jump ? 118 : 128} width="28" height="34" rx="8" fill="#8B5A2B" />
      <rect x="134" y={jump ? 124 : 134} width="16" height="8" rx="2" fill="#C4894A" />
      <Eyes cx={100} cy={94} fill="#3E6B45" happy={jump} />
      <ellipse cx="72" cy="110" rx="8" ry="4.5" fill="#F2A6C8" />
      <ellipse cx="128" cy="110" rx="8" ry="4.5" fill="#F2A6C8" />
      <Smile cx={100} cy={106} open={jump} />
      <path d="M70 124 Q100 146 130 124 L122 138 Q100 150 78 138 Z" fill="#E23B3B" />
      <path d="M118 136 L128 168 L108 146 Z" fill="#C42E2E" />
      {jump ? (
        <>
          <path d="M58 128 Q36 96 62 84" fill="none" stroke="#F6B56E" strokeWidth="13" strokeLinecap="round" />
          <path d="M142 120 L168 52" stroke="#C9A227" strokeWidth="4" />
          <path d="M168 52 L160 58 L172 64 Z" fill="#FFD166" />
          <path d="M164 40 L168 50 L178 50 L170 56 L173 66 L164 60 L155 66 L158 56 L150 50 L160 50 Z" fill="#FFD166" />
        </>
      ) : (
        <>
          <ellipse cx="72" cy="164" rx="13" ry="8" fill="#F0A15A" />
          <ellipse cx="118" cy="164" rx="13" ry="8" fill="#F0A15A" />
          <path d="M150 108 L166 62" stroke="#C9A227" strokeWidth="3.5" />
          <path d="M166 62 L160 68 L170 72 Z" fill="#FFD166" />
        </>
      )}
    </g>
  )
}

function CalicoCat({ pose }: { pose: Pose }) {
  const jump = pose === 'celebrate'
  return (
    <g>
      <ellipse cx="100" cy="184" rx="48" ry="8" fill="#78C29B" opacity="0.18" />
      <path d="M58 76 L50 32 L86 64 Z" fill="#FFF6E8" />
      <path d="M142 76 L150 32 L114 64 Z" fill="#3A3148" />
      <ellipse cx="100" cy="98" rx="54" ry="48" fill="#FFF8EE" />
      <ellipse cx="68" cy="88" rx="20" ry="18" fill="#F0A15A" />
      <ellipse cx="136" cy="84" rx="18" ry="16" fill="#3A3148" />
      <ellipse cx="100" cy={jump ? 148 : 156} rx="44" ry="30" fill="#FFF8EE" />
      <ellipse cx="74" cy={jump ? 146 : 154} rx="16" ry="12" fill="#F0A15A" />
      <path d="M96 36 Q100 18 110 34" fill="none" stroke="#5E9E72" strokeWidth="3.5" />
      <ellipse cx="108" cy="22" rx="8" ry="4.5" fill="#78C29B" transform="rotate(-24 108 22)" />
      <Eyes cx={100} cy={96} fill="#4A3F35" happy={jump} />
      <ellipse cx="74" cy="112" rx="8" ry="4.5" fill="#FF9E9D" />
      <ellipse cx="126" cy="112" rx="8" ry="4.5" fill="#FF9E9D" />
      <Smile cx={100} cy={108} open={jump} />
      {jump ? (
        <g>
          <rect x="78" y="128" width="44" height="34" rx="6" fill="#78C29B" />
          <path d="M86 140 H114 M86 148 H108" stroke="#FFF8EE" strokeWidth="3" strokeLinecap="round" />
        </g>
      ) : (
        <g>
          <rect x="78" y="132" width="36" height="28" rx="8" fill="#8FCBAA" />
          <path d="M114 140 Q128 140 126 152 Q124 160 114 156" fill="none" stroke="#8FCBAA" strokeWidth="5" />
          <ellipse cx="96" cy="132" rx="16" ry="4" fill="#6EAE8C" />
        </g>
      )}
    </g>
  )
}

function RagdollCat({ pose }: { pose: Pose }) {
  const jump = pose === 'celebrate'
  return (
    <g>
      <ellipse cx="100" cy="184" rx="50" ry="8" fill="#F49AB8" opacity="0.2" />
      <path d="M58 72 L54 34 L86 64 Z" fill="#E7D3C4" />
      <path d="M142 72 L146 34 L114 64 Z" fill="#C4A48A" />
      <ellipse cx="100" cy="98" rx="56" ry="48" fill="#FBF6F1" />
      <ellipse cx="78" cy="78" rx="16" ry="14" fill="#E4CDBE" />
      <ellipse cx="128" cy="76" rx="18" ry="15" fill="#CDB6A4" />
      <ellipse cx="100" cy="108" rx="28" ry="20" fill="#F3E6DC" />
      <ellipse cx="100" cy={jump ? 148 : 156} rx="46" ry="30" fill="#FBF6F1" />
      <Eyes cx={100} cy={94} fill="#5B8FBF" happy={jump} />
      <ellipse cx="72" cy="110" rx="8" ry="4.5" fill="#F49AB8" />
      <ellipse cx="128" cy="110" rx="8" ry="4.5" fill="#F49AB8" />
      <Smile cx={100} cy={106} open={jump} />
      <path d="M74 126 Q100 142 126 126" fill="none" stroke="#F49AB8" strokeWidth="8" strokeLinecap="round" />
      <circle cx="100" cy="136" r="6" fill="#FFD778" />
      {jump ? (
        <path d="M78 150 L100 128 L122 150 L100 142 Z" fill="#FFD778" />
      ) : (
        <>
          <ellipse cx="70" cy="164" rx="14" ry="8" fill="#F3E6DC" />
          <ellipse cx="130" cy="164" rx="14" ry="8" fill="#F3E6DC" />
        </>
      )}
    </g>
  )
}
