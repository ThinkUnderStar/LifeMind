/**
 * 账单插件的数据访问。接口都来自 life-mind-bill（8007），经网关 /life-mind/bill 前缀。
 *
 * 一个服务三个模块，这里按模块分段：
 *   ① 账单       /bill/*        /cashflow/preview
 *   ② 订阅哨兵   /subscription/*
 *   ③ 待确认账单 /pending/*
 *
 * 余额预警是后端定时任务，前端不调它的接口——它扫出结果后直接投站内信，
 * 用户在「通知」页看。所以这里没有 /notification/* 的封装，别再加回来。
 *
 * 几条口径在这里封住：
 * 1. 记一笔必填只有方向+金额，日期/用途都可以不填——别在 UI 层加必填校验；
 * 2. 金额超 1 天不能改，改金额失败后端会给明确原因，红冲是正规纠正路径；
 * 3. 待确认账 pending 态随便改，转正才计锁定窗口，取消不删除只改状态；
 * 4. 订阅到扣款日不自动记账——后端生成一条待确认账 + 一条非弹窗通知，确认后才落正式账单。
 */
import { SERVICE, del, get, post, put } from './http'
import type {
  Bill,
  BillConfirmResult,
  BillStats,
  CashflowPreview,
  Page,
  PendingBill,
  Subscription,
  SubscriptionCycle,
  SubscriptionScan,
  SubscriptionSettleResult,
} from '../core/types'

const BILL = `${SERVICE.bill}/bill`
const PENDING = `${SERVICE.bill}/pending`
const CASHFLOW = `${SERVICE.bill}/cashflow`
const SUBSCRIPTION = `${SERVICE.bill}/subscription`

/* ---------------- 正式账单 ---------------- */

export interface BillQuery {
  pageNum?: number
  pageSize?: number
  startDate?: string
  endDate?: string
  direction?: 'expense' | 'income'
  /** 本期的月份快捷筛选在组件里展开成起止两天，后端只认日期段 */
}

export function pageBills(query: BillQuery = {}): Promise<Page<Bill>> {
  return get<Page<Bill>>(`${BILL}/page`, {
    pageNum: query.pageNum ?? 1,
    pageSize: query.pageSize ?? 50,
    startDate: query.startDate,
    endDate: query.endDate,
    direction: query.direction,
  })
}

export function getBill(id: number): Promise<Bill> {
  return get<Bill>(`${BILL}/${id}`)
}

export interface BillCreatePayload {
  direction: 'expense' | 'income'
  amount: number
  billDate?: string
  purpose?: string
  note?: string
}

export function createBill(payload: BillCreatePayload): Promise<Bill> {
  return post<Bill>(`${BILL}/create`, payload)
}

export interface BillUpdatePayload {
  id: number
  amount?: number
  direction?: 'expense' | 'income'
  billDate?: string
  purpose?: string
  note?: string
}

export function updateBill(payload: BillUpdatePayload): Promise<Bill> {
  return put<Bill>(`${BILL}/update`, payload)
}

export interface BillReversePayload {
  id: number
  correctAmount: number
  reason?: string
}

export function reverseBill(payload: BillReversePayload): Promise<Bill> {
  return post<Bill>(`${BILL}/reverse`, payload)
}

export function billStats(startDate?: string, endDate?: string): Promise<BillStats> {
  return get<BillStats>(`${BILL}/statistics`, { startDate, endDate })
}

/* ---------------- 待确认账单 ---------------- */

export interface PendingQuery {
  pageNum?: number
  pageSize?: number
  status?: 'pending' | 'confirmed' | 'cancelled'
}

export function pagePending(query: PendingQuery = {}): Promise<Page<PendingBill>> {
  return get<Page<PendingBill>>(`${PENDING}/page`, {
    pageNum: query.pageNum ?? 1,
    pageSize: query.pageSize ?? 50,
    status: query.status,
  })
}

export interface PendingCreatePayload {
  direction: 'expense' | 'income'
  amount: number
  expectedDate?: string
  purpose?: string
  note?: string
}

