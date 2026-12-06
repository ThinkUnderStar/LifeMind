<script setup lang="ts">
/**
 * 一天的时间脊柱。这是整个界面唯一「用力」的地方，其余都安静。
 *
 * 为什么不是 24 小时刻度表：一天里真正有内容的往往只有五六个时刻，
 * 画满 18 个刻度会让 80% 的行是空的，信息密度反而低。
 * 所以脊柱只连接「实际发生的事」，表达的是先后顺序，不是钟面。
 *
 * 时刻列用等宽字体右对齐——这是一天里唯一需要纵向对齐的数据，
 * 字宽不一致会让 09:00 和 15:00 左右错开，扫视时很难对齐。
 */
import { computed, ref, watch } from 'vue'
import {
  batchGetItems,
  completeItem,
  deleteItem,
  overview,
  pageItems,
  upcomingReminders,
} from '../../api/schedule'
import type { Item, Overview, Reminder } from '../../core/types'
import { dayText, offsetText, parseDateTime, timeText, toDateString } from '../../core/date'
import { toast } from '../../core/store'

const props = defineProps<{ date: string; epoch: number }>()
const emit = defineEmits<{
  (e: 'edit', id: number): void
  (e: 'create', kind: 'schedule' | 'todo'): void
}>()

const schedules = ref<Item[]>([])
const todos = ref<Item[]>([])
const summary = ref<Overview | null>(null)
/** 提醒只带 itemId，标题要靠批量取一次；没取到标题的按「某条提醒」显示，不硬编一个空字符串 */
const soon = ref<Array<Reminder & { title: string }>>([])
const loading = ref(false)

const today = toDateString(new Date())
const isToday = computed(() => props.date === today)
const heading = computed(() => {
  const parsed = parseDateTime(props.date)
  return parsed ? dayText(parsed) : props.date
})

const allDay = computed(() => schedules.value.filter((i) => i.allDay === 1))
const timed = computed(() =>
  schedules.value
    .filter((i) => i.allDay !== 1 && i.startTime)
    // 时间串同格式，直接按字符串排序即可，不必解成 Date 再比
    .sort((a, b) => (a.startTime ?? '').localeCompare(b.startTime ?? '')),
)

/**
 * 待办逾期按「天」算：过了截止那天还没勾完才算，当天的截止时间过了不标红。
 * 日程不进逾期——它的时间一过就自动按下（见 doneOf），不会留下未完成的过期日程。
 */
function isOverdue(item: Item): boolean {
  if (item.status !== 0) return false
  const due = parseDateTime(item.dueTime)
  return due ? toDateString(due) < today : false
}

/**
 * 日程过了开始时刻就自动按下完成按钮，这是展示态，不改库：
 * 人没来得及勾的会不该一直挂着「未完成」，但也不该擅自在库里替他标记完成。
 * 全天日程按当天 23:59 算，结束时刻比开始晚的按结束算。
 */
function isAutoDone(item: Item): boolean {
  if (item.itemType !== 'schedule' || item.status === 1) return false
  const raw = item.endTime || item.startTime
  const at = parseDateTime(raw)
  if (!at) return false
  if (item.allDay === 1) return toDateString(at) < today
  return at.getTime() < Date.now()
}

/** 日程的完成态：手动勾过、或时间已过自动按下 */
function doneOf(item: Item): boolean {
  return item.status === 1 || isAutoDone(item)
}

const overdueCount = computed(() => todos.value.filter(isOverdue).length)

function clockOf(item: Item): string {
  return timeText(parseDateTime(item.startTime))
}

/** 副行优先显示正文摘要，其次地点，最后提醒——三者同时塞进去会挤成三行 */
function subOf(item: Item): string {
  if (item.content) return item.content
  if (item.location) return item.location
  const offsets = item.remindOffsets ?? []
  return offsets.length ? offsets.map(offsetText).join('、') : ''
}

