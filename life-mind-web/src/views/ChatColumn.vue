<script setup lang="ts">
/**
 * 对话栏。用户在右、AI 在左：两侧各有自己的一栏，但不套气泡——
 * 这里不是闲聊，是「你说一句，它去改你的日程」，内容本身才是重点。
 * 文本块靠右但仍左对齐（长句右对齐难读），比彩色气泡安静。
 *
 * 滚动策略：只在用户本来就贴着底部时才自动跟随。用户上滑看历史时如果被强行拽回底部，
 * 是这类界面最烦人的一处。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, type ComponentPublicInstance } from 'vue'
import { loadOlder, openKnowledgePage, rewrite, send, setAgentPermission, setChatMode, state, stop, stopAndSend, toast, toggleKbLink, toggleWebSearch } from '../core/store'
import type { UiMessage } from '../core/store'
import type { ChatMode } from '../api/chat'
import ApprovalCard from '../components/ApprovalCard.vue'
import TaskList from '../components/TaskList.vue'
import UiIcon from '../components/UiIcon.vue'
import brandLogo from '../assets/brand/lifemind-logo.png'
import { renderMarkdown } from '../core/markdown'

const draft = ref('')
const boxEl = ref<HTMLTextAreaElement | null>(null)
const streamEl = ref<HTMLElement | null>(null)
const stick = ref(true)
/**
 * 是否已经成功贴到底过。刷新/切会话时历史是异步填进来的：
 * 内容一瞬间从 0 条撑成几十条，浏览器仍停在 scrollTop=0，会先派发一次 scroll 事件。
 * 那次不是用户上滑，若按「距底太远」处理会让 stick 永久变 false，之后就再也不贴底了。
 * 所以在第一次真正滚到底之前，onScroll 一律不改贴底意愿。
 */
let pinnedOnce = false

/** 信任程度菜单：只两档，点开即选；点击外部或选中后收起 */
const permEl = ref<HTMLElement | null>(null)
const permOpen = ref(false)

function pickPermission(value: 'normal' | 'full') {
  setAgentPermission(value)
  permOpen.value = false
}

/** 运行模式菜单：工作 / 纯对话，同样是点开即选、点外部收起 */
const modeEl = ref<HTMLElement | null>(null)
const modeOpen = ref(false)

function pickMode(value: ChatMode) {
  setChatMode(value)
  modeOpen.value = false
}

/**
 * 知识库胶囊：常驻显示，但一个按钮两种含义。
 *
 * - 这个会话已经有资料（后端有 kb 行）→ 切换「本会话要不要检索它」；
 * - 还没有资料 → 弹一条「至少上传一个文件后才能关联」，同时打开知识库页去传。
 *
 * 之前只在有资料时才显示，结果新会话里这枚胶囊整个消失，唯一的入口藏进工作区，
 * 用户根本找不到「关联开关在哪」。宁可多一枚点得动的胶囊，也不要一个看不见的入口。
 *
 * 纯对话模式下它一定用不了：那条线走 responder、不绑任何工具，`search_knowledge_base`
 * 根本调不到。所以和联网同一套口径——按钮留着但压暗，点一下说清怎么用，别让人以为
 * 「已经关联了怎么还查不到」。
 */
const kbLinked = computed(() => state.kbInfo?.enabled === true)
/** 纯对话模式下知识库不可用（联网同理），只做视觉与提示，不改后端关联状态 */
const kbUnusable = computed(() => state.chatMode === 'chat')

const kbTitle = computed(() => {
  if (kbUnusable.value) return '纯对话模式不支持知识库，切到工作模式再用'
  const info = state.kbInfo
  if (!info) return '本会话还没有资料：点一下打开知识库上传，之后对话里可以直接查'
  if (info.enabled) return `本会话已关联知识库（${info.document_count} 个文件），对话里可以直接查`
  return '本会话未关联知识库：文件都还在，只是对话里不再检索，点一下恢复'
})

function onKbPill() {
  // 纯对话先拦：只拦「要用」（上传 / 关联），已经关联的仍允许点掉，
  // 否则用户会被一个既关不掉又用不了的开关困住
  if (kbUnusable.value && !(state.kbInfo?.enabled && state.kbInfo.document_count > 0)) {
    toast('纯对话模式不支持知识库，切到工作模式再用', 'info')
    return
  }
  // 没有库就等于没有可关联的东西：不能静悄悄地把人带走，要先说清「为什么点不亮」，
  // 再顺手把知识库页打开——那是唯一能传文件的地方，光提示一句等于让人自己找路
  if (!state.kbInfo || state.kbInfo.document_count === 0) {
    toast('至少上传一个文件后才能关联知识库', 'error')
    openKnowledgePage()
    return
  }
  void toggleKbLink()
}

/**
 * 上下文占用（展示用近似值）：分母固定为压缩点 4000 的两倍。
 * 数据源是会话列表接口回传的 conversation.context_tokens，每轮结束由 agent 回写；
 * 从 state.sessions 按当前会话取，切会话自然跟着换，不需要额外接口。
 */
const CONTEXT_DISPLAY_MAX = 8000
const contextTokens = computed(() =>
  state.sessions.find((s) => s.id === state.sessionId)?.context_tokens ?? 0,
)
const contextRatio = computed(() =>
  Math.min(1, Math.max(0, contextTokens.value / CONTEXT_DISPLAY_MAX)),
)
const contextPercent = computed(() => Math.round(contextRatio.value * 100))
const contextPercentText = computed(() => (contextRatio.value * 100).toFixed(1))

/** 悬浮提示里按 K 显示，和常见 IDE 的用量提示一致 */
function formatK(n: number): string {
  return `${(n / 1000).toFixed(1)}K`
}

function onDocPointerDown(event: PointerEvent) {
  const target = event.target as Node
  if (permOpen.value && !permEl.value?.contains(target)) permOpen.value = false
  if (modeOpen.value && !modeEl.value?.contains(target)) modeOpen.value = false
}

/**
 * 改写一条历史消息（时间回溯）。
 *
 * 只有 id 不为空的消息能改：id 来自后端，是回溯接口要的 message_id；
 * 本次刚发出去、还没从后端读回来的消息在本地是临时键，改不了。
 * 点了「改写」不直接提交，先把这条换成输入框——它会删掉这条之后的所有内容，值得再看一眼。
 */
const rewriting = ref<{ id: number; text: string } | null>(null)
const rewritingBusy = ref(false)

/**
 * 改写框默认固定两行高；内容变长时自动长到上限，再长就在框内滚动。
 * 不允许手动拉伸，否则一长条会把整屏消息顶走。
 */
const REWRITE_MIN_HEIGHT = 56
const REWRITE_MAX_HEIGHT = 240
const rewriteBoxEl = ref<HTMLTextAreaElement | null>(null)

// 改写框在 v-for 里，字符串 ref 会被 Vue 收成数组；用函数 ref 直接拿到当前那一个元素
function setRewriteBoxEl(el: Element | ComponentPublicInstance | null) {
  rewriteBoxEl.value = el instanceof HTMLTextAreaElement ? el : null
}

function fitRewriteBox() {
  const el = rewriteBoxEl.value
  if (!el) return
  el.style.height = 'auto'
  const need = el.scrollHeight
  el.style.height = `${Math.max(REWRITE_MIN_HEIGHT, Math.min(need, REWRITE_MAX_HEIGHT))}px`
  el.style.overflowY = need > REWRITE_MAX_HEIGHT ? 'auto' : 'hidden'
}

watch(() => rewriting.value?.text, () => void nextTick(fitRewriteBox))

function startRewrite(message: UiMessage) {
  if (state.streaming || message.id === null) return
  rewriting.value = { id: message.id, text: message.content }
}

