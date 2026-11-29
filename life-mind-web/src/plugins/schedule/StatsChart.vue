<script setup lang="ts">
/**
 * 待办完成情况柱形图。三档时间尺度：本周（一天一根）、本月（一天一根）、本年（一月一根）。
 *
 * 口径（与用户确认过）：只数待办，日程不进这张图。
 * - 柱高 = 这一天「完成」的待办数，按 completedTime 落天——不是按截止时间，
 *   所以「今天完成三个待办」今天这根柱就是 3，哪天截止的都算。
 * - 逾期待办（过了截止那天还没完成）在当天的柱子上以深色帽标出，并在悬停里说明；
 *   没有截止时间、落在未来的待办不计入。
 * - 用 /item/page 全量分页取待办（服务端按 startTime/dueTime 过滤，不认 completedTime，
 *   落天只能前端做）；/statistics/daily 数的是事项总量，不是完成数，不能用。
 */
import { computed, ref, watch } from 'vue'
import { pageItems } from '../../api/schedule'
import type { Item } from '../../core/types'
import { addDays, parseDateTime, startOfWeek, toDateString } from '../../core/date'
import { toast } from '../../core/store'

const props = defineProps<{ epoch: number }>()
const emit = defineEmits<{ (e: 'create'): void }>()

type RangeKey = 'week' | 'month' | 'year'

const RANGES: Array<{ key: RangeKey; label: string }> = [
  { key: 'week', label: '本周' },
  { key: 'month', label: '本月' },
  { key: 'year', label: '本年' },
]

const WEEK_LABEL = ['一', '二', '三', '四', '五', '六', '日']

interface Point {
  /** 天为 yyyy-MM-dd，月为 yyyy-MM */
  key: string
  label: string
  /** 当天完成的待办数 */
  done: number
  /** 当天到期的逾期待办数 */
  overdue: number
  today: boolean
  tip: string
}

const range = ref<RangeKey>('week')
const points = ref<Point[]>([])
const loading = ref(false)
/** 没有截止时间、永远落不到某天的待办数 */
const undated = ref(0)

let seq = 0

const sum = computed(() =>
  points.value.reduce(
    (acc, p) => ({ done: acc.done + p.done, overdue: acc.overdue + p.overdue }),
    { done: 0, overdue: 0 },
  ),
)

/** 纵轴峰值：只按完成数，至少 1 */
const peak = computed(() => Math.max(1, ...points.value.map((p) => p.done)))

const bars = computed(() =>
  points.value.map((p, index) => ({
    ...p,
    // 柱高严格等于完成数，逾期不撑高柱子——「今天完成三个就是 3」是硬口径
    pct: `${(p.done / peak.value) * 100}%`,
    empty: p.done === 0,
    align: index < points.value.length / 2 ? 'left' : 'right',
  })),
)

const showValues = computed(() => points.value.length <= 12)
const unit = computed(() => (range.value === 'year' ? '月' : '天'))

function tipOf(date: Date, done: number, overdue: number, monthly: boolean): string {
  const head = monthly
    ? `${date.getFullYear()} 年 ${date.getMonth() + 1} 月`
    : `${date.getMonth() + 1} 月 ${date.getDate()} 日`
  const parts: string[] = []
  if (done) parts.push(`完成 ${done} 件`)
  if (overdue) parts.push(`逾期 ${overdue} 件`)
  return parts.length ? `${head} · ${parts.join('，')}` : `${head} · 没有完成待办`
}

const today = toDateString(new Date())

/** 逾期待办挂在截止那天；按天判，当天截止还没做完不算逾期 */
function overdueKeyOf(item: Item): string | null {
  if (item.status !== 0) return null
  const due = parseDateTime(item.dueTime)
  if (!due) return null
  const key = toDateString(due)
  return key < today ? key : null
}

/** 完成的待办挂在完成那天 */
function doneKeyOf(item: Item): string | null {
  if (item.status !== 1) return null
  const at = parseDateTime(item.completedTime)
  return at ? toDateString(at) : null
}

