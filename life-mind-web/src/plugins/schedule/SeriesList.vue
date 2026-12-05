<script setup lang="ts">
/**
 * 重复计划。这里列的不是「某一次健身」，而是「每周三健身」这条规则本身。
 * 所以显示的是规则、进度、以及终点——不是时间。
 *
 * 停用是不可逆的批量动作（会把之后每一次都删掉），所以做成两段式内联确认，
 * 不用浏览器 confirm：那个框会遮住整页、样式也不受控，而且用户点了才知道发生了什么。
 */
import { computed, ref, watch } from 'vue'
import DateBox from '../../components/DateBox.vue'
import NumberStepper from '../../components/NumberStepper.vue'
import { createSeries, deleteSeries, getSeries, listSeries, updateSeries } from '../../api/schedule'
import type { Series } from '../../core/types'
import { parseDateTime, timeText, toDateString } from '../../core/date'
import { toast } from '../../core/store'

const props = defineProps<{ epoch: number }>()

const rows = ref<Series[]>([])
const loading = ref(false)
const confirming = ref<number | null>(null)
const busy = ref(false)

/**
 * 编辑表单：undefined 收起、null 新建、数字编辑那一条。
 *
 * 只走 scope='all'：`future` 要 anchorItemId（从「哪一次」开始改），
 * 而列表是规则的视角，界面上没有「某一次」可选。按次修改留给对话里说
 * 「从下周三起改成八点」，那边有具体实例可锚定。
 */
const editingId = ref<number | null | undefined>(undefined)
/** 间隔/时长/次数都走 NumberStepper，空值用 null 表示（时长和次数本来就可以不填） */
interface SeriesForm {
  itemType: 'schedule' | 'todo'
  title: string
  freq: 'DAILY' | 'WEEKLY' | 'MONTHLY'
  interval: number | null
  byDay: string[]
  date: string
  clock: string
  duration: number | null
  countLimit: number | null
  until: string
  location: string
}

const form = ref<SeriesForm>({
  itemType: 'schedule',
  title: '',
  freq: 'WEEKLY',
  interval: 1,
  byDay: ['WE'],
  date: toDateString(new Date()),
  clock: '20:00',
  duration: null,
  countLimit: null,
  until: '',
  location: '',
})
const saving = ref(false)
const anchorText = ref('')

const DAY_TEXT: Record<string, string> = {
  MO: '周一',
  TU: '周二',
  WE: '周三',
  TH: '周四',
  FR: '周五',
  SA: '周六',
  SU: '周日',
}

const WEEKDAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'] as const

const FREQS: Array<{ key: 'DAILY' | 'WEEKLY' | 'MONTHLY'; label: string }> = [
  { key: 'DAILY', label: '每天' },
  { key: 'WEEKLY', label: '每周' },
  { key: 'MONTHLY', label: '每月' },
]

/** 规则翻译成人话。字段名（freq / byDay / countLimit）不直接给用户看 */
function ruleText(series: Series): string {
  const step = series.interval ?? 1
  let base: string

  if (series.freq === 'DAILY') {
    base = step > 1 ? `每 ${step} 天` : '每天'
  } else if (series.freq === 'WEEKLY') {
    const days = (series.byDay ?? []).map((d) => DAY_TEXT[d] ?? d).join('、')
    base = step > 1 ? `每 ${step} 周的 ${days}` : `每${days || '周'}`
  } else {
    const day = parseDateTime(series.baseTime)
    base = step > 1 ? `每 ${step} 个月 ${day?.getDate() ?? ''} 号` : `每月 ${day?.getDate() ?? ''} 号`
  }

  const clock = timeText(parseDateTime(series.baseTime))
  const end = series.countLimit
    ? `共 ${series.countLimit} 次`
    : series.untilDate
      ? `到 ${series.untilDate}`
      : ''

  return [base, clock, end].filter(Boolean).join(' · ')
}

