<script setup lang="ts">
/**
 * 日程插件的面板根。六个分段：
 * 今天（上面日程、下面待办）、日程（月历，只显示日程）、待办（清单，不分日期）、
 * 统计（待办完成情况）、重复（规则而不是某一次）、备忘。
 *
 * 日程和待办是两类东西，不是同一个列表的两种排序：
 * 日程挂在日期上、会逾期、到点弹通知；待办是一份清单，只有设了截止才提醒逾期。
 *
 * 收到 ui 帧时 store 会改 activeTab 并递增 panelEpoch，这里 watch 到就交给子组件重新取数；
 * params.date 用于「看看 11 月 25 日」这种定位，没有就是今天。
 */
import { computed, ref, watch } from 'vue'
import { state } from '../../core/store'
import { resolvePlugin } from '../../core/plugin-registry'
import { toDateString } from '../../core/date'
import DaySpine from './DaySpine.vue'
import CalendarGrid from './CalendarGrid.vue'
import TodoTable from './TodoTable.vue'
import StatsChart from './StatsChart.vue'
import SeriesList from './SeriesList.vue'
import MemoList from './MemoList.vue'
import ItemForm from './ItemForm.vue'

const manifest = resolvePlugin('schedule')!

const date = computed(() => state.panelParams.date || toDateString(new Date()))

// agent 的旧 ui 帧可能还发 view=list；「全部」已并入日程，归一到日历而不是落进备忘
const active = computed(() => {
  const tab = state.activeTab || manifest.defaultTab
  return tab === 'list' ? 'calendar' : tab
})

/**
 * 表单开在面板内，不新开工作区页：新建/编辑是「在日程里做一件事」，
 * 另开一页会让标签栏变成一堆「新建日程」，关页时还会连未保存的输入一起丢掉。
 *
 * undefined = 没开；null = 新建；数字 = 编辑这一条。
 */
const editing = ref<number | null | undefined>(undefined)
/**
 * 新建表单预填的日期。点日历里某天再「在这天新建」要带上那一天；
 * 从页签直接点「新建」则是空串——表单会落在「不定时间」，就是「有空再做」。
 */
const formDate = ref('')
/** 新建默认类型：待办页进来就是 todo，日历「在这天新建」是 schedule */
const formKind = ref<'schedule' | 'todo'>('schedule')

function add(day?: string, kind?: 'schedule' | 'todo') {
  formDate.value = day || ''
  formKind.value = kind ?? (active.value === 'todos' ? 'todo' : 'schedule')
  editing.value = null
}

function edit(id: number) {
  editing.value = id
}

function done() {
  editing.value = undefined
  // 保存/取消后让当前分段重新取数：改完还显示旧标题是最容易漏的一处
  state.panelEpoch += 1
}

function go(tab: string) {
  state.activeTab = tab
  editing.value = undefined
  // 手动切换也算一次「面板变化」，让子组件按需重取，避免看到上次的旧数据
  state.panelEpoch += 1
}

// 面板参数由 agent 的 ui 帧写入，切走再切回来时不必重复累加 epoch，
// 但日期变了必须触发重取，否则用户会看到「说的是 25 号，显示的是今天」
watch(date, () => {
  state.panelEpoch += 1
})

const TABS = [
  { key: 'day', label: '今天' },
  { key: 'calendar', label: '日程' },
  { key: 'todos', label: '待办' },
  { key: 'stats', label: '统计' },
  { key: 'series', label: '重复' },
  { key: 'memo', label: '备忘' },
]

// 子组件用的刷新信号：父层 epoch，隐藏的 tab 不渲染就不取数
const epoch = computed(() => state.panelEpoch)
</script>

<template>
  <div class="wrap">
    <nav class="sub" aria-label="日程视图">
      <button
        v-for="tab in TABS"
        :key="tab.key"
        type="button"
        :aria-current="active === tab.key"
        @click="go(tab.key)"
      >
        {{ tab.label }}
      </button>
      <span class="pad"></span>
      <!-- 统计页也能新建：停在图表上想补一条待办，不该先切走页签 -->
      <button v-if="active !== 'series' && active !== 'memo'" class="add" type="button" @click="add()">
        新建
      </button>
    </nav>

    <div class="body">
      <ItemForm
        v-if="editing !== undefined"
        :item-id="editing"
        :default-date="formDate"
        :prefer-kind="formKind"
        @close="editing = undefined"
        @saved="done"
      />
      <DaySpine
        v-else-if="active === 'day'"
        :date="date"
        :epoch="epoch"
        @edit="edit"
        @create="add(undefined, $event)"
      />
      <CalendarGrid
        v-else-if="active === 'calendar'"
        :date="date"
        :epoch="epoch"
        @edit="edit"
        @create="add"
      />
      <TodoTable
        v-else-if="active === 'todos'"
        :epoch="epoch"
        @edit="edit"
        @create="add(undefined, 'todo')"
      />
      <StatsChart v-else-if="active === 'stats'" :epoch="epoch" @create="add(undefined, 'todo')" />
      <SeriesList v-else-if="active === 'series'" :epoch="epoch" />
      <MemoList v-else :epoch="epoch" />
    </div>
  </div>
</template>

<style scoped>
.wrap {
  display: flex;
  flex-direction: column;
  min-height: 0;
  flex: 1;
}

.sub {
  display: flex;
  gap: var(--s4);
  padding: 0 var(--s4);
  border-bottom: 1px solid var(--rule);
}

.sub button {
  padding: 9px 0;
  font-size: var(--t-xs);
  color: var(--muted);
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
}

.sub button[aria-current='true'] {
  color: var(--ink);
  border-bottom-color: var(--signal);
}

.pad {
  flex: 1;
}

/* 「新建」不抢视线：分段里已经有内容时它只是一个小动作，做成信号色的字 */
.add {
  align-self: center;
  padding: 2px 0;
  font-size: var(--t-xs);
  color: var(--signal);
  border: none;
  margin: 0;
}

.add:hover {
  color: var(--ink);
}

.body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
</style>
