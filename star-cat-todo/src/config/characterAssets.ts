import type { Pose, ThemeId } from '../types'

/**
 * 角色插圖路徑。值是 null 時使用內建 SVG。
 * 之後要換成自己的 PNG，把檔案放到 public/cats/，再填入路徑即可，例如：
 *   star: { idle: './cats/star-idle.png', celebrate: './cats/star-celebrate.png' }
 * 請使用相對路徑，這樣部署在子路徑時也能載入。
 */
export const characterAssets: Record<ThemeId, Record<Pose, string | null>> = {
  star: { idle: null, celebrate: null },
  adventure: { idle: null, celebrate: null },
  calico: { idle: null, celebrate: null },
  ragdoll: { idle: null, celebrate: null },
}
