<script setup lang="ts">
/**
 * 情绪日记：一天一篇，由健康服务每天 22:00 调 agent 内部接口生成，前端只读。
 *
 * 由 HealthPanel 传入 date，只显示这一天的一篇（by-date，没有就是空态）——
 * 这是「某一天视图」的一部分，不做成按日期倒序的日记流。
 * 卡片结构沿用日程插件的「标题 + 正文 + 小字元信息」口径；
 * degraded 的降级产物用一行小字标出，不额外渲染警示色——它只是一篇「没有明显情绪」的兜底日记。
 *
 * 数据到位后 GSAP 淡入，与 RecordList / TaskList 同一套动效口径。
 */
import { onUnmounted, ref, watch } from 'vue'
import { gsap } from 'gsap'
import { diaryByDate } from '../../api/health'
import type { EmotionDiary } from '../../core/types'
import { toast } from '../../core/store'

const props = defineProps<{ date: string; epoch: number }>()

const day = ref<EmotionDiary | null>(null)
const loading = ref(false)
const cardEl = ref<HTMLElement | null>(null)

/** 心情打分的文字档：1-5，没给就空 */
const SCORE_TEXT: Record<number, string> = {
  1: '很低',
  2: '偏低',
  3: '一般',
  4: '不错',
  5: '很好',
}

const scoreText = (d: EmotionDiary) => (d.score ? SCORE_TEXT[d.score] ?? '' : '')

async function load() {
  loading.value = true
  try {
    day.value = await diaryByDate(props.date)
  } catch (error) {
    day.value = null
    toast(error instanceof Error ? error.message : '情绪日记没取到', 'error')
  } finally {
    loading.value = false
  }
}

function reducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

let activeTween: gsap.core.Tween | null = null

function animateCard() {
  if (reducedMotion() || !cardEl.value) return
  activeTween?.kill()
  activeTween = gsap.fromTo(
    cardEl.value,
    { autoAlpha: 0, y: 8 },
    { autoAlpha: 1, y: 0, duration: 0.34, ease: 'power2.out', clearProps: 'opacity,transform,visibility' },
  )
}

watch(() => [props.date, props.epoch], load, { immediate: true })
watch(day, () => queueMicrotask(animateCard))
onUnmounted(() => activeTween?.kill())
</script>

<template>
  <div class="diary">
    <div class="bar">
      <span class="label">这一天的日记</span>
    </div>

    <p v-if="loading" class="empty">正在取…</p>
    <p v-else-if="!day" class="empty">
      这一天还没有情绪日记。每天结束时会自动根据当天的对话写下一篇，无需手动添加。
    </p>

    <article v-else ref="cardEl" class="card">
      <div class="head">
        <span class="date">{{ day.recordDate }}</span>
        <span class="mood">{{ day.mood }}</span>
        <span v-if="scoreText(day)" class="score">{{ scoreText(day) }}</span>
        <span v-if="day.degraded" class="flag" title="当天没有有效对话，这是自动生成的兜底日记">自动兜底</span>
      </div>

      <h3 class="title">{{ day.title }}</h3>
      <p class="content">{{ day.content }}</p>

      <p v-if="day.sourceQuote" class="quote">{{ day.sourceQuote }}</p>

      <div v-if="day.tags.length" class="tags">
        <span v-for="tag in day.tags" :key="tag" class="tag">{{ tag }}</span>
      </div>
    </article>
  </div>
</template>

<style scoped>
.diary {
  padding: var(--s3) var(--s4) var(--s6);
}

.bar {
  display: flex;
  align-items: center;
  gap: var(--s2);
  margin-bottom: var(--s2);
}

.label {
  font-size: var(--t-xs);
  color: var(--muted);
}

.empty {
  padding: var(--s4) 0;
  font-size: var(--t-sm);
  line-height: 1.7;
  color: var(--muted);
  border-top: 1px solid var(--rule);
}

/* 一张纸片：发丝边框 + 实底，圆角只用 --r-lg，和日程里的卡片同一档 */
.card {
  padding: var(--s3);
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper-raised);
}

.head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px;
}

.date {
  font-size: var(--t-xs);
  color: var(--muted);
}

.mood {
  font-size: var(--t-sm);
  font-weight: 500;
  color: var(--signal);
}

.score {
  font-size: var(--t-xs);
  color: var(--ink-soft);
}

.flag {
  padding: 0 5px;
  font-size: 10px;
  line-height: 1.6;
  color: var(--muted-soft);
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
}

.title {
  margin-top: 6px;
  font-size: var(--t-sm);
  font-weight: 500;
  line-height: 1.5;
  color: var(--ink);
}

.content {
  margin-top: 3px;
  font-size: var(--t-xs);
  line-height: 1.7;
  color: var(--ink-soft);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.quote {
  margin-top: var(--s2);
  padding-left: var(--s2);
  font-size: var(--t-xs);
  line-height: 1.6;
  color: var(--muted);
  border-left: 2px solid var(--rule-strong);
  overflow-wrap: anywhere;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: var(--s2);
}

.tag {
  padding: 1px 7px;
  font-size: var(--t-xs);
  color: var(--muted);
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
}
</style>
