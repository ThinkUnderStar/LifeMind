/**
 * 后端契约的唯一事实来源，逐字段对照 Java DTO 与 Python schema 抄下来的。
 * 组件里不出现 any，接口一改这里先报错。
 *
 * 两套命名并存不是笔误：Java 侧（account/schedule/message）是驼峰，
 * Python 侧（agent）是蛇形。前端不做全局转换，各自按原样声明，
 * 转换层只存在于「视图需要」的地方，避免出现一个「万能 camelize」把
 * 后端某天新加的字段也悄悄改名。
 */

/** 统一响应体。Java 的 Result 与 Python 的 Result 都是这个形状 */
export interface ApiResult<T> {
  code: number
  message: string
  data: T
  timestamp?: number
}

/** 分页。Java 侧返回 MyBatis-Plus 的 IPage，Python 侧是 PageData，字段名恰好一致 */
export interface Page<T> {
  records: T[]
  total: number
  size: number
  current: number
  pages?: number
}

/* =========================== 账号 / 插件 =========================== */

export interface LoginResult {
  jwtToken: string
  rememberMe: number
}

export interface PluginInfo {
  pluginKey: string
  name: string
  description: string
  icon: string
  version: string
  enabled: boolean
}

/* =========================== 会话 / 消息 =========================== */

/** agent 侧会话，时间是 ISO 风格（Python datetime 序列化），注意与 Java 的空格格式不同 */
export interface Conversation {
  id: number
  title: string
  status: number
  // 上一轮估算的上下文 token 数；展示用，分母固定 8000（压缩点 4000 × 2）
  context_tokens: number
  create_time: string | null
  update_time: string | null
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant' | 'system'
  content: string
  status: number
  task_bind_id: string | null
  create_time: string | null
}

export interface MessagePage {
  records: ChatMessage[]
  has_more: boolean
  next_before_id: number | null
}

/** 任务清单。status 四值：pending/running/done/已中断，done 表示「这条结束了」而非「成功」，已中断是用户点停止时未跑完被叫停的那条 */
export interface AgentTask {
  id: number
  /** 与生成本任务的那条 AI 回复同值；流式帧里可能为空（历史接口回填） */
  task_bind_id?: string | null
  goal: string
  status: 'pending' | 'running' | 'done' | '已中断'
  result: string | null
  create_time?: string | null
  update_time?: string | null
}

/** 挂起的人工确认。interrupt 的形状与 SSE 的 interrupt 帧同源 */
export interface PendingInterrupt {
  has_pending: boolean
  interrupt: ApprovalPayload | null
}

export interface ApprovalPayload {
  question: string
  options: Array<'approve' | 'reject' | 'edit'>
  /**
   * 要动的到底是哪一条——后端按 id 只读回查出来的人话，例如：
   * [['事项', '项目评审'], ['时间', '2026-12-06 15:00 ~ 16:00'], ['状态', '未完成']]。
   *
   * 有它就不必让用户对着「条目 143」盲点同意；查不到时没有这个字段，
   * 卡片退回只显示原始参数，两种形态都能用。
   */
  details?: Array<[string, string]>
  /**
   * 发卡时的轮次指纹（用户消息条数 + 末条摘要）。
   * 回传时原样带给后端，用来挡掉「几天前没人处理的卡被翻出来重新点同意」——
   * 没有它，后端只能判断「有没有挂起」，判断不了「挂起的是哪一轮」。
   */
  anchor?: string
  /**
   * 这张确认卡的唯一 id（LangGraph Interrupt.id，发卡帧与 pending 接口都会带）。
   * 和 anchor 一起原样回传：后端按 id 精确指定要恢复的中断，避免回溯分叉后
   * 按 thread 的 current 指针把旧链上没签完的卡捞出来执行。
   * 存进 sessionStorage 快照（pending 整体序列化），刷新后自动带回。
   */
  interrupt_id?: string
}

/* =========================== 日程插件 =========================== */

/**
 * 事项。一行 = 一个具体时刻：日程看 startTime，待办看 dueTime。
 * 时间字符串是 Java 的 "yyyy-MM-dd HH:mm:ss"（空格分隔），不是 ISO，
 * 直接喂给 new Date() 在 Safari 上会得到 Invalid Date，必须走 parseDateTime。
 */
