import { OTHER_CATEGORY_ID, THEMES } from '../config/themes'
import type {
  AppState,
  Category,
  Celebration,
  Difficulty,
  RepeatKind,
  Reward,
  Task,
  ThemeId,
} from '../types'
import { localDate, weekStart, yesterday } from './dates'
import { uid } from './defaults'
import { levelFromExp, nextStreak } from './progress'

export interface TaskDraft {
  title: string
  categoryId: string
  points: number
  difficulty: Difficulty
  note: string
  dueDate: string | null
  repeat: RepeatKind
}

function grantAchievements(state: AppState): AppState {
  const have = new Set(state.achievements)
  const add = (id: string) => {
    if (!have.has(id)) {
      have.add(id)
      state.achievements = [...state.achievements, id]
    }
  }
  if (state.completedCount >= 1) add('first')
  if (state.completedCount >= 10) add('ten')
  if (state.completedCount >= 50) add('fifty')
  if (state.bestStreak >= 3) add('streak3')
  if (state.bestStreak >= 7) add('streak7')
  if (state.bestStreak >= 30) add('streak30')
  if (state.unlockedThemes.length >= 2) add('unlock')
  return state
}

export function refreshRepeats(state: AppState, today = localDate()): AppState {
  const tasks = state.tasks.map((task) => {
    if (!task.done || !task.completedOn) return task
    if (task.repeat === 'daily' && task.completedOn < today) {
      return { ...task, done: false, completedAt: null, completedOn: null }
    }
    if (task.repeat === 'weekly' && weekStart(task.completedOn) < weekStart(today)) {
      return { ...task, done: false, completedAt: null, completedOn: null }
    }
    return task
  })
  let streak = state.streak
  if (state.lastCompleteDate && state.lastCompleteDate < yesterday(today)) streak = 0
  return { ...state, tasks, streak }
}

export function addTask(state: AppState, draft: TaskDraft): AppState {
  const task: Task = {
    id: uid('t'),
    title: draft.title.trim(),
    categoryId: draft.categoryId,
    points: Math.max(1, Math.round(draft.points)),
    difficulty: draft.difficulty,
    note: draft.note.trim(),
    dueDate: draft.dueDate,
    repeat: draft.repeat,
    done: false,
    completedAt: null,
    completedOn: null,
    awardedPoints: 0,
    awardedExp: 0,
    createdAt: new Date().toISOString(),
  }
  return { ...state, tasks: [task, ...state.tasks] }
}

export function updateTask(state: AppState, id: string, draft: TaskDraft): AppState {
  return {
    ...state,
    tasks: state.tasks.map((task) =>
      task.id === id
        ? {
            ...task,
            title: draft.title.trim(),
            categoryId: draft.categoryId,
            points: Math.max(1, Math.round(draft.points)),
            difficulty: draft.difficulty,
            note: draft.note.trim(),
            dueDate: draft.dueDate,
            repeat: draft.repeat,
          }
        : task,
    ),
  }
}

export function deleteTask(state: AppState, id: string): AppState {
  const task = state.tasks.find((t) => t.id === id)
  let next = { ...state, tasks: state.tasks.filter((t) => t.id !== id) }
  if (task?.done) next = undoCompletion(next, task).state
  return next
}

export function completeTask(
  state: AppState,
  id: string,
  today = localDate(),
): { state: AppState; celebration: Celebration | null } {
  const task = state.tasks.find((t) => t.id === id)
  if (!task || task.done) return { state, celebration: null }
  const before = levelFromExp(state.exp)
  const points = task.points
  const streakInfo = nextStreak(state.lastCompleteDate, today, state.streak, yesterday(today))
  const exp = state.exp + points
  const after = levelFromExp(exp)
  let next: AppState = {
    ...state,
    points: state.points + points,
    totalEarned: state.totalEarned + points,
    exp,
    streak: streakInfo.streak,
    bestStreak: Math.max(state.bestStreak, streakInfo.streak),
    lastCompleteDate: streakInfo.lastCompleteDate,
    completedCount: state.completedCount + 1,
    tasks: state.tasks.map((t) =>
      t.id === id
        ? {
            ...t,
            done: true,
            completedAt: new Date().toISOString(),
            completedOn: today,
            awardedPoints: points,
            awardedExp: points,
          }
        : t,
    ),
  }
  next = grantAchievements(next)
  return {
    state: next,
    celebration: {
      points,
      exp: points,
      leveledUp: after.level > before.level,
      level: after.level,
      remain: after.remain,
      cheer: THEMES[next.themeId].cheer,
    },
  }
}