function cancelRewrite() {
  rewriting.value = null
}

async function submitRewrite() {
  const target = rewriting.value
  if (!target || rewritingBusy.value) return
  const text = target.text.trim()
  if (!text) return toast('内容不能为空', 'error')
  rewritingBusy.value = true
  try {
    stick.value = true // 用户主动重新生成，回到贴底看新结果
    await rewrite(target.id, text)
    rewriting.value = null
  } finally {
    rewritingBusy.value = false
  }
}

// 换会话时把改名、改写这些临时态一起收起来，并回到最新消息（不管上个会话滚到哪）
watch(() => state.sessionId, () => {
  rewriting.value = null
  stick.value = true
  pinnedOnce = false
  beginSettle(1000)
  void scrollToEnd(true)
})

// 历史是异步拉回来的：这一刻容器还是空的，上面那次 force 滚了个空。
// 消息从「没有」变成「有」时再强制贴底一次——刷新后落回最新一条靠的就是这里。
watch(() => state.messages.length, (len, prev) => {
  if (len === 0) {
    pinnedOnce = false
    return
  }
  if (prev) return // 往上翻历史（len 变大）和流式新增都不该抢滚动位置
  stick.value = true
  pinnedOnce = false
  beginSettle(1200)
  void nextTick(() => {
    scrollToEnd(true)
    // markdown 渲染、中文换行、任务行挂载会二次撑高，隔一拍再补一次
    window.setTimeout(() => scrollToEnd(true), 60)
  })
})

/** AI 用品牌标，用户用账号首字母——和顶栏头像同一套口径 */
const userInitial = computed(() => (state.account || '我').trim().charAt(0).toUpperCase())

/**
 * 时间分隔条（仿微信）：相邻两条消息隔得久，就在后一条上方插一条居中的时间。
 * 阈值取 1 小时——同一段连续对话不打扰，隔了一两个小时再提示一次。
 * 后端 create_time 是不带时区的 ISO、本地新建的是带 Z 的 UTC，浏览器都能正确解析成本地时区。
 */
const TIME_GAP_MS = 60 * 60 * 1000

function parseMsgTime(raw: string | null | undefined): number | null {
  if (!raw) return null
  const t = new Date(raw).getTime()
  return Number.isFinite(t) ? t : null
}

function startOfDay(ts: number): number {
  const d = new Date(ts)
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}

