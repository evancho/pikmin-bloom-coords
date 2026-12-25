import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { CatArt } from './cats/CatArt'
import { NavIcon } from './components/NavIcon'
import { RewardArt } from './components/RewardArt'
import { CATEGORY_PALETTE, DIFFICULTY_POINTS, LOCKABLE_THEMES, OTHER_CATEGORY_ID, THEME_ORDER, THEMES } from './config/themes'
import {
  addCategory,
  addReward,
  addTask,
  completeTask,
  deleteCategory,
  deleteReward,
  deleteTask,
  redeemReward,
  refreshRepeats,
  switchTheme,
  uncompleteTask,
  unlockTheme,
  updateCategory,
  updateReward,
  updateTask,
  type TaskDraft,
} from './lib/actions'
import { makeBackup, validateBackup } from './lib/backup'
import { formatWhen, localDate } from './lib/dates'
import { createDefaultState } from './lib/defaults'
import { levelFromExp } from './lib/progress'
import { loadState, saveState } from './lib/storage'
import type { AppState, Category, Celebration, Difficulty, Reward, TabId, Task, ThemeId } from './types'

const TABS: { id: TabId; label: string }[] = [
  { id: 'tasks', label: '任務' },
  { id: 'categories', label: '分類' },
  { id: 'rewards', label: '獎勵' },
  { id: 'me', label: '成就' },
]

function formatPoints(value: number): string {
  return value.toLocaleString('zh-Hant')
}

const ACHIEVEMENTS = [
  { id: 'first', label: '第一次完成任務' },
  { id: 'streak3', label: '連續 3 天' },
  { id: 'streak7', label: '連續 7 天' },
  { id: 'streak30', label: '連續 30 天' },
  { id: 'unlock', label: '解鎖新貓咪' },
  { id: 'ten', label: '完成 10 項任務' },
  { id: 'fifty', label: '完成 50 項任務' },
]

