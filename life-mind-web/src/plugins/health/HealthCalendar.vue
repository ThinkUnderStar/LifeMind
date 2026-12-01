<script setup lang="ts">
/**
 * 健康月历，和 schedule/CalendarGrid 同一个骨架：周一起始、翻月、今天实心圆。
 * 选中不铺底色，改由一层浮起的「选中镜」表达，镜片用 GSAP 在格子间滑动落位。
 *
 * 一整月只查两次（切模式/翻月才重取），按日期归到格子里：
 * - 情绪模式：pageDiaries 拉整月，每天那篇的 mood 决定格子的色相、intensity 决定浓淡；
 *   没有日记的天不着色。颜色和详情用的是同一份数据，不会出现「格子有颜色、点开是空的」。
 * - 状况模式：pageRecords 拉整月，格子不着色（用户口径：状况日历没有颜色），
 *   有记录的天给一个中性灰点表示「这天有数据」。
 *
 * 着色只在自己的 scoped 样式里定义语义色变量，深浅主题各一套，不动全局 tokens.css——
 * 情绪色是健康插件专有语义，放进全局会污染另外三类内容的配色口径。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { gsap } from 'gsap'
import { pageDiaries, pageRecords } from '../../api/health'
import type { EmotionDiary, HealthRecord } from '../../core/types'
import { addDays, startOfWeek, toDateString } from '../../core/date'
import { toast } from '../../core/store'
import ChevronIcon from '../../components/ChevronIcon.vue'

const props = defineProps<{
  /** 选中日 yyyy-MM-dd，由 HealthPanel 持有；这里只负责高亮与抛出 */
  date: string
  /** 当前模式：emotion 着色 / record 中性 */
  mode: 'record' | 'emotion'
  /** 面板刷新计数，详情区增删后 +1 让日历一起重取 */
  epoch: number
}>()
const emit = defineEmits<{ (e: 'select', date: string): void }>()

const today = toDateString(new Date())
const cursor = ref(props.date.slice(0, 7))
const diaries = ref<Map<string, EmotionDiary>>(new Map())
const recordCounts = ref<Map<string, number>>(new Map())
const loading = ref(false)

const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']

/** mood 中文 → 语义色键；未知 mood 回落到 calm，不让格子变成无意义的白 */
const MOOD_TONE: Record<string, string> = {
  开心: 'happy',
  平静: 'calm',
  焦虑: 'uneasy',
  低落: 'low',
  生气: 'heated',
  疲惫: 'faint',
}

const title = computed(() => {
  const [y, m] = cursor.value.split('-').map(Number)
  return `${y} 年 ${m} 月`
})

/** 周一起始，补成整周；多数月份 5 行，少数 6 行 */
const cells = computed(() => {
  const [y, m] = cursor.value.split('-').map(Number)
  const first = new Date(y, m - 1, 1)
  const last = new Date(y, m, 0)
  const gridStart = startOfWeek(first)
  const gridEnd = addDays(startOfWeek(last), 6)
  const out: Array<{ key: string; day: number; inMonth: boolean }> = []
  for (let d = gridStart; d <= gridEnd; d = addDays(d, 1)) {
    out.push({ key: toDateString(d), day: d.getDate(), inMonth: d.getMonth() === m - 1 })
  }
  return out
})

/** 某格在情绪模式下的着色信息；没有日记就返回 null（保持中性） */
function toneOf(key: string): { tone: string; level: number; mood: string } | null {
  if (props.mode !== 'emotion') return null
  const d = diaries.value.get(key)
  if (!d) return null
  return {
    tone: MOOD_TONE[d.mood] || 'calm',
    level: Math.max(0, Math.min(3, d.intensity ?? 0)),
    mood: d.mood,
  }
}

function countOf(key: string): number {
  return recordCounts.value.get(key) ?? 0
}

function cellTitle(key: string): string {
  if (props.mode === 'emotion') {
    const t = toneOf(key)
    return t ? `${key} · ${t.mood}` : `${key} · 没有日记`
  }
  const n = countOf(key)
  return n ? `${key} · ${n} 条指标` : `${key} · 没有记录`
}

async function load() {
  loading.value = true
  try {
    const [y, m] = cursor.value.split('-').map(Number)
    const startDate = toDateString(new Date(y, m - 1, 1))
    const endDate = toDateString(new Date(y, m, 0))
    if (props.mode === 'emotion') {
      const page = await pageDiaries({ startDate, endDate, size: 100 })
      const map = new Map<string, EmotionDiary>()
      for (const d of page.records) if (d.recordDate) map.set(d.recordDate, d)
      diaries.value = map
    } else {
      const page = await pageRecords({ startDate, endDate, size: 100 })
      const counts = new Map<string, number>()
      for (const r of page.records) counts.set(r.recordDate, (counts.get(r.recordDate) ?? 0) + 1)
      recordCounts.value = counts
    }
  } catch (error) {
    toast(error instanceof Error ? error.message : '日历没取到', 'error')
  } finally {
    loading.value = false
  }
}

