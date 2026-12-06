<script setup lang="ts">
/**
 * 会话知识库面板（工作区里的一种页，不是插件）。
 *
 * 与插件面板的区别：插件是「用户可启停的服务」，知识库是项目自带能力，
 * 所以它不出现在插件服务库里、没有启停开关、也不走 `LifeMind-User-Plugins`；
 * 它的归属是**当前会话**——切会话就换成那个会话的库。
 *
 * 交互口径：
 * - 上传分两段：请求只等「落盘 + 建行」就返回（秒级），文件立刻出现在列表里，
 *   状态是「解析中」；解析与向量化在后台跑，面板每 2s 轮询一次，落定就停。
 *   之前是同步等解析完才返回，10MB 文档要等两分钟，期间列表一片空白，看着像没传上；
 * - 失败的文件留在列表里并显示原因，因为它同样是「发生过的事」；
 * - 删除 / 清空只在这里做，不给模型删除工具；
 * - 清空对话记录不会动这里的文件（资料与对话分开），文案里说明一次即可；
 * - 关联开关只翻标志位：关掉是「本会话暂时不用」，文件与向量都留着。
 */
import { computed, onUnmounted, ref, watch } from 'vue'
import { setKbInfo, state, toast } from '../../core/store'
import {
  clearKnowledgeBase,
  deleteKnowledgeDocument,
  getKnowledgeBase,
  setKnowledgeBaseEnabled,
  uploadKnowledgeDocument,
} from '../../api/kb'
import type { KbDocument, KbInfo } from '../../core/types'
import UiIcon from '../../components/UiIcon.vue'
import { isMobile } from '../../core/viewport'

/** 与后端 document_processor 的能力边界一致，三处（这里、后端服务、解析器）必须同一份 */
const ACCEPT = '.pdf,.docx,.txt,.md'
const MAX_MB = 30

const overview = ref<{ kb: KbInfo | null; documents: KbDocument[] }>({
  kb: null,
  documents: [],
})
const loading = ref(false)
const uploading = ref(false)
const removingId = ref<number | null>(null)
const clearing = ref(false)
const linking = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

const sessionId = computed(() => state.sessionId)
const hasSession = computed(() => !!state.sessionId)
const documents = computed(() => overview.value.documents)
const readyCount = computed(() => documents.value.filter((d) => d.status === 1).length)
const processingCount = computed(() => documents.value.filter((d) => d.status === 0).length)
const linked = computed(() => overview.value.kb?.enabled ?? true)
/**
 * 能不能「关联」：至少得有一个文件。空库没有可检索的东西，绑定等于开一个空开关，
 * 所以没文件时按钮直接禁用（关掉不受限——已经在关联中的空库允许随时解绑）。
 */
const canBind = computed(() => linked.value || documents.value.length > 0)

function formatSize(bytes: number): string {
  if (!bytes) return '0 KB'
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function statusText(doc: KbDocument): string {
  if (doc.status === 2) return '没入库'
  return `${doc.chunk_count} 段`
}

/** 有文件在解析 / 向量化：面板要跟着刷新，直到它们全部落定 */
const processing = computed(() => documents.value.some((d) => d.status === 0))

let pollTimer: number | null = null

function stopPolling() {
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer)
    pollTimer = null
  }
}

/**
 * 解析中的轮询：2s 一次，全部落定就停。
 *
 * 用 setTimeout 链而不是 setInterval：单次请求慢于间隔时不会把请求堆起来。
 * 轮询是「静默」的——它每 2s 跑一次，网络抖一下就弹提示条会吵得没法用。
 */
function schedulePoll() {
  stopPolling()
  if (!processing.value) return
  pollTimer = window.setTimeout(async () => {
    pollTimer = null
    await reload({ silent: true })
    schedulePoll()
  }, 2000)
}

async function reload(options: { silent?: boolean } = {}) {
  if (!sessionId.value) {
    overview.value = { kb: null, documents: [] }
    setKbInfo(null)
    return
  }
  if (!options.silent) loading.value = true
  try {
    // 轮询期间「解析中 → 没入库」的变化要说一声：那一行只是从转圈变成灰字，
    // 用户很可能正在看别处，不提示就等于白传了
    const before = new Map(documents.value.map((d) => [d.id, d.status]))
    overview.value = await getKnowledgeBase(sessionId.value)
    for (const doc of overview.value.documents) {
      if (before.get(doc.id) === 0 && doc.status === 2) {
        toast(`${doc.file_name} 没能入库：${doc.error_msg || '解析失败'}`, 'error')
      }
    }
    // 输入区那枚「知识库」胶囊读的是 store：首传之后要出现、清空之后要消失，
    // 所以每次重取都顺手同步一次，别让它和面板各说各话
    setKbInfo(overview.value.kb)
  } catch (error) {
    if (!options.silent) toast(error instanceof Error ? error.message : '读取知识库失败', 'error')
  } finally {
    if (!options.silent) loading.value = false
  }
}

