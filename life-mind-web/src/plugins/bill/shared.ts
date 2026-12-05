/**
 * 账单插件三个模块共用的小工具。
 *
 * 只放「口径」不放状态：金额怎么显示、周期怎么说人话、风险类型怎么归类。
 * 三个模块各写一份的后果是同一个 ¥68.00 在三个面板里长得不一样。
 */
import type { SubscriptionAlertType, SubscriptionCycle } from '../../core/types'

/** 金额一律两位小数带 ¥。null 显示破折号而不是 ¥0.00——「没有值」和「零」不是一回事 */
export function money(n: number | null | undefined): string {
  if (n === null || n === undefined) return '—'
  return `¥${Number(n).toFixed(2)}`
}

export function dirText(d: 'expense' | 'income'): string {
  return d === 'expense' ? '支出' : '收入'
}

export const CYCLE_TEXT: Record<SubscriptionCycle, string> = {
  weekly: '每周',
  monthly: '每月',
  quarterly: '每季',
  yearly: '每年',
}

export const CYCLE_OPTIONS: Array<{ value: SubscriptionCycle; label: string }> = [
  { value: 'weekly', label: '每周' },
  { value: 'monthly', label: '每月' },
  { value: 'quarterly', label: '每季' },
  { value: 'yearly', label: '每年' },
]

/**
 * 两类提醒的展示口径。tone 决定颜色：
 * 试用到期用 warn（不处理就自动扣费）、即将扣款用 muted（是常态，只是提前告知）。
 */
export const ALERT_META: Record<
  SubscriptionAlertType,
  { label: string; tone: 'alert' | 'warn' | 'muted' }
> = {
  trial_ending: { label: '试用将到期', tone: 'warn' },
  upcoming_charge: { label: '即将扣款', tone: 'muted' },
}

export const SUB_STATUS_TEXT: Record<string, string> = {
  active: '生效中',
  cancelled: '已取消',
  expired: '已过期',
}

export function todayStr(): string {
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

/** 「YYYY-MM」展开成当月首日到 min(月末, 今天)，未来月份不该有账 */
export function monthRange(month: string): { start: string; end: string } {
  const [y, m] = month.split('-').map(Number)
  const pad = (n: number) => String(n).padStart(2, '0')
  const start = `${y}-${pad(m)}-01`
  const last = new Date(y, m, 0).getDate()
  const end = `${y}-${pad(m)}-${pad(last)}`
  const today = todayStr()
  return { start, end: end > today ? today : end }
}

export function currentMonth(): string {
  return todayStr().slice(0, 7)
}

/**
 * 1 天锁定：创建当日 + 次日 24:00 前可改核心字段（金额/方向/账单日期）。
 * 与后端 edit-window-days=1 同口径——这里只是提前把按钮置灰，后端才是最终裁判。
 */
export function editable(createTime: string | null): boolean {
  if (!createTime) return true
  const deadline = new Date(createTime.slice(0, 10) + 'T00:00:00')
  deadline.setDate(deadline.getDate() + 2)
  return Date.now() < deadline.getTime()
}

/** 天数差，负数表示已过去 */
export function daysUntil(date: string | null): number | null {
  if (!date) return null
  const target = new Date(date + 'T00:00:00').getTime()
  const today = new Date(todayStr() + 'T00:00:00').getTime()
  return Math.round((target - today) / 86400000)
}
