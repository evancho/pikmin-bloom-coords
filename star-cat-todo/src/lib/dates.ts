export function localDate(d = new Date()): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

export function addDays(isoDate: string, days: number): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  const dt = new Date(y, m - 1, d + days)
  return localDate(dt)
}

export function yesterday(isoDate: string): string {
  return addDays(isoDate, -1)
}

/** Monday of the local week that contains isoDate. */
export function weekStart(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  const dt = new Date(y, m - 1, d)
  const weekday = dt.getDay()
  const offset = weekday === 0 ? 6 : weekday - 1
  return addDays(isoDate, -offset)
}

export function formatWhen(iso: string): string {
  const d = new Date(iso)
  const date = localDate(d)
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  return `${date} ${hh}:${mm}`
}