function formatTimeMark(ts: number): string {
  const d = new Date(ts)
  const hm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  const daysAgo = Math.round((startOfDay(Date.now()) - startOfDay(ts)) / 86400000)
  if (daysAgo <= 0) return hm
  if (daysAgo === 1) return `昨天 ${hm}`
  if (daysAgo < 7) return `${['周日', '周一', '周二', '周三', '周四', '周五', '周六'][d.getDay()]} ${hm}`
  if (d.getFullYear() === new Date().getFullYear()) return `${d.getMonth() + 1}月${d.getDate()}日 ${hm}`
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${hm}`
}

/** key → 要显示的时间文案。首条恒显示；之后仅在间隔达阈值或跨天时显示 */
const timeMarks = computed<Record<string, string>>(() => {
  const marks: Record<string, string> = {}
  let prev: number | null = null
  for (const m of state.messages) {
    const ts = parseMsgTime(m.createTime)
    if (ts === null) {
      // 老数据没有时间字段：不插条，也别让它的存在打乱相邻判断
      continue
    }
    if (prev === null || ts - prev >= TIME_GAP_MS || startOfDay(ts) !== startOfDay(prev)) {
      marks[m.key] = formatTimeMark(ts)
    }
    prev = ts
  }
  return marks
})

/**
 * 首个字出来之前的等待态。纯静态文案会让人以为卡住了，
 * 用跳点 + 轮播的中性提示告诉用户「还在干活」，但不承诺具体在做哪一步。
 */
const THINKING_HINTS = ['正在理解你的问题', '正在梳理相关信息', '正在组织回答']
const thinkingStep = ref(0)
/**
 * 停止按钮的说明：两种禁用原因要分开说。
 * - 工具确认卡挂着：这时候停会把确认链打断，必须先选同意/拒绝；
 * - 刚发出去 0.5 秒内：服务端此刻正在清上一轮残留的停止信号，这时点的停止会被吃掉。
 */
const stopHint = computed(() => {
  if (state.stopping) return '正在中断…'
  if (state.pending) return '请先完成工具确认'
  if (state.stopLocked) return '正在开始生成，稍等一下'
  return '停止生成'
})
const waitingFirstToken = computed(() =>
  state.messages.some((m) => m.role === 'assistant' && m.streaming && !m.content),
)
let thinkingTimer: number | undefined

watch(
  waitingFirstToken,
  (waiting) => {
    if (thinkingTimer !== undefined) {
      window.clearInterval(thinkingTimer)
      thinkingTimer = undefined
    }
    if (!waiting) return
    thinkingStep.value = 0
    thinkingTimer = window.setInterval(() => {
      thinkingStep.value = (thinkingStep.value + 1) % THINKING_HINTS.length
    }, 2600)
  },
  { immediate: true },
)

/**
 * 一键复制这条消息的原文。AI 回复复制的是 markdown 源，粘到别处不丢格式；
 * 用户消息就是原话。剪贴板 API 在非安全上下文可能不可用，降级到 execCommand。
 */
async function copyMessage(message: UiMessage) {
  const text = message.content
  if (!text) return
  // 先试现代剪贴板 API；它抛错（非安全上下文、无权限）时再降级到 execCommand。
  // 两条路都走不通才提示手动复制。
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
      toast('已复制')
      return
    }
  } catch {
    /* 落到下面的 execCommand */
  }
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    if (!ok) throw new Error('copy failed')
    toast('已复制')
  } catch {
    toast('复制失败，请手动选择文本', 'error')
  }
}

const bodyEl = ref<HTMLElement | null>(null)
// 程序贴底也会触发 scroll 事件，用它区分「用户主动上滑」和「我们自己滚到底」
let programmatic = false
let programmaticTimer: number | null = null

function markProgrammatic() {
  programmatic = true
  if (programmaticTimer !== null) window.clearTimeout(programmaticTimer)
  // scroll 事件是异步派发的，留一帧再解除标记
  programmaticTimer = window.setTimeout(() => { programmatic = false }, 80)
}

/**
 * 开场锚定期。刷新恢复时浏览器会把滚动容器的 scrollTop 还原成上次的值（往往是 0），
 * 这个还原可能晚于我们的任何一次 rAF 补滚，而且不一定派发 scroll 事件——
 * 光靠「首次贴底前不改 stick」挡不住它。所以在刚挂载 / 刚切会话 / 历史刚到达的一小段时间内，
 * 定时把位置拉回底部，期间任何「跑到上面去」的滚动都当作浏览器恢复而不是用户操作。
 */
let settleUntil = 0
let settleTimers: number[] = []

function beginSettle(ms = 1400) {
  settleUntil = Date.now() + ms
  for (const t of settleTimers) window.clearTimeout(t)
  // 浏览器恢复的时机不固定（load 之后、字体就绪之后都可能），多补几拍把它压过去
  settleTimers = [0, 60, 160, 300, 520, 800, 1200].map((d) =>
    window.setTimeout(() => scrollToEnd(true), d),
  )
}

/* ---- 上滑自动翻历史 ---------------------------------------------------- */
const olderBusy = ref(false)
// 并发闸：一次上滑会连发好几个 scroll，不加锁会用同一个 before_id 重复请求
let olderLoading = false

/**
 * 滚到接近顶部就补上一页。
 * 关键是插入后的锚定：往数组前面插内容时 scrollTop 数值不变，视觉上却被推下去一屏，
 * 所以插入前记下 scrollHeight，插入后把新增高度补进 scrollTop，视口就钉在原地不动。
 */
async function loadOlderAuto() {
  const el = streamEl.value
  if (!el || olderLoading) return
  if (!state.historyHasMore || !state.historyCursor) return
  if (el.scrollTop > 80) return
  olderLoading = true
  olderBusy.value = true
  const prevHeight = el.scrollHeight
  const prevTop = el.scrollTop
  try {
    await loadOlder()
    await nextTick()
    const grown = el.scrollHeight - prevHeight
    if (grown > 0) {
      markProgrammatic()
      el.scrollTop = prevTop + grown
    }
  } catch {
    // loadOlder 内部已经 toast 过，这里只负责解锁
  } finally {
    olderLoading = false
    olderBusy.value = false
  }
}

/**
 * 首屏兜底：消息少到不足一屏时没有滚动条，也就没有 scroll 事件可用，
 * 但历史可能还没取完。内容不溢出就继续往前补，最多 5 次，防异常时死循环。
 */
async function fillViewport() {
  for (let i = 0; i < 5; i += 1) {
    const el = streamEl.value
    if (!el) return
    if (!state.historyHasMore || !state.historyCursor) return
    if (el.scrollHeight > el.clientHeight + 24) return
    const before = el.scrollHeight
    try {
      await loadOlder()
    } catch {
      return
    }
    await nextTick()
    if (el.scrollHeight <= before) return
  }
}

function onScroll() {
  // 自己滚的，不改贴底意愿
  if (programmatic) return
  const el = streamEl.value
  if (!el) return
  // 开场窗口内：位置突然跑到上面去是浏览器恢复造成的，直接纠正
  if (Date.now() < settleUntil) {
    stick.value = true
    scrollToEnd(true)
    return
  }
  // 首次贴底之前：历史正在填，这类 scroll 一律不当成用户上滑
  if (!pinnedOnce) {
    stick.value = true
    return
  }
  // 距底 60px 内算「贴着底部」。留一点余量，避免中文换行、任务行出现时抖动误判
  stick.value = el.scrollHeight - el.scrollTop - el.clientHeight < 60
  // 翻到顶附近就把上一页自动补上，用户不需要点任何按钮
  if (el.scrollTop < 80) void loadOlderAuto()
}

/** 把视图拉到最新一条。force 用于切会话/主动发消息：无视之前是否滚过，一律回到底部 */
function scrollToEnd(force = false) {
  const el = streamEl.value
  if (!el) return
  if (!force && !stick.value) return
  markProgrammatic()
  el.scrollTop = el.scrollHeight
  // 内容确实溢出时才算真的贴到了底；空会话滚不动，不能拿它当「已贴底」
  if (el.scrollHeight > el.clientHeight) pinnedOnce = true
  // 本帧之后高度还可能再变：中文换行重排、任务行挂载、输入框撑高把视口压矮。
  // 下一帧补一次即可，不做循环——避免和用户上滑抢控制权。
  requestAnimationFrame(() => {
    const box = streamEl.value
    if (!box) return
    if (!force && !stick.value) return
    markProgrammatic()
    box.scrollTop = box.scrollHeight
    if (box.scrollHeight > box.clientHeight) pinnedOnce = true
  })
}

// 内容高度一变就贴底——这是可靠的关键。
// 只盯 content.length 的 watch 在「一帧塞进大段文本」时会漏：watch 只触发一次，
// nextTick 时中文换行、任务行尚未把高度撑到最终值，之后没有第二次触发，最后一条就被留在输入框下面。
// ResizeObserver 观察内容容器的真实高度，任何一次布局增长（文本、换行、任务行）都会回调。
let ro: ResizeObserver | null = null

// 注意：刷新时 .stream 被 chatLoading 的 v-if 挡着，是不存在的——
// onMounted 里拿到的 streamEl/bodyEl 都是 null，那时建 RO 会直接落空，
// 等消息渲染出来就再没人贴底了（表现为刷新后停在最上面）。
// 所以这里盯元素本身出现：v-if 一放开就装监听并钉到底。
watch(
  [streamEl, bodyEl],
  ([stream, body]) => {
    ro?.disconnect()
    ro = null
    if (!stream || !body) return
    if (typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(() => scrollToEnd())
      ro.observe(body)
      // 视口本身变矮时（输入框撑高、操作行换行）也要重新贴底，
      // 否则内容没变、可视区变小，最后一条会被压在下面露不出来
      ro.observe(stream)
    }
    pinnedOnce = false
    stick.value = true
    beginSettle()
    scrollToEnd(true)
  },
  { flush: 'post' },
)

onMounted(() => {
  document.addEventListener('pointerdown', onDocPointerDown)
  // 刷新恢复时别让浏览器还原文档滚动，位置由我们自己钉到最新一条
  if ('scrollRestoration' in history) history.scrollRestoration = 'manual'
  // 开场锚定：刷新后历史异步到达 + 浏览器延迟还原滚动位置，这一小段时间由我们接管
  beginSettle()
  scrollToEnd(true)
})

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onDocPointerDown)
  ro?.disconnect()
  ro = null
  for (const t of settleTimers) window.clearTimeout(t)
  settleTimers = []
  if (programmaticTimer !== null) window.clearTimeout(programmaticTimer)
  if (thinkingTimer !== undefined) window.clearInterval(thinkingTimer)
})

// 末尾消息 key 变化（用户发出、AI 回复、流式首帧）：交给 RO + 这里双保险。
// loadOlder 往数组前面插历史、末尾那条不变，不会触发，看历史时位置保持不动。
watch(
  () => state.messages[state.messages.length - 1]?.key ?? null,
  () =>
    nextTick(() => {
      scrollToEnd()
      // 消息不够一屏时没有滚动条，上滑加载永远触发不了，这里先把视口填满
      void fillViewport()
    }),
)

/**
 * 流式输出期间用户已经打了字：这颗钮先停、再发。
 * 两个动作必须串行——后端新一轮入口会清掉上一轮残留的停止信号，
 * 并行发会把中断信号吃掉，两条流写同一条 thread。等多久、能不能等，全在 store 里。
 */
const stopSendBusy = ref(false)

/** 清空草稿并把输入框收回单行高度：高度是内联 style，清空不会自己退回去 */
function clearDraft() {
  draft.value = ''
  void nextTick(() => {
    const el = boxEl.value
    if (el) el.style.height = 'auto'
  })
}

function submit() {
  const text = draft.value.trim()
  if (!text) return
  if (state.streaming) {
    void submitStopAndSend()
    return
  }
  clearDraft()
  stick.value = true
  void send(text)
}

async function submitStopAndSend() {
  const text = draft.value.trim()
  if (!text || stopSendBusy.value || state.stopping) return
  stopSendBusy.value = true
  try {
    // 发出了才清草稿：没等上一轮收尾时它得留在框里，用户再点一次就行
    if (await stopAndSend(text)) {
      clearDraft()
      stick.value = true
    }
  } finally {
    stopSendBusy.value = false
  }
}

function onKeydown(event: KeyboardEvent) {
  // Enter 发送，Shift+Enter 换行。中文输入法组字时的 Enter 不能当发送
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    submit()
  }
}

/** 输入框自动长高，超过上限就停住、交给框内滚动（与 CSS 的 max-height 保持一致） */
const BOX_MAX_HEIGHT = 180

function autoGrow(event: Event) {
  const el = event.target as HTMLTextAreaElement
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, BOX_MAX_HEIGHT)}px`
}
</script>

