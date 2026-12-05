<script setup lang="ts">
/**
 * 模块② 订阅哨兵。
 *
 * 只盯两类，都由你自己填的日期直接推出来，系统不猜：
 *   试用将到期  trial_end_date 临近，不处理就自动扣费
 *   即将扣款    next_charge_date 临近
 *
 * 到扣款日**不自动记账**：后端生成一条待确认账 + 一条不弹窗的站内通知，
 * 你去「待确认账单」确认后才会落成正式账单。订阅只是「平台会扣」，
 * 不等于「已经扣成功」，直接入账等于替用户编一笔支出。
 *
 * 「涨价」「闲置」两类已删除——它们要系统自己记住上次扣多少、推断多久没用，
 * 用户没设过也不认，误报成本高于收益。
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { state } from '../../core/store'
import { ApiError } from '../../api/http'
import {
  cancelSubscription,
  createSubscription,
  deleteSubscription,
  pageSubscriptions,
  scanSubscriptions,
  settleSubscriptions,
  updateSubscription,
} from '../../api/bill'
import type { Page, Subscription, SubscriptionCycle, SubscriptionScan } from '../../core/types'
import { ALERT_META, CYCLE_OPTIONS, CYCLE_TEXT, SUB_STATUS_TEXT, daysUntil, money, todayStr } from './shared'
import SegControl from './SegControl.vue'
import { useDialogMotion } from './motion'
import './ops.css'

type Filter = 'active' | 'all'

const filter = ref<Filter>('active')
const items = ref<Subscription[]>([])
const loading = ref(false)
const error = ref('')
const busy = ref(false)

const scan = ref<SubscriptionScan | null>(null)
const scanLoading = ref(false)
const scanError = ref('')

const settleBusy = ref(false)
const settleNote = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const page: Page<Subscription> = await pageSubscriptions({
      status: filter.value === 'active' ? 'active' : undefined,
      pageSize: 50,
    })
    items.value = page.records
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '订阅加载失败'
  } finally {
    loading.value = false
  }
}

async function loadScan() {
  scanLoading.value = true
  scanError.value = ''
  try {
    scan.value = await scanSubscriptions()
  } catch (e) {
    scanError.value = e instanceof ApiError ? e.message : '扫描失败'
  } finally {
    scanLoading.value = false
  }
}

const alerts = computed(() => scan.value?.alerts ?? [])

/**
 * 已到扣款日、但凌晨的定时任务还没跑到的订阅数。
 * 试用期内的后端会跳过，这里也必须跳过——否则会给一个「点了没反应」的入口。
 */
const TODAY = todayStr()
const dueNow = computed(() =>
  items.value.filter(
    (s) =>
      s.status === 'active'
      && s.nextChargeDate <= TODAY
      && !(s.trialEndDate && s.trialEndDate >= TODAY),
  ).length,
)


/** 手动结算：把已到扣款日的订阅立刻生成待确认账，不用等凌晨的定时任务 */
async function doSettle() {
  settleBusy.value = true
  settleNote.value = ''
  error.value = ''
  try {
    const r = await settleSubscriptions()
    settleNote.value = r.generated > 0
      ? `已生成 ${r.generated} 条待确认账，去「待确认账单」确认`
      : '没有到扣款日的订阅，不用结算'
    await load()
    await loadScan()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '结算失败'
  } finally {
    settleBusy.value = false
  }
}

/* ---------------- 新建 / 编辑 ---------------- */
const showForm = ref(false)
const { maskRef, panelRef, playEnter, playLeave, shakePanel, flagField } = useDialogMotion()
const nameInput = ref<HTMLInputElement | null>(null)
const amountInput = ref<HTMLInputElement | null>(null)

/** 关弹窗要先播完退出动画再卸载，否则 v-if 一断就是「啪」一下消失 */
function closeDialog() {
  playLeave(() => { showForm.value = false })
}

function setCycle(v: string) {
  fCycle.value = v as SubscriptionCycle
}
const editingId = ref<number | null>(null)
const fName = ref('')
const fAmount = ref('')
const fCycle = ref<SubscriptionCycle>('monthly')
const fNext = ref(todayStr())
const fTrial = ref('')
const fCategory = ref('')
const fNote = ref('')
const formBusy = ref(false)
const formError = ref('')