function build(key: RangeKey, items: Item[]): Point[] {
  const doneByDay = new Map<string, number>()
  const overByDay = new Map<string, number>()
  for (const item of items) {
    const d = doneKeyOf(item)
    if (d) doneByDay.set(d, (doneByDay.get(d) ?? 0) + 1)
    const o = overdueKeyOf(item)
    if (o) overByDay.set(o, (overByDay.get(o) ?? 0) + 1)
  }

  const cellOf = (k: string) => ({ done: doneByDay.get(k) ?? 0, overdue: overByDay.get(k) ?? 0 })
  const out: Point[] = []

  if (key === 'week') {
    const start = startOfWeek(new Date())
    for (let i = 0; i < 7; i += 1) {
      const day = addDays(start, i)
      const dateKey = toDateString(day)
      const cell = cellOf(dateKey)
      out.push({
        key: dateKey,
        label: WEEK_LABEL[i],
        ...cell,
        today: dateKey === today,
        tip: tipOf(day, cell.done, cell.overdue, false),
      })
    }
    return out
  }

  if (key === 'month') {
    const now = new Date()
    const days = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate()
    for (let d = 1; d <= days; d += 1) {
      const day = new Date(now.getFullYear(), now.getMonth(), d)
      const dateKey = toDateString(day)
      const cell = cellOf(dateKey)
      const mark = d === 1 || d % 5 === 0
      out.push({
        key: dateKey,
        label: mark ? String(d) : '',
        ...cell,
        today: dateKey === today,
        tip: tipOf(day, cell.done, cell.overdue, false),
      })
    }
    return out
  }

  const byMonth = new Map<string, { done: number; overdue: number }>()
  const addToMonth = (dateKey: string, field: 'done' | 'overdue', n: number) => {
    const monthKey = dateKey.slice(0, 7)
    const cell = byMonth.get(monthKey) ?? { done: 0, overdue: 0 }
    cell[field] += n
    byMonth.set(monthKey, cell)
  }
  for (const [dateKey, n] of doneByDay) addToMonth(dateKey, 'done', n)
  for (const [dateKey, n] of overByDay) addToMonth(dateKey, 'overdue', n)
  const year = new Date().getFullYear()
  for (let m = 1; m <= 12; m += 1) {
    const monthKey = `${year}-${String(m).padStart(2, '0')}`
    const cell = byMonth.get(monthKey) ?? { done: 0, overdue: 0 }
    const day = new Date(year, m - 1, 1)
    out.push({
      key: monthKey,
      label: String(m),
      ...cell,
      today: monthKey === today.slice(0, 7),
      tip: tipOf(day, cell.done, cell.overdue, true),
    })
  }
  return out
}

/** 取全部待办（不限日期）：完成时间不是后端的查询字段，落天只能前端做 */
async function fetchAllTodos(): Promise<Item[]> {
  const all: Item[] = []
  for (let page = 1; page <= 20; page += 1) {
    const res = await pageItems({ itemType: 'todo', pageSize: 100, pageNum: page })
    all.push(...res.records.filter((item) => item.status !== 2))
    const pages = res.pages ?? Math.ceil(res.total / 100)
    if (page >= pages) break
  }
  return all
}

async function load() {
  const own = ++seq
  loading.value = true
  try {
    const all = await fetchAllTodos()
    if (own !== seq) return
    points.value = build(range.value, all)
    undated.value = all.filter((item) => item.status === 0 && !item.dueTime).length
  } catch (error) {
    if (own === seq) toast(error instanceof Error ? error.message : '统计没取到', 'error')
  } finally {
    if (own === seq) loading.value = false
  }
}

function pick(key: RangeKey) {
  if (range.value === key) return
  range.value = key
}

watch(range, load)
watch(() => props.epoch, load, { immediate: true })
</script>

<template>
  <div class="stats">
    <nav class="seg" aria-label="统计范围">
      <button
        v-for="item in RANGES"
        :key="item.key"
        type="button"
        :aria-current="range === item.key"
        @click="pick(item.key)"
      >
        {{ item.label }}
      </button>
    </nav>

    <div class="tally">
      <div class="cell">
        <b class="mono">{{ sum.done }}</b>
        <span>已完成待办</span>
      </div>
      <div class="cell">
        <b class="mono warn">{{ sum.overdue }}</b>
        <span>逾期</span>
      </div>
      <div class="cell">
        <b class="mono">{{ undated }}</b>
        <span>有空再做</span>
      </div>
    </div>

    <figure v-if="loading || sum.done || sum.overdue" class="chart" :data-loading="loading">
      <div class="plot">
        <span class="grid" aria-hidden="true"></span>
        <div class="bars" :data-dense="points.length > 20">
          <div v-for="bar in bars" :key="bar.key" class="slot" :data-align="bar.align">
            <span
              class="bar"
              :data-empty="bar.empty"
              :data-today="bar.today"
              :style="{ height: bar.pct }"
            >
              <i v-if="bar.overdue" class="over" :title="bar.tip"></i>
            </span>
            <b v-if="showValues && bar.done" class="val" :style="{ bottom: `calc(${bar.pct} + 4px)` }">
              {{ bar.done }}
            </b>
            <span class="float">{{ bar.tip }}</span>
          </div>
        </div>
      </div>
      <div class="caps" aria-hidden="true">
        <span v-for="bar in bars" :key="bar.key" :data-today="bar.today">{{ bar.label }}</span>
      </div>
    </figure>

    <div v-else class="empty">
      <p>这段时间还没完成待办。日程不计入这张图。</p>
      <button class="empty-act" type="button" @click="emit('create')">＋ 新建待办</button>
    </div>

    <p v-if="sum.done || sum.overdue" class="foot">
      每{{ unit }}完成的待办数（按完成那天算），柱顶黄点表示那天有逾期待办。峰值 {{ peak }} 件。
    </p>
  </div>
</template>

<style scoped>
.stats {
  padding: var(--s4) var(--s4) var(--s6);
}

