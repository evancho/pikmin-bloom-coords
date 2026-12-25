import type { Theme, ThemeId } from '../types'

export const THEMES: Record<ThemeId, Theme> = {
  star: {
    id: 'star',
    letter: 'C',
    name: '星光黑貓',
    title: '魔法師',
    unlockCost: 0,
    cheer: '魔法完成了！選個小獎賞吧',
    colors: {
      bg: '#F9F6FF',
      card: '#FFFFFF',
      border: '#DED5F2',
      primary: '#9E87DB',
      gold: '#FFD166',
      blush: '#F2A6C8',
      text: '#3E3552',
      muted: '#5C5270',
      accent: '#F2A6C8',
    },
  },
  adventure: {
    id: 'adventure',
    letter: 'A',
    name: '冒險橘貓',
    title: '冒險家',
    unlockCost: 300,
    cheer: '冒險辛苦了！換個獎勵吧',
    colors: {
      bg: '#FFF8EE',
      card: '#FFFFFF',
      border: '#F0D9C0',
      primary: '#F79B5C',
      gold: '#FFD166',
      blush: '#F2A6C8',
      text: '#4A3F35',
      muted: '#6B5B4E',
      accent: '#74C69D',
    },
  },
  calico: {
    id: 'calico',
    letter: 'B',
    name: '糰子三花貓',
    title: '小園丁',
    unlockCost: 500,
    cheer: '慢慢來也很棒！換份小確幸',
    colors: {
      bg: '#FFFBF2',
      card: '#FFFFFF',
      border: '#E4E0C8',
      primary: '#78C29B',
      gold: '#FFD166',
      blush: '#FF9E9D',
      text: '#4A3F35',
      muted: '#5F564C',
      accent: '#FF9E9D',
    },
  },
  ragdoll: {
    id: 'ragdoll',
    letter: 'D',
    name: '麻糬布偶貓',
    title: '小管家',
    unlockCost: 800,
    cheer: '今天也超棒！挑個禮物寵自己',
    colors: {
      bg: '#FFF8FA',
      card: '#FFFFFF',
      border: '#F0D5DE',
      primary: '#F49AB8',
      gold: '#FFD778',
      blush: '#F49AB8',
      text: '#4E3F44',
      muted: '#6A585E',
      accent: '#8CC6E8',
    },
  },
}

export const THEME_ORDER: ThemeId[] = ['star', 'adventure', 'calico', 'ragdoll']
export const LOCKABLE_THEMES: ThemeId[] = ['adventure', 'calico', 'ragdoll']

export const OTHER_CATEGORY_ID = 'other'

export const CATEGORY_PALETTE = [
  '#F2A6C8',
  '#9E87DB',
  '#FFD166',
  '#74C69D',
  '#8CC6E8',
  '#F79B5C',
  '#FF9E9D',
  '#C3B1E1',
]

export const DIFFICULTY_POINTS = {
  easy: 15,
  normal: 30,
  hard: 50,
} as const