async function toggleLink() {
  if (!sessionId.value || !overview.value.kb || linking.value) return
  if (!canBind.value) {
    toast('至少上传一个文件后才能关联', 'error')
    return
  }
  const next = !linked.value
  linking.value = true
  try {
    const kb = await setKnowledgeBaseEnabled(sessionId.value, next)
    overview.value.kb = kb
    setKbInfo(kb)
    toast(next ? '知识库已关联到本会话' : '已取消关联，文件仍然保留')
  } catch (error) {
    toast(error instanceof Error ? error.message : '切换关联失败', 'error')
  } finally {
    linking.value = false
  }
}

function pick() {
  if (!hasSession.value) {
    toast('先开一条会话，再来传资料')
    return
  }
  fileInput.value?.click()
}

async function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !sessionId.value) return

  if (file.size > MAX_MB * 1024 * 1024) {
    toast(`单个文件最多 ${MAX_MB}MB，请拆分后再传`, 'error')
    return
  }

  uploading.value = true
  try {
    const doc = await uploadKnowledgeDocument(sessionId.value, file)
    // 后端现在只等「落盘 + 建行」就返回，把这一行先插进列表：
    // 用户马上看到「文件进来了、正在解析」，而不是等两分钟一片空白
    overview.value.documents = [doc, ...overview.value.documents.filter((d) => d.id !== doc.id)]
    // 成功不弹提示条：行已经出现、并且在转圈，这就是最好的反馈。
    // 面板在右上角，那条提示会正好压住头部的「关联 / 上传文件」按钮，白挡六秒。
    if (doc.status === 2) toast(doc.error_msg || '这个文件没有入库', 'error')
    // 再对一次后端列表（拿 kb 行与计数），然后开始轮询解析进度
    await reload({ silent: true })
    schedulePoll()
  } catch (error) {
    toast(error instanceof Error ? error.message : '上传失败', 'error')
  } finally {
    uploading.value = false
  }
}

async function removeDoc(doc: KbDocument) {
  if (!sessionId.value) return
  removingId.value = doc.id
  try {
    await deleteKnowledgeDocument(sessionId.value, doc.id)
    await reload()
  } catch (error) {
    toast(error instanceof Error ? error.message : '删除失败', 'error')
  } finally {
    removingId.value = null
  }
}

async function clearAll() {
  if (!sessionId.value) return
  if (!window.confirm('把本会话的知识库清空？上传的文件会一起删掉，不可恢复。')) return
  clearing.value = true
  try {
    await clearKnowledgeBase(sessionId.value)
    await reload()
    toast('知识库已清空')
  } catch (error) {
    toast(error instanceof Error ? error.message : '清空失败', 'error')
  } finally {
    clearing.value = false
  }
}

// 面板跟着当前会话走：切会话、归档、刷新后打开都重新取一次。
// 不能直接 `watch(sessionId, reload)`：watch 会把新值当第一个参数传进去，
// 而 reload 的第一个参数是 options，会被误当成 {silent: sessionId}
watch(sessionId, () => {
  stopPolling()
  void reload().then(schedulePoll)
}, { immediate: true })
// 输入区那枚胶囊切换关联时会递增 panelEpoch：这里重取一次，两边状态就对齐了
watch(() => state.panelEpoch, () => {
  void reload().then(schedulePoll)
})

onUnmounted(stopPolling)
</script>