.seg {
  display: inline-flex;
  gap: 1px;
  padding: 2px;
  background: var(--paper-sunken);
  border-radius: var(--r-pill);
}

.seg button {
  padding: 4px 12px;
  font-size: var(--t-xs);
  color: var(--muted);
  border-radius: var(--r-pill);
  transition: background var(--dur) var(--ease), color var(--dur) var(--ease);
}

.seg button[aria-current='true'] {
  background: var(--paper-raised);
  color: var(--ink);
  box-shadow: 0 0 0 1px var(--rule);
}

.tally {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: var(--s2);
  margin: var(--s4) 0 var(--s5);
}

.cell {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.cell b {
  font-size: 20px;
  font-weight: 500;
  line-height: 1.2;
  color: var(--ink);
}

.cell b.warn {
  color: var(--warn-strong);
}

.cell span {
  font-size: var(--t-xs);
  color: var(--muted);
}

.chart {
  margin: 0;
  transition: opacity var(--dur) var(--ease);
}

.chart[data-loading='true'] {
  opacity: 0.5;
}

.plot {
  position: relative;
  height: 132px;
  padding-top: 10px;
}

.grid {
  position: absolute;
  inset: 10px 0 0;
  background:
    linear-gradient(var(--rule), var(--rule)) top / 100% 1px no-repeat,
    linear-gradient(var(--rule), var(--rule)) 50% / 100% 1px no-repeat,
    linear-gradient(var(--rule-strong), var(--rule-strong)) bottom / 100% 1px no-repeat;
}

.bars {
  position: relative;
  display: flex;
  align-items: flex-end;
  gap: 1px;
  height: 100%;
}

.bars[data-dense='true'] {
  gap: 0;
}

.bars[data-dense='true'] .bar {
  width: 86%;
  border-radius: 1.5px 1.5px 0 0;
}

.slot {
  position: relative;
  display: flex;
  flex: 1 1 0;
  align-items: flex-end;
  justify-content: center;
  min-width: 0;
  height: 100%;
}

/* 柱高严格是完成数；没有完成的那天留一条细底线，横轴不会断 */
.bar {
  position: relative;
  display: block;
  width: min(20px, 76%);
  min-width: 4px;
  border-radius: 2px 2px 0 0;
  background: var(--done);
  transition: height var(--dur) var(--ease), background var(--dur) var(--ease);
}

.bar[data-empty='true'] {
  min-height: 2px;
  background: var(--rule-strong);
  border-radius: var(--r-pill);
  opacity: 0.5;
}

.bar[data-today='true'] {
  box-shadow: inset 0 0 0 1px var(--signal);
}

/* 逾期标在横轴那天的小点，不撑高柱子：柱高只代表完成数 */
.over {
  position: absolute;
  top: -4px;
  left: 50%;
  width: 4px;
  height: 4px;
  margin-left: -2px;
  border-radius: 50%;
  background: var(--warn-strong);
}

.slot:hover .bar {
  filter: brightness(0.94);
}

.val {
  position: absolute;
  right: 0;
  left: 0;
  font-size: 9px;
  font-weight: 500;
  line-height: 1;
  color: var(--muted);
  text-align: center;
  pointer-events: none;
  transition: opacity 120ms var(--ease);
}

.slot:hover .val {
  opacity: 0;
}

.float {
  position: absolute;
  bottom: calc(100% + 6px);
  left: 0;
  z-index: 2;
  padding: 3px 7px;
  font-size: var(--t-xs);
  line-height: 1.4;
  color: var(--ink);
  white-space: nowrap;
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--r-md);
  box-shadow: 0 4px 12px rgb(0 0 0 / 8%);
  opacity: 0;
  pointer-events: none;
  transform: translateY(2px);
  transition: opacity 120ms var(--ease), transform 120ms var(--ease);
}

.slot[data-align='right'] .float {
  right: 0;
  left: auto;
}

.slot:hover .float {
  opacity: 1;
  transform: translateY(0);
}

.caps {
  display: flex;
  gap: 2px;
  margin-top: 4px;
}

.caps span {
  flex: 1 1 0;
  min-width: 0;
  font-size: 9px;
  line-height: 1.4;
  color: var(--muted-soft);
  text-align: center;
}

.caps span[data-today='true'] {
  color: var(--signal);
  font-weight: 500;
}

.foot {
  margin-top: var(--s3);
  font-size: var(--t-xs);
  line-height: 1.6;
  color: var(--muted);
}

.empty {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--s3);
  padding: var(--s6) 0 var(--s4);
  border-top: 1px solid var(--rule);
}

.empty p {
  font-size: var(--t-sm);
  line-height: 1.7;
  color: var(--muted);
}

.empty-act {
  padding: 5px 12px;
  font-size: var(--t-xs);
  color: var(--signal);
  border: 1px solid var(--signal-line);
  border-radius: var(--r-pill);
  background: var(--signal-soft);
}

.empty-act:hover {
  color: var(--ink);
  border-color: var(--rule-strong);
}
</style>