function statusText(series: Series): string {
  if (series.status === 1) return '已结束'
  if (series.status === 2) return '已暂停'
  return ''
}

async function load() {
  loading.value = true
  try {
    rows.value = await listSeries()
  } catch (error) {
    toast(error instanceof Error ? error.message : '重复计划没取到', 'error')
  } finally {
    loading.value = false
  }
}

async function stop(series: Series) {
  if (busy.value) return
  busy.value = true
  try {
    await deleteSeries({ id: series.id, scope: 'all' })
    confirming.value = null
    toast('已停用，之后不再生成新的日程')
    await load()
  } catch (error) {
    toast(error instanceof Error ? error.message : '没停掉', 'error')
  } finally {
    busy.value = false
  }
}

function startCreate() {
  editingId.value = null
  anchorText.value = ''
  form.value = {
    itemType: 'schedule',
    title: '',
    freq: 'WEEKLY',
    interval: 1,
    byDay: ['WE'],
    date: toDateString(new Date()),
    clock: '20:00',
    duration: null,
    countLimit: null,
    until: '',
    location: '',
  }
}

async function startEdit(series: Series) {
  editingId.value = series.id
  const start = parseDateTime(series.baseTime)
  form.value = {
    itemType: series.itemType,
    title: series.title,
    freq: series.freq,
    interval: series.interval ?? 1,
    byDay: series.byDay ?? [],
    date: start ? toDateString(start) : toDateString(new Date()),
    clock: start ? timeText(start) : '20:00',
    duration: series.durationMinutes ? series.durationMinutes : null,
    countLimit: series.countLimit ? series.countLimit : null,
    until: series.untilDate ?? '',
    location: series.location ?? '',
  }
  anchorText.value = ruleText(series)
  try {
    const fresh = await getSeries(series.id)
    if (editingId.value !== series.id) return
    form.value.title = fresh.title
    form.value.location = fresh.location ?? ''
  } catch {
    // 详情取不到就按列表里的值编辑
  }
}

function close() {
  editingId.value = undefined
  anchorText.value = ''
}

function toggleDay(day: string) {
  const set = new Set(form.value.byDay)
  if (set.has(day)) set.delete(day)
  else set.add(day)
  form.value.byDay = WEEKDAYS.filter((d) => set.has(d))
}

const canSave = computed(() => {
  if (!form.value.title.trim()) return false
  if (form.value.freq === 'WEEKLY' && form.value.byDay.length === 0) return false
  return true
})

async function save() {
  if (editingId.value === undefined || saving.value) return
  const value = form.value
  const title = value.title.trim()
  if (!title) return toast('先写个标题', 'error')
  if (value.freq === 'WEEKLY' && !value.byDay.length) return toast('每周重复要选至少一天', 'error')

  saving.value = true
  try {
    if (editingId.value === null) {
      await createSeries({
        itemType: value.itemType,
        title,
        location: value.itemType === 'schedule' ? value.location.trim() || undefined : undefined,
        freq: value.freq,
        interval: value.interval || undefined,
        byDay: value.freq === 'WEEKLY' ? value.byDay : undefined,
        // 锚点：日程是开始时刻，待办是截止时刻
        baseTime: `${value.date} ${value.clock}:00`,
        durationMinutes: Number(value.duration) || undefined,
        countLimit: Number(value.countLimit) || undefined,
        untilDate: value.until || undefined,
      })
      toast('已建好，之后按这条规则自动排')
    } else {
      await updateSeries({
        id: editingId.value,
        scope: 'all',
        title,
        location: value.itemType === 'schedule' ? value.location.trim() || undefined : undefined,
        freq: value.freq,
        interval: value.interval || undefined,
        byDay: value.freq === 'WEEKLY' ? value.byDay : undefined,
        countLimit: Number(value.countLimit) || undefined,
        untilDate: value.until || undefined,
      })
      toast('已更新这条规则')
    }
    close()
    await load()
  } catch (error) {
    toast(error instanceof Error ? error.message : '没存上', 'error')
  } finally {
    saving.value = false
  }
}