export interface Item {
  id: number
  itemType: 'schedule' | 'todo'
  title: string
  content: string | null
  location: string | null
  startTime: string | null
  endTime: string | null
  dueTime: string | null
  allDay: number
  priority: number
  status: number
  completedTime: string | null
  tags: string | null
  remindOffsets: number[] | null
  requestId: string | null
  source: string
  seriesId: number | null
  seriesIndex: number | null
  createTime: string | null
  updateTime: string | null
}

export interface ItemQuery {
  pageNum?: number
  pageSize?: number
  itemType?: 'schedule' | 'todo'
  status?: number
  keyword?: string
  overdue?: boolean
  date?: string
  startDate?: string
  endDate?: string
  seriesId?: number
}

/** 重复系列。baseTime 对日程是开始时刻、对待办是截止时刻 */
export interface Series {
  id: number
  itemType: 'schedule' | 'todo'
  title: string
  content: string | null
  location: string | null
  priority: number
  allDay: number
  tags: string | null
  freq: 'DAILY' | 'WEEKLY' | 'MONTHLY'
  interval: number
  byDay: string[] | null
  untilDate: string | null
  countLimit: number | null
  baseTime: string
  durationMinutes: number | null
  remindOffsets: number[] | null
  status: number
  source: string
  itemCount: number
  firstItemId: number | null
  lastItemId: number | null
  createTime: string | null
  updateTime: string | null
}

export interface Memo {
  id: number
  title: string
  content: string | null
  tags: string | null
  pinned: number
  createTime: string | null
  updateTime: string | null
}

export interface Reminder {
  id: number
  itemId: number
  remindTime: string
  offsetMinutes: number
  status: number
}

export interface Overview {
  todayScheduleCount: number
  todayTodoCount: number
  todayTodoDoneCount: number
  overdueTodoCount: number
  weekTodoCount: number
  weekTodoDoneCount: number
  weekCompletionRate: number
}

export interface DailyStat {
  date: string
  scheduleCount: number
  todoCount: number
  todoDoneCount: number
}

/**
 * 批量操作的结果。后端不做整体事务：一条失败不影响其余，
 * 所以这里同时给成功数与逐条失败原因，界面才能说清「哪几条没成」。
 */
export interface BatchResult {
  successCount: number
  succeeded: number[]
  failed: Array<{ id: number; reason: string }>
}

/** 反馈类型。数值与后端 feedback 表的 type 字典一致 */
export type FeedbackType = 1 | 2 | 3 | 4

export interface FeedbackSubmitPayload {
  type: FeedbackType
  content: string
  /** 联系方式，可空——登录用户其实已经能找得到，留在这里是给「换个号联系我」的情况 */
  contact?: string
  /** 截图，可空。服务端只收一张，且限 5MB 内的常见图片格式 */
  file?: File
}

/**
 * 一条已经提交过的反馈。
 *
 * 状态取值与后端 feedback 表一致：0-待处理 1-处理中 2-已回复 3-已关闭。
 * 服务端不会下发回复人的用户 ID（那是内部信息），所以这里也不声明。
 */
export interface FeedbackRecord {
  id: number
  type: FeedbackType
  content: string
  /** 截图地址，形如 /minio/life-mind-public/users/{uid}/feedback-images/{uuid}.png；没传图时为 null */
  images: string | null
  contact: string | null
  status: number
  reply: string | null
  replyTime: string | null
  createTime: string
}

/* =========================== 右侧工作区页面 =========================== */

/**
 * agent 的 ui 帧带来的面板定位参数。
 *
 * - date：定位到某一天（日程月历、健康日历、账单的月份）；
 * - id：定位到某一条（详情面板、账单行）；
 * - section：插件内部的子分段。账单的「统计」「预演」和「明细」共用 ledger 视图，
 *   只靠 view 分不开，agent 用这个值告诉面板进来先切到哪一屏。
 */
export interface PanelParams {
  date?: string
  id?: number
  section?: string
}

