<script setup lang="ts">
/**
 * 模块① 账单。
 *
 * 明细 / 统计 / 预演是**同一个模块的三个视图**，不是三个模块——
 * 它们读的都是 bill 表，切视图不换数据源。所以这里的分段用组件内 ref，
 * 不占全局 state.activeTab（那个是模块级的，用来在工作区切页时还原）。
 *
 * 两条业务规则在这里落地：
 * - 金额超 1 天不能改，只能补用途/备注，纠正走红冲（后端也会拒，这里提前置灰）；
 * - 红冲不改历史，原账保留，另生成反向账 + 正确账。
 */
import { nextTick, onMounted, ref, watch } from 'vue'
import { state } from '../../core/store'
import { ApiError } from '../../api/http'
import {
  billStats,
  cashflowPreview,
  createBill,
  pageBills,
  reverseBill,
  updateBill,
} from '../../api/bill'
import type { Bill, BillStats, CashflowPreview, Page } from '../../core/types'
import { currentMonth, dirText, editable, money, monthRange, todayStr } from './shared'
import SegControl from './SegControl.vue'
import NumberStepper from '../../components/NumberStepper.vue'
import { useDialogMotion } from './motion'
import './ops.css'

const VIEWS = [
  { key: 'list', label: '明细' },
  { key: 'stats', label: '统计' },
  { key: 'flow', label: '预演' },
] as const
type ViewKey = (typeof VIEWS)[number]['key']
const view = ref<ViewKey>('list')

const month = ref(currentMonth())

/* ---------------- 明细 ---------------- */
const bills = ref<Bill[]>([])
const billsTotal = ref(0)
const loading = ref(false)
const error = ref('')
const busy = ref(false)

async function loadBills() {
  loading.value = true
  error.value = ''
  const { start, end } = monthRange(month.value)
  try {
    const page: Page<Bill> = await pageBills({ startDate: start, endDate: end, pageSize: 50 })
    bills.value = page.records
    billsTotal.value = page.total
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '账本加载失败'
  } finally {
    loading.value = false
  }
}

/* ---------------- 统计 ---------------- */
const stats = ref<BillStats | null>(null)
const statsLoading = ref(false)
const statsError = ref('')
async function loadStats() {
  statsLoading.value = true
  statsError.value = ''
  const { start, end } = monthRange(month.value)
  try {
    stats.value = await billStats(start, end)
  } catch (e) {
    statsError.value = e instanceof ApiError ? e.message : '统计加载失败'
  } finally {
    statsLoading.value = false
  }
}

/* ---------------- 预演 ---------------- */
const flow = ref<CashflowPreview | null>(null)
/** 允许为空：用户清空输入时先不预演，别拿 0 去请求一个没意义的结果 */
const flowDays = ref<number | null>(30)
const flowLoading = ref(false)
const flowError = ref('')
async function loadFlow() {
  flowLoading.value = true
  flowError.value = ''
  try {
    flow.value = await cashflowPreview(flowDays.value ?? 30)
  } catch (e) {
    flowError.value = e instanceof ApiError ? e.message : '预演加载失败'
  } finally {
    flowLoading.value = false
  }
}

/* ---------------- 记一笔 ---------------- */
const showCreate = ref(false)
const { maskRef, panelRef, playEnter, playLeave, shakePanel, flagField } = useDialogMotion()
const amountInput = ref<HTMLInputElement | null>(null)
const formDirection = ref<'expense' | 'income'>('expense')
const formAmount = ref('')
const formDate = ref(todayStr())
const formPurpose = ref('')
const formNote = ref('')
const formBusy = ref(false)
const formError = ref('')

const DIR_OPTIONS = [
  { value: 'expense', label: '支出' },
  { value: 'income', label: '收入' },
]

/** 关弹窗先播退出动画，播完再卸载 */
function closeDialog() {
  playLeave(() => { showCreate.value = false })
}

function setDirection(v: string) {
  formDirection.value = v as 'expense' | 'income'
}

function openCreate() {
  showCreate.value = true
  formDirection.value = 'expense'
  formAmount.value = ''
  formDate.value = todayStr()
  formPurpose.value = ''
  formNote.value = ''
  formError.value = ''
  nextTick(playEnter)
}