async function load() {
  loading.value = true
  try {
    const [day, pending, stats, upcoming] = await Promise.all([
      pageItems({ date: props.date, itemType: 'schedule', pageSize: 100 }),
      // 待办是一份清单，不按日期取：今天这一屏看到的是「还能做掉哪些」
      pageItems({ itemType: 'todo', status: 0, pageSize: 100 }),
      isToday.value ? overview() : Promise.resolve(null),
      // 提醒只对「今天」有意义：翻到别的日期时看的是那一天的历史，不是未来七天
      isToday.value ? upcomingReminders(7) : Promise.resolve([]),
    ])
    schedules.value = day.records
    todos.value = pending.records
    summary.value = stats

    // 提醒只有 itemId，标题得另取一次；一条都没取到标题也要能把时间显示出来
    const ids = [...new Set(upcoming.map((r) => r.itemId))]
    const titles = new Map<number, string>()
    if (ids.length) {
      try {
        for (const item of await batchGetItems(ids)) titles.set(item.id, item.title)
      } catch {
        // 标题取失败不影响提醒本身，退化成「某条日程」
      }
    }
    soon.value = upcoming.map((r) => ({ ...r, title: titles.get(r.itemId) ?? '某条日程' }))
  } catch (error) {
    toast(error instanceof Error ? error.message : '日程没取到', 'error')
  } finally {
    loading.value = false
  }
}

/**
 * 完成 / 取消完成。日程与待办共用：后端的 doComplete 只看 status，不分类型；
 * 日程做完同样要取消未发送的提醒，这一点也由后端统一处理。
 */
async function toggle(item: Item) {
  try {
    await completeItem(item.id, item.status !== 1)
    await load()
  } catch (error) {
    toast(error instanceof Error ? error.message : '没改成', 'error')
  }
}

async function remove(item: Item) {
  try {
    await deleteItem(item.id)
    await load()
  } catch (error) {
    toast(error instanceof Error ? error.message : '没删掉', 'error')
  }
}

function whenText(raw: string): string {
  const date = parseDateTime(raw)
  if (!date) return raw
  // 工作区很窄，「11月25日 周二」会把标题挤成一行两三个字；这里只留「11/25 09:00」
  return `${date.getMonth() + 1}/${date.getDate()} ${timeText(date)}`
}

watch(() => [props.date, props.epoch], load, { immediate: true })
</script>

<template>
  <div class="spine">
    <header class="head">
      <h2 class="day">{{ isToday ? '今天' : heading }}</h2>
      <p class="meta">
        <template v-if="isToday">{{ heading }} · </template>
        {{ schedules.length }} 项已安排 · {{ todos.length }} 条待办
        <!-- 后端给的就是 0~100 的百分数，不是 0~1，别再乘 100 -->
        <template v-if="summary"> · 本周完成 {{ Math.round(summary.weekCompletionRate ?? 0) }}%</template>
      </p>

    </header>

    <p v-if="loading" class="empty">正在取这一天的安排…</p>

    <template v-else>
      <p v-if="!schedules.length && !todos.length" class="empty">
        这一天还是空的。在对话里说一句「{{ isToday ? '今天下午三点开会' : heading + '下午三点开会' }}」就会出现在这里，提醒也会一起排上。
      </p>

      <div class="sect-head">
        <h3 class="sec">日程</h3>
        <button class="add-one" type="button" @click="emit('create', 'schedule')">＋ 加日程</button>
      </div>

      <ul v-if="allDay.length" class="allday">
        <li v-for="item in allDay" :key="item.id" :data-done="doneOf(item)">
          <button
            class="check"
            type="button"
            :data-on="doneOf(item)"
            :aria-label="`${doneOf(item) ? '取消完成' : '完成'} ${item.title}`"
            :title="doneOf(item) ? '设为未完成' : '设为已完成'"
            @click="toggle(item)"
          ></button>
          <span class="allday-tag">全天</span>
          <button class="open" type="button" @click="emit('edit', item.id)">
            <span class="title">{{ item.title }}</span>
          </button>
        </li>
      </ul>

      <!-- 脊柱本体：一条竖线贯穿，节点落在线上 -->
      <ol v-if="timed.length" class="axis">
        <li v-for="item in timed" :key="item.id" class="slot" :data-done="doneOf(item)">
          <span class="clock mono">{{ clockOf(item) }}</span>
          <span class="dot" aria-hidden="true"></span>
          <button class="content open" type="button" @click="emit('edit', item.id)">
            <span class="title">{{ item.title }}</span>
            <span v-if="subOf(item)" class="sub">{{ subOf(item) }}</span>
          </button>
          <button
            class="check"
            type="button"
            :data-on="doneOf(item)"
            :aria-label="`${doneOf(item) ? '取消完成' : '完成'} ${item.title}`"
            :title="doneOf(item) ? '设为未完成' : '设为已完成'"
            @click="toggle(item)"
          ></button>
          <button class="kill" type="button" title="删除" @click="remove(item)">×</button>
        </li>
      </ol>

      <div class="sect-head">
        <h3 class="sec">
          待办
          <span v-if="overdueCount" class="overdue">{{ overdueCount }} 条已逾期</span>
        </h3>
        <button class="add-one" type="button" @click="emit('create', 'todo')">＋ 加待办</button>
      </div>

      <section v-if="todos.length" class="todos">
        <ul>
          <li v-for="todo in todos" :key="todo.id" class="todo" :data-overdue="isOverdue(todo)">
            <button class="check" type="button" :aria-label="`完成 ${todo.title}`" @click="toggle(todo)" />
            <button class="content open" type="button" @click="emit('edit', todo.id)">
              <span class="title">{{ todo.title }}</span>
              <span v-if="todo.dueTime" class="sub">截止 {{ todo.dueTime.slice(5, 16) }}</span>
            </button>
            <button class="kill" type="button" title="删除" @click="remove(todo)">×</button>
          </li>
        </ul>
      </section>

      <!-- 提醒不是「今天的日程」，是「快到了的事」：放在最后，不打断今天的安排 -->
      <section v-if="soon.length" class="upcoming">
        <h3 class="sec">接下来 7 天</h3>
        <ul>
          <li v-for="r in soon.slice(0, 6)" :key="r.id" class="next">
            <span class="when mono">{{ whenText(r.remindTime) }}</span>
            <button class="content open" type="button" @click="emit('edit', r.itemId)">
              <span class="title">{{ r.title }}</span>
            </button>
            <span class="offset">{{ offsetText(r.offsetMinutes) }}</span>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<style scoped>