watch(() => props.epoch, load, { immediate: true })

</script>

<template>
  <div class="series">
    <div class="bar">
      <span class="count">共 {{ rows.length }} 条规则</span>
      <span class="pad"></span>
      <button class="pickmode" type="button" @click="editingId === undefined ? startCreate() : close()">
        {{ editingId === undefined ? '新建重复' : '收起' }}
      </button>
    </div>

    <!-- 新建 / 编辑规则。编辑时锚点只读：改「从哪天开始」等于换一条规则，用新建更清楚 -->
    <form v-if="editingId !== undefined" class="sheet" @submit.prevent="save">
      <div v-if="editingId === null" class="seg">
        <button type="button" :aria-current="form.itemType === 'schedule'" @click="form.itemType = 'schedule'">
          日程
        </button>
        <button type="button" :aria-current="form.itemType === 'todo'" @click="form.itemType = 'todo'">
          待办
        </button>
      </div>

      <label class="row2">
        <span class="lab">标题</span>
        <input v-model="form.title" class="field" type="text" maxlength="100" placeholder="例如 健身" />
      </label>

      <div v-if="form.itemType === 'schedule'" class="row2">
        <span class="lab">地点</span>
        <input v-model="form.location" class="field" type="text" maxlength="100" placeholder="可空" />
      </div>

      <!-- 分三组，靠组标题和留白分开。原来每行都画一条横线、行高 38px，
           在 315px 宽的面板里读起来像一张挤住的表格 -->
      <p class="group">重复</p>

      <div class="row2">
        <span class="lab">频率</span>
        <div class="chips">
          <button
            v-for="f in FREQS"
            :key="f.key"
            class="chip"
            type="button"
            :aria-pressed="form.freq === f.key"
            @click="form.freq = f.key"
          >
            {{ f.label }}
          </button>
        </div>
      </div>

      <!-- 「每 N 周」是一个整体，不再被拆成 每 / 输入框 / 周 三个孤立元素 -->
      <div class="row2">
        <span class="lab">间隔</span>
        <div class="unit">
          <span>每</span>
          <NumberStepper v-model="form.interval" class="num" :min="1" :max="12" />
          <span>{{ form.freq === 'DAILY' ? '天' : form.freq === 'WEEKLY' ? '周' : '个月' }}</span>
        </div>
      </div>

      <!-- 七个星期等分成网格，不按内容宽度排：否则每周胶囊因「周一/周二」等宽不齐 -->
      <div v-if="form.freq === 'WEEKLY'" class="row2">
        <span class="lab">星期</span>
        <div class="days">
          <button
            v-for="day in WEEKDAYS"
            :key="day"
            class="chip"
            type="button"
            :aria-pressed="form.byDay.includes(day)"
            @click="toggleDay(day)"
          >
            {{ DAY_TEXT[day] }}
          </button>
        </div>
      </div>

      <p class="group">时间</p>

      <!-- 日期和时间分成两行：面板收到 315px 时两者并排会把时间框挤到下一行，
           还只挂在空白处，像没标签的孤框 -->
      <template v-if="editingId === null">
        <div class="row2">
          <span class="lab">日期</span>
          <DateBox v-model="form.date" class="datebox date" label="日期" />
        </div>
        <div class="row2">
          <span class="lab">时间</span>
          <DateBox v-model="form.clock" class="datebox clock" type="time" label="时刻" />
        </div>
      </template>
      <div v-else class="row2">
        <span class="lab">锚点</span>
        <span class="ro">{{ anchorText }}</span>
      </div>

      <div v-if="editingId === null && form.itemType === 'schedule'" class="row2">
        <span class="lab">时长</span>
        <div class="unit">
          <NumberStepper v-model="form.duration" class="num" :min="0" :max="1440" placeholder="0" />
          <span>分钟，可空</span>
        </div>
      </div>

      <p class="group">结束</p>

      <div class="row2">
        <span class="lab">次数</span>
        <div class="unit">
          <NumberStepper v-model="form.countLimit" class="num" :min="1" placeholder="不限" />
          <span>次后停</span>
        </div>
      </div>

      <div class="row2">
        <span class="lab">或到</span>
        <DateBox v-model="form.until" class="datebox date" placeholder="不再截止" label="截止日期" />
      </div>

      <div class="foot">
        <button class="act" type="button" @click="close">取消</button>
        <button class="act primary" type="submit" :disabled="saving || !canSave">
          {{ saving ? '保存中…' : editingId === null ? '建好' : '保存' }}
        </button>
      </div>
    </form>

    <p v-if="loading && !rows.length" class="empty">正在取…</p>

    <p v-else-if="!rows.length" class="empty">
      还没有重复计划。跟它说「每周三晚上健身，先来 12 次」，这里就会出现一条规则，
      每天的事项由它自动排出来。
    </p>

    <ul v-else>
      <li v-for="series in rows" :key="series.id" class="row" :data-off="series.status !== 0">
        <button class="content open" type="button" @click="startEdit(series)">
          <span class="title">
            {{ series.title }}
            <span v-if="statusText(series)" class="flag">{{ statusText(series) }}</span>
          </span>
          <span class="rule">{{ ruleText(series) }}</span>
          <span class="progress">
            已排 {{ series.itemCount }} 条
            <template v-if="series.itemType === 'todo'"> · 待办</template>
          </span>
        </button>

        <div v-if="series.status === 0" class="ops">
          <template v-if="confirming === series.id">
            <button class="btn btn-danger" type="button" :disabled="busy" @click="stop(series)">
              {{ busy ? '停用中…' : '确认停用' }}
            </button>
            <button class="btn btn-text" type="button" :disabled="busy" @click="confirming = null">
              算了
            </button>
          </template>
          <button v-else class="btn btn-text" type="button" @click="confirming = series.id">
            停用
          </button>
        </div>
      </li>
    </ul>

    <p v-if="rows.length" class="note">
      停用只影响以后生成的日程，已经排好的那些还在「全部」里，可以逐条改。
    </p>
  </div>
