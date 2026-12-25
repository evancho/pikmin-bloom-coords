import type { TabId } from '../types'

export function NavIcon({ id, active }: { id: TabId; active: boolean }) {
  const stroke = active ? 'var(--primary)' : '#B0A8BC'
  const fill = active ? 'var(--primary)' : 'none'
  if (id === 'tasks') {
    return (
      <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M4 11 L12 4 L20 11 V20 H4 Z" fill={fill} stroke={stroke} strokeWidth="1.8" strokeLinejoin="round" />
        <path d="M10 20 V14 H14 V20" fill="none" stroke={active ? '#fff' : stroke} strokeWidth="1.6" />
      </svg>
    )
  }
  if (id === 'categories') {
    return (
      <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M5 6 H14 L20 12 L14 18 H5 Z" fill={active ? 'var(--blush)' : 'none'} stroke={active ? 'var(--primary)' : stroke} strokeWidth="1.8" strokeLinejoin="round" />
        <circle cx="9" cy="12" r="1.4" fill={active ? 'var(--primary)' : stroke} />
      </svg>
    )
  }
  if (id === 'rewards') {
    return (
      <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
        <rect x="4" y="10" width="16" height="10" rx="2" fill={active ? 'var(--primary)' : 'none'} stroke={stroke} strokeWidth="1.8" />
        <path d="M4 10 H20 V8 H4 Z" fill={active ? 'var(--blush)' : 'none'} stroke={stroke} strokeWidth="1.8" />
        <path d="M12 8 V20" stroke={active ? '#fff' : stroke} strokeWidth="1.6" />
      </svg>
    )
  }
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="8" r="3.2" fill={fill} stroke={stroke} strokeWidth="1.8" />
      <path d="M5 19 C6.5 15 17.5 15 19 19" fill={fill} stroke={stroke} strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  )
}