<template>
  <section class="kb" :data-mobile="isMobile">
    <!--
      手机上页头已经写着「知识库」，这里不再重复大标题；
      长说明也一并收掉——它和右侧三个胶囊抢同一行宽度，会把正文压成 84px 宽的一列（每行 4 个字）。
      空库时连操作行也不渲染：空态里已经有一个明确的上传入口，两处按钮只会让人犹豫点哪个。
    -->
    <header v-if="!isMobile || documents.length" class="head">
      <div v-if="!isMobile" class="titles">
        <h2>知识库</h2>
        <p>
          这个会话可以带一份资料，随时可以取消关联——文件会留着，只是对话里不再查。
          只在本会话生效，清空聊天记录不会删掉文件。
        </p>
      </div>
      <div class="ops">
        <button
          v-if="overview.kb"
          class="link-toggle"
          type="button"
          :data-on="linked"
          :disabled="linking || canBind === false"
          :title="canBind === false
            ? '至少上传一个文件后才能关联'
            : linked ? '关掉后文件保留，但本会话不再检索' : '打开后本会话恢复检索这些资料'"
          @click="toggleLink"
        >
          <i aria-hidden="true"></i>{{ linking ? '切换中…' : linked ? '已关联' : '未关联' }}
        </button>
        <button v-if="documents.length" class="ghost" type="button" :disabled="clearing" @click="clearAll">
          清空
        </button>
        <button class="cta" type="button" :disabled="uploading || !hasSession" @click="pick">
          <UiIcon name="copy" :size="14" />
          {{ uploading ? '上传中…' : '上传文件' }}
        </button>
      </div>
    </header>

    <input ref="fileInput" class="hidden" type="file" :accept="ACCEPT" @change="onFileChange" />

    <div v-if="hasSession && !loading && overview.kb && !linked" class="off-hint">
      当前未关联：文件还在，但本会话的对话不会检索它们。点上面的「未关联」即可恢复。
    </div>

    <!-- 纯对话模式走 responder、不绑工具，这里关联着也查不到：说清楚，别让人白问一轮 -->
    <div v-if="state.chatMode === 'chat'" class="off-hint">
      当前是纯对话模式：这条线不调用任何工具，知识库不会被检索。切到工作模式后自动恢复。
    </div>

    <div v-if="!hasSession" class="hint">
      <span v-if="isMobile" class="empty-mark"><UiIcon name="list" :size="22" /></span>
      <template v-if="isMobile">
        <p class="empty-title">先开一条会话</p>
        <p class="empty-desc">资料是跟着会话走的。去下面的「会话」开一条，再回来传。</p>
      </template>
      <template v-else>先开一条会话，再来传资料。</template>
    </div>

    <div v-else-if="loading" class="hint">正在读取…</div>

    <div v-else-if="!documents.length" class="empty">
      <span v-if="isMobile" class="empty-mark"><UiIcon name="list" :size="22" /></span>
      <p class="empty-title">还没有文件</p>
      <p class="empty-desc">
        支持 PDF、Word（docx）、纯文本与 Markdown，单个不超过 {{ MAX_MB }}MB。
        传完就能在对话里按内容提问，比如「合同里的付款比例是多少」。
      </p>
      <button class="cta" type="button" :disabled="uploading" @click="pick">
        <UiIcon name="copy" :size="14" />选一个文件
      </button>
    </div>

    <ul v-else class="list">
      <li
        v-for="doc in documents"
        :key="doc.id"
        class="row"
        :data-failed="doc.status === 2"
        :data-processing="doc.status === 0"
      >
        <span class="ext">{{ doc.file_ext.toUpperCase() }}</span>
        <span class="meta">
          <span class="name" :title="doc.file_name">{{ doc.file_name }}</span>
          <span class="sub">
            {{ formatSize(doc.file_size) }} ·
            <span v-if="doc.status === 0" class="parsing">
              <i class="spinner" aria-hidden="true"></i>解析中…
            </span>
            <template v-else>{{ statusText(doc) }}</template>
            <template v-if="doc.status === 2 && doc.error_msg">· {{ doc.error_msg }}</template>
          </span>
        </span>
        <button
          class="del"
          type="button"
          title="从知识库里删掉这个文件"
          :disabled="removingId === doc.id"
          @click="removeDoc(doc)"
        >
          ×
        </button>
      </li>
    </ul>

    <p v-if="documents.length" class="foot">
      共 {{ documents.length }} 个文件，其中 {{ readyCount }} 个可检索<template v-if="processingCount">，{{ processingCount }} 个解析中</template>。
    </p>
  </section>
</template>

<style scoped>
.kb {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: var(--s6) var(--s5);
}

/*
 * 标题区和操作区并排，但**允许换行**。
 *
 * 原来这里是死并排：面板只有 372px（去掉内边距 324px），三个胶囊要 242px，
 * 留给说明文字的只剩 66px —— 正文被压成每行 4 个字的竖条，手机上更窄。
 * 给 titles 一个 240px 的 flex-basis：放得下就并排，放不下就整块下沉，
 * 说明文字始终能拿到整行宽度。
 */
.head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--s3) var(--s4);
}

.titles {
  flex: 1 1 240px;
  min-width: 0;
}