<template>
  <section class="chat">
    <!-- 刷新后后端还没回数据时，空 messages 不是「欢迎页」，先给一个明确的加载态 -->
    <div v-if="state.chatLoading" class="chat-loading" aria-live="polite">
      <span class="loading-mark" aria-hidden="true"></span>
      <span>正在载入对话…</span>
    </div>

    <template v-else>
    <div ref="streamEl" class="stream" @scroll="onScroll">
      <!-- 自动翻历史时的顶部提示。sticky + 零高：贴在滚动口顶部，但不占内容高度，
           插入更早的消息时不会因为提示出现/消失而多跳一次 -->
      <div v-if="olderBusy" class="older-hint" aria-live="polite">
        <span class="older-pill">
          <span class="loading-mark" aria-hidden="true"></span>
          正在加载更早的消息…
        </span>
      </div>
     <div ref="bodyEl" class="stream-body">
      <div v-if="!state.messages.length" class="intro">
        <h1>说一件事，它替你去记。</h1>
        <p class="intro-lede">
          日程、待办、提醒和备忘都收在工作区里。说清楚什么时候、做什么，它会把要做的事摆出来问你，确认后再落库。
        </p>
      </div>

      <template v-for="message in state.messages" :key="message.key">
      <!-- 时间分隔：仿微信，隔久了才出现，夹在两条消息之间居中显示 -->
      <div v-if="timeMarks[message.key]" class="time-mark">{{ timeMarks[message.key] }}</div>
      <article
        class="turn"
        :data-role="message.role"
      >
        <span class="avatar" :title="message.role === 'user' ? '你' : 'LifeMind'">
          <img v-if="message.role === 'assistant'" :src="brandLogo" alt="LifeMind" />
          <template v-else>{{ userInitial }}</template>
        </span>
        <div class="body">
          <!-- 改写态：行内编辑面板，两个动作收在面板右下角 -->
          <template v-if="rewriting && rewriting.id === message.id">
            <div class="rewrite-panel">
              <textarea
                :ref="setRewriteBoxEl"
                v-model="rewriting.text"
                class="rewrite-box"
                @input="fitRewriteBox"
              ></textarea>
              <div class="rewrite-acts">
                <span class="warn">会删掉这条之后的内容，重新生成</span>
                <button class="btn btn-text" type="button" :disabled="rewritingBusy" @click="cancelRewrite">
                  取消
                </button>
                <button class="btn btn-primary" type="button" :disabled="rewritingBusy" @click="submitRewrite">
                  {{ rewritingBusy ? '重新生成中…' : '重新生成' }}
                </button>
              </div>
            </div>
          </template>

          <template v-else>
            <!-- 这一轮排了哪几步、每条走到哪：生成中自动展开，回复结束后收起，可再点开 -->
            <TaskList
              v-if="message.role === 'assistant' && message.tasks?.length"
              :tasks="message.tasks"
              :streaming="message.streaming"
            />
            <!-- AI 回复按 markdown 渲染（串行逐帧更新已修，格式随字长出来）；用户原话保持纯文本 -->
            <div
              v-if="message.content && message.role === 'assistant'"
              class="md"
              v-html="renderMarkdown(message.content)"
            ></div>
            <template v-else-if="message.content">{{ message.content }}</template>
            <!-- 确认卡挂着时不显示「正在梳理相关信息」：图已经停在等人批准，
                 再播进度文案会让用户以为它还在跑，而卡片又在等他点 -->
            <span v-else-if="message.streaming && !state.pending" class="thinking" role="status" aria-label="正在生成回复">
              <span class="thinking-dots" aria-hidden="true"><i></i><i></i><i></i></span>
              <span :key="thinkingStep" class="thinking-text" aria-hidden="true">{{ THINKING_HINTS[thinkingStep] }}</span>
            </span>
            <span v-if="message.streaming && message.content" class="caret" aria-hidden="true"></span>
            <!-- 消息操作条：每条都有一键复制；用户消息额外有改写。悬停才显，不抢阅读 -->
            <div v-if="message.content && !message.streaming" class="msg-actions">
              <button
                class="msg-icon"
                type="button"
                title="复制这条内容"
                aria-label="复制这条内容"
                @click="copyMessage(message)"
              >
                <UiIcon name="copy" :size="14" />
              </button>
              <button
                v-if="message.role === 'user' && message.id !== null && !state.streaming"
                class="msg-icon"
                type="button"
                title="改写这句话，从这一句重新生成"
                aria-label="改写这句话"
                @click="startRewrite(message)"
              >
                <UiIcon name="edit" :size="14" />
              </button>
            </div>
          </template>
        </div>
      </article>
      </template>

      <!-- 工具进度：成对出现，跑完就消失。不写「第几步」，因为任务是动态生成的，编号会跳 -->
      <ul v-if="state.liveTools.length" class="tools" aria-live="polite">
        <li v-for="tool in state.liveTools" :key="tool.id" class="tool">
          <span class="pulse" aria-hidden="true"></span>
          {{ tool.action }}
        </li>
      </ul>

      <ApprovalCard v-if="state.pending" />
     </div>
    </div>

    <form class="composer" @submit.prevent="submit">
      <!-- 输入框一整条圆角容器：上面留输入空间，操作组与发送钮收在框内底部，不再单独占一行 -->
      <div class="input-shell" :data-streaming="state.streaming">
        <textarea
          ref="boxEl"
          v-model="draft"
          class="box"
          rows="1"
          :placeholder="state.streaming
            ? '可以先接着打，Enter 会中断并发送'
            : '说点什么，比如「明天三点提醒我」'"
          @keydown="onKeydown"
          @input="autoGrow"
        ></textarea>

        <div class="shell-foot">
          <div class="left-ops">
            <!-- 运行模式：纯对话下后端不建任务、不动组件，是硬开关，不靠模型自觉 -->
            <!-- 高亮类名不能用 chat：本文件根容器已有 .chat（带 flex-direction:column），会串样式 -->
            <div ref="modeEl" class="perm-picker">
              <button
                class="mode-toggle"
                :class="{ 'is-chat': state.chatMode === 'chat' }"
                type="button"
                aria-haspopup="menu"
                :aria-expanded="modeOpen"
                :title="state.chatMode === 'chat' ? '纯对话模式：只聊天不执行任务' : '工作模式：该建任务就建任务'"
                @click="modeOpen = !modeOpen"
              >
                <UiIcon :name="state.chatMode === 'chat' ? 'feedback' : 'apps'" :size="15" />
                <span>{{ state.chatMode === 'chat' ? '纯对话' : '工作' }}</span>
              </button>
              <div v-if="modeOpen" class="perm-menu" role="menu">
                <button
                  type="button"
                  role="menuitem"
                  :class="{ active: state.chatMode === 'work' }"
                  @click="pickMode('work')"
                >
                  <UiIcon name="apps" :size="13" />
                  <span>工作模式</span>
                  <UiIcon v-if="state.chatMode === 'work'" name="check" :size="13" class="perm-mark" />
                </button>
                <button
                  type="button"
                  role="menuitem"
                  :class="{ active: state.chatMode === 'chat' }"
                  @click="pickMode('chat')"
                >
                  <UiIcon name="feedback" :size="13" />
                  <span>纯对话模式</span>
                  <UiIcon v-if="state.chatMode === 'chat'" name="check" :size="13" class="perm-mark" />
                </button>
              </div>
            </div>

            <button
              class="web-toggle"
              :class="{ on: state.webSearch, muted: state.chatMode === 'chat' && !state.webSearch }"
              type="button"
              :aria-pressed="state.webSearch"
              :title="state.chatMode === 'chat'
                ? '纯对话模式不支持联网，切到工作模式可开启'
                : state.webSearch ? '本会话联网已开启，可用搜索查最新信息' : '本会话联网已关闭，点一下开启'"
              @click="toggleWebSearch"
            >
              <UiIcon name="globe" :size="15" />
              <span>联网</span>
            </button>

            <!-- 知识库：项目自带能力，不是可启停的插件，所以和联网并排放在「本会话能力」这一组。
                 常驻显示（哪怕这个会话还没传过文件），没资料时点它是「去传资料」 -->
            <button
              class="kb-toggle"
              :class="{ on: kbLinked, idle: !state.kbInfo, muted: kbUnusable }"
              type="button"
              :aria-pressed="kbLinked"
              :title="kbTitle"
              @click="onKbPill"
            >
              <UiIcon name="list" :size="14" />
              <span>知识库</span>
            </button>

            <!-- 信任程度按会话独立；full 下敏感工具不弹确认卡直接执行 -->
            <div ref="permEl" class="perm-picker">
              <button
                class="perm-toggle"
                :class="{ trust: state.agentPermission === 'full' }"
                type="button"
                aria-haspopup="menu"
                :aria-expanded="permOpen"
                :title="state.agentPermission === 'full' ? '本会话完全信任，敏感操作直接执行' : '本会话每次敏感操作需确认'"
                @click="permOpen = !permOpen"
              >
                <UiIcon :name="state.agentPermission === 'full' ? 'check' : 'list'" :size="14" />
                <span>{{ state.agentPermission === 'full' ? '完全信任' : '需确认' }}</span>
              </button>
              <div v-if="permOpen" class="perm-menu" role="menu">
                <button
                  type="button"
                  role="menuitem"
                  :class="{ active: state.agentPermission === 'normal' }"
                  @click="pickPermission('normal')"
                >
                  <UiIcon name="list" :size="13" />
                  <span>每次确认</span>
                  <UiIcon v-if="state.agentPermission === 'normal'" name="check" :size="13" class="perm-mark" />
                </button>
                <button
                  type="button"
                  role="menuitem"
                  :class="{ active: state.agentPermission === 'full' }"
                  @click="pickPermission('full')"
                >
                  <UiIcon name="check" :size="13" />
                  <span>完全信任</span>
                  <UiIcon v-if="state.agentPermission === 'full'" name="check" :size="13" class="perm-mark" />
                </button>
              </div>
            </div>

            <!-- 上下文占用：常驻小圆环，悬浮展开用量提示；分母 = 压缩点 4000 × 2 -->
            <div class="context-meter" :data-warn="contextPercent >= 80">
              <span
                class="context-ring"
                role="img"
                :aria-label="`上下文已使用 ${contextPercentText}%`"
                :style="{ '--used': (contextRatio * 100) + '%' }"
              ></span>
              <span class="context-tip" role="tooltip">
                {{ contextPercentText }}% · {{ formatK(contextTokens) }} / {{ formatK(CONTEXT_DISPLAY_MAX) }} 上下文已使用
              </span>
            </div>
          </div>

          <!-- 流式中已经打了字：同一颗钮改成「中断并发送」，点一下先停再发 -->
          <button
            v-if="state.streaming && draft.trim()"
            class="stop-send"
            :class="{ 'is-stopping': state.stopping }"
            type="button"
            :disabled="!!state.pending || state.stopLocked || state.stopping"
            :title="state.pending
              ? '请先完成工具确认'
              : state.stopping ? '正在中断，随后自动发送' : '中断这条回复，并发送这句话'"
            :aria-label="state.stopping ? '正在中断，随后自动发送' : '中断并发送'"
            @click="submitStopAndSend"
          >
            <span class="ss-glyph" aria-hidden="true">
              <!-- |▶ ：竖条=结束这一条，三角=接着发出去，一个符号说完两个动作 -->
              <svg class="ss-skip" viewBox="0 0 16 16">
                <rect x="2.2" y="2.6" width="2.2" height="10.8" rx="1.1" />
                <path d="M7.2 4.2 L12.8 8 L7.2 11.8 Z" />
              </svg>
              <span class="ss-ring" />
            </span>
            <span class="ss-label">{{ state.stopping ? '正在中断…' : '中断并发送' }}</span>
          </button>
          <button
            v-else-if="state.streaming"
            class="send-icon stop"
            :class="{ 'is-stopping': state.stopping }"
            type="button"
            :disabled="!!state.pending || state.stopLocked || state.stopping"
            :title="stopHint"
            :aria-label="stopHint"
            @click="stop"
          >
            <span class="stop-core">
              <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="4.5" y="4.5" width="11" height="11" rx="2.5" /></svg>
            </span>
            <span class="stop-ring" aria-hidden="true" />
          </button>
          <button
            v-else
            class="send-icon"
            type="submit"
            title="发送（Enter）"
            aria-label="发送"
            :disabled="!draft.trim()"
          >
            <UiIcon name="send" :size="16" />
          </button>
        </div>
      </div>
    </form>
    </template>
  </section>
