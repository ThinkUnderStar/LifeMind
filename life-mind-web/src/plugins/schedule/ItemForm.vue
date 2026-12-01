<script setup lang="ts">
/**
 * 事项表单。日程与待办是两类东西，入口决定默认类型，顶部也可以自己改：
 * - 日程：必须挂日期，占一段时间，到点弹窗提醒；过了日子没勾会显示逾期。
 * - 待办：一份清单，时间可空（「有空再做」），设了截止时间就只提醒逾期，不到点弹窗。
 *
 * 编辑时沿用记录原本的类型：后端 update 不接受改类型，只会按原类型解释传上来的时间字段。
 * 所以编辑旧待办要把时间写到 dueTime，日程写到 startTime/endTime，不能统一塞 startTime。
 */
import { computed, onMounted, ref } from 'vue'
import DateBox from '../../components/DateBox.vue'
import { cancelItem, completeItem, createItem, deleteItem, getItem, updateItem } from '../../api/schedule'
import type { ItemCreatePayload } from '../../api/schedule'
import type { Item } from '../../core/types'
import { parseDateTime, toDateString } from '../../core/date'
import { toast } from '../../core/store'

const props = defineProps<{
  itemId: number | null
  /** 新建时预填的日期：点日历某天「在这天新建」会带过来 */
  defaultDate?: string
  /** 新建时默认类型：从「待办」页进来的就是 todo，其余是 schedule */
  preferKind?: 'schedule' | 'todo'
}>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'saved'): void }>()

const editing = computed(() => props.itemId !== null)
const kind = ref<'schedule' | 'todo'>(props.preferKind ?? 'schedule')

const title = ref('')
const location = ref('')
const note = ref('')
/** 空串 = 不定时间。日程不允许空（必须挂日期），待办空串就是「有空再做」 */
const date = ref(props.defaultDate || '')
/** 空串 = 全天/当天结束前，日程表示全天，待办表示「当天结束前」 */
const clock = ref(props.defaultDate ? '09:00' : '')
const end = ref('')
/** 日程默认勾「到点」——到点弹通知；待办不弹到点，永远空数组 */
const offsets = ref<number[]>([0])

const isSchedule = computed(() => kind.value === 'schedule')
const hasTime = computed(() => !!date.value.trim())
const allDay = computed(() => hasTime.value && !clock.value)
/** 只有日程能设到点提醒；待办的逾期提醒由后端扫描，不在这张表里配 */
const canRemind = computed(() => isSchedule.value && hasTime.value)

const loading = ref(false)
const saving = ref(false)
const status = ref(0)
const originalStatus = ref(0)
/** 取消是单向的（后端幂等但不可逆），所以做成两段：点一次只把按钮换成「确认取消」 */
const arming = ref<'' | 'cancel' | 'delete'>('')

const OFFSETS = [
  { value: 0, label: '到点' },
  { value: 5, label: '5 分钟前' },
  { value: 15, label: '15 分钟前' },
  { value: 30, label: '30 分钟前' },
  { value: 60, label: '1 小时前' },
]

