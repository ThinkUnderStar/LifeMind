<script setup lang="ts">
/**
 * 分段选择（支出/收入、每周/每月/每季/每年）。
 *
 * 选中态用一块「滑动的底片」表示，切换时用 GSAP 把底片推到目标格子上，
 * 而不是每格各自闪一下边框——这样「从哪一格到哪一格」这件事本身是可读的，
 * 手指/鼠标点下去有连贯的反馈。跟健康月历的「选中镜」是同一套语言。
 *
 * 尺寸全部现算（offsetLeft/offsetWidth），不写死格子宽度：
 * 中文标签 2~3 个字宽窄不一，写死必然错位。
 */
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { gsap } from 'gsap'

const props = defineProps<{
  modelValue: string
  options: ReadonlyArray<{ value: string; label: string }>
  disabled?: boolean
}>()

const emit = defineEmits<{ (e: 'update:modelValue', v: string): void }>()

const wrap = ref<HTMLElement | null>(null)
const thumb = ref<HTMLElement | null>(null)

const REDUCED = typeof window !== 'undefined'
  && window.matchMedia('(prefers-reduced-motion: reduce)').matches

function place(animate: boolean) {
  const box = wrap.value
  const bar = thumb.value
  if (!box || !bar) return
  const on = box.querySelector<HTMLElement>('.bill-seg-btn.on')
  if (!on) return

  const x = on.offsetLeft
  const width = on.offsetWidth
  if (!animate || REDUCED) {
    gsap.set(bar, { x, width })
    return
  }
  gsap.to(bar, { x, width, duration: 0.34, ease: 'power3.out' })
}

function pick(v: string) {
  if (props.disabled || v === props.modelValue) return
  emit('update:modelValue', v)
}

watch(() => props.modelValue, () => nextTick(() => place(true)))

let ro: ResizeObserver | null = null
onMounted(() => {
  // 首次到位不要动画：弹窗刚出现，底片应该已经在正确位置
  nextTick(() => place(false))
  if (typeof ResizeObserver !== 'undefined' && wrap.value) {
    ro = new ResizeObserver(() => place(false))
    ro.observe(wrap.value)
  }
})
onBeforeUnmount(() => {
  ro?.disconnect()
  ro = null
  if (thumb.value) gsap.killTweensOf(thumb.value)
})
</script>

<template>
  <div ref="wrap" class="bill-seg" :data-disabled="disabled ? 'true' : undefined">
    <span ref="thumb" class="bill-seg-thumb" aria-hidden="true"></span>
    <button
      v-for="o in options"
      :key="o.value"
      type="button"
      class="bill-seg-btn"
      :class="{ on: modelValue === o.value }"
      :disabled="disabled"
      :aria-pressed="modelValue === o.value"
      @click="pick(o.value)"
    >{{ o.label }}</button>
  </div>
</template>

<style scoped>
.bill-seg {
  position: relative;
  display: inline-flex;
  justify-self: start;
  padding: 3px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  background: var(--paper-sunken);
}

/* 底片：不用纯色，取墨色的 13% 叠在轨道上，浅色/深色主题都读得出「选中的是这一格」；
   9% 时深色主题下几乎看不见，别往下调 */
.bill-seg-thumb {
  position: absolute;
  top: 3px;
  bottom: 3px;
  left: 0;
  width: 0;
  border-radius: var(--r-pill);
  background: color-mix(in srgb, var(--ink) 13%, transparent);
  box-shadow: 0 1px 2px color-mix(in srgb, #000 12%, transparent);
  pointer-events: none;
}

.bill-seg-btn {
  position: relative;
  z-index: 1;
  padding: 4px 14px;
  font-family: inherit;
  font-size: var(--t-xs);
  line-height: 1.5;
  white-space: nowrap;
  color: var(--muted);
  background: none;
  border: 0;
  border-radius: var(--r-pill);
  cursor: pointer;
  transition: color var(--dur) var(--ease);
}

.bill-seg-btn.on { color: var(--ink); }
.bill-seg-btn:hover:not(.on) { color: var(--ink-soft); }
.bill-seg-btn:focus-visible { outline: 2px solid var(--signal-line); outline-offset: 1px; }

.bill-seg[data-disabled='true'] { opacity: 0.5; }
.bill-seg[data-disabled='true'] .bill-seg-btn { cursor: not-allowed; }
</style>