function openCreate() {
  editingId.value = null
  fName.value = ''
  fAmount.value = ''
  fCycle.value = 'monthly'
  fNext.value = todayStr()
  fTrial.value = ''
  fCategory.value = ''
  fNote.value = ''
  formError.value = ''
  showForm.value = true
  nextTick(playEnter)
}

function openEdit(sub: Subscription) {
  editingId.value = sub.id
  fName.value = sub.name
  fAmount.value = String(sub.amount)
  fCycle.value = sub.cycle
  fNext.value = sub.nextChargeDate
  fTrial.value = sub.trialEndDate || ''
  fCategory.value = sub.category || ''
  fNote.value = sub.note || ''
  formError.value = ''
  showForm.value = true
  nextTick(playEnter)
}

async function submitForm() {
  if (!fName.value.trim()) {
    formError.value = '订阅名不能空'
    shakePanel()
    flagField(nameInput.value)
    return
  }
  const amount = Number(fAmount.value)
  if (!Number.isFinite(amount) || amount <= 0) {
    formError.value = '金额得是正数'
    shakePanel()
    flagField(amountInput.value)
    return
  }
  if (!fNext.value) {
    formError.value = '下次扣款日不能空'
    shakePanel()
    return
  }
  formBusy.value = true
  formError.value = ''
  try {
    if (editingId.value === null) {
      await createSubscription({
        name: fName.value.trim(),
        amount,
        cycle: fCycle.value,
        nextChargeDate: fNext.value,
        trialEndDate: fTrial.value || undefined,
        category: fCategory.value || undefined,
        note: fNote.value || undefined,
      })
    } else {
      await updateSubscription({
        id: editingId.value,
        name: fName.value.trim(),
        amount,
        cycle: fCycle.value,
        nextChargeDate: fNext.value,
        trialEndDate: fTrial.value || undefined,
        category: fCategory.value || undefined,
        note: fNote.value || undefined,
      })
    }
    closeDialog()
    await load()
    await loadScan()
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : '保存失败'
    shakePanel()
  } finally {
    formBusy.value = false
  }
}

/* ---------------- 取消 / 删除 ---------------- */
async function doCancel(sub: Subscription) {
  busy.value = true
  try {
    await cancelSubscription(sub.id)
    await load()
    await loadScan()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '取消失败'
  } finally {
    busy.value = false
  }
}

const removingId = ref<number | null>(null)

async function doDelete(sub: Subscription) {
  if (removingId.value !== sub.id) {
    // 两段确认：先点一下进入待确认，再点一下才真删
    removingId.value = sub.id
    return
  }
  busy.value = true
  try {
    await deleteSubscription(sub.id)
    removingId.value = null
    await load()
    await loadScan()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '删除失败'
  } finally {
    busy.value = false
  }
}

/** 扣款日还剩几天，人话提示 */
function dueText(date: string): string {
  const d = daysUntil(date)
  if (d === null) return ''
  if (d < 0) return `已到扣款日 ${-d} 天`
  if (d === 0) return '今天扣款'
  return `${d} 天后扣款`
}

watch(filter, () => void load())
watch(() => state.panelEpoch, () => { void load(); void loadScan() })
onMounted(() => { void load(); void loadScan() })
</script>