</template>

<style scoped>
.chat {
  position: relative;
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
}

/* 内容列居中：宽屏不散开，窄屏至少留 24px。左右用同一个表达式，滚动条出现时也不歪。
   .stream 是唯一的滚动容器；.stream-body 包住全部内容，高度随消息真实增长，
   由 ResizeObserver 观察它来贴底——比盯 content.length 可靠（大帧/换行/任务行都能捕获）。
   消息从顶部往下正常排列（主流网页对话式）：不贴底、不撑杆。只有内容超过一屏时，
   scrollToEnd 才会把它滚到最新一条；消息少时 scrollTop=0，自然停在顶部。 */
.stream {
  flex: 1;
  overflow-y: auto;
  /* 操作组已在中间列顶部单独占一行，这里只留常规上间距；底部留出一段空白，
     流式输出时最后一行文字和输入框之间始终有呼吸，不会贴着框上沿 */
  padding: var(--s6) max(var(--s5), calc((100% - 760px) / 2)) calc(var(--s6) + var(--s3));
  overflow-anchor: none;
}

/* 普通块级容器：消息从顶部排列。min-height 让空态 intro 能垂直居中 */
.stream-body {
  min-height: 100%;
}

/* 空态欢迎语垂直居中；有消息时它不渲染，不影响消息的顶部对齐 */
.intro {
  display: flex;
  flex-direction: column;
  justify-content: center;
  min-height: 100%;
  padding-top: var(--s5);
}

.intro h1 {
  font-size: 28px;
  font-weight: 500;
  line-height: 1.35;
  letter-spacing: -0.02em;
}

.intro h1::before {
  content: '';
  display: block;
  width: 28px;
  height: 2px;
  margin-bottom: var(--s5);
  background: var(--signal);
}

.intro-lede {
  margin-top: var(--s4);
  color: var(--ink-soft);
  font-size: var(--t-md);
  line-height: 1.8;
}

/* 刷新后数据未就绪时的加载态：居中一小段，不闪欢迎页 */
.chat-loading {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--muted);
  font-size: var(--t-sm);
}

.loading-mark {
  width: 14px;
  height: 14px;
  border: 2px solid var(--rule-strong);
  border-top-color: var(--signal);
  border-radius: 50%;
  animation: chat-loading-spin 0.8s linear infinite;
}

@keyframes chat-loading-spin {
  to { transform: rotate(360deg); }
}

/* 顶部「正在加载更早的消息」提示。
   sticky 让它贴在滚动口顶部而不是跟着内容滚走；高度为 0 所以不占内容高度，
   提示出现/消失都不会让 scrollHeight 变化，插入时的锚定就不会被它打乱。 */
