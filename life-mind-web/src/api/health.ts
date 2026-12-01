/**
 * 健康插件的数据访问。接口都来自 life-mind-health（8006），经网关 /life-mind/health 前缀。
 *
 * 两点与日程接口不同，刻意在这里封住：
 * 1. 读接口没有分页页码，后端 query 只有 size（默认 50/30），返回体仍是 IPage；
 *    所以这里用 size 拉一页，不做页码翻页——健康记录是「最近一段时间」的回顾，不是台账。
 * 2. 情绪日记只有读，没有新建：它由健康服务的定时任务每天生成，前端不能造。
 */
import { ApiError, SERVICE, del, get, post } from './http'
import type { EmotionDiary, HealthRecord, Page } from '../core/types'

const RECORD = `${SERVICE.health}/record`
const EMOTION = `${SERVICE.health}/emotion`

export interface HealthRecordQuery {
  metric?: string
  startDate?: string
  endDate?: string
  size?: number
}

/** 身体状况记录：最近一页，可按指标与日期范围过滤 */
export function pageRecords(query: HealthRecordQuery = {}): Promise<Page<HealthRecord>> {
  return get<Page<HealthRecord>>(`${RECORD}/page`, {
    metric: query.metric,
    startDate: query.startDate,
    endDate: query.endDate,
    size: query.size ?? 50,
  })
}

export interface HealthRecordCreatePayload {
  /** yyyy-MM-dd；不填后端按今天 */
  recordDate?: string
  metric: string
  metricName: string
  value: string
  unit?: string
  note?: string
}

/** 手填一条指标。来源由后端标成 web，与聊天静默记录的 agent 区分 */
export function createRecord(payload: HealthRecordCreatePayload): Promise<HealthRecord> {
  return post<HealthRecord>(`${RECORD}/create`, payload)
}

/** 删除一条记录（逻辑删除，仅限本人） */
export function deleteRecord(id: number): Promise<void> {
  return del<void>(`${RECORD}/${id}`)
}

export interface EmotionDiaryQuery {
  startDate?: string
  endDate?: string
  size?: number
}

/** 情绪日记：最近一页 */
export function pageDiaries(query: EmotionDiaryQuery = {}): Promise<Page<EmotionDiary>> {
  return get<Page<EmotionDiary>>(`${EMOTION}/page`, {
    startDate: query.startDate,
    endDate: query.endDate,
    size: query.size ?? 30,
  })
}

/**
 * 指定日期那一篇。后端「当天尚未生成」用 code=404 表达，这是正常空态而不是故障，
 * 在这里归一成 null，免得每切到一篇没日记的日期就弹一次错误提示。
 */
export async function diaryByDate(date: string): Promise<EmotionDiary | null> {
  try {
    return await get<EmotionDiary | null>(`${EMOTION}/by-date`, { date })
  } catch (error) {
    if (error instanceof ApiError && error.code === 404) return null
    throw error
  }
}