async function submitCreate() {
  const amount = Number(formAmount.value)
  if (!Number.isFinite(amount) || amount <= 0) {
    formError.value = '请填一个正数金额'
    shakePanel()
    flagField(amountInput.value)
    return
  }
  formBusy.value = true
  formError.value = ''
  try {
    await createBill({
      direction: formDirection.value,
      amount,
      billDate: formDate.value || undefined,
      purpose: formPurpose.value || undefined,
      note: formNote.value || undefined,
    })
    closeDialog()
    await loadBills()
    if (view.value === 'stats') await loadStats()
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : '保存失败'
    shakePanel()
  } finally {
    formBusy.value = false
  }
}

/* ---------------- 补用途 / 红冲 ---------------- */
const editingId = ref<number | null>(null)
const editPurpose = ref('')
const editNote = ref('')

function openEdit(bill: Bill) {
  editingId.value = bill.id
  editPurpose.value = bill.purpose || ''
  editNote.value = bill.note || ''
}

async function saveEdit(bill: Bill) {
  busy.value = true
  try {
    await updateBill({ id: bill.id, purpose: editPurpose.value, note: editNote.value })
    editingId.value = null
    await loadBills()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '修改失败'
  } finally {
    busy.value = false
  }
}

const reversingId = ref<number | null>(null)
const reverseAmount = ref('')
const reverseReason = ref('')

function openReverse(bill: Bill) {
  reversingId.value = bill.id
  reverseAmount.value = String(bill.amount)
  reverseReason.value = ''
  error.value = ''
}

async function submitReverse(bill: Bill) {
  const correct = Number(reverseAmount.value)
  if (!Number.isFinite(correct) || correct <= 0) {
    error.value = '正确金额得是正数'
    return
  }
  busy.value = true
  try {
    await reverseBill({
      id: bill.id,
      correctAmount: correct,
      reason: reverseReason.value || '手工红冲',
    })
    reversingId.value = null
    await loadBills()
    if (view.value === 'stats') await loadStats()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '红冲失败'
  } finally {
    busy.value = false
  }
}

/* ---------------- 加载调度 ---------------- */
function reload() {
  if (view.value === 'list') void loadBills()
  else if (view.value === 'stats') void loadStats()
  else void loadFlow()
}

/**
 * agent 的 ui 帧定位：section 切子视图（明细/统计/预演），date 跳到对应月份。
 *
 * 为什么需要：agent 记了一笔上个月的账、或说「看看这个月统计」时，
 * 面板如果还停在当月明细，用户会觉得「它记到别的地方去了」。
 *
 * 只读不写回 store：本地翻月翻视图不该改掉别的插件的面板参数。
 * 返回值表示是否真的改动了 ref —— 改动了就让 [view, month] 的 watcher 去拉数据，
 * 没改动（同一屏同一月）才由这里补一次 reload，避免重复请求。
 */
function applyFrame(): boolean {
  let changed = false
  const { section, date } = state.panelParams

  if (section === 'list' || section === 'stats' || section === 'flow') {
    if (view.value !== section) {
      view.value = section
      changed = true
    }
  }

  // date 形如 2026-12-05，取前 7 位当月份；格式不对就忽略，别把月份弄成非法值
  if (date && date.length >= 7) {
    const target = date.slice(0, 7)
    if (target !== month.value) {
      month.value = target
      changed = true
    }
  }
  return changed
}

// 两个来源合成一个 watcher：view 和 month 同时变时只触发一次请求
watch([view, month], reload)
/* 清空输入时不发请求：用 30 天兜底去请求，界面却显示空，数字和列表对不上 */
watch(flowDays, () => { if (view.value === 'flow' && flowDays.value != null) void loadFlow() })
watch(() => state.panelEpoch, () => {
  if (!applyFrame()) reload()
})
onMounted(reload)
</script>