.spine {
  padding: var(--s4) var(--s4) var(--s6);
}

.head {
  margin-bottom: var(--s4);
}

.day {
  font-size: var(--t-lg);
  letter-spacing: -0.01em;
}

.meta {
  margin-top: 2px;
  font-size: var(--t-xs);
  color: var(--muted);
}

.allday {
  display: flex;
  flex-wrap: wrap;
  gap: var(--s2);
  margin-bottom: var(--s3);
}

.allday li {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--t-sm);
}

/* 全天日程是多列并排的短条，勾选要跟文字基线对齐，不能沿用时间轴的 5px 缩进 */
.allday .check {
  margin-top: 0;
}

.allday li[data-done='true'] .title {
  color: var(--muted-soft);
  text-decoration: line-through;
}

.allday-tag {
  font-size: var(--t-xs);
  color: var(--muted);
  border: 1px solid var(--rule);
  border-radius: var(--r-sm);
  padding: 0 4px;
}

/* 行内容本身是按钮：点开就能编辑，不必先选中再找「编辑」 */
button.open {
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

/* 竖线画在容器上而不是每个 li 上：li 之间不会被行高撑出断口 */
.axis {
  position: relative;
  margin: var(--s2) 0 var(--s5);
}

.axis::before {
  content: '';
  position: absolute;
  /* 必须等于节点圆心横坐标：时刻列 52 + 圆点 margin-left 2 + 半径 3.5 ≈ 57.5。
     写成 63（第二列右边界）会让线偏在圆点右侧，看起来像两个不同的东西 */
  left: 57px;
  top: 16px;
  bottom: 18px;
  width: 1px;
  background: var(--spine);
}

.slot {
  position: relative;
  display: grid;
  /* 末两列是勾选与删除：勾选常驻（用户要能一眼看到「这条能标记完成」），
     删除仍只在悬停时出现，两者不抢同一格 */
  grid-template-columns: 52px 12px minmax(0, 1fr) 16px 18px;
  align-items: start;
  gap: 0;
  padding: 6px 0;
}

.clock {
  font-size: var(--t-sm);
  color: var(--ink-soft);
  text-align: right;
  padding-right: 10px;
  line-height: 1.5;
}

.dot {
  width: 7px;
  height: 7px;
  margin-top: 7px;
  margin-left: 2px;
  border-radius: 50%;
  background: var(--paper);
  border: 1.5px solid var(--signal);
  position: relative;
  z-index: 1;
}

.content {
  padding-left: var(--s3);
  min-width: 0;
}

.title {
  display: block;
  font-size: var(--t-sm);
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.sub {
  margin-top: 1px;
  font-size: var(--t-xs);
  color: var(--muted);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.upcoming {
  margin-top: var(--s5);
}

.next {
  display: grid;
  grid-template-columns: 74px minmax(0, 1fr) auto;
  align-items: baseline;
  gap: 8px;
  padding: 5px 0;
  border-bottom: 1px solid var(--rule);
}

.next:last-child {
  border-bottom: none;
}

.next .when {
  font-size: var(--t-xs);
  color: var(--muted);
  padding-top: 1px;
}

.next .offset {
  font-size: var(--t-xs);
  color: var(--muted-soft);
}

/* 删除只在悬停/聚焦时出现：常驻的 × 会让每一行都像一个待处理的错误 */
.kill {
  font-size: var(--t-md);
  color: var(--muted-soft);
  line-height: 1;
  padding: 2px;
  opacity: 0;
  transition: opacity var(--dur) var(--ease), color var(--dur) var(--ease);
}

.slot:hover .kill,
.slot:focus-within .kill,
.todo:hover .kill,
.todo:focus-within .kill {
  opacity: 1;
}

.kill:hover {
  color: var(--alert);
}

.sect-head {
  display: flex;
  align-items: baseline;
  gap: var(--s2);
  margin-top: var(--s4);
}

.sec {
  flex: 1;
  display: flex;
  align-items: baseline;
  gap: var(--s2);
  font-size: var(--t-xs);
  font-weight: 500;
  color: var(--muted);
  padding-bottom: var(--s2);
  border-bottom: 1px solid var(--rule);
}

.add-one {
  font-size: var(--t-xs);
  color: var(--signal);
  padding-bottom: var(--s2);
}

.add-one:hover {
  color: var(--ink);
}

/* 逾期归土黄（与日历同一口径），陶土红只留给删除这类不可逆操作 */
.overdue {
  color: var(--warn-strong);
}

.todo {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr) 18px;
  align-items: start;
  gap: 0;
  padding: 5px 0;
}

.check {
  width: 11px;
  height: 11px;
  margin-top: 5px;
  border: 1.5px solid var(--rule-strong);
  border-radius: 50%;
  position: relative;
  flex: none;
  transition: border-color var(--dur) var(--ease), background var(--dur) var(--ease);
}

.check:hover {
  border-color: var(--signal);
}

/* 已完成用日历里同一个绿：勾选、月历短条、明细标题三处同一口径，
   不要让「完成」在同一个插件里出现两种颜色 */
.check[data-on='true'] {
  background: var(--done);
  border-color: var(--done);
}

.check[data-on='true']::after {
  content: '';
  position: absolute;
  left: 3px;
  top: 0px;
  width: 3px;
  height: 6px;
  border: solid var(--on-signal);
  border-width: 0 1.5px 1.5px 0;
  transform: rotate(42deg);
}

/* 做完的日程整条压暗：不再和「还没做」的条目抢注意力，但仍然可读、可点回去改 */
.slot[data-done='true'] .clock,
.slot[data-done='true'] .title {
  color: var(--muted-soft);
}

.slot[data-done='true'] .title {
  text-decoration: line-through;
}

.slot[data-done='true'] .sub {
  opacity: 0.55;
}

.slot[data-done='true'] .dot {
  background: var(--done);
  border-color: var(--done);
}

.todo .content {
  padding-left: 11px;
}

.todo[data-overdue='true'] .sub {
  color: var(--warn-strong);
}

/*
 * 触摸设备没有悬停：上面那套「悬停才露出删除」在这里等于没有删除入口。
 * 改成常驻，并把列宽和点击区一起放大——19px 的 × 在手机上基本点不中。
 * 用 (hover: none) 而不是宽度断点：这是输入方式的问题，不是屏幕宽窄的问题
 * （窄窗口的桌面浏览器仍然有鼠标，不该被改）。
 *
 * 必须写在文件最后：.slot/.todo/.check 的原规则在上面，同特异性下后写的才生效。
 */
@media (hover: none) {
  .slot {
    grid-template-columns: 44px 12px minmax(0, 1fr) 20px 30px;
  }

  /* 竖线的 left 是「时刻列宽 + 圆点左移 + 半径」算出来的死值，上面把时刻列
     从 52 收到 44 之后必须跟着改，否则线会偏在圆点右边 7.5px */
  .axis::before {
    left: calc(44px + 2px + 3.5px);
  }

  .todo {
    grid-template-columns: 18px minmax(0, 1fr) 30px;
  }

  .kill {
    opacity: 1;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    margin: -6px 0 -6px -2px;
  }

  /* 勾选同样只有 11px，一起放大到能点中；勾的形状要跟着挪，
     否则 3×6 的小勾会贴在圆的左上角 */
  .check {
    width: 18px;
    height: 18px;
    margin-top: 1px;
    justify-self: center;
  }

  /* 标题写满时右边界正好顶到勾的左边界，中间零间隙，看起来像被勾压住。
     留 8px 出来，换行位置也跟着提前一格 */
  .content {
    padding-right: var(--s2);
  }

  .check[data-on='true']::after {
    left: 6px;
    top: 3px;
  }
}
</style>
