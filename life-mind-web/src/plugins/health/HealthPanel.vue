<script setup lang="ts">
/**
 * 健康插件的面板根：以月历为主体，一个按钮切换「状况日历 / 情绪日历」。
 * - 顶部 tab 只决定模式，不影响选中的日期；两种日历看的是同一天。
 * - 点月历某一天 → 下方详情区显示那天的指标或情绪日记（按当前模式区分）。
 * - 切换模式只换详情卡和月历着色，选中日不动；翻月/选日也不改模式。
 *
 * date 初值取 agent ui 帧的 panelParams.date（没有就是今天），本地操作不回写 store，
 * 免得污染别的插件的面板参数；ui 帧再带新日期则同步过来。
 */
import { computed, onUnmounted, ref, watch } from 'vue'
import { gsap } from 'gsap'
import { state } from '../../core/store'
import { resolvePlugin } from '../../core/plugin-registry'
import { dayText, parseDateTime, toDateString } from '../../core/date'
import HealthCalendar from './HealthCalendar.vue'
import RecordList from './RecordList.vue'
import MoodDiary from './MoodDiary.vue'

const manifest = resolvePlugin('health')!

const date = ref(state.panelParams.date || toDateString(new Date()))
const dayDate = computed(() => parseDateTime(date.value) ?? new Date())
const heading = computed(() => dayText(dayDate.value))

/** 模式只决定显示哪张日历与哪种详情；写回 store 让切走再切回时记住上次看的 */
const active = computed(() => {
  const tab = state.activeTab || manifest.defaultTab
  return tab === 'emotion' || tab === 'diary' ? 'emotion' : 'record'
})

const TABS = [
  { key: 'record', label: '状况日历' },
  { key: 'emotion', label: '情绪日历' },
]

function go(tab: string) {
  if (tab === active.value) return
  state.activeTab = tab
  state.panelEpoch += 1
}

const epoch = computed(() => state.panelEpoch)

/** 详情区增删后 +1，让月历的标记/着色跟着刷新（两者视图同源） */
function refreshCalendar() {
  state.panelEpoch += 1
}

// agent 的 ui 帧带来新日期时跳过去；本地翻页不回写，避免污染别的插件的面板参数
watch(
  () => state.panelParams.date,
  (next) => {
    if (next && next !== date.value) date.value = next
  },
)

/* 切模式/切日期给详情区一个轻淡入；只动 transform/opacity，DOM 挂载仍由子组件 v-if 决定 */
const bodyEl = ref<HTMLElement | null>(null)
let activeTween: gsap.core.Tween | null = null

function reducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

watch([date, active], () => {
  if (reducedMotion() || !bodyEl.value) return
  activeTween?.kill()
  activeTween = gsap.fromTo(
    bodyEl.value,
    { autoAlpha: 0.45, y: 5 },
    { autoAlpha: 1, y: 0, duration: 0.26, ease: 'power2.out', clearProps: 'opacity,transform,visibility' },
  )
})

onUnmounted(() => activeTween?.kill())
</script>

<template>
  <div class="wrap">
    <nav class="sub" aria-label="健康日历模式">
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
    </nav>

    <HealthCalendar :date="date" :mode="active" :epoch="epoch" @select="date = $event" />

    <div ref="bodyEl" class="body">
      <div class="detail-head">
        <h3>{{ heading }}</h3>
        <span>{{ active === 'emotion' ? '情绪日记' : '身体状况' }}</span>
      </div>
      <RecordList
        v-if="active === 'record'"
        :date="date"
        :epoch="epoch"
        @changed="refreshCalendar"
      />
      <MoodDiary v-else :date="date" :epoch="epoch" />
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

.body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.detail-head {
  display: flex;
  align-items: baseline;
  gap: var(--s2);
  margin: 0 var(--s4);
  padding-top: var(--s3);
  border-top: 1px solid var(--rule);
}

.detail-head h3 {
  font-size: var(--t-sm);
  font-weight: 500;
}

.detail-head span {
  font-size: var(--t-xs);
  color: var(--muted);
}
</style>