/**
 * 工作区里的一张页面，和对话区互不掺和。
 *
 * 两种 kind：
 * - plugin：插件服务的面板，pluginKey 为 null 就是空白页（列出能打开的插件）；
 * - kb：本会话的知识库，项目自带能力、不是插件，所以没有 pluginKey。
 * 左栏里的插件服务库、通知、意见反馈、个人主页都是顶层独立界面，不在这里开标签。
 * 同一个插件可以开多页，所以 key 是本地序号而不是 plugin key。
 */
export interface WorkspacePage {
  key: string
  kind: 'plugin' | 'kb'
  pluginKey: string | null
  label: string
  /** 插件面板内的分段，切走再切回来要还原 */
  tab?: string
  /** agent 的 ui 帧带来的定位参数 */
  params?: PanelParams
}

/* =========================== 会话知识库 =========================== */

/**
 * 知识库本身。一个会话最多一个，首个文件上传时由后端懒创建，
 * 所以「还没传过文件」时 kb 是 null，不是错误。
 */
export interface KbInfo {
  id: number
  conversation_id: number
  title: string
  document_count: number
  /** 是否关联到本会话；false 时文件仍在，但对话里不会检索 */
  enabled: boolean
  collection_name: string
  create_time: string | null
}

/**
 * 知识库里的一个文件。
 *
 * status：0-处理中 1-可用 2-失败。失败时 error_msg 是后端已经写好的中文原因，
 * 直接展示，前端不要再翻译一遍（解析失败的种类太多，前端猜不准）。
 */
export interface KbDocument {
  id: number
  kb_id: number
  file_name: string
  file_size: number
  file_ext: string
  chunk_count: number
  status: 0 | 1 | 2
  error_msg: string | null
  create_time: string | null
}

export interface KbOverview {
  kb: KbInfo | null
  documents: KbDocument[]
}

/* =========================== 通知 =========================== */

export interface Notice {
  id: number
  type: string
  title: string
  content: string | null
  senderId: number | null
  bizType: string | null
  bizId: string | null
  jumpUrl: string | null
  level: number
  /** 1 = 到点要打断用户。前端只轮询这个为 1 且未读的 */
  needPopup: number
  isRead: number
  readTime: string | null
  extra: string | null
  createTime: string | null
}

/* =========================== SSE 帧 =========================== */

/**
 * `/chat/send|resume|backtrack` 的帧，统一为 `data: {"type":...,"data":...}`。
 *
 * text      回复片段，直接追加
 * tool      插件工具开始/结束，start 与 end 带同一个 id，前端据此配对
 * ui        该打开哪个插件面板、定位到哪一天或哪一条（只在 start 时推）
 * interrupt 需要用户确认，弹卡后调 /chat/resume
 * done      本轮结束
 * error     执行失败
 */
export type SseEvent =
  | { type: 'text'; data: string }
  | { type: 'tasks'; data: AgentTask[] }
  | { type: 'tool'; data: ToolFrame }
  | { type: 'ui'; data: UiFrame }
  | { type: 'interrupt'; data: ApprovalPayload }
  | { type: 'done'; data?: null }
  | { type: 'error'; data: string }
  | { type: 'expired'; data?: null }

export interface ToolFrame {
  id: string
  phase: 'start' | 'end'
  plugin: string
  action: string
}

export interface UiFrame {
  id: string
  plugin: string
  /** 插件内部的面板名，如 week / list / reminder / memo / stats */
  view: string
  /** 人话动作名，如「查看日程」 */
  label: string
  params: PanelParams
}

/* =========================== 健康 =========================== */

/**
 * 身体状况指标。一行一条，metric 是机器名、metricName 是展示名，
 * value/unit 分开存，前端拼成「70 kg」这种读法。
 * source=agent 表示聊天里静默记下的，source=web 是面板手填的。
 */
export interface HealthRecord {
  id: number
  userId: number
  /** 指标归属日 yyyy-MM-dd */
  recordDate: string
  metric: string
  metricName: string
  value: string
  unit: string | null
  /** 这条指标是从哪句话里抽出来的 */
  sourceQuote: string | null
  note: string | null
  source: string | null
  createTime: string | null
}