export function createPending(payload: PendingCreatePayload): Promise<PendingBill> {
  return post<PendingBill>(`${PENDING}/create`, payload)
}

export interface PendingUpdatePayload {
  id: number
  direction?: 'expense' | 'income'
  amount?: number
  expectedDate?: string
  purpose?: string
  note?: string
}

export function updatePending(payload: PendingUpdatePayload): Promise<PendingBill> {
  return put<PendingBill>(`${PENDING}/update`, payload)
}

export interface PendingConfirmPayload {
  id: number
  actualAmount?: number
  note?: string
}

export function confirmPending(payload: PendingConfirmPayload): Promise<BillConfirmResult> {
  return post<BillConfirmResult>(`${PENDING}/confirm`, payload)
}

export function cancelPending(id: number): Promise<PendingBill> {
  return post<PendingBill>(`${PENDING}/cancel`, { id })
}

/* ---------------- 现金流预演 ---------------- */

export function cashflowPreview(days = 30): Promise<CashflowPreview> {
  return get<CashflowPreview>(`${CASHFLOW}/preview`, { days })
}

/* ---------------- 模块② 订阅哨兵 ---------------- */

export interface SubscriptionQuery {
  pageNum?: number
  pageSize?: number
  status?: 'active' | 'cancelled' | 'expired'
  category?: string
}

export function pageSubscriptions(query: SubscriptionQuery = {}): Promise<Page<Subscription>> {
  return get<Page<Subscription>>(`${SUBSCRIPTION}/page`, {
    pageNum: query.pageNum ?? 1,
    // 后端上限 50，超过直接被参数校验打回
    pageSize: query.pageSize ?? 50,
    status: query.status,
    category: query.category,
  })
}

export function getSubscription(id: number): Promise<Subscription> {
  return get<Subscription>(`${SUBSCRIPTION}/${id}`)
}

export interface SubscriptionCreatePayload {
  name: string
  amount: number
  cycle: SubscriptionCycle
  nextChargeDate: string
  currency?: string
  /** 非空即表示当前在试用期，到期会扣费 */
  trialEndDate?: string
  category?: string
  note?: string
}

export function createSubscription(payload: SubscriptionCreatePayload): Promise<Subscription> {
  return post<Subscription>(`${SUBSCRIPTION}/create`, payload)
}

export interface SubscriptionUpdatePayload {
  id: number
  name?: string
  amount?: number
  cycle?: SubscriptionCycle
  nextChargeDate?: string
  currency?: string
  trialEndDate?: string
  category?: string
  status?: 'active' | 'cancelled' | 'expired'
  note?: string
}

export function updateSubscription(payload: SubscriptionUpdatePayload): Promise<Subscription> {
  return put<Subscription>(`${SUBSCRIPTION}/update`, payload)
}

/**
 * 跳过本期：只把 nextChargeDate 推进到下一期，不生成任何账单。
 * 正常扣款不点这个——到扣款日后端会自动生成待确认账。
 */
export function renewSubscription(id: number): Promise<Subscription> {
  return post<Subscription>(`${SUBSCRIPTION}/${id}/renew`)
}

export function cancelSubscription(id: number): Promise<Subscription> {
  return post<Subscription>(`${SUBSCRIPTION}/${id}/cancel`)
}

/** 逻辑删除，记录仍在库里 */
export function deleteSubscription(id: number): Promise<void> {
  return del<void>(`${SUBSCRIPTION}/${id}`)
}

/** 哨兵扫描：试用将到期 / 即将扣款 两类提醒一次取回 */
export function scanSubscriptions(): Promise<SubscriptionScan> {
  return get<SubscriptionScan>(`${SUBSCRIPTION}/scan`)
}

/**
 * 立即结算：把已到扣款日的订阅生成待确认账 + 非弹窗通知，并推进扣款日。
 * 后端每天 00:05 会自动跑一次，这里是手动触发。
 */
export function settleSubscriptions(): Promise<SubscriptionSettleResult> {
  return post<SubscriptionSettleResult>(`${SUBSCRIPTION}/settle`)
}

