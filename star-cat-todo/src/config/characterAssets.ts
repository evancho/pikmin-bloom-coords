import type { Pose, ThemeId } from '../types'

/**
 * 角色插圖路徑。值是 null 時使用內建 SVG。
 * 請使用相對路徑，這樣部署在子路徑時也能載入。
 */
export const characterAssets: Record<ThemeId, Record<Pose, string | null>> = {
  star: { idle: './cats/star-idle.png', celebrate: './cats/star-celebrate.png' },
  adventure: { idle: './cats/adventure-idle.png', celebrate: './cats/adventure-celebrate.png' },
  calico: { idle: './cats/calico-idle.png', celebrate: './cats/calico-celebrate.png' },
  ragdoll: { idle: './cats/ragdoll-idle.png', celebrate: './cats/ragdoll-celebrate.png' },
}