/** 情绪日记。由健康服务定时任务调用 agent 内部接口生成，前端只读 */
export interface EmotionDiary {
  id: number
  userId: number
  recordDate: string
  mood: string
  /** 0-3 */
  intensity: number
  /** 1-5，模型没给时为 null */
  score: number | null
  tags: string[]
  title: string
  content: string
  sourceQuote: string | null
  messageCount: number
  degraded: boolean
  createTime: string | null
}

/* =========================== 账单 / 待确认 / 现金流 =========================== */

/** 正式账单。金额正数存储，方向由 direction 表达；错账走红冲不改历史 */
export interface Bill {
  id: number
  userId: number
  direction: 'expense' | 'income'
  amount: number
  billDate: string
  purpose: string | null
  note: string | null
  source: string | null
  /** 红冲账指向的原账单ID；正常账单为 null */
  reversalOf: number | null
  createTime: string | null
  updateTime: string | null
}

/** 待确认账单：会有钱进出但还没付。pending 态可随意改，转正才开始计 1 天锁定 */
export interface PendingBill {
  id: number
  userId: number
  direction: 'expense' | 'income'
  amount: number
  expectedDate: string
  purpose: string | null
  note: string | null
  status: 'pending' | 'confirmed' | 'cancelled'
  confirmedBillId: number | null
  /** web / agent / subscription_sentinel */
  source: string | null
  /** 订阅扣款来源的订阅ID；手动记为 null */
  sourceRefId: number | null
  /** 订阅扣款的应扣日（这一期）；手动记为 null */
  sourcePeriod: string | null
  createTime: string | null
  updateTime: string | null
}

/** 收支统计 */
export interface BillStats {
  income: number
  expense: number
  balance: number
  count: number
}

/** 现金流预演：逐日预计余额，warnings 是跌破 0 的日子 */
export interface CashflowPreview {
  days: Array<{ date: string; balance: number; note: string | null }>
  warnings: Array<{ date: string; balance: number; note: string | null }>
}

/** 转正结果：待确认记录（新状态）+ 生成的正式账单 */
export interface BillConfirmResult {
  pending: PendingBill
  bill: Bill
}

/* =========================== 模块② 订阅哨兵 =========================== */

/** 扣款周期。后端校验正则只认这四个值，前端别自造 */
export type SubscriptionCycle = 'weekly' | 'monthly' | 'quarterly' | 'yearly'

/**
 * 一笔周期订阅。哨兵只看两组字段，都由用户自己填：
 * 扣款（cycle + nextChargeDate）、试用（trialEndDate 非空即试用中）。
 *
 * 到扣款日不会自动记账：后端生成一条待确认账 + 一条非弹窗通知，确认后才落正式账单。
 */
export interface Subscription {
  id: number
  userId: number
  name: string
  amount: number
  currency: string
  cycle: SubscriptionCycle
  nextChargeDate: string
  trialEndDate: string | null
  category: string | null
  status: 'active' | 'cancelled' | 'expired'
  source: string | null
  note: string | null
  createTime: string | null
  updateTime: string | null
}

/**
 * 两类提醒，都由用户自己填的日期直接推出来。
 * 「涨价」「闲置」已删除：那两类要系统自己记住上次扣多少、推断多久没用，
 * 用户没设过也不认，误报成本高于收益。
 */
export type SubscriptionAlertType = 'trial_ending' | 'upcoming_charge'

export interface SubscriptionAlert {
  id: number
  name: string
  type: SubscriptionAlertType
  message: string
  /** 扣款日或试用到期日 */
  date: string | null
  amount: number
}

/** 哨兵扫描结果：两类计数 + 明细 + active 订阅折算的月度总额 */
export interface SubscriptionScan {
  alerts: SubscriptionAlert[]
  trialEnding: number
  upcomingCharge: number
  monthlyTotal: number
}

/** 订阅到点结算结果：生成待确认账的条数与被幂等跳过的条数 */
export interface SubscriptionSettleResult {
  generated: number
  skipped: number
  pendingIds: number[]
}

