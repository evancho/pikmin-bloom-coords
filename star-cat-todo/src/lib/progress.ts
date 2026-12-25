export function expToNext(level: number): number {
  return level * 100
}

export function levelFromExp(totalExp: number): {
  level: number
  into: number
  need: number
  remain: number
} {
  let level = 1
  let left = Math.max(0, totalExp)
  while (left >= expToNext(level)) {
    left -= expToNext(level)
    level += 1
  }
  const need = expToNext(level)
  return { level, into: left, need, remain: need - left }
}

export function nextStreak(
  lastCompleteDate: string | null,
  today: string,
  streak: number,
  yesterdayDate: string,
): { streak: number; lastCompleteDate: string } {
  if (lastCompleteDate === today) return { streak, lastCompleteDate: today }
  if (lastCompleteDate === yesterdayDate) return { streak: streak + 1, lastCompleteDate: today }
  return { streak: 1, lastCompleteDate: today }
}
