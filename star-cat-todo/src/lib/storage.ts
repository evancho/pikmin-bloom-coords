import type { AppState } from '../types'
import { createDefaultState, STORAGE_KEY } from './defaults'
import { validateBackup } from './backup'

export function loadState(): AppState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return createDefaultState()
    const parsed: unknown = JSON.parse(raw)
    if (parsed && typeof parsed === 'object' && 'app' in (parsed as object)) {
      const checked = validateBackup(parsed)
      return checked.ok ? checked.data : createDefaultState()
    }
    const checked = validateBackup({
      app: 'star-cat-todo',
      version: 1,
      exportedAt: '',
      data: parsed,
    })
    return checked.ok ? checked.data : createDefaultState()
  } catch {
    return createDefaultState()
  }
}

export function saveState(state: AppState): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
}