.titles h2 {
  font-size: 19px;
  font-weight: 500;
  letter-spacing: -0.01em;
  color: var(--ink);
}

.titles p {
  margin-top: 7px;
  max-width: 46ch;
  font-size: var(--t-xs);
  line-height: 1.7;
  color: var(--muted);
}

.ops {
  display: flex;
  align-items: center;
  gap: var(--s2);
  flex: 0 0 auto;
}

.cta,
.ghost {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 14px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  font-size: var(--t-xs);
  color: var(--ink);
  background: var(--paper);
}

.cta {
  border-color: var(--signal-line);
  color: var(--signal);
}

.cta:hover:not(:disabled),
.ghost:hover:not(:disabled) {
  background: var(--signal-soft);
}

.cta:disabled,
.ghost:disabled {
  opacity: 0.5;
}

/* 关联开关：安静的小胶囊，实心点=关联中，空心点=未关联 */
.link-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  background: var(--paper);
  color: var(--muted);
  font-size: var(--t-xs);
}

.link-toggle i {
  flex: none;
  width: 6px;
  height: 6px;
  border: 1px solid currentColor;
  border-radius: 50%;
}

.link-toggle[data-on='true'] {
  color: var(--signal);
  border-color: var(--signal-line);
}

.link-toggle[data-on='true'] i {
  background: currentColor;
}

.link-toggle:hover:not(:disabled) {
  background: var(--signal-soft);
}

.link-toggle:disabled {
  opacity: 0.5;
}

.off-hint {
  margin-top: var(--s4);
  padding: 9px 12px;
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper-sunken);
  font-size: var(--t-xs);
  line-height: 1.7;
  color: var(--muted);
}

.hidden {
  display: none;
}

.hint {
  margin-top: var(--s5);
  font-size: var(--t-xs);
  color: var(--muted);
}

.empty {
  margin-top: var(--s6);
  padding: var(--s5);
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
}

.empty-title {
  font-size: var(--t-sm);
  color: var(--ink);
}

.empty-desc {
  margin: 7px 0 var(--s4);
  font-size: var(--t-xs);
  line-height: 1.7;
  color: var(--muted);
}

/* 文件行：发丝分隔，不画卡片阴影，和插件面板保持同一张纸的观感 */
.list {
  margin-top: var(--s5);
  border-top: 1px solid var(--rule);
}

.row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 2px;
  border-bottom: 1px solid var(--rule);
}

.ext {
  flex: 0 0 auto;
  min-width: 46px;
  padding: 3px 7px;
  border-radius: var(--r-sm);
  background: var(--paper-sunken);
  color: var(--muted);
  font-size: 10px;
  letter-spacing: 0.04em;
  text-align: center;
}

.row[data-failed='true'] .ext {
  color: var(--alert);
  background: var(--alert-soft);
}

/* 解析中：标签呼吸 + 一行转圈的小环，让人一眼看出「还在跑，不是卡住了」。
   环用 border-top 透明做缺口，1.5px 在 10px 尺寸下比实心圆点更清楚 */
.row[data-processing='true'] .ext {
  color: var(--signal);
  background: var(--signal-soft);
  animation: kb-breath 1.8s ease-in-out infinite;
}

.parsing {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--signal);
}

.spinner {
  width: 10px;
  height: 10px;
  border: 1.5px solid currentColor;
  border-top-color: transparent;
  border-radius: 50%;
  animation: kb-spin 0.8s linear infinite;
}

@keyframes kb-spin {
  to {
    transform: rotate(360deg);
  }
}

@keyframes kb-breath {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.55;
  }
}

.meta {
  display: flex;
  flex-direction: column;
  gap: 3px;
  flex: 1;
  min-width: 0;
}

.name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--t-sm);
  color: var(--ink);
}

.sub {
  font-size: var(--t-xs);
  color: var(--muted);
}

.row[data-failed='true'] .sub {
  color: var(--alert);
}

.del {
  flex: 0 0 auto;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  font-size: 15px;
  line-height: 1;
  color: var(--muted-soft);
}

.del:hover:not(:disabled) {
  color: var(--alert);
  background: var(--alert-soft);
}

.foot {
  margin-top: var(--s4);
  font-size: var(--t-xs);
  color: var(--muted-soft);
}