<template>
  <section class="module">
    <header class="bill-head">
      <div class="bill-views">
        <button
          type="button"
          class="bill-chip"
          :class="{ on: filter === 'active' }"
          @click="filter = 'active'"
        >生效中</button>
        <button
          type="button"
          class="bill-chip"
          :class="{ on: filter === 'all' }"
          @click="filter = 'all'"
        >全部</button>
      </div>
      <span class="bill-grow"></span>
      <button type="button" class="bill-add" @click="openCreate">＋ 记一笔订阅</button>
    </header>

    <!-- 哨兵结论 -->
    <div v-if="scan" class="scan">
      <div class="scan-cells">
        <div class="cell" :data-tone="scan.trialEnding ? 'warn' : 'muted'">
          <span>试用将到期</span><strong>{{ scan.trialEnding }}</strong>
        </div>
        <div class="cell" data-tone="muted">
          <span>即将扣款</span><strong>{{ scan.upcomingCharge }}</strong>
        </div>
        <div class="cell monthly">
          <span>月度合计</span><strong>{{ money(scan.monthlyTotal) }}</strong>
        </div>
      </div>

      <ul v-if="alerts.length" class="alerts">
        <li v-for="a in alerts" :key="`${a.type}-${a.id}`" class="alert" :data-tone="ALERT_META[a.type].tone">
          <span class="kind">{{ ALERT_META[a.type].label }}</span>
          <span class="who">{{ a.name }}</span>
          <span class="msg">{{ a.message }}</span>
          <span v-if="a.date" class="when">{{ a.date }}</span>
        </li>
      </ul>
      <p v-else class="calm">
        {{ scanLoading ? '哨兵正在核对…' : '哨兵没发现异常：没有快到期的试用，也没有临期扣款。' }}
      </p>

      <p class="rule">
        到扣款日不会自动记账——系统会生成一条待确认账并给你一条站内通知（不弹窗），
        确认后才会算进支出。
      </p>

      <!--
        只有真到扣款日才出现，且写成一句话而不是工具条上的常驻按钮：
        平时它是个看不懂的名词，真卡住（比如今天刚记一笔今天就该扣）时它才有意义。
      -->
      <p v-if="dueNow" class="due">
        有 {{ dueNow }} 个订阅已到扣款日。系统每天 00:05 自动生成待确认账，
        <button type="button" class="bill-link" :disabled="settleBusy" @click="doSettle">
          {{ settleBusy ? '结算中…' : '现在就结算一次' }}
        </button>
      </p>
    </div>
    <p v-else-if="scanError" class="err">{{ scanError }}</p>

    <p v-if="settleNote" class="note">{{ settleNote }}</p>
    <p v-if="error" class="err">{{ error }}</p>
    <p v-if="loading" class="muted">加载中…</p>

    <ul v-else class="list">
      <li v-for="sub in items" :key="sub.id" class="row">
        <div class="row-main">
          <span class="name">{{ sub.name }}</span>
          <span class="amount">{{ money(sub.amount) }}</span>
          <span class="cycle">{{ CYCLE_TEXT[sub.cycle] || sub.cycle }}</span>
          <span class="date">{{ sub.nextChargeDate }}</span>
          <span class="due">{{ dueText(sub.nextChargeDate) }}</span>
          <span v-if="sub.status !== 'active'" class="status">{{ SUB_STATUS_TEXT[sub.status] || sub.status }}</span>
          <span v-if="sub.trialEndDate" class="tag">试用至 {{ sub.trialEndDate }}</span>
        </div>

        <div class="row-ops bill-ops">
          <template v-if="sub.status === 'active'">
            <button type="button" @click="openEdit(sub)">改</button>
            <button type="button" :disabled="busy" @click="doCancel(sub)">取消订阅</button>
          </template>
          <button
            type="button"
            class="danger"
            :disabled="busy"
            :data-armed="removingId === sub.id"
            @click="doDelete(sub)"
          >{{ removingId === sub.id ? '再点一次确认删除' : '删除' }}</button>
        </div>
      </li>
      <li v-if="!items.length" class="empty">
        还没有订阅。把每月固定扣费的服务记进来，哨兵才盯得住。
      </li>
    </ul>

    <!-- 新建 / 编辑订阅 -->
    <div v-if="showForm" ref="maskRef" class="bill-mask" @click.self="closeDialog">
      <form ref="panelRef" class="bill-dialog" @submit.prevent="submitForm">
        <div class="bill-dlg-head">
          <h3>{{ editingId === null ? '记一笔订阅' : '改订阅' }}</h3>
          <p class="bill-dlg-sub">
            必填只有名称、金额和下次扣款日。填了试用到期日就表示当前在试用期，哨兵会在到期前提醒。
          </p>
        </div>

        <div class="bill-dlg-body">
          <div class="bill-frow">
            <label for="sub-name">名称</label>
            <input
              id="sub-name"
              ref="nameInput"
              v-model="fName"
              maxlength="100"
              placeholder="如：云存储、影音会员"
              required
            />
          </div>
          <div class="bill-frow">
            <label for="sub-amount">每期金额</label>
            <input
              id="sub-amount"
              ref="amountInput"
              v-model="fAmount"
              type="number"
              step="0.01"
              min="0.01"
              placeholder="0.00"
              required
            />
          </div>
          <div class="bill-frow">
            <label>周期</label>
            <SegControl :model-value="fCycle" :options="CYCLE_OPTIONS" @update:model-value="setCycle" />
          </div>
          <div class="bill-frow">
            <label for="sub-next">下次扣款</label>
            <input id="sub-next" v-model="fNext" type="date" required />
          </div>
          <div class="bill-frow">
            <label for="sub-trial">试用到期</label>
            <input id="sub-trial" v-model="fTrial" type="date" />
          </div>
          <div class="bill-frow">
            <label for="sub-category">分类</label>
            <input id="sub-category" v-model="fCategory" maxlength="50" placeholder="如：影音、工具" />
          </div>
          <div class="bill-frow">
            <label for="sub-note">备注</label>
            <input id="sub-note" v-model="fNote" maxlength="500" />
          </div>

          <p v-if="editingId !== null" class="bill-dlg-hint">
            试用到期日留空表示「不修改」，不会清掉已填的值——后端把空值当未变更。
            要彻底去掉试用，取消后重新记一笔。
          </p>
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