<template>
  <section class="module">
    <header class="bill-head">
      <div class="bill-views">
        <button
          v-for="v in VIEWS"
          :key="v.key"
          type="button"
          class="bill-chip"
          :class="{ on: view === v.key }"
          @click="view = v.key"
        >{{ v.label }}</button>
      </div>
      <span class="bill-grow"></span>
      <button v-if="view === 'list'" type="button" class="bill-add" @click="openCreate">＋ 记一笔</button>
    </header>

    <p v-if="error" class="err">{{ error }}</p>

    <!-- 明细 -->
    <template v-if="view === 'list'">
      <div class="bar">
        <label class="field-inline">月份 <input type="month" v-model="month" class="bill-input" /></label>
        <span class="muted">共 {{ billsTotal }} 笔</span>
      </div>

      <p v-if="loading" class="muted">加载中…</p>
      <ul v-else class="list">
        <li v-for="bill in bills" :key="bill.id" class="row">
          <div class="row-main">
            <span class="dir" :class="bill.direction">{{ dirText(bill.direction) }}</span>
            <span class="amount" :class="bill.direction">{{ money(bill.amount) }}</span>
            <span class="purpose">{{ bill.purpose || '未填用途' }}</span>
            <span class="date">{{ bill.billDate }}</span>
            <span v-if="bill.reversalOf" class="tag">红冲 #{{ bill.reversalOf }}</span>
          </div>

          <div v-if="editingId === bill.id" class="inline-form bill-ops">
            <input v-model="editPurpose" placeholder="用途" maxlength="128" />
            <input v-model="editNote" placeholder="备注" maxlength="512" />
            <button type="button" class="act" :disabled="busy" @click="saveEdit(bill)">保存</button>
            <button type="button" @click="editingId = null">取消</button>
          </div>

          <div v-else-if="reversingId === bill.id" class="inline-form bill-ops">
            <span class="hint">红冲会保留原账，另记反向账与正确账</span>
            <input v-model="reverseAmount" type="number" step="0.01" min="0.01" placeholder="正确金额" class="w-num" />
            <input v-model="reverseReason" placeholder="原因（可空）" maxlength="200" />
            <button type="button" class="act" :disabled="busy" @click="submitReverse(bill)">确认红冲</button>
            <button type="button" @click="reversingId = null">取消</button>
          </div>

          <div v-else class="row-ops bill-ops">
            <button type="button" @click="openEdit(bill)">补用途</button>
            <button v-if="editable(bill.createTime)" type="button" @click="openReverse(bill)">红冲</button>
            <span v-else class="lock" title="金额已过 1 天修改期，纠正只能走红冲">已锁定</span>
          </div>
        </li>
        <li v-if="!bills.length" class="empty">这个月还没有账目</li>
      </ul>
    </template>

    <!-- 统计 -->
    <template v-else-if="view === 'stats'">
      <div class="bar">
        <label class="field-inline">月份 <input type="month" v-model="month" class="bill-input" /></label>
      </div>
      <p v-if="statsLoading" class="muted">加载中…</p>
      <p v-else-if="statsError" class="err">{{ statsError }}</p>
      <div v-else-if="stats" class="stats-grid">
        <div class="stat"><span>收入</span><strong class="income">{{ money(stats.income) }}</strong></div>
        <div class="stat"><span>支出</span><strong class="expense">{{ money(stats.expense) }}</strong></div>
        <div class="stat"><span>结余</span><strong>{{ money(stats.balance) }}</strong></div>
        <div class="stat"><span>笔数</span><strong>{{ stats.count }}</strong></div>
      </div>
    </template>

    <!-- 预演 -->
    <template v-else>
      <div class="bar">
        <label class="field-inline">
          未来 <NumberStepper v-model="flowDays" :min="1" :max="90" width="62px" /> 天
        </label>
        <span class="muted">已把待确认账与订阅扣款一起算进去</span>
      </div>
      <p v-if="flowLoading" class="muted">加载中…</p>
      <p v-else-if="flowError" class="err">{{ flowError }}</p>
      <template v-else-if="flow">
        <p v-if="flow.warnings.length" class="warn">
          ⚠ {{ flow.warnings.length }} 天预计余额不足：{{ flow.warnings.map((w) => w.date).join('、') }}
        </p>
        <ul class="list">
          <li v-for="day in flow.days" :key="day.date" class="row flow-row">
            <span class="date">{{ day.date }}</span>
            <span class="amount" :class="day.balance < 0 ? 'expense' : ''">{{ money(day.balance) }}</span>
            <span v-if="day.note" class="purpose">{{ day.note }}</span>
          </li>
        </ul>
      </template>
    </template>

    <!-- 记一笔 -->
    <div v-if="showCreate" ref="maskRef" class="bill-mask" @click.self="closeDialog">
      <form ref="panelRef" class="bill-dialog" @submit.prevent="submitCreate">
        <div class="bill-dlg-head">
          <h3>记一笔</h3>
          <p class="bill-dlg-sub">必填只有方向和金额，用途与日期都可以不填。</p>
        </div>

        <div class="bill-dlg-body">
          <div class="bill-frow">
            <label>方向</label>
            <SegControl :model-value="formDirection" :options="DIR_OPTIONS" @update:model-value="setDirection" />
          </div>
          <div class="bill-frow">
            <label for="bill-amount">金额</label>
            <input
              id="bill-amount"
              ref="amountInput"
              v-model="formAmount"
              type="number"
              step="0.01"
              min="0.01"
              placeholder="0.00"
              required
            />
          </div>
          <div class="bill-frow">
            <label for="bill-date">账单日期</label>
            <input id="bill-date" v-model="formDate" type="date" />
          </div>
          <div class="bill-frow">
            <label for="bill-purpose">用途</label>
            <input id="bill-purpose" v-model="formPurpose" maxlength="128" placeholder="如：晚饭、房租" />
          </div>
          <div class="bill-frow">
            <label for="bill-note">备注</label>
            <input id="bill-note" v-model="formNote" maxlength="512" />
          </div>
        </div>

        <p v-if="formError" class="bill-dlg-err">{{ formError }}</p>

        <div class="bill-dlg-foot">
          <button type="button" class="bill-btn bill-btn-plain" @click="closeDialog">取消</button>
          <button type="submit" class="bill-btn bill-btn-fill" :disabled="formBusy">保存</button>
        </div>
      </form>
    </div>
  </section>
