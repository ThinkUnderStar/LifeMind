<script setup lang="ts">
/**
 * 模块③ 待确认账单。
 *
 * 语义是「钱一定会进出，但还没发生」：先占个位，现金流预演会把它算进未来余额，
 * 真到付款那天点「转正」才生成正式账。
 *
 * 与模块① 的关键差别：pending 态**不受 1 天锁定**，金额方向日期随便改；
 * 锁定窗口从转正那一刻开始算。取消只是改状态，记录不删——所以「取消」不能做成删除按钮。
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { state } from '../../core/store'
import { ApiError } from '../../api/http'
import { cancelPending, confirmPending, createPending, pagePending, updatePending } from '../../api/bill'
import type { Page, PendingBill } from '../../core/types'
import { dirText, money, todayStr } from './shared'
import SegControl from './SegControl.vue'
import { useDialogMotion } from './motion'
import './ops.css'

type Filter = 'pending' | 'confirmed' | 'cancelled' | 'all'

const FILTERS: Array<{ key: Filter; label: string }> = [
  { key: 'pending', label: '待确认' },
  { key: 'confirmed', label: '已转正' },
  { key: 'cancelled', label: '已取消' },
  { key: 'all', label: '全部' },
]

const filter = ref<Filter>('pending')
const items = ref<PendingBill[]>([])
const loading = ref(false)
const error = ref('')
const busy = ref(false)

const pendingCount = computed(() => items.value.filter((i) => i.status === 'pending').length)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const page: Page<PendingBill> = await pagePending({
      status: filter.value === 'all' ? undefined : filter.value,
      pageSize: 50,
    })
    items.value = page.records
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '待确认账加载失败'
  } finally {
    loading.value = false
  }
}

/* ---------------- 记一条 ---------------- */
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
    await createPending({
      direction: formDirection.value,
      amount,
      expectedDate: formDate.value || undefined,
      purpose: formPurpose.value || undefined,
      note: formNote.value || undefined,
    })
    closeDialog()
    if (filter.value !== 'pending' && filter.value !== 'all') filter.value = 'pending'
    await load()
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : '保存失败'
    shakePanel()
  } finally {
    formBusy.value = false
  }
}

/* ---------------- 改金额（pending 态不限时） ---------------- */
const editingId = ref<number | null>(null)
const editAmount = ref('')
const editPurpose = ref('')
const editDate = ref('')

function openEdit(item: PendingBill) {
  editingId.value = item.id
  editAmount.value = String(item.amount)
  editPurpose.value = item.purpose || ''
  editDate.value = item.expectedDate || ''
}

async function saveEdit(item: PendingBill) {
  const amount = Number(editAmount.value)
  if (!Number.isFinite(amount) || amount <= 0) {
    error.value = '金额得是正数'
    return
  }
  busy.value = true
  try {
    await updatePending({
      id: item.id,
      amount,
      purpose: editPurpose.value,
      expectedDate: editDate.value || undefined,
    })
    editingId.value = null
    await load()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '修改失败'
  } finally {
    busy.value = false
  }
}

/* ---------------- 转正 ---------------- */
const confirmingId = ref<number | null>(null)
const actualAmount = ref('')

function openConfirm(item: PendingBill) {
  confirmingId.value = item.id
  // 默认按预计金额，实际付多少就改多少
  actualAmount.value = String(item.amount)
}

async function submitConfirm(item: PendingBill) {
  const amount = Number(actualAmount.value)
  if (!Number.isFinite(amount) || amount <= 0) {
    error.value = '实际金额得是正数'
    return
  }
  busy.value = true
  try {
    await confirmPending({ id: item.id, actualAmount: amount })
    confirmingId.value = null
    await load()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '转正失败'
  } finally {
    busy.value = false
  }
}

async function doCancel(item: PendingBill) {
  busy.value = true
  try {
    await cancelPending(item.id)
    await load()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '取消失败'
  } finally {
    busy.value = false
  }
}

const STATUS_TEXT: Record<string, string> = {
  pending: '待确认',
  confirmed: '已转正',
  cancelled: '已取消',
}

watch(filter, () => void load())
watch(() => state.panelEpoch, () => void load())
onMounted(() => void load())
</script>

