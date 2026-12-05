<script setup lang="ts">
/**
 * 确认卡。它是整个界面里唯一「用力」的地方，所以形态是插入对话流的一段，
 * 不是浮在屏幕中央的模态框：用户的视线刚读完上一句，卡片就出现在同一列里。
 *
 * 形态与到点提醒（NoticeLayer）同一族：一整张圆角纸片、四边同一条发丝线、
 * 浮层投影，级别由顶栏那颗小圆点承担。不用左侧 3px 竖条——那会把卡片切成
 * 「提示框 + 内容」两块，像十几年前的 alert，也压掉标题的分量。
 *
 * 后端给的是一段纯文本（动作 + 一行 JSON 参数），这里把它拆回结构：
 * 动作做标题，参数做字段表。拆不出来就原样显示，保证任何工具的确认卡都能用。
 * 字段一律翻成人话：技术键名（item_ids 之类）不上屏，编号列表折成「N 条：…」。
 *
 * 光有参数还不够：写工具的入参常常只有一个 id，卡片就成了「条目 143」。
 * 所以后端会按 id 只读回查一次，把「要动的是哪一条」放进 `details`——
 * 那几行排在参数前面，参数里只剩 id 的行随之隐藏（id 已经被翻成标题了）。
 */
import { computed, ref, watch } from 'vue'
import { respond, state } from '../core/store'

const editMode = ref(false)
const edited = ref('')
const busy = ref(false)

const question = computed(() => state.pending?.question ?? '')
const canEdit = computed(() => state.pending?.options?.includes('edit') ?? false)

interface Fact {
  key: string
  label: string
  value: string
  mono?: boolean
  tag?: boolean
}

const FIELD_LABELS: Record<string, string> = {
  item_type: '类型',
  title: '标题',
  content: '内容',
  start_time: '开始时间',
  end_time: '结束时间',
  due_time: '截止时间',
  remind_offsets: '提醒',
  location: '地点',
  repeat_rule: '重复',
  query: '搜索内容',
  collection_name: '知识库',
  memory: '记忆内容',
  item_id: '条目',
  item_ids: '条目',
  task_id: '任务',
  task_ids: '任务',
  ids: '条目',
}

function labelOf(key: string): string {
  return FIELD_LABELS[key] ?? key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

function valueOf(key: string, value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (key === 'item_type') {
    return value === 'schedule' ? '日程' : value === 'todo' ? '待办' : String(value)
  }
  if (key === 'remind_offsets' && Array.isArray(value)) {
    if (!value.length) return '不提醒'
    return value
      .map((offset) => (Number(offset) === 0 ? '到点提醒' : `提前 ${offset} 分钟`))
      .join('、')
  }
  if (typeof value === 'boolean') return value ? '是' : '否'
  // 编号数组：直接 toString 就是 "[140,139,136]" 这种内部结构，读的人根本不知道在删什么。
  // 先给条数，再给编号——用户要确认的是「几条」，编号只是可核对的凭据。
  if (Array.isArray(value)) {
    if (!value.length) return '无'
    const flat = value.map((v) => (typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v)))
    if (/(^|_)ids$/.test(key)) {
      const shown = flat.slice(0, 8).map((id) => `#${id}`).join('、')
      return flat.length > 8 ? `${flat.length} 条：${shown} 等` : `${flat.length} 条：${shown}`
    }
    return flat.join('、')
  }
  if (typeof value === 'object') return JSON.stringify(value)
  // Java 的 "yyyy-MM-dd HH:mm:ss"：秒位对用户没用，去掉后也更好扫读
  const text = String(value)
  return text.replace(/^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}):\d{2}$/, '$1 $2')
}

const parsed = computed(() => {
  const raw = question.value
  const match = raw.match(/^([\s\S]*?)\n参数：(\{[\s\S]*\})\s*$/)
  if (!match) return { action: '', facts: [] as Fact[], rawArgs: '' }

  const action = match[1].trim().replace(/^是否允许执行「(.+)」？$/, '$1')
  try {
    const args = JSON.parse(match[2]) as Record<string, unknown>
    const facts: Fact[] = Object.entries(args).map(([key, value]) => ({
      key,
      label: labelOf(key),
      value: valueOf(key, value),
      mono: /^(start_time|end_time|due_time)$/.test(key),
      tag: key === 'item_type',
    }))
    return { action, facts, rawArgs: '' }
  } catch {
    // 后端按字数截断时 JSON 会断在半路，拆不出字段就保留原文，别把参数吞掉
    return { action, facts: [] as Fact[], rawArgs: match[2] }
  }
})

// 只带 id 的参数不用单独占一行：后端已经把 id 换成「事项/时间/金额」摆上来了，
// 再显示一行「条目 143」只会把真正要读的信息挤下去
const ID_ONLY_KEYS = new Set([
  'id',
  'ids',
  'bill_id',
  'item_id',
  'item_ids',
  'memo_id',
  'pending_id',
  'subscription_id',
  'series_id',
  'task_id',
  'task_ids',
])

