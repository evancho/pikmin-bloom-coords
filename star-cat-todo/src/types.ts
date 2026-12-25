export type ThemeId = 'star' | 'adventure' | 'calico' | 'ragdoll'
export type RepeatKind = 'none' | 'daily' | 'weekly'
export type Difficulty = 'easy' | 'normal' | 'hard' | 'custom'
export type TabId = 'tasks' | 'categories' | 'rewards' | 'me'
export type Pose = 'idle' | 'celebrate'

export interface Category {
  id: string
  name: string
  color: string
  locked: boolean
}

export interface Task {
  id: string
  title: string
  categoryId: string
  points: number
  difficulty: Difficulty
  note: string
  dueDate: string | null
  repeat: RepeatKind
  done: boolean
  completedAt: string | null
  completedOn: string | null
  awardedPoints: number
  awardedExp: number
  createdAt: string
}

export interface Reward {
  id: string
  name: string
  cost: number
  emoji: string
}

export interface RedeemLog {
  id: string
  rewardId: string
  name: string
  cost: number
  at: string
}

export interface AppState {
  version: 1
  themeId: ThemeId
  unlockedThemes: ThemeId[]
  points: number
  totalEarned: number
  exp: number
  streak: number
  bestStreak: number
  lastCompleteDate: string | null
  completedCount: number
  tasks: Task[]
  categories: Category[]
  rewards: Reward[]
  redeems: RedeemLog[]
  achievements: string[]
}

export interface Theme {
  id: ThemeId
  letter: string
  name: string
  title: string
  unlockCost: number
  cheer: string
  colors: {
    bg: string
    card: string
    border: string
    primary: string
    gold: string
    blush: string
    text: string
    muted: string
    accent: string
  }
}

export interface Celebration {
  points: number
  exp: number
  leveledUp: boolean
  level: number
  remain: number
  cheer: string
}