/* ── 选中镜 ──────────────────────────────────────────────────────────────
   选中不再铺整格底色：整月三十多个格子，铺一块 --row-active 会在纸底上糊成一片灰，
   情绪模式下还会把当天的 mood 色整个盖掉（原来只能补一个小点把颜色找回来）。
   改成一层绝对定位的镜片浮在格子上——只留一圈发丝主色环，不铺底，下面的情绪色一点不丢；
   换天时镜片在两格之间滑过去，落位再散一圈淡光环、把当天的数字轻轻顶一下，
   动作本身就是「选中」的反馈，不必靠一块色块。系统要求减少动效时只做瞬时落位。*/
const gridRef = ref<HTMLElement | null>(null)
const lensRef = ref<HTMLElement | null>(null)
const pulseRef = ref<HTMLElement | null>(null)
let lensTween: gsap.core.Tween | null = null
/** 镜片是否已经有位置：首帧不放动画，否则会从左上角 0×0 飞过来 */
let lensPlaced = false
let resizeObserver: ResizeObserver | null = null

function reducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/** 当前选中格（相对 .grid 的浮点尺寸与位置）；选中日不在本月格子里就返回 null。
 *  用 rect 相减而不是 offsetLeft：描边只有 1px，取整差半像素就会看着歪。 */
function selectedBox(): { x: number; y: number; width: number; height: number } | null {
  const grid = gridRef.value
  const cell = grid?.querySelector<HTMLElement>('.cell[data-on="true"]')
  if (!grid || !cell) return null
  const g = grid.getBoundingClientRect()
  const c = cell.getBoundingClientRect()
  return { x: c.left - g.left, y: c.top - g.top, width: c.width, height: c.height }
}

/** 落镜片。animate=false 用于首次挂载、翻月、容器变宽——这些场景下「滑」反而像错位 */
function placeLens(animate: boolean) {
  const lens = lensRef.value
  if (!lens) return
  const box = selectedBox()
  if (!box) {
    lensTween?.kill()
    gsap.set(lens, { autoAlpha: 0 })
    lensPlaced = false
    return
  }
  lensTween?.kill()
  if (!animate || !lensPlaced || reducedMotion()) {
    gsap.set(lens, { ...box, scale: 1, autoAlpha: 1 })
    lensPlaced = true
    return
  }
  lensTween = gsap.to(lens, {
    ...box,
    autoAlpha: 1,
    duration: 0.44,
    ease: 'power3.out',
    // 光环要等镜片到了再散，不然飞行途中就在终点往外扩，看着像两件事
    onComplete: () => popSelection(),
  })
}

/** 落位的一下：外扩淡出的光环 + 数字回弹，两个动作都很轻，不抢详情区 */
function popSelection() {
  if (reducedMotion()) return
  const box = selectedBox()
  const pulse = pulseRef.value
  const cell = gridRef.value?.querySelector<HTMLElement>('.cell[data-on="true"]')
  if (!box || !pulse || !cell) return
  gsap.killTweensOf(pulse)
  // 光环只散一点点就没了：格子只有 48px，扩得太开就会压到上下两行，看着像气泡
  gsap.fromTo(
    pulse,
    { ...box, scale: 1, autoAlpha: 0.42 },
    { scale: 1.07, autoAlpha: 0, duration: 0.46, ease: 'power2.out' },
  )
  const num = cell.querySelector<HTMLElement>('.num')
  if (num) {
    gsap.fromTo(num, { scale: 0.82, y: 1 }, { scale: 1, y: 0, duration: 0.44, ease: 'back.out(2.6)' })
  }
}

onMounted(() => {
  void nextTick(() => placeLens(false))
  // 工作区展开、窗口缩放都会改变格子宽度，镜片要跟着重算
  resizeObserver = new ResizeObserver(() => placeLens(false))
  if (gridRef.value) resizeObserver.observe(gridRef.value)
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  lensTween?.kill()
  if (lensRef.value) gsap.killTweensOf(lensRef.value)
  if (pulseRef.value) gsap.killTweensOf(pulseRef.value)
})

function pick(key: string) {
  const month = key.slice(0, 7)
  if (month !== cursor.value) {
    // 点到补位格里属于邻月的那天：整批换格子，镜片重新落位、数据重拉
    cursor.value = month
    lensPlaced = false
    void load()
  }
  emit('select', key)
}

