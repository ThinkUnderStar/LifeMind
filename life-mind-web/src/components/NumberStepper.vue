<script setup lang="ts">
/**
 * 数字步进器。替掉浏览器原生的上下箭头（spinner）。
 *
 * 原生 spinner 是系统控件：深色主题下是一块白底 + 黑三角，尺寸和配色都不受
 * 页面控制，和全站的发丝描边不是一套语言。这里自己画：
 * 一个描边盒子，左边输入，右边一条 20px 竖列放上下两个细尖角，
 * 中间用发丝线分隔。颜色全走 token，深浅主题自动适配。
 *
 * 按住不放会加速——先走一步，400ms 后每 80ms 走一步，
 * 调「未来 90 天」这种跨度不用连点 60 次。指针抬起、移出、取消都会停表。
 *
 * 值允许为空（日程的「时长」「次数」都可以不填），空值 emit null，
 * 由调用方自己决定空值语义（跳过这个参数 / 用默认值）。
 */
import { computed, onUnmounted } from 'vue'
import ChevronIcon from './ChevronIcon.vue'

const props = withDefaults(
  defineProps<{
    min?: number
    max?: number
    step?: number
    /** 整体宽度，默认 68px；窄一点的地方传 60px */
    width?: string
    placeholder?: string
  }>(),
  { step: 1, width: '68px', placeholder: '' },
)

const model = defineModel<number | null>({ default: null })

const canUp = computed(
  () => props.max === undefined || (model.value ?? props.min ?? 0) < props.max,
)
/** 空值时没有「减」的对象，下键直接禁用，别让它先跳成 max 再往下减 */
const canDown = computed(
  () => model.value != null && (props.min === undefined || model.value > props.min),
)

function clamp(n: number): number {
  let v = n
  if (props.min !== undefined && v < props.min) v = props.min
  if (props.max !== undefined && v > props.max) v = props.max
  return v
}

function stepBy(dir: 1 | -1) {
  const cur = model.value
  if (typeof cur !== 'number' || !Number.isFinite(cur)) {
    // 空值时按任一方向都从下限起步（没设下限就从 0 起），不做 max 兜底
    model.value = props.min ?? 0
    return
  }
  model.value = clamp(cur + dir * props.step)
}

/** 输入过程中不 clamp，否则打「1」想打「15」会被立刻按成 1 或 90；失焦再收口 */
function onInput(e: Event) {
  const raw = (e.target as HTMLInputElement).value.trim()
  if (raw === '') {
    model.value = null
    return
  }
  const n = Number(raw)
  model.value = Number.isFinite(n) ? n : null
}

function onBlur() {
  if (typeof model.value === 'number') model.value = clamp(model.value)
}

/* ---------------- 按住连续步进 ---------------- */
let delay: number | undefined
let ticker: number | undefined

function stopRepeat() {
  if (delay !== undefined) window.clearTimeout(delay)
  if (ticker !== undefined) window.clearInterval(ticker)
  delay = undefined
  ticker = undefined
}

function startRepeat(dir: 1 | -1) {
  stepBy(dir)
  delay = window.setTimeout(() => {
    ticker = window.setInterval(() => stepBy(dir), 80)
  }, 400)
}

onUnmounted(stopRepeat)
</script>

<template>
  <span class="stepper" :style="{ width }">
    <input
      :value="model ?? ''"
      type="number"
      inputmode="numeric"
      :min="min"
      :max="max"
      :step="step"
      :placeholder="placeholder"
      @input="onInput"
      @blur="onBlur"
      @keydown.up.prevent="stepBy(1)"
      @keydown.down.prevent="stepBy(-1)"
    />
    <span class="col">
      <button
        type="button"
        class="up"
        tabindex="-1"
        :disabled="!canUp"
        aria-label="加一"
        @pointerdown.prevent="startRepeat(1)"
        @pointerup="stopRepeat"
        @pointerleave="stopRepeat"
        @pointercancel="stopRepeat"
      >
        <ChevronIcon dir="up" :size="11" />
      </button>
      <button
        type="button"
        class="down"
        tabindex="-1"
        :disabled="!canDown"
        aria-label="减一"
        @pointerdown.prevent="startRepeat(-1)"
        @pointerup="stopRepeat"
        @pointerleave="stopRepeat"
        @pointercancel="stopRepeat"
      >
        <ChevronIcon dir="down" :size="11" />
      </button>
    </span>
  </span>
</template>

<style scoped>
.stepper {
  display: inline-flex;
  align-items: stretch;
  height: 30px;
  flex: none;
  border: 1px solid var(--rule);
  border-radius: var(--r-sm);
  background: var(--paper-sunken);
  overflow: hidden;
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease),
    background var(--dur) var(--ease);
}

.stepper:hover { border-color: var(--rule-strong); }

.stepper:focus-within {
  background: var(--paper-raised);
  border-color: var(--signal);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--signal) 14%, transparent);
}

.stepper input {
  width: 100%;
  min-width: 0;
  padding: 0 4px;
  border: 0;
  background: transparent;
  color: var(--ink);
  font-family: inherit;
  font-size: var(--t-sm);
  line-height: 1;
  text-align: center;
  font-variant-numeric: tabular-nums;
  appearance: textfield;
  -moz-appearance: textfield;
}

.stepper input:focus { outline: none; }
.stepper input::placeholder { color: var(--muted-soft); }

.stepper input::-webkit-outer-spin-button,
.stepper input::-webkit-inner-spin-button {
  -webkit-appearance: none;
  margin: 0;
}

.col {
  display: flex;
  flex-direction: column;
  flex: none;
  width: 20px;
  border-left: 1px solid var(--rule);
}

.col button {
  flex: 1;
  display: grid;
  place-items: center;
  color: var(--muted);
  background: transparent;
  border: 0;
  padding: 0;
  cursor: pointer;
  transition: background var(--dur) var(--ease), color var(--dur) var(--ease);
}

.col button + button { border-top: 1px solid var(--rule); }

.col button:hover:not(:disabled) {
  background: color-mix(in srgb, var(--ink) 9%, transparent);
  color: var(--ink);
}

.col button:active:not(:disabled) {
  background: color-mix(in srgb, var(--signal) 18%, transparent);
  color: var(--signal);
}

.col button:disabled {
  opacity: 0.3;
  cursor: default;
}
</style>