.older-hint {
  position: sticky;
  top: 0;
  z-index: 2;
  display: flex;
  justify-content: center;
  height: 0;
  pointer-events: none;
}

.older-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 2px;
  padding: 3px 10px 3px 8px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  background: var(--paper-raised);
  color: var(--muted);
  font-size: var(--t-xs);
  line-height: 1.6;
  box-shadow: 0 1px 4px rgb(0 0 0 / 4%);
}

.older-pill .loading-mark {
  width: 11px;
  height: 11px;
  border-width: 1.5px;
}

/* 时间分隔：仿微信的浅灰小胶囊，居中、不抢消息。上下留出比普通消息更多的空 */
.time-mark {
  /* stream-body 是普通块容器，align-self 不生效——靠 fit-content + 左右 auto 居中 */
  width: fit-content;
  margin: var(--s4) auto var(--s2);
  padding: 2px 9px;
  border-radius: var(--r-pill);
  background: var(--paper-sunken);
  color: var(--muted);
  font-size: var(--t-xs);
  line-height: 1.6;
  letter-spacing: 0.02em;
}

/* 头像在正文侧边，不在上方——消息谁说的靠位置和头像就够，不必再占一行标签 */
.turn {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: var(--s4) 0;
  flex: 0 0 auto;
}

/* AI 头像在左、用户头像在右；正文跟随各自一侧 */
.turn[data-role='user'] {
  flex-direction: row-reverse;
}

.avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
  margin-top: 3px;
  border-radius: 50%;
  font-size: var(--t-xs);
  font-weight: 500;
  line-height: 1;
}

.avatar img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.turn[data-role='assistant'] .avatar {
  background: var(--signal-soft);
}

.turn[data-role='user'] .avatar {
  background: var(--signal);
  color: var(--on-signal);
}

.body {
  /* 限制宽度，长消息不铺满整栏；块靠右，但内部文字仍左对齐 */
  max-width: min(88%, 620px);
  font-size: 16px;
  line-height: 1.75;
  color: var(--ink);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.turn[data-role='user'] .body {
  color: var(--ink-soft);
}

/* Markdown 正文样式已移到 styles/markdown.css：v-html 插入的节点拿不到 scoped
   的 data-v 属性，留在这里的规则一条都不会生效（列表曾因此没有圆点与缩进）。 */

.thinking {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: var(--t-sm);
}

.thinking-dots {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 1em;
}

.thinking-dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--signal);
  animation: think-bounce 1.2s var(--ease) infinite;
}

.thinking-dots i:nth-child(2) { animation-delay: 0.15s; }
.thinking-dots i:nth-child(3) { animation-delay: 0.3s; }

@keyframes think-bounce {
  0%, 60%, 100% { transform: translateY(0); opacity: 0.32; }
  30% { transform: translateY(-4px); opacity: 1; }
}

.thinking-text {
  animation: think-in 0.45s var(--ease);
}

@keyframes think-in {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: none; }
}

@media (prefers-reduced-motion: reduce) {
  .thinking-dots i,
  .thinking-text { animation: none; }
}

/* 光标只在一个地方出现：正在长出来的那句末尾 */
.caret {
  display: inline-block;
  width: 2px;
  height: 1em;
  margin-left: 2px;
  vertical-align: -0.15em;
  background: var(--signal);
  animation: blink 1s steps(2, start) infinite;
}

@keyframes blink {
  to {
    visibility: hidden;
  }
}

.tools {
  display: flex;
  flex-wrap: wrap;
  gap: var(--s2);
  padding: var(--s2) 0 var(--s4);
  flex: 0 0 auto;
}

.tool {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border: 1px solid var(--rule);
  border-radius: 999px;
  font-size: var(--t-xs);
  color: var(--muted);
}

.pulse {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--signal);
  animation: breathe 1.4s var(--ease) infinite;
}

@keyframes breathe {
  0%,
  100% {
    opacity: 0.25;
  }
  50% {
    opacity: 1;
  }
}

.composer {
  /* 操作组已经收进输入框内部，这里只需要和消息区之间的边距 */
  padding: var(--s4) max(var(--s5), calc((100% - 760px) / 2)) var(--s4);
  border-top: 1px solid var(--rule);
  background: var(--paper);
}

/* 胶囊行只许一行：折行后「需确认」会单独掉到第二行、把发送键顶歪，比挤一点更难看。
   宽度不够时由窄屏断点先收图标再收内边距（见文件末尾），不靠 flex-wrap 兜底 */
.left-ops {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: var(--s2);
  min-width: 0;
}

.left-ops .btn-text {
  padding: 0;
  font-size: var(--t-xs);
  color: var(--muted);
}

.left-ops .btn-text:hover:not(:disabled) {
  color: var(--ink);
}

/* 上下文占用：常驻小圆环；悬浮时在上方弹出用量提示（仿 IDE 的 token 指示器） */
.context-meter {
  position: relative;
  display: inline-flex;
  align-items: center;
  height: 16px;
  color: var(--muted);
  font-size: var(--t-xs);
  white-space: nowrap;
  cursor: default;
}
.context-ring {
  flex: none;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: conic-gradient(currentColor var(--used), var(--paper-sunken) 0);
  -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 3px), #000 0);
  mask: radial-gradient(farthest-side, transparent calc(100% - 3px), #000 0);
  transition: transform 0.18s ease;
}
.context-meter:hover .context-ring {
  transform: scale(1.08);
}
.context-tip {
  position: absolute;
  left: 50%;
  bottom: calc(100% + 9px);
  z-index: 30;
  padding: 6px 10px;
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper-raised);
  box-shadow: var(--shadow-pop);
  color: var(--ink);
  line-height: 1.4;
  opacity: 0;
  pointer-events: none;
  transform: translate(-50%, 4px);
  transition: opacity 0.16s ease, transform 0.16s ease;
}
.context-tip::after {
  content: '';
  position: absolute;
  top: 100%;
  left: 50%;
  transform: translateX(-50%);
  border: 5px solid transparent;
  border-top-color: var(--paper-raised);
}
.context-meter:hover .context-tip {
  opacity: 1;
  transform: translate(-50%, 0);
}
.context-meter[data-warn='true'] {
  color: var(--alert);
}

/* 联网开关：关着是一枚安静的描边胶囊，开启后实心反白——一眼能看出这轮会不会上网 */
.web-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px 3px 8px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  background: transparent;
  color: var(--muted);
  font-size: var(--t-sm);
  line-height: 1.6;
  white-space: nowrap;
  transition: color var(--dur) var(--ease), border-color var(--dur) var(--ease),
    background var(--dur) var(--ease);
}

.web-toggle:hover:not(.on) {
  color: var(--ink);
  border-color: var(--signal-line);
}

.web-toggle.on {
  border-color: transparent;
  background: var(--signal);
  color: var(--on-signal);
}

.web-toggle.on:hover {
  background: var(--signal-deep);
}

/* 纯对话模式开不了联网：和知识库一起压暗，两枚能力胶囊在这个模式下都不该亮 */
.web-toggle.muted {
  opacity: 0.5;
}

/* 知识库：常驻。关联时用浅底 + 主色字，比联网的实心轻一档——
   联网是「这轮会不会上网」的强信号，知识库只说明「资料在手边」，不该抢同一级注意力。
   还没传过资料时用虚线边，一眼看出这格是空的、点了能填，而不是一个坏掉的开关 */
.kb-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px 3px 8px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  background: transparent;
  color: var(--muted);
  font-size: var(--t-sm);
  line-height: 1.6;
  white-space: nowrap;
  transition: color var(--dur) var(--ease), border-color var(--dur) var(--ease),
    background var(--dur) var(--ease);
}

