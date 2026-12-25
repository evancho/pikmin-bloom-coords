import type { AppState, ThemeId } from '../types'
import { createDefaultState } from './defaults'

export const BACKUP_APP = 'star-cat-todo'

export interface BackupFile {
  app: typeof BACKUP_APP
  version: 1
  exportedAt: string
  data: AppState
}

const THEMES: ThemeId[] = ['star', 'adventure', 'calico', 'ragdoll']

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

function isTask(v: unknown): boolean {
  return isRecord(v) && typeof v.id === 'string' && typeof v.title === 'string' && typeof v.categoryId === 'string' && typeof v.points === 'number'
}

function isCategory(v: unknown): boolean {
  return isRecord(v) && typeof v.id === 'string' && typeof v.name === 'string' && typeof v.color === 'string'
}

function isReward(v: unknown): boolean {
  return isRecord(v) && typeof v.id === 'string' && typeof v.name === 'string' && typeof v.cost === 'number'
}

export function validateBackup(raw: unknown): { ok: true; data: AppState } | { ok: false; error: string } {
  if (!isRecord(raw)) return { ok: false, error: '檔案不是 JSON 物件' }
  if (raw.app !== BACKUP_APP) return { ok: false, error: '這不是星光待辦的備份檔' }
  if (raw.version !== 1) return { ok: false, error: '備份版本不相容' }
  if (!isRecord(raw.data)) return { ok: false, error: '備份缺少資料內容' }
  const d = raw.data
  if (d.version !== 1) return { ok: false, error: '資料版本不相容' }
  if (!THEMES.includes(d.themeId as ThemeId)) return { ok: false, error: '主題資料不正確' }
  if (!Array.isArray(d.tasks) || !Array.isArray(d.categories) || !Array.isArray(d.rewards)) {
    return { ok: false, error: '任務、分類或獎勵格式不正確' }
  }
  if (typeof d.points !== 'number' || typeof d.exp !== 'number') {
    return { ok: false, error: '積分或經驗值格式不正確' }
  }
  if (!d.tasks.every(isTask) || !d.categories.every(isCategory) || !d.rewards.every(isReward)) {
    return { ok: false, error: '任務、分類或獎勵內容不完整' }
  }
  const base = createDefaultState()
  const data: AppState = {
    ...base,
    ...(d as unknown as AppState),
    version: 1,
    unlockedThemes: Array.isArray(d.unlockedThemes)
      ? (d.unlockedThemes as ThemeId[]).filter((t) => THEMES.includes(t))
      : ['star'],
  }
  if (!data.unlockedThemes.includes('star')) data.unlockedThemes.unshift('star')
  if (!data.unlockedThemes.includes(data.themeId)) data.themeId = 'star'
  return { ok: true, data }
}

export function makeBackup(data: AppState): BackupFile {
  return {
    app: BACKUP_APP,
    version: 1,
    exportedAt: new Date().toISOString(),
    data,
  }
}