/* 哨兵结论：一排格子，不铺卡片阴影，靠发丝线分隔 */
.scan { margin-bottom: var(--s4); }
.scan-cells {
  display: grid;
  grid-template-columns: repeat(2, 1fr) 1.3fr;
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  overflow: hidden;
}
.cell {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 10px 12px;
  border-right: 1px solid var(--rule);
}
.cell:last-child { border-right: 0; }
.cell span { font-size: 10px; color: var(--muted); }
.cell strong { font-size: var(--t-md); font-variant-numeric: tabular-nums; color: var(--ink); }
.cell[data-tone='warn'] strong { color: var(--warn, var(--ink)); }
.cell[data-tone='alert'] strong { color: var(--alert); }
.cell.monthly strong { color: var(--signal); }

.alerts { list-style: none; margin-top: var(--s3); display: flex; flex-direction: column; gap: 4px; }
.alert {
  display: flex;
  align-items: baseline;
  gap: var(--s2);
  padding: 7px 10px;
  border: 1px solid var(--rule);
  border-radius: var(--r-md);
  font-size: var(--t-xs);
}
.alert[data-tone='alert'] { border-color: var(--alert); }
.alert[data-tone='warn'] { border-color: var(--warn, var(--rule-strong, var(--rule))); }
.kind { flex: none; color: var(--muted); }
.alert[data-tone='alert'] .kind { color: var(--alert); }
.alert[data-tone='warn'] .kind { color: var(--warn, var(--muted)); }
.who { flex: none; color: var(--ink); font-weight: 500; }
.msg { flex: 1; min-width: 0; color: var(--muted); }
.when { flex: none; color: var(--muted); font-variant-numeric: tabular-nums; }
.calm { margin-top: var(--s3); font-size: var(--t-xs); color: var(--muted); }

/* 记账口径说明：一句话讲清「不会自动扣」，别让用户以为系统替他花了钱 */
.rule {
  margin-top: var(--s3);
  padding-top: var(--s3);
  border-top: 1px solid var(--rule);
  font-size: 10px;
  line-height: 1.7;
  color: var(--muted-soft, var(--muted));
}

/* 真到扣款日才出现的补充说明；动作做成行内链接，不做成工具条上的常驻按钮 */
.due {
  margin-top: var(--s2);
  font-size: 10px;
  line-height: 1.8;
  color: var(--ink-soft);
}

.muted { font-size: var(--t-xs); color: var(--muted); }
.err { font-size: var(--t-xs); color: var(--alert); margin-bottom: var(--s2); }
.note { font-size: var(--t-xs); color: var(--signal); margin-bottom: var(--s2); }

.list { list-style: none; display: flex; flex-direction: column; gap: 2px; }
.row { padding: 9px 0; border-bottom: 1px solid var(--rule); font-size: var(--t-xs); }
/* 允许换行：试用标签这类长尾信息在窄面板里会顶到右边缘，宁可折到第二行也不裁字 */
.row-main { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px var(--s2); }
.name { color: var(--ink); font-weight: 500; }
.amount { font-variant-numeric: tabular-nums; font-weight: 600; color: var(--ink); }
.cycle { color: var(--muted); }
.date { color: var(--muted); font-variant-numeric: tabular-nums; }
.due { color: var(--muted-soft, var(--muted)); }
.status { color: var(--muted-soft, var(--muted)); }
.tag {
  padding: 1px 6px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  font-size: 10px;
  color: var(--muted);
  white-space: nowrap;
}

/* 按钮外观在 ops.css 里统一成胶囊，这里只留行的位置 */
.row-ops { margin-top: 8px; }

.empty { color: var(--muted); padding: var(--s5) 0; text-align: center; line-height: 1.7; }

/* 弹窗（.bill-mask/.bill-dialog/.bill-frow…）在 ops.css 里统一，这里不再各写一份 */
</style>