async function shiftMonth(delta: number) {
  const [y, m] = cursor.value.split('-').map(Number)
  cursor.value = toDateString(new Date(y, m - 1 + delta, 1)).slice(0, 7)
  // 换月等于整批换格子，镜片重新落位而不是横穿整月飞过去
  lensPlaced = false
  void load()
  await nextTick()
  placeLens(false)
}

function goToday() {
  if (today.slice(0, 7) !== cursor.value) lensPlaced = false
  cursor.value = today.slice(0, 7)
  emit('select', today)
  void load()
}

/** 选中日变了：跨月就瞬时落位（格子整批换了），同月让镜片滑过去，落位后再散光环 */
watch(() => props.date, async (date) => {
  const month = date.slice(0, 7)
  if (month !== cursor.value) {
    cursor.value = month
    lensPlaced = false
    void load()
  }
  await nextTick()
  placeLens(true)
})
watch(() => [props.mode, props.epoch], load, { immediate: true })
</script>

<template>
  <div class="calendar">
    <header class="month">
      <button class="arrow" type="button" title="上个月" aria-label="上个月" @click="shiftMonth(-1)">
        <ChevronIcon dir="left" :size="15" />
      </button>
      <h2 class="label">{{ title }}</h2>
      <button class="arrow" type="button" title="下个月" aria-label="下个月" @click="shiftMonth(1)">
        <ChevronIcon :size="15" />
      </button>
      <span class="pad"></span>
      <button class="today-btn" type="button" @click="goToday">今天</button>
    </header>

    <div class="weekdays" aria-hidden="true">
      <span v-for="w in WEEKDAYS" :key="w">{{ w }}</span>
    </div>

    <div ref="gridRef" class="grid" :data-loading="loading" :data-mode="mode">
      <button
        v-for="cell in cells"
        :key="cell.key"
        class="cell"
        type="button"
        :class="{ 'has-tone': !!toneOf(cell.key) }"
        :data-tone="toneOf(cell.key)?.tone || undefined"
        :data-level="toneOf(cell.key)?.level ?? 0"
        :data-out="!cell.inMonth"
        :data-today="cell.key === today"
        :data-on="cell.key === date"
        :title="cellTitle(cell.key)"
        @click="pick(cell.key)"
      >
        <span class="num">{{ cell.day }}</span>
        <!-- 状况模式：有数据给中性灰点 -->
        <i v-if="mode === 'record' && countOf(cell.key) > 0" class="dot" aria-hidden="true"></i>
      </button>
      <!-- 两个浮层放在格子之后：DOM 顺序上盖在格子上面，pointer-events 已关掉 -->
      <div ref="pulseRef" class="pulse" aria-hidden="true"></div>
      <div ref="lensRef" class="lens" aria-hidden="true"></div>
    </div>

    <div class="legend">
      <template v-if="mode === 'emotion'">
        <span class="legend-item"><i class="swatch" data-tone="happy"></i>开心</span>
        <span class="legend-item"><i class="swatch" data-tone="calm"></i>平静</span>
        <span class="legend-item"><i class="swatch" data-tone="uneasy"></i>焦虑</span>
        <span class="legend-item"><i class="swatch" data-tone="low"></i>低落</span>
        <span class="legend-item"><i class="swatch" data-tone="heated"></i>生气</span>
        <span class="legend-item"><i class="swatch" data-tone="faint"></i>疲惫</span>
      </template>
      <span v-else class="hint">灰色圆点表示这天有记录</span>
    </div>
  </div>
</template>

<style scoped>
.calendar {
  padding: var(--s4) var(--s4) var(--s3);
}

/* 情绪语义色：低饱和，深浅主题各一套。只在本组件内生效，不进全局 tokens */
.calendar {
  --mood-happy: #c9a13c;
  --mood-calm: #5f9d80;
  --mood-uneasy: #cc7f3a;
  --mood-low: #5f7ba3;
  --mood-heated: #bd5b47;
  --mood-faint: #8b719f;
}

:global(html[data-theme='dark']) .calendar {
  --mood-happy: #d8b45a;
  --mood-calm: #74c2a0;
  --mood-uneasy: #e09a58;
  --mood-low: #86a3d0;
  --mood-heated: #dc8169;
  --mood-faint: #ad95c2;
}

.month {
  display: flex;
  align-items: center;
  gap: var(--s2);
  margin-bottom: var(--s3);
}

.label {
  flex: 0 0 auto;
  min-width: 92px;
  font-size: var(--t-md);
  font-weight: 500;
  text-align: center;
}

.arrow {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: var(--r-sm);
  color: var(--muted);
}

.arrow:hover {
  background: var(--paper-sunken);
  color: var(--ink);
}

.pad {
  flex: 1;
}

.today-btn {
  font-size: var(--t-xs);
  color: var(--signal);
}

.today-btn:hover {
  color: var(--ink);
}

.weekdays,
.grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
}

