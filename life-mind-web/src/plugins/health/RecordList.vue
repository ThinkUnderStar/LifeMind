<script setup lang="ts">
/**
 * 身体状况：一天里的指标，一行一条，和备忘列表同一个骨架（左边内容、右边删除、hover 才显形）。
 *
 * 由 HealthPanel 传入 date，只查这一天的记录；切日期就重取，不做「最近一个月的流水」。
 * 主要来源是 agent 在聊天里静默记下的（source=agent），手填只是补充——
 * 所以「手填」放在一行折叠表单里，默认落在选中那一天。
 *
 * 加载完成后用 GSAP 让行逐条淡入（stagger），对齐 TaskList 的入场口径与减少动效策略。
 */
import { computed, onUnmounted, ref, watch } from 'vue'
import { gsap } from 'gsap'
import { createRecord, deleteRecord, pageRecords } from '../../api/health'
import type { HealthRecord } from '../../core/types'
import { toast } from '../../core/store'

const props = defineProps<{ date: string; epoch: number }>()
/** 增删成功后通知面板 +1 epoch，让月历上的「有数据」标记跟着刷新 */
const emit = defineEmits<{ (e: 'changed'): void }>()

const rows = ref<HealthRecord[]>([])
const loading = ref(false)
const showForm = ref(false)
const busy = ref(false)
const listEl = ref<HTMLElement | null>(null)

/** 常用指标预置，metric 是机器名，metricName 是展示名；选「自定义」两项可手输 */
const METRICS = [
  { metric: 'weight', name: '体重', unit: 'kg' },
  { metric: 'blood_pressure', name: '血压', unit: 'mmHg' },
  { metric: 'heart_rate', name: '心率', unit: 'bpm' },
  { metric: 'sleep', name: '睡眠', unit: 'h' },
  { metric: 'blood_sugar', name: '血糖', unit: 'mmol/L' },
  { metric: 'step', name: '步数', unit: '步' },
  // 没有数值的身体不适：腿疼、头痛、拉肚子……value 直接写状况，不要单位。
  // agent 侧同样落 metric=symptom，两边口径一致才能在同一行里混排。
  { metric: 'symptom', name: '状况', unit: '' },
]

const metricKey = ref(METRICS[0].metric)
const customName = ref('')
const customUnit = ref('')
const value = ref('')
const unit = ref(METRICS[0].unit)
const note = ref('')

const isCustom = computed(() => metricKey.value === 'custom')
const metricNameOf = computed(() =>
  isCustom.value ? customName.value.trim() : METRICS.find((m) => m.metric === metricKey.value)?.name ?? '',
)
const unitOf = computed(() => (isCustom.value ? customUnit.value.trim() : unit.value))

function pickMetric(key: string) {
  metricKey.value = key
  if (!isCustom.value) unit.value = METRICS.find((m) => m.metric === key)?.unit ?? ''
}

async function load() {
  loading.value = true
  try {
    // 只取选中当天：起止同一天，后端按 [startDate, endDate] 闭区间过滤
    const page = await pageRecords({ startDate: props.date, endDate: props.date, size: 100 })
    rows.value = page.records
  } catch (error) {
    toast(error instanceof Error ? error.message : '健康记录没取到', 'error')
  } finally {
    loading.value = false
  }
}

function reducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

let activeTween: gsap.core.Tween | null = null

/** 数据到位后逐行淡入；只动 transform/opacity，不动布局 */
function animateRows() {
  if (reducedMotion() || !listEl.value) return
  const items = Array.from(listEl.value.children) as HTMLElement[]
  if (!items.length) return
  activeTween?.kill()
  activeTween = gsap.fromTo(
    items,
    { autoAlpha: 0, y: 8 },
    { autoAlpha: 1, y: 0, duration: 0.32, stagger: 0.05, ease: 'power2.out', clearProps: 'opacity,transform,visibility' },
  )
}

async function add() {
  const val = value.value.trim()
  if (!val || busy.value) return
  if (isCustom.value && !metricNameOf.value) return toast('请填写指标名', 'error')
  busy.value = true
  try {
    await createRecord({
      // 手填落在面板选中的那一天，和这一屏看到的数据一致
      recordDate: props.date,
      metric: isCustom.value ? `custom_${Date.now()}` : metricKey.value,
      metricName: metricNameOf.value,
      value: val,
      unit: unitOf.value || undefined,
      note: note.value.trim() || undefined,
    })
    resetForm()
    showForm.value = false
    await load()
    emit('changed')
    toast('已记下')
  } catch (error) {
    toast(error instanceof Error ? error.message : '没记上', 'error')
  } finally {
    busy.value = false
  }
}

function resetForm() {
  value.value = ''
  note.value = ''
  customName.value = ''
  customUnit.value = ''
  metricKey.value = METRICS[0].metric
  unit.value = METRICS[0].unit
}

async function remove(row: HealthRecord) {
  try {
    await deleteRecord(row.id)
    rows.value = rows.value.filter((r) => r.id !== row.id)
    emit('changed')
    toast('已删除')
  } catch (error) {
    toast(error instanceof Error ? error.message : '没删掉', 'error')
  }
}

function display(row: HealthRecord): string {
  return row.unit ? `${row.value} ${row.unit}` : row.value
}

watch(() => [props.date, props.epoch], load, { immediate: true })
watch(rows, () => queueMicrotask(animateRows))
onUnmounted(() => activeTween?.kill())
</script>