/**
 * 卡片上的事实行 = 后端回查的「当前是什么」（details）+ 模型给的其余参数。
 * 回查那几行排在前面：用户先确认「是不是这一条」，再看「要改成什么」。
 */
const facts = computed<Fact[]>(() => {
  const rows: Fact[] = []

  const details = state.pending?.details ?? []
  details.forEach(([label, value], index) => {
    rows.push({ key: `detail-${index}`, label, value: String(value) })
  })

  const hasDetails = details.length > 0
  for (const fact of parsed.value.facts) {
    if (hasDetails && ID_ONLY_KEYS.has(fact.key)) continue
    rows.push(fact)
  }
  return rows
})


// 换了一张新的确认卡就退出编辑态，否则上一张的内容会漏到下一张
watch(
  () => state.pending,
  () => {
    editMode.value = false
    edited.value = ''
  },
)

async function decide(choice: 'approve' | 'reject') {
  if (busy.value) return
  busy.value = true
  try {
    await respond(choice)
  } finally {
    busy.value = false
  }
}

async function submitEdit() {
  if (busy.value || !edited.value.trim()) return
  busy.value = true
  try {
    await respond('approve', edited.value.trim())
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="ask" aria-live="assertive">
    <div class="card">
      <div class="head">
        <span class="dot" aria-hidden="true"></span>
        <span class="kicker">需要你确认</span>
      </div>

      <template v-if="parsed.action">
        <p class="action">{{ parsed.action }}</p>
        <p class="hint">确认后才继续执行</p>
        <dl v-if="facts.length" class="facts">
          <div v-for="fact in facts" :key="fact.key" class="fact">
            <dt>{{ fact.label }}</dt>
            <dd :class="{ mono: fact.mono }">
              <span v-if="fact.tag" class="tag">{{ fact.value }}</span>
              <template v-else>{{ fact.value }}</template>
            </dd>
          </div>
        </dl>
        <pre v-if="parsed.rawArgs" class="raw">{{ parsed.rawArgs }}</pre>
      </template>
      <p v-else class="question">{{ question }}</p>

      <template v-if="editMode">
        <textarea
          v-model="edited"
          class="field edit"
          rows="3"
          placeholder="改成你要它记住的样子"
        ></textarea>
        <div class="actions">
          <button class="btn btn-primary" type="button" :disabled="busy || !edited.trim()" @click="submitEdit">
            {{ busy ? '提交中…' : '按这个存' }}
          </button>
          <button class="btn btn-quiet" type="button" :disabled="busy" @click="editMode = false">
            返回
          </button>
        </div>
      </template>

      <template v-else>
        <div class="actions">
          <button class="btn btn-primary" type="button" :disabled="busy" @click="decide('approve')">
            {{ busy ? '执行中…' : '同意' }}
          </button>
          <button class="btn btn-quiet" type="button" :disabled="busy" @click="decide('reject')">
            不同意
          </button>
          <button v-if="canEdit" class="btn btn-text" type="button" :disabled="busy" @click="editMode = true">
            改一下内容
          </button>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.ask {
  margin: var(--s4) 0 var(--s5);
  max-width: 40em;
}

.card {
  padding: var(--s4);
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper-raised);
  box-shadow: var(--shadow-pop);
}

.head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: var(--s2);
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--signal);
}

.kicker {
  font-size: var(--t-xs);
  color: var(--muted);
  letter-spacing: 0.04em;
}

.action {
  margin: 0;
  font-size: var(--t-md);
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: -0.01em;
  color: var(--ink);
  overflow-wrap: anywhere;
}

.hint {
  margin: 6px 0 0;
  font-size: var(--t-xs);
  color: var(--muted);
}

.question {
  margin: 0 0 var(--s4);
  font-size: var(--t-md);
  line-height: 1.7;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

/* 参数不画行间横线：分隔线会让纸片看起来像待填的表单格子，
   靠左列标签与行距分段就够了 */
.facts {
  margin: var(--s3) 0 0;
  display: grid;
  gap: 6px;
}

.fact {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr);
  gap: var(--s3);
  font-size: var(--t-sm);
  line-height: 1.6;
}

.fact dt {
  color: var(--muted);
}

.fact dd {
  margin: 0;
  color: var(--ink);
  overflow-wrap: anywhere;
}

.fact dd.mono {
  font-family: var(--font-mono);
  font-size: var(--t-xs);
}

.tag {
  display: inline-block;
  padding: 0 var(--s2);
  border-radius: var(--r-pill);
  background: var(--signal-soft);
  color: var(--signal-deep);
  font-size: var(--t-xs);
  line-height: 20px;
}

.raw {
  margin: 0 0 var(--s4);
  padding: var(--s2) var(--s3);
  border-radius: var(--r-md);
  background: var(--paper-sunken);
  color: var(--ink-soft);
  font-family: var(--font-mono);
  font-size: var(--t-xs);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.edit {
  margin-top: var(--s3);
}

.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--s2);
  margin-top: var(--s4);
}

.btn-text {
  padding: 6px 4px;
}
</style>