.kb-toggle.idle {
  border-style: dashed;
}

/* 纯对话模式：这枚胶囊一定用不了（responder 不绑任何工具），压暗成「看得见但点不亮」，
   和联网同一套处理，别让人以为关联了却查不到 */
.kb-toggle.muted {
  opacity: 0.5;
}

.kb-toggle:hover:not(.on) {
  color: var(--ink);
  border-color: var(--signal-line);
}

.kb-toggle.on {
  color: var(--signal);
  border-color: var(--signal-line);
  background: var(--signal-soft);
}

.kb-toggle.on:hover {
  border-color: var(--signal);
}

/* 信任程度与运行模式：联网旁边两枚胶囊，都是按会话存的偏好。菜单只两档，点开即选，不写解释小字 */
.perm-picker {
  position: relative;
}

.perm-toggle,
.mode-toggle {
  display: inline-flex;
  flex-direction: row;
  align-items: center;
  gap: 6px;
  padding: 3px 10px 3px 8px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  background: transparent;
  color: var(--muted);
  font-size: var(--t-sm);
  line-height: 1.6;
  white-space: nowrap;
  transition: color var(--dur) var(--ease), border-color var(--dur) var(--ease),
    background var(--dur) var(--ease);
}

.perm-toggle:hover,
.mode-toggle:hover {
  color: var(--ink);
  border-color: var(--rule-strong);
}

.perm-toggle.trust {
  color: var(--signal);
  border-color: var(--signal-line);
  background: var(--signal-soft);
}

/* 模式只换文字与图标（工作 / 纯对话），高亮只染字色和描边，不铺底色——
   免得它变成三枚胶囊里唯一一块实心块，抢了输入框的注意力 */
.mode-toggle.is-chat {
  color: var(--signal);
  border-color: var(--signal-line);
}

.perm-menu {
  position: absolute;
  left: 0;
  bottom: calc(100% + 8px);
  z-index: 20;
  min-width: 148px;
  padding: 4px;
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper);
  box-shadow: 0 8px 24px rgb(0 0 0 / 10%);
}

.perm-menu button {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 7px 9px;
  border: 0;
  border-radius: var(--r-pill);
  background: transparent;
  color: var(--ink-soft);
  font-size: var(--t-xs);
  text-align: left;
  cursor: pointer;
}

.perm-menu button:hover {
  background: var(--signal-soft);
}

.perm-menu button.active {
  color: var(--signal);
  background: var(--signal-soft);
}

.perm-menu .perm-mark {
  margin-left: auto;
}

/* 消息操作条：悬停才显的小圆钮，收在消息下方各自一侧（AI 靠左、用户靠右），不抢阅读 */
.msg-actions {
  display: flex;
  justify-content: flex-start;
  gap: var(--s2);
  height: 26px;
  margin-top: 2px;
  opacity: 0;
  transition: opacity var(--dur) var(--ease);
}

.turn[data-role='user'] .msg-actions {
  justify-content: flex-end;
}

.turn:hover .msg-actions,
.turn:focus-within .msg-actions {
  opacity: 1;
}

/*
 * 触摸设备没有悬停：复制 / 重新生成这些操作在手机上永远出不来。
 * 改成常驻（26px 高的圆钮本来就占着位，只是透明度为 0，不额外撑高消息）。
 */
@media (hover: none) {
  .msg-actions {
    opacity: 1;
  }

  .msg-icon {
    width: 30px;
    height: 30px;
  }
}

.msg-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border: 1px solid var(--rule);
  border-radius: 50%;
  color: var(--muted);
  transition: color var(--dur) var(--ease), border-color var(--dur) var(--ease),
    background var(--dur) var(--ease);
}

.msg-icon:hover {
  color: var(--signal);
  border-color: var(--signal-line);
  background: var(--signal-soft);
}


/* 改写面板：圆角纸面行内展开，两个动作收在右下角，和输入框同一套语言 */
.rewrite-panel {
  margin-top: var(--s2);
  padding: var(--s3);
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper-raised);
}

.rewrite-box {
  display: block;
  width: 100%;
  min-width: 260px;
  height: 56px; /* 默认固定两行；实际高度由 fitRewriteBox 按内容算，上限 240px */
  max-height: 240px;
  padding: 6px 8px;
  border: 0;
  border-radius: var(--r-md);
  background: transparent;
  font: inherit;
  font-size: var(--t-sm);
  line-height: 1.7;
  color: var(--ink);
  resize: none; /* 高度只跟内容走，不让手动拖成无限长 */
  overflow-y: hidden; /* 到上限后才由 fitRewriteBox 切成 auto */
  white-space: pre-wrap;
}

.rewrite-box:focus {
  outline: none;
}

.rewrite-acts {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--s2);
  margin-top: var(--s2);
  padding-top: var(--s2);
  border-top: 1px solid var(--rule);
}

.rewrite-acts .warn {
  flex: 1;
  font-size: var(--t-xs);
  color: var(--muted-soft);
}

.rewrite-acts .btn-text {
  padding: 6px 12px;
  border-radius: var(--r-pill);
  font-size: var(--t-xs);
  color: var(--muted);
}

.rewrite-acts .btn-text:hover:not(:disabled) {
  color: var(--ink);
  background: var(--paper-sunken);
}

.rewrite-acts .btn-primary {
  padding: 7px 16px;
  border-radius: var(--r-pill);
  font-size: var(--t-xs);
}

/* 输入框是一整条圆角容器：文字在上，操作组与发送钮收在框内底部一行 */
.input-shell {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  border: 1px solid var(--rule);
  /* 框体比常规卡片再圆一档，配合更大的内边距，别显得方硬 */
  border-radius: calc(var(--r-lg) + 4px);
  background: var(--paper-raised);
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}

.input-shell:focus-within {
  border-color: var(--signal);
  box-shadow: inset 0 0 0 1px var(--signal-line);
}

.box {
  flex: none;
  width: 100%;
  min-width: 0;
  min-height: 64px;
  resize: none;
  /* 多行超出 max-height 后就在框内滚动，不再继续长高 */
  overflow-y: auto;
  padding: 20px 22px 10px;
  border: 0;
  background: transparent;
  font-size: var(--t-md);
  line-height: var(--lh-body);
  max-height: 180px;
}

/* 框内操作行：左边胶囊组、右边发送钮，和输入文字同一个容器里 */
.shell-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--s3);
  min-height: 36px;
  padding: 0 12px 12px 14px;
}

.box:focus {
  outline: none;
}

.box:disabled {
  color: var(--muted);
}

/* 发送/停止共用一个圆形图标钮，放在操作行最右端 */
.send-icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border: 0;
  border-radius: 50%;
  background: var(--signal);
  color: var(--on-signal);
  transition: opacity var(--dur) var(--ease), background var(--dur) var(--ease);
}

.send-icon:hover:not(:disabled) {
  background: var(--signal-deep);
}

.send-icon:disabled {
  /* 空输入时不做半透明幽灵，改成一块安静的浅底——存在感在，但不催人 */
  background: var(--signal-soft);
  color: var(--muted-soft);
  cursor: default;
}

/* 「中断并发送」：流式输出中用户已经接着打了字，这颗钮同时表达两件事——
   先停、再发。沿用停止键的描边语言（红只勾边，不铺整块底），文字把动作说清；
   符号用 |▶（结束这一条 + 接着发），比实心小方块更说得明白也更像一枚符号。 */
