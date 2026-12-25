import { describe, expect, it } from 'vitest'
import { completeTask, deleteCategory, uncompleteTask, unlockTheme } from './actions'
import { validateBackup, makeBackup } from './backup'
import { createDefaultState } from './defaults'
import { levelFromExp } from './progress'

describe('points and exp', () => {
  it('awards and fully refunds a completion', () => {
    const start = createDefaultState()
    const task = start.tasks[0]
    const done = completeTask(start, task.id, '2026-12-26')
    expect(done.state.points).toBe(task.points)
    expect(done.state.exp).toBe(task.points)
    expect(done.celebration?.points).toBe(task.points)
    const undone = uncompleteTask(done.state, task.id)
    expect(undone.points).toBe(0)
    expect(undone.exp).toBe(0)
    expect(undone.tasks.find((t) => t.id === task.id)?.done).toBe(false)
  })

  it('levels with 100 exp per level', () => {
    expect(levelFromExp(0).level).toBe(1)
    expect(levelFromExp(100).level).toBe(2)
    expect(levelFromExp(320).level).toBe(3)
    expect(levelFromExp(320).need).toBe(300)
  })
})

describe('categories and themes', () => {
  it('moves tasks to 其他 when a custom category is deleted', () => {
    const start = createDefaultState()
    const withCat = {
      ...start,
      categories: [...start.categories, { id: 'tmp', name: '臨時', color: '#ccc', locked: false }],
      tasks: start.tasks.map((t, i) => (i === 0 ? { ...t, categoryId: 'tmp' } : t)),
    }
    const next = deleteCategory(withCat, 'tmp')
    expect(next.categories.some((c) => c.id === 'tmp')).toBe(false)
    expect(next.tasks[0].categoryId).toBe('other')
    expect(deleteCategory(next, 'other').categories.some((c) => c.id === 'other')).toBe(true)
  })

  it('unlocks a cat only when points are enough', () => {
    const poor = createDefaultState()
    const fail = unlockTheme(poor, 'adventure')
    expect('error' in fail).toBe(true)
    const rich = { ...poor, points: 300 }
    const ok = unlockTheme(rich, 'adventure')
    expect('error' in ok).toBe(false)
    if (!('error' in ok)) {
      expect(ok.points).toBe(0)
      expect(ok.themeId).toBe('adventure')
      expect(ok.unlockedThemes).toContain('adventure')
    }
  })
})

describe('backup', () => {
  it('rejects foreign json and accepts its own export', () => {
    expect(validateBackup({ hello: 1 }).ok).toBe(false)
    const backup = makeBackup(createDefaultState())
    const checked = validateBackup(backup)
    expect(checked.ok).toBe(true)
  })
})