/* ============================================================
 * 移动端（≤720px）
 *
 * 桌面版是「标题 + 长说明」在左、「三个胶囊」在右的横排。到手机上宽度不够，
 * 两边抢同一行会把说明压成 84px 宽的一列（每行 4 个字），这是最难看的地方。
 * 所以移动端换一套排法，而不是把桌面版缩小：
 *   1. 不重复标题（页头已经有「知识库」）；
 *   2. 操作独占一行，状态在左、上传推到最右；
 *   3. 文件行改顶对齐两段式，长文件名两行截断，删除键放大到 30px。
 * 样式全部挂在 [data-mobile='true'] 下，桌面端一个选择器都不命中。
 * ============================================================ */
.kb[data-mobile='true'] {
  padding: var(--s4);
}

.kb[data-mobile='true'] .head {
  justify-content: flex-start;
}

/* 操作行吃满宽度：三枚胶囊本来只有 254px，剩下 100px 用来把「上传文件」顶到右边 */
.kb[data-mobile='true'] .ops {
  width: 100%;
  gap: 6px;
}

.kb[data-mobile='true'] .ops .cta {
  margin-left: auto;
}

/* 36px 是触屏上「一眼能点中」的下限，桌面保持 32px */
.kb[data-mobile='true'] .cta,
.kb[data-mobile='true'] .ghost,
.kb[data-mobile='true'] .link-toggle {
  height: 36px;
  padding: 0 13px;
  font-size: var(--t-sm);
}

.kb[data-mobile='true'] .off-hint {
  margin-top: var(--s3);
  padding: 10px 12px;
}

.kb[data-mobile='true'] .list {
  margin-top: var(--s4);
}

/*
 * 顶对齐而不是居中：解析失败的说明可能有两三行，居中会把文件类型标签
 * 吊在行中间，看起来像另一个元素的角标。
 */
.kb[data-mobile='true'] .row {
  align-items: flex-start;
  gap: 10px;
  padding: 14px 0;
}

.kb[data-mobile='true'] .ext {
  margin-top: 1px;
  min-width: 44px;
  padding: 3px 6px;
}

/* 文件名在手机上允许两行：一行只剩 200px，长文件名会被截得看不出是什么。
   -webkit-line-clamp 必须配 overflow:hidden，否则既不截断、盒子高度还会塌成 0，
   文字直接溢到下一行上去（实测行与行叠在一起）。 */
.kb[data-mobile='true'] .name {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  white-space: normal;
  line-height: 1.45;
  font-size: var(--t-sm);
}

.kb[data-mobile='true'] .sub {
  margin-top: 2px;
  line-height: 1.5;
  /* 后端把异常原文塞进了 error_msg，里面带本地路径，没有断点会横向撑破 */
  overflow-wrap: anywhere;
}

/*
 * 失败原因在手机上只留两行：完整堆栈是给开发看的，用户只要知道「没入库」。
 * 只在失败行上开 clamp——正常行里有「解析中」那个 inline-flex 小转圈，
 * 套进 -webkit-box 会被拉变形。
 */
.kb[data-mobile='true'] .row[data-failed='true'] .sub {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}

.kb[data-mobile='true'] .del {
  width: 30px;
  height: 30px;
  margin-top: -3px;
  font-size: 17px;
  color: var(--muted);
}

.kb[data-mobile='true'] .foot {
  margin-top: var(--s3);
  padding-bottom: var(--s2);
}

/* 空态：手机上是「第一次打开」的主要界面，居中 + 一个明确的按钮 */
.kb[data-mobile='true'] .empty {
  margin-top: var(--s6);
  padding: var(--s6) var(--s4);
  border-style: dashed;
  text-align: center;
}

.kb[data-mobile='true'] .empty-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  margin-bottom: var(--s3);
  border-radius: 50%;
  background: var(--paper-sunken);
  color: var(--muted);
}

.kb[data-mobile='true'] .empty-title {
  font-size: var(--t-md);
}

.kb[data-mobile='true'] .empty-desc {
  margin: 8px auto var(--s5);
  max-width: 30ch;
  text-align: center;
}

.kb[data-mobile='true'] .empty .cta {
  height: 40px;
  padding: 0 20px;
}

.kb[data-mobile='true'] .hint {
  margin-top: var(--s6);
  text-align: center;
}

.kb[data-mobile='true'] .hint .empty-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  margin-bottom: var(--s3);
  border-radius: 50%;
  background: var(--paper-sunken);
  color: var(--muted);
}

.kb[data-mobile='true'] .hint .empty-title {
  font-size: var(--t-md);
  color: var(--ink);
}

.kb[data-mobile='true'] .hint .empty-desc {
  margin: 8px auto 0;
  max-width: 26ch;
  text-align: center;
}
</style>
