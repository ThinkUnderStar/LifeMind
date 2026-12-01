<script setup lang="ts">
/**
 * 日期 / 时刻框。
 *
 * 为什么不用裸 <input type="date">：Chromium 的日期控件在聚焦时会选中某一段
 * （年/月/日），并把那一段涂成系统高亮色——在纸面配色里是一整块饱和蓝。
 * 这个高亮画在控件的内部 shadow tree 里，`::-webkit-datetime-edit-*-field:focus`、
 * `::selection`、`accent-color` 全都压不住（已逐个实测）。
 *
 * 所以这里把原生控件的内容整体藏掉（文字色透明 + 编辑区 opacity:0 + 指indicator 透明），
 * 自己画一层文本和图标；点击时用 showPicker() 打开日历。原生 input 仍然完整存在，
 * 所以值、校验、键盘、无障碍都还是浏览器那一套，只是不再显示它自己的排版。
 *
 * 空值不显示 `yyyy/mm/日`，显示「选一天」这类提示——原生占位在中文界面里读起来像报错。
 */
import { computed, ref } from 'vue'
import UiIcon from './UiIcon.vue'

const props = withDefaults(
  defineProps<{
    modelValue: string
    type?: 'date' | 'time'
    /** 空值时的提示文案 */
    placeholder?: string
    label?: string
  }>(),
  { type: 'date', placeholder: '', label: '' },
)

const emit = defineEmits<{ (e: 'update:modelValue', value: string): void }>()

const native = ref<HTMLInputElement | null>(null)

const FALLBACK: Record<'date' | 'time', string> = { date: '选一天', time: '设置时刻' }

const text = computed(() => {
  const value = props.modelValue
  if (!value) return props.placeholder || FALLBACK[props.type]
  if (props.type === 'time') return value

  // 「2026-12-01」→ 今年只写「12月1日」，跨年才带上年份
  const [year, month, day] = value.split('-')
  if (!month || !day) return value
  const sameYear = Number(year) === new Date().getFullYear()
  return sameYear ? `${Number(month)}月${Number(day)}日` : `${year}年${Number(month)}月${Number(day)}日`
})

function onInput(event: Event) {
  emit('update:modelValue', (event.target as HTMLInputElement).value)
}

/**
 * 点整块都能开日历。不靠原生行为：点文字区域原生只聚焦不弹窗，
 * 用户得精准点到右边那个小图标才算点到，太难了。
 * showPicker 要求调用发生在用户手势内——这个 click 就是手势本身。
 */
function open() {
  const el = native.value
  if (!el) return
  try {
    el.showPicker()
  } catch {
    el.focus()
  }
}
</script>

<template>
  <div class="datebox" :data-empty="!modelValue" @click="open">
    <span class="val">{{ text }}</span>
    <UiIcon v-if="type === 'date'" name="calendar" :size="15" class="glyph" />
    <input
      ref="native"
      class="native"
      :type="type"
      :value="modelValue"
      :aria-label="label || placeholder || (type === 'date' ? '日期' : '时刻')"
      @input="onInput"
    />
  </div>
</template>

<style scoped>
.datebox {
  position: relative;
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  min-height: 35px;
  padding: 7px 10px;
  border: 1px solid var(--rule);
  border-radius: var(--r-md);
  background: var(--paper-raised);
  font-size: var(--t-sm);
  color: var(--ink);
  cursor: pointer;
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}

.datebox:hover {
  border-color: var(--rule-strong);
}

/* 原生 input 铺满整块：它才是真正的焦点和点击目标，只是把自己画的东西全藏了 */
.datebox:focus-within {
  border-color: var(--signal);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--signal) 14%, transparent);
}

.val {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}

/* 空值走弱化色，和填了值的框一眼能分开 */
.datebox[data-empty='true'] .val {
  color: var(--muted-soft);
}

.glyph {
  flex: 0 0 auto;
  color: var(--muted);
}

.native {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: transparent;
  caret-color: transparent;
  cursor: pointer;
}

/* 三个一起藏：文字、段分割、日历图标。留下它，聚焦时那块系统蓝就回来了 */
.native::-webkit-datetime-edit {
  opacity: 0;
}

.native::-webkit-calendar-picker-indicator {
  opacity: 0;
}

/* 全局 :focus-visible 会给一圈 2px 实心描边，画在透明控件边界上就是一层白框 */
.native:focus,
.native:focus-visible {
  outline: none;
}
</style>