.weekdays {
  margin-bottom: var(--s1);
}

.weekdays span {
  padding-bottom: var(--s1);
  font-size: var(--t-xs);
  color: var(--muted-soft);
  text-align: center;
}

.grid {
  position: relative;
  gap: 2px;
  transition: opacity var(--dur) var(--ease);
}

.grid[data-loading='true'] {
  opacity: 0.55;
}

/* 选中镜与落位光环：绝对定位浮在格子上，不接鼠标事件；初始尺寸为 0 且不可见，
   由 GSAP 落位时写成具体格子大小 */
.lens,
.pulse {
  position: absolute;
  top: 0;
  left: 0;
  width: 0;
  height: 0;
  border-radius: var(--r-lg);
  pointer-events: none;
  visibility: hidden;
}

/* 选中镜：只有一圈发丝描边，不铺底。铺底会把当天的 mood 色压成一块浑色，
   留 1.5px 主色环 + 数字加深就够认出「选中」，颜色语义一点不丢。
   环色跟全局 :focus-visible 同源（--signal），键盘焦点和鼠标选中是同一套语言 */
.lens {
  box-shadow: inset 0 0 0 1.5px color-mix(in srgb, var(--signal) 58%, transparent);
}

/* 落位光环：亮一下随即外扩淡出，只在点新的那天出现 */
.pulse {
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--signal) 38%, transparent);
}

/* 普通日期不铺底；今天用数字实心圆、选中用内描边，互不覆盖 */
.cell {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-start;
  gap: 3px;
  min-width: 0;
  height: 48px;
  padding: 5px 1px 3px;
  border-radius: var(--r-lg);
  background: transparent;
  transition: background var(--dur) var(--ease);
}

/* 情绪模式：有日记的格子按 mood 上色，intensity 决定浓淡（0-3 → 18%~60%） */
.cell.has-tone[data-tone='happy'] { --tone: var(--mood-happy); }
.cell.has-tone[data-tone='calm'] { --tone: var(--mood-calm); }
.cell.has-tone[data-tone='uneasy'] { --tone: var(--mood-uneasy); }
.cell.has-tone[data-tone='low'] { --tone: var(--mood-low); }
.cell.has-tone[data-tone='heated'] { --tone: var(--mood-heated); }
.cell.has-tone[data-tone='faint'] { --tone: var(--mood-faint); }

.cell.has-tone {
  background: var(--tone);
  background: color-mix(in srgb, var(--tone) calc(18% + var(--level) * 14%), var(--paper));
}

.cell.has-tone .num {
  color: var(--ink);
  font-weight: 500;
}

.cell:not(.has-tone):hover:not([data-on='true']) {
  background: var(--paper-sunken);
}

.cell[data-out='true'] {
  opacity: 0.34;
}

.num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border: 1px solid transparent;
  border-radius: 50%;
  font-size: var(--t-xs);
  line-height: 1;
  color: var(--ink-soft);
}

/* 选中日只是「数字再压深一档」，底色交给上面的选中镜；今天再压过它 */
.cell[data-on='true'] .num {
  color: var(--ink);
  font-weight: 500;
}

/* 今天：不用圆圈（20px 的圆不管实心还是淡底，都像给数字贴了个徽章/圆圈）。
   改成主色数字 + 格子下部一条 12px 短横：横线不贴着数字、压到格子下沿附近，
   跟数字是「两个元素」而不是下划线，也不抢选中镜；状况模式的「有记录」灰点
   在数字正下方，横线在它下面，两者不会粘在一起 */
.cell[data-today='true'] .num {
  color: var(--signal);
  font-weight: 500;
}

.cell[data-today='true']::after {
  content: '';
  position: absolute;
  left: 50%;
  bottom: 5px;
  width: 12px;
  height: 2px;
  margin-left: -6px;
  border-radius: 2px;
  background: var(--signal);
}

/* 状况模式的灰点：中性色，不算「颜色」 */
.dot {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--ink-soft);
}

.legend {
  display: flex;
  flex-wrap: wrap;
  gap: var(--s2) var(--s3);
  margin-top: var(--s3);
  padding-top: var(--s2);
  border-top: 1px solid var(--rule);
}

.legend-item,
.hint {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: var(--t-xs);
  color: var(--muted);
}

.swatch {
  width: 8px;
  height: 8px;
  border-radius: var(--r-sm);
}

.swatch[data-tone='happy'] { background: var(--mood-happy); }
.swatch[data-tone='calm'] { background: var(--mood-calm); }
.swatch[data-tone='uneasy'] { background: var(--mood-uneasy); }
.swatch[data-tone='low'] { background: var(--mood-low); }
.swatch[data-tone='heated'] { background: var(--mood-heated); }
.swatch[data-tone='faint'] { background: var(--mood-faint); }
</style>
