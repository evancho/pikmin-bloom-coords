import { OTHER_CATEGORY_ID } from '../config/themes'
import type { AppState, Category, Reward, Task } from '../types'
import { localDate } from './dates'

export const STORAGE_KEY = 'star-cat-todo:v1'

export function defaultCategories(): Category[] {
  return [
    { id: 'life', name: '生活', color: '#F2A6C8', locked: true },
    { id: 'study', name: '學習', color: '#9E87DB', locked: true },
    { id: 'shop', name: '採買', color: '#FFD166', locked: true },
    { id: 'sport', name: '運動', color: '#74C69D', locked: true },
    { id: OTHER_CATEGORY_ID, name: '其他', color: '#C3B1E1', locked: true },
  ]
}

export function defaultRewards(): Reward[] {
  return [
    { id: 'r-drink', name: '喝一杯手搖飲', cost: 150, emoji: '🧋' },
    { id: 'r-cake', name: '週末吃甜點', cost: 300, emoji: '🍰' },
    { id: 'r-show', name: '追劇放空 2 小時', cost: 200, emoji: '🛋️' },
    { id: 'r-gift', name: '買個小禮物', cost: 800, emoji: '🎁' },
  ]
}

function sampleTask(
  id: string,
  title: string,
  categoryId: string,
  points: number,
  difficulty: Task['difficulty'],
): Task {
  return {
    id,
    title,
    categoryId,
    points,
    difficulty,
    note: '',
    dueDate: null,
    repeat: 'none',
    done: false,
    completedAt: null,
    completedOn: null,
    awardedPoints: 0,
    awardedExp: 0,
    createdAt: new Date().toISOString(),
  }
}

export function defaultTasks(): Task[] {
  return [
    sampleTask('t-invoice', '整理桌上發票', 'life', 20, 'custom'),
    sampleTask('t-jp', '讀日文 30 分鐘', 'study', 40, 'custom'),
    sampleTask('t-sport', '運動 30 分鐘', 'sport', 50, 'hard'),
    sampleTask('t-milk', '買鮮奶', 'shop', 15, 'easy'),
  ]
}

export function createDefaultState(): AppState {
  return {
    version: 1,
    themeId: 'star',
    unlockedThemes: ['star'],
    points: 0,
    totalEarned: 0,
    exp: 0,
    streak: 0,
    bestStreak: 0,
    lastCompleteDate: null,
    completedCount: 0,
    tasks: defaultTasks(),
    categories: defaultCategories(),
    rewards: defaultRewards(),
    redeems: [],
    achievements: [],
  }
}

export function uid(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`
}

export { localDate }