<template>
  <div class="records">
    <div class="bar">
      <span class="label">这一天的记录</span>
      <span class="pad"></span>
      <button class="toggle" type="button" :aria-expanded="showForm" @click="showForm = !showForm">
        {{ showForm ? '收起' : '＋ 记一条' }}
      </button>
    </div>

    <form v-if="showForm" class="form" @submit.prevent="add">
      <div class="grid">
        <label class="cell">
          <span>指标</span>
          <select class="field" :value="metricKey" @change="pickMetric(($event.target as HTMLSelectElement).value)">
            <option v-for="m in METRICS" :key="m.metric" :value="m.metric">{{ m.name }}</option>
            <option value="custom">自定义</option>
          </select>
        </label>
        <label v-if="isCustom" class="cell">
          <span>名称</span>
          <input v-model="customName" class="field" type="text" placeholder="如 体脂率" />
        </label>
        <label class="cell">
          <span>{{ metricKey === 'symptom' ? '状况' : '数值' }}</span>
          <input v-model="value" class="field" type="text" :placeholder="metricKey === 'symptom' ? '如 腿疼' : '如 70'" />
        </label>
        <label v-if="metricKey !== 'symptom'" class="cell">
          <span>单位</span>
          <input v-if="isCustom" v-model="customUnit" class="field" type="text" placeholder="可空" />
          <input v-else :value="unit" class="field" type="text" readonly />
        </label>
        <label class="cell">
          <span>日期</span>
          <input class="field" type="text" :value="props.date" readonly />
        </label>
        <label class="cell wide">
          <span>备注（可空）</span>
          <input v-model="note" class="field" type="text" placeholder="想补充的一句" />
        </label>
      </div>
      <div class="acts">
        <button class="act primary" type="submit" :disabled="busy">{{ busy ? '保存中…' : '保存' }}</button>
        <button class="act" type="button" @click="showForm = false">取消</button>
      </div>
    </form>

    <p v-if="loading && !rows.length" class="empty">正在取…</p>
    <p v-else-if="!rows.length" class="empty">
      这一天还没有健康记录。聊天里提到体重、血压、睡了多久，或者说了哪儿不舒服，都会被记到这一天。
    </p>

    <ul v-else ref="listEl" class="lines">
      <li v-for="row in rows" :key="row.id" class="line">
        <div class="content">
          <div class="head">
            <span class="name">{{ row.metricName || row.metric }}</span>
            <span class="val">{{ display(row) }}</span>
            <span v-if="row.source === 'agent'" class="tag">聊天记录</span>
          </div>
          <div class="meta">
            <span>{{ row.recordDate }}</span>
            <span v-if="row.note">· {{ row.note }}</span>
          </div>
          <p v-if="row.sourceQuote" class="quote">{{ row.sourceQuote }}</p>
        </div>
        <button class="kill" type="button" title="删除" @click="remove(row)">×</button>
      </li>
    </ul>
  </div>
</template>

<style scoped>
/* 与 MemoList 同一套留白、字号、发丝分隔线；只在「指标值」上做一档强调 */
.records {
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

.pad {
  flex: 1;
}

.toggle {
  padding: 2px 0;
  font-size: var(--t-xs);
  color: var(--signal);
  border: none;
}

.toggle:hover {
  color: var(--ink);
}

.form {
  padding: var(--s3);
  margin-bottom: var(--s3);
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper-raised);
}

.grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--s2);
}

.cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.cell.wide {
  grid-column: 1 / -1;
}

.cell > span {
  font-size: var(--t-xs);
  color: var(--muted);
}

.cell .field {
  width: 100%;
  min-width: 0;
}

.acts {
  display: flex;
  gap: var(--s3);
  margin-top: var(--s3);
}

.act {
  padding: 3px 0;
  font-size: var(--t-xs);
  color: var(--muted);
}

.act:hover {
  color: var(--ink);
}

.act.primary {
  color: var(--signal);
}

.act:disabled {
  opacity: 0.5;
}

.empty {
  padding: var(--s4) 0;
  font-size: var(--t-sm);
  line-height: 1.7;
  color: var(--muted);
  border-top: 1px solid var(--rule);
}

.line {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 18px;
  align-items: start;
  gap: var(--s2);
  padding: var(--s2) 0;
  border-bottom: 1px solid var(--rule);
}

.content {
  min-width: 0;
}

.head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px;
}

.name {
  font-size: var(--t-sm);
  color: var(--ink);
}

.val {
  font-size: var(--t-sm);
  font-weight: 500;
  color: var(--signal);
}

.tag {
  padding: 0 5px;
  font-size: 10px;
  line-height: 1.6;
  color: var(--muted);
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
}

.meta {
  display: flex;
  gap: 4px;
  margin-top: 2px;
  font-size: var(--t-xs);
  color: var(--muted);
}

.quote {
  margin-top: 3px;
  font-size: var(--t-xs);
  line-height: 1.6;
  color: var(--muted-soft);
  overflow-wrap: anywhere;
}

.kill {
  font-size: var(--t-md);
  color: var(--muted-soft);
  line-height: 1;
  opacity: 0;
}

.line:hover .kill,
.line:focus-within .kill {
  opacity: 1;
}

.kill:hover {
  color: var(--alert);
}

/* 触摸设备没有悬停：删除入口必须常驻，点击区撑到 30px（见 DaySpine 同一处说明） */
@media (hover: none) {
  .line {
    grid-template-columns: minmax(0, 1fr) 30px;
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
}
</style>