function clockOf(value: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(value.getHours())}:${pad(value.getMinutes())}`
}

function fill(item: Item) {
  kind.value = item.itemType
  title.value = item.title
  location.value = item.location ?? ''
  note.value = item.content ?? ''
  status.value = item.status
  originalStatus.value = item.status
  offsets.value = item.remindOffsets ?? []

  const at = parseDateTime(item.itemType === 'schedule' ? item.startTime : item.dueTime)
  if (at) {
    date.value = toDateString(at)
    // 全天日程的 startTime 存在当天 00:00，界面要还原成「全天」而不是 00:00
    clock.value = item.itemType === 'schedule' && item.allDay === 1 ? '' : clockOf(at)
  } else {
    date.value = ''
    clock.value = ''
  }

  const finish = parseDateTime(item.endTime)
  end.value = finish ? clockOf(finish) : ''
}

onMounted(async () => {
  if (props.itemId === null) return
  loading.value = true
  try {
    fill(await getItem(props.itemId))
  } catch (error) {
    toast(error instanceof Error ? error.message : '这条事项没取到', 'error')
    emit('close')
  } finally {
    loading.value = false
  }
})

/** 切换类型时把提醒口径归位：日程默认到点，待办清空（不弹到点） */
function pickKind(next: 'schedule' | 'todo') {
  if (kind.value === next) return
  kind.value = next
  end.value = ''
  offsets.value = next === 'schedule' ? [0] : []
  if (next === 'schedule' && !date.value) {
    date.value = props.defaultDate || toDateString(new Date())
    clock.value = '09:00'
  }
}

function toggleOffset(value: number) {
  const set = new Set(offsets.value)
  if (set.has(value)) set.delete(value)
  else set.add(value)
  offsets.value = [...set].sort((a, b) => a - b)
}

/** 从「不定时间」切到有时间：给个今天 09:00 的起点，让用户直接改 */
function pickTime() {
  date.value = props.defaultDate || toDateString(new Date())
  clock.value = '09:00'
}

function toggleAllDay() {
  clock.value = clock.value ? '' : '09:00'
  if (!clock.value) end.value = ''
}

/**
 * 加结束默认给一小时。
 * 不能直接抄开始时刻——后端要求结束必须晚于开始，抄过去等于一保存就报错。
 * 23 点之后没有「一小时后」，退到 23:59。
 */
function addEnd() {
  const [hour, minute] = (clock.value || '09:00').split(':').map(Number)
  end.value = hour >= 23 ? '23:59' : `${String(hour + 1).padStart(2, '0')}:${String(minute || 0).padStart(2, '0')}`
}

function dropTime() {
  date.value = ''
  clock.value = ''
  end.value = ''
}

async function save() {
  const name = title.value.trim()
  if (!name) return toast('先写个标题', 'error')
  if (isSchedule.value && !hasTime.value) return toast('日程要选一天，待办才可以不设时间', 'error')

  const payload: ItemCreatePayload = {
    itemType: kind.value,
    title: name,
    content: note.value.trim() || undefined,
    allDay: allDay.value ? 1 : 0,
    // 待办永远不带 remindOffsets：它不弹到点通知，逾期提醒由后端扫描截止时刻
    remindOffsets: canRemind.value ? offsets.value : [],
  }

  /** 需要显式写成 null 的字段：updateById 跳过 null，不清就会留着上一次的值 */
  const clears: string[] = []
  const place = location.value.trim()

  if (isSchedule.value) {
    payload.startTime = `${date.value} ${clock.value || '00:00'}:00`
    if (clock.value && end.value) payload.endTime = `${date.value} ${end.value}:00`
    else clears.push('endTime')
    if (place) payload.location = place
    else clears.push('location')
  } else {
    // 待办只填日期不填时刻，按「当天结束前」算
    if (hasTime.value) payload.dueTime = `${date.value} ${clock.value || '23:59'}:00`
    else clears.push('dueTime')
    // 待办没有地点；从日程改过来时要把旧值清掉
    clears.push('location', 'startTime', 'endTime')
  }

  saving.value = true
  try {
    if (props.itemId === null) {
      await createItem(payload)
    } else {
      await updateItem({ ...payload, id: props.itemId, clearFields: clears })
      // 状态不在 update 的入参里：后端用 /item/complete 单独改，并且会连带取消未发送的提醒。
      if (status.value !== originalStatus.value) {
        await completeItem(props.itemId, status.value === 1)
        originalStatus.value = status.value
      }
    }
    toast(editing.value ? '已更新' : '已记下')
    emit('saved')
  } catch (error) {
    toast(error instanceof Error ? error.message : '没存上', 'error')
  } finally {
    saving.value = false
  }
}

async function kill() {
  if (props.itemId === null) return
  if (!arming.value) {
    arming.value = kind.value === 'schedule' ? 'cancel' : 'delete'
    return
  }
  saving.value = true
  try {
    if (kind.value === 'schedule') await cancelItem(props.itemId)
    else await deleteItem(props.itemId)
    toast(kind.value === 'schedule' ? '已取消' : '已删除')
    emit('saved')
  } catch (error) {
    toast(error instanceof Error ? error.message : '没改成', 'error')
    arming.value = ''
  } finally {
    saving.value = false
  }
}

const killLabel = computed(() => {
  if (!arming.value) return kind.value === 'schedule' ? '取消这条' : '删除'
  return arming.value === 'cancel' ? '确认取消？不可恢复' : '确认删除？'
})
</script>

<template>
  <div class="form">
    <header class="head">
      <h2>{{ editing ? '编辑' : '新建' }}{{ kind === 'schedule' ? '日程' : '待办' }}</h2>
      <button class="shut" type="button" title="关闭" aria-label="关闭" @click="emit('close')">×</button>
    </header>

    <p v-if="loading" class="hint">正在取这一条…</p>

    <template v-else>
      <!-- 类型只在新建时可选：编辑改类型会被后端按原类型解释，写脏数据 -->
      <div v-if="!editing" class="row">
        <span class="lab">类型</span>
        <div class="chips">
          <button class="chip" type="button" :aria-pressed="kind === 'schedule'" @click="pickKind('schedule')">
            日程
          </button>
          <button class="chip" type="button" :aria-pressed="kind === 'todo'" @click="pickKind('todo')">
            待办
          </button>
        </div>
      </div>

      <label class="row">
        <span class="lab">标题</span>
        <input v-model="title" class="field" type="text" maxlength="100" :placeholder="kind === 'schedule' ? '要做什么' : '要做的事'" />
      </label>

      <!-- 状态放在标题下面而不是塞进页脚：它是「这条事办没办完」，属于内容本身 -->
      <div v-if="editing && status !== 2" class="row">
        <span class="lab">状态</span>
        <div class="chips">
          <button class="chip" type="button" :aria-pressed="status === 0" @click="status = 0">未完成</button>
          <button class="chip" type="button" :aria-pressed="status === 1" @click="status = 1">已完成</button>
        </div>
      </div>

      <p class="group">时间</p>

      <!--
        日程：日期必填，时刻可空（全天），可加结束。
        待办：时间可空；设了就是截止时间，过了会提醒逾期。

        控件统一包在 .fields 里：面板能拖到 315px，那时这一行必须换行，
        换了行也得从标签右边接上，不能掉回容器左边缘
      -->
      <div class="row top">
        <span class="lab">{{ kind === 'schedule' ? '日期' : '截止' }}</span>
        <div class="fields">
          <template v-if="hasTime">
            <DateBox v-model="date" class="datebox date" label="日期" />
            <DateBox v-if="clock" v-model="clock" class="datebox clock" type="time" label="时刻" />
            <span v-else class="muted">全天</span>
            <div class="chips">
              <button class="chip" type="button" @click="toggleAllDay">
                {{ clock ? (kind === 'schedule' ? '全天' : '只到当天') : '定时刻' }}
              </button>
              <button
                v-if="kind === 'todo' || !editing"
                class="chip"
                type="button"
                :title="kind === 'schedule' ? '日程必须挂日期，不能清' : '清掉截止，变成「有空再做」'"
                @click="dropTime"
              >
                不定
              </button>
            </div>
          </template>
          <template v-else>
            <span class="muted">{{ kind === 'schedule' ? '选一天' : '不定时间' }}</span>
            <div class="chips">
              <button class="chip" type="button" @click="pickTime">
                {{ kind === 'schedule' ? '选日期' : '加个截止' }}
              </button>
            </div>
          </template>
        </div>
      </div>

      <!-- 结束时刻只有日程有意义：待办只有一个截止点，不占时间段 -->
      <div v-if="kind === 'schedule' && hasTime && clock" class="row">
        <span class="lab">结束</span>
        <div class="fields">
          <DateBox v-if="end" v-model="end" class="datebox clock" type="time" label="结束时刻" />
          <span v-else class="muted">不占时间段</span>
          <div class="chips">
            <button v-if="end" class="chip" type="button" @click="end = ''">清除</button>
            <button v-else class="chip" type="button" @click="addEnd">加结束</button>
          </div>
        </div>
      </div>

      <p class="group">详情</p>

      <label v-if="kind === 'schedule'" class="row">
        <span class="lab">地点</span>
        <input v-model="location" class="field" type="text" maxlength="100" placeholder="可空" />
      </label>

      <label class="row top">
        <span class="lab">备注</span>
        <textarea v-model="note" class="field area" rows="2" maxlength="500" placeholder="可空"></textarea>
      </label>

      <div class="row top">
        <span class="lab">提醒</span>
        <div v-if="canRemind" class="chips">
          <button
            v-for="item in OFFSETS"
            :key="item.value"
            class="chip"
            type="button"
            :aria-pressed="offsets.includes(item.value)"
            @click="toggleOffset(item.value)"
          >
            {{ item.label }}
          </button>
        </div>
        <span v-else class="noremind">
          {{ kind === 'todo'
            ? (hasTime ? '待办不弹到点通知；过了截止时间还没做完会提醒。' : '设了截止时间，逾期才会提醒。')
            : '选一天就能设到点提醒，到点会弹通知。' }}
        </span>
      </div>

      <footer class="foot">
        <button
          v-if="editing && status !== 2"
          class="act danger"
          type="button"
          :disabled="saving"
          @click="kill"
        >
          {{ killLabel }}
        </button>
        <span class="pad"></span>
        <button class="act" type="button" @click="emit('close')">取消</button>
        <button class="act primary" type="button" :disabled="saving" @click="save">
          {{ saving ? '保存中…' : '保存' }}
        </button>
      </footer>
    </template>
  </div>
</template>

<style scoped>
.form {
  display: flex;
  flex-direction: column;
  gap: 0;
  height: 100%;
  overflow-y: auto;
  padding: var(--s4) var(--s4) var(--s5);
}

.head {
  display: flex;
  align-items: center;
  gap: var(--s2);
  margin-bottom: var(--s2);
}

.head h2 {
  flex: 1;
  font-size: var(--t-md);
  font-weight: 500;
}

.shut {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  font-size: var(--t-md);
  line-height: 1;
  color: var(--muted-soft);
}

.shut:hover {
  color: var(--ink);
}

.hint {
  font-size: var(--t-sm);
  color: var(--muted);
  padding: var(--s4) 0;
}

.row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  padding: 3px 0;
  font-size: var(--t-sm);
}

.row.top {
  align-items: flex-start;
}

/* 标签列定宽 52px。原来是 42px，标签和控件只隔 8px，挤在一起分不开 */
.lab {
  flex: 0 0 52px;
  color: var(--muted);
  line-height: 1.5;
}

.row.top .lab {
  padding-top: 7px;
}

/* 控件组：面板收到 315px 时这一行要换行，换了也得从标签右边接上，
   不能掉回容器左边缘变成一排没有标签的控件 */
.fields {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  flex: 1;
  min-width: 0;
}

.field {
  flex: 1 1 auto;
  min-width: 0;
  padding: 7px 10px;
  border: 1px solid var(--rule);
  border-radius: var(--r-md);
  font-size: var(--t-sm);
  color: var(--ink);
  background: var(--paper-raised);
}

/*
 * 日期框和时间框要能在 315px 面板里并排：
 * 可用宽度只有 ~223px（315 - 两侧留白 - 52px 标签 - 间距），
 * 所以两者都允许收缩（basis 110 / 100），日期框到 200px 就够宽了，
 * 再宽只是空白。跨年时显示「2026年12月1日」，超出就省略号。
 */
.datebox.date {
  flex: 1 1 110px;
  max-width: 200px;
}

.datebox.clock {
  flex: 1 1 100px;
  max-width: 120px;
}

.area {
  resize: vertical;
  min-height: 52px;
  line-height: 1.6;
}

.muted {
  font-size: var(--t-xs);
  color: var(--muted);
}

.noremind {
  flex: 1;
  font-size: var(--t-xs);
  line-height: 1.6;
  color: var(--muted-soft);
}

.pad {
  flex: 1;
}

/* 分组标题：靠上留白分段，不再逐行画横线 */
.group {
  padding: var(--s5) 0 2px;
  font-size: var(--t-xs);
  color: var(--muted);
}

.chips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 2px 0;
  min-width: 0;
}

.chip {
  padding: 5px 10px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  font-size: var(--t-xs);
  color: var(--muted);
  background: var(--paper);
  white-space: nowrap;
}

.chip:hover {
  color: var(--ink);
  border-color: var(--rule-strong);
}

.chip[aria-pressed='true'] {
  color: var(--signal);
  border-color: var(--signal-line);
  background: var(--signal-soft);
}

.foot {
  display: flex;
  align-items: center;
  gap: var(--s2);
  margin-top: var(--s5);
  padding-top: var(--s3);
}

/* 底部动作改成胶囊按钮：原来是零内边距的纯文字，几个词挨在一起分不开 */
.act {
  padding: 7px 16px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  font-size: var(--t-sm);
  color: var(--ink-soft);
  transition: color var(--dur) var(--ease), border-color var(--dur) var(--ease);
}

.act:hover {
  color: var(--ink);
  border-color: var(--rule-strong);
}

.act.primary {
  color: var(--signal-deep);
  background: var(--signal-soft);
  border-color: transparent;
  font-weight: 500;
}

.act.primary:hover {
  background: color-mix(in srgb, var(--signal) 14%, transparent);
}

.act.danger {
  color: var(--muted-soft);
  border-color: transparent;
}

.act.danger:hover {
  color: var(--alert);
}

.act:disabled {
  opacity: 0.5;
}
</style>