.stop-send {
  position: relative;
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  height: 36px;
  /* 两种文案字数不同，给个固定最小宽：切换时按钮不会左右抖 */
  min-width: 146px;
  padding: 0 14px 0 12px;
  border: 1.5px solid var(--alert);
  border-radius: var(--r-pill);
  background: transparent;
  color: var(--alert);
  font-size: var(--t-sm);
  line-height: 1;
  white-space: nowrap;
  animation: stop-send-in 0.18s var(--ease);
  transition: background var(--dur) var(--ease), border-color var(--dur) var(--ease),
    transform var(--dur) var(--ease);
}

.stop-send:hover:not(:disabled) {
  background: var(--alert-soft);
}

.stop-send:active:not(:disabled) {
  transform: scale(0.97);
}

/* 不可点期（确认卡挂着、刚发出的 0.5 秒）：和停止键同一口径，中性色、不闪动画 */
.stop-send:disabled {
  border-color: var(--rule-strong);
  color: var(--muted-soft);
  cursor: default;
}

.ss-glyph {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 15px;
  height: 15px;
}

/* 笔画与文字同色，粗细跟着文字走，别让它比文案更抢眼 */
.ss-skip {
  width: 15px;
  height: 15px;
  fill: currentColor;
  overflow: visible;
  transition: opacity 0.16s var(--ease), transform 0.16s var(--ease);
}

.ss-skip path {
  stroke: currentColor;
  stroke-width: 1.4;
  stroke-linejoin: round;
}

.stop-send.is-stopping,
.stop-send.is-stopping:disabled {
  /* 中断中是「正在做一件事」，不是「不可用」：保持红描边，别被 :disabled 降成灰色 */
  border-color: var(--alert);
  color: var(--alert);
  background: var(--alert-soft);
  opacity: 1;
  cursor: default;
}

/* 中断中：符号收掉，原地换成一枚转起来的小弧——这时的主角是「正在处理」 */
.stop-send.is-stopping .ss-skip {
  opacity: 0;
  transform: scale(0.7);
}

.ss-label {
  white-space: nowrap;
}

/* 中断中的弧：就地占住符号那一格转，不往外扩——外扩会碰到文字，看着像画歪了。
   用 conic-gradient + 环形遮罩画完整的 3/4 圈，比 border 拼两个象限更像「在等」。 */
.ss-ring {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: conic-gradient(from 0deg, transparent 0deg 90deg, currentColor 90deg 360deg);
  -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 1.5px), #000 calc(100% - 1.5px));
  mask: radial-gradient(farthest-side, transparent calc(100% - 1.5px), #000 calc(100% - 1.5px));
  opacity: 0;
  pointer-events: none;
}

.stop-send.is-stopping .ss-ring {
  opacity: 1;
  animation: stop-ring-spin 0.9s linear infinite;
}

@keyframes stop-send-in {
  from {
    opacity: 0;
    transform: scale(0.94);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

/* 停止键用描边式，不用整块红底——生成中是安静的等待态，不该像个警报按钮。
   方块放大（viewBox 里 11×11），圆角跟随整站；红色只勾边和图标，克制。 */
.send-icon.stop {
  position: relative;
  background: var(--alert-soft);
  color: var(--alert);
  border: 1.5px solid var(--alert);
  transition: transform var(--dur) var(--ease), background var(--dur) var(--ease),
    box-shadow var(--dur) var(--ease);
}

.send-icon.stop:hover:not(:disabled) {
  transform: scale(1.06);
  box-shadow: 0 0 0 3px var(--alert-soft);
}

/* 不可点期间（工具确认中、刚发出的 0.5 秒保护期）：中性底色、降透明度，
   不要复用下面按下态的红圈动画，否则每发一条消息都要闪一下。 */
.send-icon.stop:disabled:not(.is-stopping) {
  background: var(--signal-soft);
  color: var(--muted-soft);
  border-color: transparent;
  opacity: 0.65;
}

/* 点过一次后就地按下：缩小、保持红边，不再接受第二次点击 */
.send-icon.stop.is-stopping {
  background: var(--alert-soft);
  color: var(--alert);
  border-color: var(--alert);
  transform: scale(0.88);
  box-shadow: 0 0 0 2px var(--alert-soft);
  cursor: default;
}

/* 中断加载动画：环绕按钮转的开口圈，表示请求已发出、后端正在收尾。
   放在按钮外侧，不遮住中间的方块；只在本轮按下态出现。 */
.stop-ring {
  position: absolute;
  inset: -6px;
  border-radius: 50%;
  border: 1.5px solid transparent;
  border-top-color: var(--alert);
  border-right-color: var(--alert);
  opacity: 0;
  pointer-events: none;
}

.send-icon.stop.is-stopping .stop-ring {
  opacity: 1;
  animation: stop-ring-spin 0.9s linear infinite;
}

@keyframes stop-ring-spin {
  to { transform: rotate(360deg); }
}

/* 发送图标是 UiIcon（fill 风格），停止方块是原生 svg（需显式 fill） */
.send-icon svg {
  width: 18px;
  height: 18px;
}

.stop-core {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.send-icon.stop svg {
  fill: currentColor;
}

/* 系统要求减少动效时，把圈放慢到几乎静止，不做突然消失 */
@media (prefers-reduced-motion: reduce) {
  .send-icon.stop.is-stopping .stop-ring {
    animation-duration: 3s;
  }

  .stop-send,
  .stop-send.is-stopping .ss-ring {
    animation: none;
  }
}

/* 窄屏：只留 |▶ 符号，文字省掉，别把左边三枚胶囊挤下去 */
@media (max-width: 560px) {
  .stop-send {
    min-width: 0;
    gap: 0;
    padding: 0 11px;
  }

  .stop-send .ss-label {
    display: none;
  }
}

/* 窄屏靠底部三段开工作区，右上角开关不显示，免得点了看不到面板 */
@media (max-width: 1180px) {
  .workspace-op {
    display: none;
  }
}

/* 窄屏：胶囊行必须挤在一行里，压的顺序是「先收图标、再收字号内边距」，不靠折行 */
@media (max-width: 720px) {
  .stream {
    padding-top: calc(var(--s6) + 16px);
  }

  .box {
    /* placeholder 已收成一行，64px 就够；留到 72px 是让空框别贴着上下边 */
    min-height: 72px;
    /*
     * 必须 ≥16px：iOS Safari 在字号小于 16px 的输入框上聚焦时会自动放大整个页面，
     * 放大后页头和发送键都跑到屏幕外，用户只能手动缩回去。这一条不是审美问题。
     */
    font-size: 16px;
  }
}

/*
 * 560 以下四枚胶囊带图标就塞不下了：实测图标版需要约 346px，而这里可用宽度只剩 330px 上下。
 * 省掉图标——四枚的文案本身已经说明用途，每枚还带 title，桌面端照旧保留，不是全局去掉。
 */
@media (max-width: 560px) {
  .left-ops {
    gap: 6px;
  }

  .web-toggle,
  .kb-toggle,
  .perm-toggle,
  .mode-toggle {
    gap: 0;
    padding: 5px 9px;
    font-size: var(--t-xs);
  }

  .web-toggle > svg,
  .kb-toggle > svg,
  .perm-toggle > svg,
  .mode-toggle > svg {
    display: none;
  }
}

/* 再窄一档（iPhone SE / 小屏安卓）：继续收内边距与间距，仍然保持一行 */
@media (max-width: 400px) {
  .left-ops {
    gap: 4px;
  }

  .web-toggle,
  .kb-toggle,
  .perm-toggle,
  .mode-toggle {
    padding: 5px 8px;
  }
}

/* 320px 屏：四枚胶囊 + 发送键已经把底行占满，上下文圆环会压到发送键下面，这里让位 */
@media (max-width: 340px) {
  .context-meter {
    display: none;
  }
}
</style>