</template>

<style scoped>
.module { padding: var(--s4); }

/* 工具条（.bill-head/.bill-chip/.bill-add）在 ops.css 里统一，这里不再各写一份 */

.bar { display: flex; align-items: center; gap: var(--s3); margin-bottom: var(--s3); }
.field-inline { display: flex; align-items: center; gap: var(--s2); font-size: var(--t-xs); color: var(--muted); }
/* 输入框外观在 ops.css 的 .bill-input，这里只管宽度 */
.w-num { width: 64px; }

.muted { font-size: var(--t-xs); color: var(--muted); }
.err { font-size: var(--t-xs); color: var(--alert); margin-bottom: var(--s2); }
.warn {
  font-size: var(--t-xs);
  color: var(--alert);
  border: 1px solid var(--alert);
  border-radius: var(--r-lg);
  padding: 8px 10px;
  margin-bottom: var(--s3);
}

.list { list-style: none; display: flex; flex-direction: column; gap: 2px; }
.row { padding: 9px 0; border-bottom: 1px solid var(--rule); font-size: var(--t-xs); }
.row-main { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px var(--s2); }
.dir { min-width: 30px; color: var(--muted); }
.amount { font-variant-numeric: tabular-nums; font-weight: 600; }
.amount.income, .income { color: var(--positive, var(--signal)); }
.amount.expense, .expense { color: var(--alert); }
.purpose {
  color: var(--ink);
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.date { color: var(--muted); font-variant-numeric: tabular-nums; }
.tag {
  padding: 1px 6px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  font-size: 10px;
  color: var(--muted-soft, var(--muted));
  white-space: nowrap;
}
.flow-row { display: flex; gap: var(--s3); }

/* 按钮外观统一在 ops.css，这里只管行的位置和输入框 */
.row-ops { margin-top: 8px; }

.inline-form { margin-top: 8px; }
.inline-form input { flex: 1; min-width: 0; font-size: var(--t-xs); border: 1px solid var(--rule); border-radius: var(--r-sm); padding: 5px 7px; }
.inline-form input.w-num { flex: 0 0 90px; }
.inline-form .hint { font-size: 10px; color: var(--muted-soft, var(--muted)); white-space: nowrap; }

.empty { color: var(--muted); padding: var(--s5) 0; text-align: center; }

.stats-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: var(--s3); }
.stat {
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  padding: var(--s3);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.stat span { font-size: var(--t-xs); color: var(--muted); }
.stat strong { font-size: var(--t-md); font-variant-numeric: tabular-nums; }

/* 弹窗（.bill-mask/.bill-dialog/.bill-frow…）在 ops.css 里统一，这里不再各写一份 */
</style>