<template>
  <section class="module">
    <header class="bill-head">
      <div class="bill-views">
        <button
          v-for="f in FILTERS"
          :key="f.key"
          type="button"
          class="bill-chip"
          :class="{ on: filter === f.key }"
          @click="filter = f.key"
        >{{ f.label }}</button>
      </div>
      <span class="bill-grow"></span>
      <button type="button" class="bill-add" @click="openCreate">＋ 记一条</button>
    </header>

    <p class="lead">
      待确认账先占位，现金流预演会把它算进未来余额；真付了再转正，才生成正式账。
      订阅到扣款日会自动生成一条，确认后才会算进支出。
      <span v-if="filter === 'pending' && pendingCount" class="count">当前 {{ pendingCount }} 条待处理</span>
    </p>

    <p v-if="error" class="err">{{ error }}</p>
    <p v-if="loading" class="muted">加载中…</p>

    <ul v-else class="list">
      <li v-for="item in items" :key="item.id" class="row">
        <div class="row-main">
          <span class="dir" :class="item.direction">{{ dirText(item.direction) }}</span>
          <span class="amount" :class="item.direction">{{ money(item.amount) }}</span>
          <span class="purpose">{{ item.purpose || '未填用途' }}</span>
          <span class="date">预计 {{ item.expectedDate }}</span>
          <span class="status" :class="item.status">{{ STATUS_TEXT[item.status] || item.status }}</span>
          <span v-if="item.source === 'subscription_sentinel'" class="tag">订阅扣款</span>
        </div>

        <div v-if="editingId === item.id" class="inline-form bill-ops">
          <input v-model="editAmount" type="number" step="0.01" min="0.01" class="w-num" placeholder="金额" />
          <input v-model="editPurpose" placeholder="用途" maxlength="128" />
          <input v-model="editDate" type="date" class="w-date" />
          <button type="button" class="act" :disabled="busy" @click="saveEdit(item)">保存</button>
          <button type="button" @click="editingId = null">取消</button>
        </div>

        <div v-else-if="confirmingId === item.id" class="inline-form bill-ops">
          <span class="hint">实际付了多少？会按这个数生成正式账</span>
          <input v-model="actualAmount" type="number" step="0.01" min="0.01" class="w-num" placeholder="实际金额" />
          <button type="button" class="act" :disabled="busy" @click="submitConfirm(item)">确认转正</button>
          <button type="button" @click="confirmingId = null">取消</button>
        </div>

        <div v-else-if="item.status === 'pending'" class="row-ops bill-ops">
          <button type="button" class="act" @click="openConfirm(item)">转正</button>
          <button type="button" @click="openEdit(item)">改金额</button>
          <button type="button" :disabled="busy" @click="doCancel(item)">取消这条</button>
        </div>

        <div v-else-if="item.status === 'confirmed' && item.confirmedBillId" class="row-ops bill-ops">
          <span class="lock">已生成正式账 #{{ item.confirmedBillId }}</span>
        </div>
      </li>
      <li v-if="!items.length" class="empty">这里还没有记录</li>
    </ul>

    <!-- 记一条待确认 -->
    <div v-if="showCreate" ref="maskRef" class="bill-mask" @click.self="closeDialog">
      <form ref="panelRef" class="bill-dialog" @submit.prevent="submitCreate">
        <div class="bill-dlg-head">
          <h3>记一条待确认账</h3>
          <p class="bill-dlg-sub">必填只有方向和金额；预计日期不填就按今天算。</p>
        </div>

        <div class="bill-dlg-body">
          <div class="bill-frow">
            <label>方向</label>
            <SegControl :model-value="formDirection" :options="DIR_OPTIONS" @update:model-value="setDirection" />
          </div>
          <div class="bill-frow">
            <label for="pend-amount">金额</label>
            <input
              id="pend-amount"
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
            <label for="pend-date">预计日期</label>
            <input id="pend-date" v-model="formDate" type="date" />
          </div>
          <div class="bill-frow">
            <label for="pend-purpose">用途</label>
            <input id="pend-purpose" v-model="formPurpose" maxlength="128" placeholder="如：房租、退款" />
          </div>
          <div class="bill-frow">
            <label for="pend-note">备注</label>
            <input id="pend-note" v-model="formNote" maxlength="512" />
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

.lead { font-size: var(--t-xs); color: var(--muted); line-height: 1.7; margin-bottom: var(--s3); }
.count { margin-left: 6px; color: var(--signal); }

.muted { font-size: var(--t-xs); color: var(--muted); }
.err { font-size: var(--t-xs); color: var(--alert); margin-bottom: var(--s2); }

.list { list-style: none; display: flex; flex-direction: column; gap: 2px; }
.row { padding: 9px 0; border-bottom: 1px solid var(--rule); font-size: var(--t-xs); }
.row-main { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px var(--s2); }
.dir { min-width: 30px; color: var(--muted); }
.amount { font-variant-numeric: tabular-nums; font-weight: 600; }
.amount.income { color: var(--positive, var(--signal)); }
.amount.expense { color: var(--alert); }
.purpose {
  color: var(--ink);
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.date { color: var(--muted); font-variant-numeric: tabular-nums; }
.status { color: var(--muted); }
.status.pending { color: var(--warn, var(--muted)); }
.status.confirmed { color: var(--positive, var(--signal)); }
/* 来源标签：让「订阅到点自动生成」的账一眼能认出来，不必去翻备注 */
.tag {
  padding: 1px 6px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  font-size: 10px;
  color: var(--muted);
  white-space: nowrap;
}

/* 按钮外观统一在 ops.css，这里只管行的位置和输入框 */
.row-ops { margin-top: 8px; }

.inline-form { margin-top: 8px; }
.inline-form input {
  flex: 1;
  min-width: 0;
  font-size: var(--t-xs);
  border: 1px solid var(--rule);
  border-radius: var(--r-sm);
  padding: 5px 7px;
}
.inline-form input.w-num { flex: 0 0 92px; }
.inline-form input.w-date { flex: 0 0 130px; }
.inline-form .hint { font-size: 10px; color: var(--muted-soft, var(--muted)); white-space: nowrap; }

.empty { color: var(--muted); padding: var(--s5) 0; text-align: center; }

/* 弹窗（.bill-mask/.bill-dialog/.bill-frow…）在 ops.css 里统一，这里不再各写一份 */
</style>