</template>

<style scoped>
.series {
  padding: var(--s3) var(--s4) var(--s6);
}

.bar {
  display: flex;
  align-items: center;
  gap: var(--s2);
  padding-bottom: var(--s3);
  border-bottom: 1px solid var(--rule);
  font-size: var(--t-xs);
  color: var(--muted);
}

.pad {
  flex: 1;
}

.pickmode {
  font-size: var(--t-xs);
  color: var(--signal);
  padding: 2px 0;
}

.pickmode:hover {
  color: var(--ink);
}

/* 规则表单：一行一字段。面板最窄能到 315px，所有宽度按这个上限算，
   单位文字不许被输入框的内边距挤掉 */
.sheet {
  padding: var(--s3) 0 var(--s4);
  border-bottom: 1px solid var(--rule);
}

.seg {
  display: flex;
  gap: var(--s4);
  padding: 2px 0 var(--s3);
}

.seg button {
  font-size: var(--t-sm);
  color: var(--muted);
  padding: 3px 0;
  border-bottom: 1px solid transparent;
}

.seg button[aria-current='true'] {
  color: var(--ink);
  border-bottom-color: var(--ink);
}

/* 组标题：靠一段上留白和一个极小的字把三段分开，不再逐行画横线 */
.group {
  padding: var(--s5) 0 2px;
  font-size: var(--t-xs);
  color: var(--muted);
}

.row2 {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-height: 40px;
  padding: 3px 0;
  font-size: var(--t-sm);
}

