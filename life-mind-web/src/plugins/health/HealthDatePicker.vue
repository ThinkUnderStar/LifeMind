<script setup lang="ts">
/**
 * 健康插件的日期弹层：点「选日期」开一个华历，直接从格子上点那一天。
 * 比原生 <input type=date> 好在能一眼看到前后几天、有月份上下文，和日程的月历同一套手感。
 *
 * 口径照抄 schedule/CalendarGrid：周一起始、今天实心高亮、选中更深一档、翻月与「今天」按钮。
 * 只负责「选哪天」，不查任何数据——数据由 HealthPanel 的 date 驱动子组件重取。
 */
import { computed, onUnmounted, ref, watch } from 'vue'
import { addDays, startOfWeek, toDateString } from '../../core/date'
import ChevronIcon from '../../components/ChevronIcon.vue'

const props = defineProps<{ date: string }>()
const emit = defineEmits<{ (e: 'select', date: string): void }>()

const today = toDateString(new Date())
const open = ref(false)
const root = ref<HTMLElement | null>(null)
/** 当前显示的月份，YYYY-MM；与选中的日期分开，翻月不等于选中某天 */
const cursor = ref(props.date.slice(0, 7))

const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']

// 打开时回到选中日所在的月份，免得上次翻到别月后这次打开停在旧位置
watch(open, (now) => {
  if (now) cursor.value = props.date.slice(0, 7)
})

function dateOf(key: string): Date {
  const [y, m, d] = key.split('-').map(Number)
  return new Date(y, m - 1, d)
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

function shiftMonth(delta: number) {
  const [y, m] = cursor.value.split('-').map(Number)
  const next = new Date(y, m - 1 + delta, 1)
  cursor.value = `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, '0')}`
}

function pick(key: string) {
  emit('select', key)
  open.value = false
}

/** 点弹层外面关掉；挂在 document 上，组件卸载时务必摘掉 */
function onDocClick(event: MouseEvent) {
  if (open.value && root.value && !root.value.contains(event.target as Node)) open.value = false
}
document.addEventListener('click', onDocClick)
onUnmounted(() => document.removeEventListener('click', onDocClick))
</script>

<template>
  <div ref="root" class="picker">
    <button
      class="trigger"
      type="button"
      :aria-expanded="open"
      title="打开日历选一天"
      @click="open = !open"
    >
      选日期
    </button>

    <div v-if="open" class="cal" @click.stop>
      <header class="month">
        <button class="arrow" type="button" title="上个月" aria-label="上个月" @click="shiftMonth(-1)">
          <ChevronIcon dir="left" :size="14" />
        </button>
        <span class="label">{{ title }}</span>
        <button class="arrow" type="button" title="下个月" aria-label="下个月" @click="shiftMonth(1)">
          <ChevronIcon :size="14" />
        </button>
      </header>

      <div class="weekdays" aria-hidden="true">
        <span v-for="w in WEEKDAYS" :key="w">{{ w }}</span>
      </div>

      <div class="grid">
        <button
          v-for="cell in cells"
          :key="cell.key"
          class="cell"
          type="button"
          :data-out="!cell.inMonth"
          :data-today="cell.key === today"
          :data-on="cell.key === props.date"
          :title="cell.key"
          @click="pick(cell.key)"
        >
          {{ cell.day }}
        </button>
      </div>

      <footer class="foot">
        <button type="button" @click="pick(today)">回到今天</button>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.picker {
  position: relative;
  flex: 0 0 auto;
}

.trigger {
  font-size: var(--t-xs);
  color: var(--signal);
  white-space: nowrap;
}

.trigger:hover {
  color: var(--ink);
}

/* 弹层浮在导航上方，右对齐防止在窄面板里溢出；层级高于分段与正文 */
.cal {
  position: absolute;
  z-index: 20;
  top: calc(100% + 6px);
  right: 0;
  width: 246px;
  padding: var(--s2) var(--s3) var(--s2);
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper-raised);
  box-shadow: 0 8px 24px rgb(0 0 0 / 12%);
}

.month {
  display: flex;
  align-items: center;
  gap: var(--s2);
  margin-bottom: var(--s2);
}

.arrow {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  flex: 0 0 auto;
  border-radius: var(--r-sm);
  color: var(--muted);
}

.arrow:hover {
  background: var(--paper-sunken);
  color: var(--ink);
}

.label {
  flex: 1;
  font-size: var(--t-sm);
  font-weight: 500;
  text-align: center;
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
  gap: 2px;
}

.cell {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  aspect-ratio: 1;
  border-radius: var(--r-sm);
  font-size: var(--t-xs);
  color: var(--ink);
}

.cell[data-out='true'] {
  color: var(--muted-soft);
  opacity: 0.55;
}

/* 今天：浅底 + 信号色；选中：更深的信号底，二者不抢同一档 */
.cell[data-today='true'] {
  color: var(--signal);
  background: var(--signal-soft);
}

.cell[data-on='true'] {
  color: var(--on-signal);
  background: var(--signal);
}

.cell:hover {
  background: var(--paper-sunken);
}

.cell[data-on='true']:hover {
  background: var(--signal);
}

.foot {
  display: flex;
  justify-content: flex-end;
  margin-top: var(--s2);
  padding-top: var(--s2);
  border-top: 1px solid var(--rule);
}

.foot button {
  font-size: var(--t-xs);
  color: var(--signal);
}

.foot button:hover {
  color: var(--ink);
}
</style>