export default function App() {
  const [state, setState] = useState<AppState>(() => refreshRepeats(loadState()))
  const [tab, setTab] = useState<TabId>('tasks')
  const [filter, setFilter] = useState<string>('all')
  const [taskEditor, setTaskEditor] = useState<Task | 'new' | null>(null)
  const [categoryEditor, setCategoryEditor] = useState<Category | 'new' | null>(null)
  const [rewardEditor, setRewardEditor] = useState<Reward | 'new' | null>(null)
  const [celebration, setCelebration] = useState<Celebration | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const importRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    saveState(state)
  }, [state])

  useEffect(() => {
    const theme = THEMES[state.themeId]
    const root = document.documentElement
    root.style.setProperty('--bg', theme.colors.bg)
    root.style.setProperty('--card', theme.colors.card)
    root.style.setProperty('--border', theme.colors.border)
    root.style.setProperty('--primary', theme.colors.primary)
    root.style.setProperty('--gold', theme.colors.gold)
    root.style.setProperty('--blush', theme.colors.blush)
    root.style.setProperty('--text', theme.colors.text)
    root.style.setProperty('--muted', theme.colors.muted)
    root.style.setProperty('--accent', theme.colors.accent)
    document.body.style.background = theme.colors.bg
  }, [state.themeId])

  useEffect(() => {
    if (!toast) return
    const t = window.setTimeout(() => setToast(null), 2200)
    return () => window.clearTimeout(t)
  }, [toast])

  const theme = THEMES[state.themeId]
  const progress = levelFromExp(state.exp)
  const categoryById = useMemo(() => new Map(state.categories.map((c) => [c.id, c])), [state.categories])

  const visibleTasks = state.tasks.filter((t) => filter === 'all' || t.categoryId === filter)

  function flash(message: string) {
    setToast(message)
  }

  function onToggle(task: Task) {
    if (task.done) {
      setState((s) => uncompleteTask(s, task.id))
      flash(`已取消完成，扣回 ${task.awardedPoints || task.points}⭐`)
      return
    }
    const result = completeTask(state, task.id)
    setState(result.state)
    if (result.celebration) setCelebration(result.celebration)
  }

  function exportBackup() {
    const blob = new Blob([JSON.stringify(makeBackup(state), null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `star-cat-todo-${localDate()}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  async function importBackup(file: File) {
    try {
      const raw: unknown = JSON.parse(await file.text())
      const checked = validateBackup(raw)
      if (!checked.ok) {
        flash(checked.error)
        return
      }
      if (!window.confirm('匯入會覆蓋目前所有資料，確定要繼續嗎？')) return
      setState(refreshRepeats(checked.data))
      flash('備份已匯入')
    } catch {
      flash('無法讀取這個檔案')
    }
  }

  return (
    <div className="app-shell">
      <div className="phone">
        <main
          className="flex-1 overflow-y-auto px-4"
          style={{
            paddingTop: 'calc(12px + var(--safe-top))',
            paddingBottom: 'calc(112px + var(--safe-bottom))',
          }}
        >
          {tab === 'tasks' && (
            <TasksPage
              state={state}
              themeTitle={theme.title}
              progress={progress}
              filter={filter}
              setFilter={setFilter}
              tasks={visibleTasks}
              categoryById={categoryById}
              onToggle={onToggle}
              onEdit={setTaskEditor}
              onAddCategory={() => setCategoryEditor('new')}
            />
          )}
          {tab === 'categories' && (
            <CategoriesPage
              state={state}
              onAdd={() => setCategoryEditor('new')}
              onEdit={setCategoryEditor}
              onDelete={(id) => {
                if (window.confirm('刪除後，這個分類的任務會移到「其他」。確定嗎？')) {
                  setState((s) => deleteCategory(s, id))
                }
              }}
            />
          )}
          {tab === 'rewards' && (
            <RewardsPage
              state={state}
              onUnlock={(id) => {
                const result = unlockTheme(state, id)
                if ('error' in result) flash(result.error)
                else {
                  setState(result)
                  flash(`已解鎖 ${THEMES[id].name}`)
                }
              }}
              onSwitch={(id) => setState((s) => switchTheme(s, id))}
              onRedeem={(id) => {
                const result = redeemReward(state, id)
                if ('error' in result) flash(result.error)
                else {
                  setState(result)
                  flash('兌換成功，好好享受吧')
                }
              }}
              onAdd={() => setRewardEditor('new')}
              onEdit={setRewardEditor}
              onDelete={(id) => {
                if (window.confirm('要刪除這個獎勵嗎？')) setState((s) => deleteReward(s, id))
              }}
            />
          )}
          {tab === 'me' && (
            <MePage
              state={state}
              progress={progress}
              onSwitch={(id) => setState((s) => switchTheme(s, id))}
              onExport={exportBackup}
              onImport={() => importRef.current?.click()}
              onReset={() => {
                if (!window.confirm('重設會清除所有任務、積分與主題，且無法復原。')) return
                if (!window.confirm('真的要重設全部資料嗎？')) return
                setState(createDefaultState())
                flash('資料已重設')
              }}
            />
          )}
        </main>

        {tab === 'tasks' && (
          <button
            className="tap absolute right-5 grid h-14 w-14 place-items-center rounded-full text-3xl text-white shadow-lg"
            style={{ background: 'var(--primary)', bottom: 'calc(84px + var(--safe-bottom))' }}
            onClick={() => setTaskEditor('new')}
            aria-label="新增任務"
          >
            +
          </button>
        )}

        <nav
          className="absolute inset-x-0 bottom-0 z-10 grid grid-cols-4 border-t bg-[var(--card)] px-2 pt-2"
          style={{ borderColor: 'var(--border)', paddingBottom: 'calc(8px + var(--safe-bottom))' }}
        >
          {TABS.map((item) => (
            <button
              key={item.id}
              className="tap flex flex-col items-center gap-0.5 text-xs"
              style={{ color: tab === item.id ? 'var(--primary)' : 'var(--muted)' }}
              onClick={() => setTab(item.id)}
            >
              <NavIcon id={item.id} active={tab === item.id} />
              {item.label}
            </button>
          ))}
        </nav>
      </div>

      {taskEditor && (
        <TaskModal
          categories={state.categories}
          initial={taskEditor === 'new' ? null : taskEditor}
          onClose={() => setTaskEditor(null)}
          onAddCategory={() => setCategoryEditor('new')}
          onDelete={
            taskEditor === 'new'
              ? undefined
              : () => {
                  if (!window.confirm('要刪除這項任務嗎？')) return
                  setState((s) => deleteTask(s, taskEditor.id))
                  setTaskEditor(null)
                }
          }
          onSave={(draft) => {
            setState((s) => (taskEditor === 'new' ? addTask(s, draft) : updateTask(s, taskEditor.id, draft)))
            setTaskEditor(null)
          }}
        />
      )}
      {categoryEditor && (
        <CategoryModal
          initial={categoryEditor === 'new' ? null : categoryEditor}
          onClose={() => setCategoryEditor(null)}
          onSave={(name, color) => {
            setState((s) =>
              categoryEditor === 'new' ? addCategory(s, name, color) : updateCategory(s, categoryEditor.id, name, color),
            )
            setCategoryEditor(null)
          }}
        />
      )}
      {rewardEditor && (
        <RewardModal
          initial={rewardEditor === 'new' ? null : rewardEditor}
          onClose={() => setRewardEditor(null)}
          onSave={(name, cost, emoji) => {
            setState((s) =>
              rewardEditor === 'new' ? addReward(s, name, cost, emoji) : updateReward(s, rewardEditor.id, name, cost, emoji),
            )
            setRewardEditor(null)
          }}
        />
      )}
      {celebration && (
        <CelebrationCard
          themeId={state.themeId}
          title={theme.title}
          celebration={celebration}
          onClose={() => setCelebration(null)}
        />
      )}
      {toast && (
        <div className="fixed left-1/2 top-6 z-50 -translate-x-1/2 rounded-full bg-[var(--text)] px-4 py-2 text-sm text-white">
          {toast}
        </div>
      )}
      <input
        ref={importRef}
        type="file"
        accept="application/json"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) void importBackup(file)
          e.target.value = ''
        }}
      />
    </div>
  )
}

function StatusCard({
  state,
  title,
  progress,
}: {
  state: AppState
  title: string
  progress: ReturnType<typeof levelFromExp>
}) {
  const catRight = state.themeId === 'adventure'
  const info = (
    <div className="min-w-0 flex-1">
      {catRight ? (
        <>
          <div className="text-[26px] font-extrabold leading-none">Lv.{progress.level}</div>
          <div className="mt-1 text-xl font-bold">{title}</div>
        </>
      ) : (
        <div className="text-[22px] font-extrabold leading-tight">
          Lv.{progress.level} {title}
        </div>
      )}
      <div className="mt-2 flex items-center gap-2">
        <div className="h-2.5 flex-1 overflow-hidden rounded-full" style={{ background: 'color-mix(in srgb, var(--border) 80%, white)' }}>
          <div className="h-full rounded-full" style={{ width: `${Math.max(progress.into === 0 ? 0 : 8, (progress.into / progress.need) * 100)}%`, background: 'var(--primary)' }} />
        </div>
        <div className="shrink-0 text-xs font-semibold" style={{ color: 'var(--muted)' }}>
          EXP {progress.into}/{progress.need}
        </div>
      </div>
      <div className="mt-2 flex gap-3 text-sm font-bold">
        <span>⭐ {formatPoints(state.points)}</span>
        <span>🔥 {state.streak}天</span>
      </div>
    </div>
  )
  return (
    <section className="card mb-3 flex items-center gap-2 px-3 py-3">
      {!catRight && <CatArt themeId={state.themeId} size={108} />}
      {info}
      {catRight && <CatArt themeId={state.themeId} size={118} />}
    </section>
  )
}

function TasksPage(props: {
  state: AppState
  themeTitle: string
  progress: ReturnType<typeof levelFromExp>
  filter: string
  setFilter: (id: string) => void
  tasks: Task[]
  categoryById: Map<string, Category>
  onToggle: (task: Task) => void
  onEdit: (task: Task) => void
  onAddCategory: () => void
}) {
  return (
    <>
      <h1 className="sr-only">今日任務</h1>
      <StatusCard state={props.state} title={props.themeTitle} progress={props.progress} />
      <div className="mb-3 flex items-center gap-2">
        <div className="chip-row min-w-0 flex-1">
          <Chip active={props.filter === 'all'} onClick={() => props.setFilter('all')}>
            全部
          </Chip>
          {props.state.categories.map((c) => (
            <Chip key={c.id} active={props.filter === c.id} onClick={() => props.setFilter(c.id)}>
              {c.name}
            </Chip>
          ))}
        </div>
        <button
          className="grid h-9 w-9 shrink-0 place-items-center rounded-full border text-lg"
          style={{ borderColor: 'var(--border)', background: 'var(--card)', color: 'var(--text)' }}
          onClick={props.onAddCategory}
          aria-label="新增分類"
        >
          +
        </button>
      </div>
      <ul className="space-y-2.5">
        {props.tasks.map((task) => {
          const cat = props.categoryById.get(task.categoryId)
          return (
            <li key={task.id} className="card flex items-center gap-3 px-3 py-3">
              <button
                className="tap grid h-7 w-7 shrink-0 place-items-center rounded-full border-2"
                style={{
                  borderColor: task.done ? 'var(--primary)' : 'var(--border)',
                  background: task.done ? 'var(--primary)' : 'transparent',
                  color: 'white',
                }}
                onClick={() => props.onToggle(task)}
                aria-label={task.done ? '取消完成' : '完成任務'}
              >
                {task.done ? '✓' : ''}
              </button>
              <button className="min-w-0 flex-1 text-left" onClick={() => props.onEdit(task)}>
                <div className={task.done ? 'font-semibold line-through opacity-55' : 'font-semibold'}>{task.title}</div>
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <span
                    className="rounded-full px-2 py-0.5 text-[11px] font-semibold"
                    style={{ background: `color-mix(in srgb, ${cat?.color ?? '#ddd'} 55%, white)`, color: 'var(--text)' }}
                  >
                    {cat?.name ?? '其他'}
                  </span>
                  {task.dueDate && <span className="text-[11px]" style={{ color: 'var(--muted)' }}>到期 {task.dueDate}</span>}
                  {task.repeat !== 'none' && (
                    <span className="text-[11px]" style={{ color: 'var(--muted)' }}>
                      {task.repeat === 'daily' ? '每日' : '每週'}
                    </span>
                  )}
                </div>
              </button>
              <div className="shrink-0 text-sm font-extrabold" style={{ color: 'var(--text)' }}>
                +{task.points} <span style={{ color: 'var(--gold)' }}>★</span>
              </div>
            </li>
          )
        })}
      </ul>
      {props.tasks.length === 0 && <p className="mt-8 text-center text-sm" style={{ color: 'var(--muted)' }}>這個分類還沒有任務</p>}
    </>
  )
}

function CategoriesPage({
  state,
  onAdd,
  onEdit,
  onDelete,
}: {
  state: AppState
  onAdd: () => void
  onEdit: (c: Category) => void
  onDelete: (id: string) => void
}) {
  return (
    <>
      <div className="mb-3 flex items-center justify-between">
        <h1 className="text-xl font-bold">分類</h1>
        <button className="tap rounded-full px-4 text-sm text-white" style={{ background: 'var(--primary)' }} onClick={onAdd}>
          + 新增分類
        </button>
      </div>
      <ul className="space-y-3">
        {state.categories.map((c) => {
          const tasks = state.tasks.filter((t) => t.categoryId === c.id)
          const done = tasks.filter((t) => t.done).length
          const open = tasks.length - done
          const rate = tasks.length ? Math.round((done / tasks.length) * 100) : 0
          return (
            <li key={c.id} className="card p-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-semibold">
                  <span className="h-3 w-3 rounded-full" style={{ background: c.color }} />
                  {c.name}
                </div>
                <div className="flex gap-2 text-sm">
                  <button className="tap" onClick={() => onEdit(c)}>
                    編輯
                  </button>
                  {!c.locked && c.id !== OTHER_CATEGORY_ID && (
                    <button className="tap" onClick={() => onDelete(c.id)}>
                      刪除
                    </button>
                  )}
                </div>
              </div>
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-[var(--border)]">
                <div className="h-full" style={{ width: `${rate}%`, background: c.color }} />
              </div>
              <div className="mt-2 text-sm" style={{ color: 'var(--muted)' }}>
                完成率 {rate}% · 未完成 {open}
              </div>
            </li>
          )
        })}
      </ul>
    </>
  )
}

function RewardsPage({
  state,
  onUnlock,
  onSwitch,
  onRedeem,
  onAdd,
  onEdit,
  onDelete,
}: {
  state: AppState
  onUnlock: (id: ThemeId) => void
  onSwitch: (id: ThemeId) => void
  onRedeem: (id: string) => void
  onAdd: () => void
  onEdit: (r: Reward) => void
  onDelete: (id: string) => void
}) {
  return (
    <>
      <div className="mb-3 flex items-center justify-between">
        <h1 className="text-xl font-bold">獎勵兌換所</h1>
        <span className="font-bold">⭐ {formatPoints(state.points)}</span>
      </div>
      <section className="mb-4 flex items-center gap-2">
        <CatArt themeId={state.themeId} size={84} />
        <p className="card flex-1 px-3 py-3 text-sm font-semibold">{THEMES[state.themeId].cheer}</p>
      </section>
      <h2 className="mb-2 font-semibold">解鎖貓咪夥伴</h2>
      <div className="mb-5 space-y-3">
        {LOCKABLE_THEMES.map((id) => {
          const theme = THEMES[id]
          const unlocked = state.unlockedThemes.includes(id)
          const active = state.themeId === id
          return (
            <article key={id} className="card flex items-center gap-3 p-3">
              <CatArt themeId={id} size={72} />
              <div className="min-w-0 flex-1">
                <div className="font-bold">
                  {theme.letter}. {theme.name}
                </div>
                <div className="text-sm" style={{ color: 'var(--muted)' }}>
                  {theme.title} · {unlocked ? '已解鎖' : `${theme.unlockCost}⭐`}
                </div>
                <div className="mt-1 flex gap-1">
                  {[theme.colors.bg, theme.colors.primary, theme.colors.gold, theme.colors.accent].map((c) => (
                    <span key={c} className="h-3 w-3 rounded-full border" style={{ background: c, borderColor: 'var(--border)' }} />
                  ))}
                </div>
              </div>
              {!unlocked ? (
                <button
                  className="tap rounded-full px-3 text-sm text-white disabled:opacity-40"
                  style={{ background: 'var(--primary)' }}
                  disabled={state.points < theme.unlockCost}
                  onClick={() => onUnlock(id)}
                >
                  解鎖
                </button>
              ) : (
                <button
                  className="tap rounded-full px-3 text-sm"
                  style={{ background: active ? 'var(--border)' : 'var(--primary)', color: active ? 'var(--text)' : 'white' }}
                  onClick={() => onSwitch(id)}
                >
                  {active ? '使用中' : '切換使用'}
                </button>
              )}
            </article>
          )
        })}
      </div>
      <h2 className="mb-2 font-semibold">我的小獎勵</h2>
      <div className="grid grid-cols-2 gap-3">
        {state.rewards.map((reward, index) => (
          <article
            key={reward.id}
            className="card p-3 text-center"
            style={{ background: ['#F4FBFF', '#FFF6F8', '#FFF9F0', '#FFF8EC'][index % 4] }}
          >
            <RewardArt id={reward.id} emoji={reward.emoji} />
            <div className="mt-1 text-sm font-bold leading-snug">{reward.name}</div>
            <div className="text-sm font-semibold">
              {reward.cost} <span style={{ color: 'var(--gold)' }}>★</span>
            </div>
            <button
              className="tap mt-2 w-full rounded-full text-sm font-bold text-white disabled:opacity-40"
              style={{ background: 'var(--primary)' }}
              disabled={state.points < reward.cost}
              onClick={() => onRedeem(reward.id)}
            >
              兌換
            </button>
            <div className="mt-1 flex justify-center gap-3 text-xs" style={{ color: 'var(--muted)' }}>
              <button onClick={() => onEdit(reward)}>編輯</button>
              <button onClick={() => onDelete(reward.id)}>刪除</button>
            </div>
          </article>
        ))}
      </div>
      <button
        className="tap mt-3 w-full rounded-2xl border border-dashed py-3 text-sm font-semibold"
        style={{ borderColor: 'var(--primary)', color: 'var(--primary)', background: 'transparent' }}
        onClick={onAdd}
      >
        + 自訂我的獎勵
      </button>
      <h2 className="mb-2 mt-5 font-semibold">兌換紀錄</h2>
      {state.redeems.length === 0 ? (
        <p className="text-sm" style={{ color: 'var(--muted)' }}>
          還沒有兌換紀錄
        </p>
      ) : (
        <ul className="space-y-2">
          {state.redeems.map((row) => (
            <li key={row.id} className="card flex justify-between p-3 text-sm">
              <span>
                {row.name} · {row.cost}⭐
              </span>
              <span style={{ color: 'var(--muted)' }}>{formatWhen(row.at)}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function MePage({
  state,
  progress,
  onSwitch,
  onExport,
  onImport,
  onReset,
}: {
  state: AppState
  progress: ReturnType<typeof levelFromExp>
  onSwitch: (id: ThemeId) => void
  onExport: () => void
  onImport: () => void
  onReset: () => void
}) {
  return (
    <>
      <h1 className="mb-3 text-xl font-bold">成就／我的</h1>
      <section className="card mb-4 p-4">
        <div className="mb-2 font-semibold">已解鎖貓咪</div>
        <div className="flex gap-2 overflow-x-auto">
          {THEME_ORDER.filter((id) => state.unlockedThemes.includes(id)).map((id) => (
            <button
              key={id}
              className="tap flex flex-col items-center rounded-2xl border px-2 py-1"
              style={{ borderColor: state.themeId === id ? 'var(--primary)' : 'var(--border)' }}
              onClick={() => onSwitch(id)}
            >
              <CatArt themeId={id} size={56} />
              <span className="text-xs">{THEMES[id].name}</span>
            </button>
          ))}
        </div>
      </section>
      <section className="card mb-4 grid grid-cols-3 gap-2 p-4 text-center">
        <Stat label="完成任務" value={String(state.completedCount)} />
        <Stat label="累積積分" value={String(state.totalEarned)} />
        <Stat label="最高連續" value={`${state.bestStreak} 天`} />
      </section>
      <p className="mb-4 text-sm" style={{ color: 'var(--muted)' }}>
        目前 Lv.{progress.level}，距離下一級還差 {progress.remain} EXP
      </p>
      <section className="mb-4 grid grid-cols-2 gap-2">
        {ACHIEVEMENTS.map((a) => {
          const on = state.achievements.includes(a.id)
          return (
            <div key={a.id} className="card p-3 text-sm" style={{ opacity: on ? 1 : 0.45 }}>
              {on ? '🏅' : '🔒'} {a.label}
            </div>
          )
        })}
      </section>
      <div className="space-y-2">
        <button className="tap card w-full p-3 text-left" onClick={onExport}>
          匯出 JSON 備份
        </button>
        <button className="tap card w-full p-3 text-left" onClick={onImport}>
          匯入 JSON 備份
        </button>
        <button className="tap card w-full p-3 text-left" onClick={onReset}>
          重設資料
        </button>
      </div>
    </>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-lg font-bold">{value}</div>
      <div className="text-xs" style={{ color: 'var(--muted)' }}>
        {label}
      </div>
    </div>
  )
}

function Chip({
  active,
  onClick,
  children,
  color,
}: {
  active: boolean
  onClick: () => void
  children: ReactNode
  color?: string
}) {
  return (
    <button
      className="tap shrink-0 rounded-full px-3 font-semibold"
      style={{
        background: active ? 'var(--primary)' : 'var(--card)',
        color: active ? 'white' : 'var(--text)',
        border: `1px solid ${active ? 'var(--primary)' : color ?? 'var(--border)'}`,
        fontSize: 12,
        minHeight: 32,
        minWidth: 0,
        paddingInline: 8,
      }}
      onClick={onClick}
    >
      {children}
    </button>
  )
}

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-black/40 p-3 sm:items-center">
      <div
        className="card celebrate-pop w-full max-w-md overflow-y-auto p-4"
        style={{
          background: 'var(--card)',
          maxHeight: 'min(92dvh, 760px)',
          paddingBottom: 'calc(16px + var(--safe-bottom))',
        }}
      >
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-lg font-bold">{title}</h2>
          <button className="tap" onClick={onClose}>
            關閉
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

function TaskModal({
  categories,
  initial,
  onClose,
  onSave,
  onAddCategory,
  onDelete,
}: {
  categories: Category[]
  initial: Task | null
  onClose: () => void
  onSave: (draft: TaskDraft) => void
  onAddCategory: () => void
  onDelete?: () => void
}) {
  const [title, setTitle] = useState(initial?.title ?? '')
  const [categoryId, setCategoryId] = useState(initial?.categoryId ?? categories[0]?.id ?? OTHER_CATEGORY_ID)
  const [difficulty, setDifficulty] = useState<Difficulty>(initial?.difficulty ?? 'easy')
  const [points, setPoints] = useState(initial?.points ?? DIFFICULTY_POINTS.easy)
  const [note, setNote] = useState(initial?.note ?? '')
  const [dueDate, setDueDate] = useState(initial?.dueDate ?? '')
  const [repeat, setRepeat] = useState(initial?.repeat ?? 'none')

  function pick(next: Difficulty) {
    setDifficulty(next)
    if (next !== 'custom') setPoints(DIFFICULTY_POINTS[next])
  }

  return (
    <Modal title={initial ? '編輯任務' : '新增任務'} onClose={onClose}>
      <label className="mb-3 block">
        <span className="sr-only">標題</span>
        <input
          className="w-full rounded-2xl border px-3 py-3"
          style={fieldStyle}
          value={title}
          placeholder="想完成什麼任務？"
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      <div className="chip-row mb-3">
        {categories.map((c) => (
          <Chip key={c.id} active={categoryId === c.id} onClick={() => setCategoryId(c.id)}>
            {c.name}
          </Chip>
        ))}
        <button
          className="tap shrink-0 rounded-full border border-dashed px-3 text-sm"
          style={{ borderColor: 'var(--border)', fontSize: 13 }}
          onClick={onAddCategory}
        >
          + 新增分類
        </button>
      </div>
      <div className="mb-3 grid grid-cols-3 gap-2">
        {(
          [
            ['easy', '輕鬆', '+15'],
            ['normal', '一般', '+30'],
            ['hard', '挑戰', '+50'],
          ] as const
        ).map(([id, label, pts]) => (
          <button
            key={id}
            className="tap rounded-2xl px-2 py-2 text-sm font-bold"
            style={{
              background: difficulty === id ? 'var(--gold)' : 'var(--bg)',
              color: 'var(--text)',
            }}
            onClick={() => pick(id)}
          >
            <div>{label}</div>
            <div>{pts}</div>
          </button>
        ))}
      </div>
      <button
        className="mb-2 text-sm"
        style={{ color: difficulty === 'custom' ? 'var(--primary)' : 'var(--muted)' }}
        onClick={() => pick('custom')}
      >
        自訂積分
      </button>
      {difficulty === 'custom' && (
        <label className="mb-2 block text-sm">
          自訂積分
          <input
            type="number"
            min={1}
            className="mt-1 w-full rounded-xl border px-3 py-2"
            style={fieldStyle}
            value={points}
            onChange={(e) => setPoints(Number(e.target.value))}
          />
        </label>
      )}
      <label className="mb-2 block text-sm">
        備註（選填）
        <textarea className="mt-1 w-full rounded-xl border px-3 py-2" style={fieldStyle} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <label className="mb-2 block text-sm">
        到期日（選填）
        <input type="date" className="mt-1 w-full rounded-xl border px-3 py-2" style={fieldStyle} value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
      </label>
      <label className="mb-3 block text-sm">
        重複
        <select className="mt-1 w-full rounded-xl border px-3 py-2" style={fieldStyle} value={repeat} onChange={(e) => setRepeat(e.target.value as TaskDraft['repeat'])}>
          <option value="none">不重複</option>
          <option value="daily">每日</option>
          <option value="weekly">每週</option>
        </select>
      </label>
      <button
        className="tap w-full rounded-full py-3 font-bold text-white"
        style={{ background: 'var(--primary)' }}
        onClick={() => {
          if (!title.trim()) return
          onSave({
            title,
            categoryId,
            points,
            difficulty,
            note,
            dueDate: dueDate || null,
            repeat,
          })
        }}
      >
        {initial ? '儲存' : '加入任務清單'}
      </button>
      {onDelete && (
        <button className="tap mt-2 w-full py-2 text-sm" style={{ color: 'var(--muted)' }} onClick={onDelete}>
          刪除任務
        </button>
      )}
    </Modal>
  )
}

function CategoryModal({
  initial,
  onClose,
  onSave,
}: {
  initial: Category | null
  onClose: () => void
  onSave: (name: string, color: string) => void
}) {
  const [name, setName] = useState(initial?.name ?? '')
  const [color, setColor] = useState(initial?.color ?? CATEGORY_PALETTE[0])
  return (
    <Modal title={initial ? '編輯分類' : '新增分類'} onClose={onClose}>
      <input className="mb-3 w-full rounded-xl border px-3 py-2" style={fieldStyle} value={name} onChange={(e) => setName(e.target.value)} placeholder="分類名稱" />
      <div className="mb-4 flex flex-wrap gap-2">
        {CATEGORY_PALETTE.map((c) => (
          <button key={c} className="h-9 w-9 rounded-full border-2" style={{ background: c, borderColor: color === c ? 'var(--text)' : 'transparent' }} onClick={() => setColor(c)} aria-label={c} />
        ))}
      </div>
      <button className="tap w-full rounded-full py-3 font-bold text-white" style={{ background: 'var(--primary)' }} onClick={() => name.trim() && onSave(name, color)}>
        儲存
      </button>
    </Modal>
  )
}

function RewardModal({
  initial,
  onClose,
  onSave,
}: {
  initial: Reward | null
  onClose: () => void
  onSave: (name: string, cost: number, emoji: string) => void
}) {
  const [name, setName] = useState(initial?.name ?? '')
  const [cost, setCost] = useState(initial?.cost ?? 100)
  const [emoji, setEmoji] = useState(initial?.emoji ?? '⭐')
  return (
    <Modal title={initial ? '編輯獎勵' : '自訂我的獎勵'} onClose={onClose}>
      <input className="mb-2 w-full rounded-xl border px-3 py-2" style={fieldStyle} value={name} onChange={(e) => setName(e.target.value)} placeholder="獎勵名稱" />
      <input type="number" min={1} className="mb-2 w-full rounded-xl border px-3 py-2" style={fieldStyle} value={cost} onChange={(e) => setCost(Number(e.target.value))} />
      <input className="mb-3 w-full rounded-xl border px-3 py-2" style={fieldStyle} value={emoji} onChange={(e) => setEmoji(e.target.value)} placeholder="表情符號" />
      <button className="tap w-full rounded-full py-3 font-bold text-white" style={{ background: 'var(--primary)' }} onClick={() => name.trim() && onSave(name, cost, emoji)}>
        儲存
      </button>
    </Modal>
  )
}

function CelebrationCard({
  themeId,
  title,
  celebration,
  onClose,
}: {
  themeId: ThemeId
  title: string
  celebration: Celebration
  onClose: () => void
}) {
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4">
      <div
        className="card celebrate-pop relative w-full max-w-sm overflow-hidden p-5 text-center"
        style={{ background: 'var(--card)', opacity: 1 }}
      >
        {[0, 1, 2, 3, 4].map((i) => (
          <span key={i} className="spark absolute text-xl" style={{ left: `${12 + i * 16}%`, top: '18%' }}>
            {i % 2 ? '⭐' : '✨'}
          </span>
        ))}
        <div className="celebrate-jump mx-auto w-fit">
          <CatArt themeId={themeId} pose="celebrate" size={140} />
        </div>
        <div className="mt-2 text-2xl font-extrabold">
          完成任務！ <span style={{ color: 'var(--primary)' }}>+{celebration.points}</span>{' '}
          <span style={{ color: 'var(--gold)' }}>★</span>
        </div>
        <div className="mt-1 text-sm font-semibold" style={{ color: 'var(--muted)' }}>
          距離 Lv.{celebration.level + 1} 還差 {celebration.remain} EXP
        </div>
        {celebration.leveledUp && (
          <div className="mt-2 font-bold" style={{ color: 'var(--primary)' }}>
            升級了！Lv.{celebration.level} {title}
          </div>
        )}
        <p className="mt-2">{celebration.cheer}</p>
        <button className="tap mt-4 w-full rounded-full py-3 font-bold text-white" style={{ background: 'var(--primary)' }} onClick={onClose}>
          太棒了
        </button>
      </div>
    </div>
  )
}

const fieldStyle: CSSProperties = {
  borderColor: 'var(--border)',
  background: 'var(--bg)',
  color: 'var(--text)',
}