/* 标签列定宽，标签与控件之间固定 8px；原来只有 6px，视觉上是黏在一起的 */
.lab {
  flex: 0 0 52px;
  color: var(--muted);
  line-height: 1.45;
}

.field {
  flex: 1 1 auto;
  min-width: 0;
  width: auto;
  padding: 7px 10px;
}

/* 日期框：最窄 138px 才装得下「2026年12月1日」；再宽截到 240px，
   否则宽面板里一个日期框铺满整行会显得空 */
.datebox.date {
  flex: 1 1 138px;
  max-width: 200px;
}

.datebox.clock {
  flex: 0 0 120px;
}

/* 数字框 76px：装得下「不限」两个字的占位符，也给右侧上下箭头留了位置 */
/* 数字步进器：宽度和原来一致（76px），文字居中由组件内部处理。
   不再挂 .field —— 那是全局输入框样式（自带边框和内边距），套在组件外壳上会双层描边 */
.num {
  flex: 0 0 76px;
}

.ro {
  flex: 1;
  color: var(--ink-soft);
}

.chips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.chip {
  padding: 5px 10px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  font-size: var(--t-xs);
  color: var(--muted);
  background: var(--paper);
  white-space: nowrap;
}

.chip:hover {
  color: var(--ink);
  border-color: var(--rule-strong);
}

.chip[aria-pressed='true'] {
  color: var(--signal);
  border-color: var(--signal-line);
  background: var(--signal-soft);
}

/* 「每 N 周」成组：文字和输入框贴在一起，读起来是一个短语而不是三个碎片 */
.unit {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--t-sm);
  color: var(--muted);
}

/* 星期：七等分。按内容宽度排会让右边空出一截，看着像没排满 */
.days {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 4px;
  flex: 1;
  min-width: 0;
}

.days .chip {
  padding: 6px 0;
  text-align: center;
}

.foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--s2);
  padding-top: var(--s5);
}

/* 底部两个动作改成胶囊按钮：原来是零内边距的纯文字，两个词挨着分不开 */
.act {
  padding: 7px 16px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  font-size: var(--t-sm);
  color: var(--ink-soft);
  transition: color var(--dur) var(--ease), border-color var(--dur) var(--ease);
}

.act:hover {
  color: var(--ink);
  border-color: var(--rule-strong);
}

.act.primary {
  color: var(--signal-deep);
  background: var(--signal-soft);
  border-color: transparent;
  font-weight: 500;
}

.act.primary:hover {
  background: color-mix(in srgb, var(--signal) 14%, transparent);
}

.act:disabled {
  opacity: 0.45;
}

button.open {
  display: block;
  width: 100%;
  border: 0;
  background: none;
  font: inherit;
  color: inherit;
  text-align: left;
  cursor: pointer;
}

button.open:hover .title {
  color: var(--ink-soft);
}

.row {
  padding: var(--s3) 0;
  border-bottom: 1px solid var(--rule);
}

.row[data-off='true'] {
  opacity: 0.55;
}

.content {
  min-width: 0;
}

.title {
  display: block;
  font-size: var(--t-sm);
  font-weight: 500;
}

.flag {
  margin-left: 6px;
  font-size: var(--t-xs);
  font-weight: 400;
  color: var(--muted);
}

.rule {
  display: block;
  margin-top: 2px;
  font-size: var(--t-sm);
  color: var(--ink-soft);
  line-height: 1.6;
}

.progress {
  display: block;
  margin-top: 1px;
  font-size: var(--t-xs);
  color: var(--muted);
}

.ops {
  display: flex;
  align-items: center;
  gap: var(--s2);
  margin-top: var(--s2);
}

.ops .btn {
  padding: 4px 10px;
  font-size: var(--t-xs);
}

.note {
  margin-top: var(--s4);
  font-size: var(--t-xs);
  color: var(--muted-soft);
  line-height: 1.6;
}
</style>