function undoCompletion(state: AppState, task: Task): { state: AppState } {
  const points = task.awardedPoints || task.points
  const exp = task.awardedExp || task.points
  const tasks = state.tasks.map((t) =>
    t.id === task.id
      ? {
          ...t,
          done: false,
          completedAt: null,
          completedOn: null,
          awardedPoints: 0,
          awardedExp: 0,
        }
      : t,
  )
  const stillToday = tasks.some((t) => t.done && t.completedOn === task.completedOn)
  let lastCompleteDate = state.lastCompleteDate
  let streak = state.streak
  if (task.completedOn && !stillToday && lastCompleteDate === task.completedOn) {
    const dates = tasks
      .map((t) => t.completedOn)
      .filter((d): d is string => Boolean(d))
      .sort()
    lastCompleteDate = dates.at(-1) ?? null
    streak = lastCompleteDate ? Math.max(0, streak - 1) : 0
  }
  return {
    state: {
      ...state,
      tasks,
      points: Math.max(0, state.points - points),
      totalEarned: Math.max(0, state.totalEarned - points),
      exp: Math.max(0, state.exp - exp),
      completedCount: Math.max(0, state.completedCount - 1),
      lastCompleteDate,
      streak,
    },
  }
}

export function uncompleteTask(state: AppState, id: string): AppState {
  const task = state.tasks.find((t) => t.id === id)
  if (!task || !task.done) return state
  return undoCompletion(state, task).state
}

export function addCategory(state: AppState, name: string, color: string): AppState {
  const trimmed = name.trim()
  if (!trimmed) return state
  const category: Category = { id: uid('c'), name: trimmed, color, locked: false }
  return { ...state, categories: [...state.categories, category] }
}

export function updateCategory(
  state: AppState,
  id: string,
  name: string,
  color: string,
): AppState {
  return {
    ...state,
    categories: state.categories.map((c) =>
      c.id === id ? { ...c, name: name.trim() || c.name, color } : c,
    ),
  }
}

export function deleteCategory(state: AppState, id: string): AppState {
  const category = state.categories.find((c) => c.id === id)
  if (!category || category.locked || id === OTHER_CATEGORY_ID) return state
  return {
    ...state,
    categories: state.categories.filter((c) => c.id !== id),
    tasks: state.tasks.map((t) => (t.categoryId === id ? { ...t, categoryId: OTHER_CATEGORY_ID } : t)),
  }
}

export function unlockTheme(state: AppState, id: ThemeId): AppState | { error: string } {
  if (state.unlockedThemes.includes(id)) return { ...state, themeId: id }
  const cost = THEMES[id].unlockCost
  if (state.points < cost) return { error: `積分不足，還差 ${cost - state.points}⭐` }
  const next = grantAchievements({
    ...state,
    points: state.points - cost,
    unlockedThemes: [...state.unlockedThemes, id],
    themeId: id,
  })
  return next
}

export function switchTheme(state: AppState, id: ThemeId): AppState {
  if (!state.unlockedThemes.includes(id)) return state
  return { ...state, themeId: id }
}

export function addReward(state: AppState, name: string, cost: number, emoji: string): AppState {
  const reward: Reward = {
    id: uid('r'),
    name: name.trim(),
    cost: Math.max(1, Math.round(cost)),
    emoji: emoji.trim() || '⭐',
  }
  if (!reward.name) return state
  return { ...state, rewards: [...state.rewards, reward] }
}

export function updateReward(
  state: AppState,
  id: string,
  name: string,
  cost: number,
  emoji: string,
): AppState {
  return {
    ...state,
    rewards: state.rewards.map((r) =>
      r.id === id
        ? { ...r, name: name.trim() || r.name, cost: Math.max(1, Math.round(cost)), emoji: emoji.trim() || r.emoji }
        : r,
    ),
  }
}

export function deleteReward(state: AppState, id: string): AppState {
  return { ...state, rewards: state.rewards.filter((r) => r.id !== id) }
}

export function redeemReward(state: AppState, id: string): AppState | { error: string } {
  const reward = state.rewards.find((r) => r.id === id)
  if (!reward) return { error: '找不到這個獎勵' }
  if (state.points < reward.cost) return { error: `積分不足，還差 ${reward.cost - state.points}⭐` }
  return {
    ...state,
    points: state.points - reward.cost,
    redeems: [
      {
        id: uid('d'),
        rewardId: reward.id,
        name: reward.name,
        cost: reward.cost,
        at: new Date().toISOString(),
      },
      ...state.redeems,
    ],
  }
}
