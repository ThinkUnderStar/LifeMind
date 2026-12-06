<script setup lang="ts">
/**
 * 会话栏。按后端返回的顺序（update_time 倒序）直接渲染，前端不再排序——
 * 两处排序规则各写一遍，早晚会不一致。
 *
 * 当前会话用「深一档的行底 + 左侧 3px 竖条 + 标题提到墨色」三重标记。
 * 行底必须比未选行肉眼可辨：原来借 --signal-soft 只有 2% 亮度差，
 * 等于只靠竖条区分，扫一眼分不出当前是哪条。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  loadSessions,
  logout,
  newSession,
  openFeedback,
  openNotice,
  openPluginLibrary,
  openProfile,
  openSession,
  state,
  switchSessionView,
  toast,
} from '../core/store'
import { applyTheme, currentTheme, THEMES, type ThemeKey } from '../core/theme'
import { isMobile } from '../core/viewport'
import ChevronIcon from '../components/ChevronIcon.vue'
import SessionOpsIcon from '../components/SessionOpsIcon.vue'
import UiIcon from '../components/UiIcon.vue'
import * as sessionApi from '../api/session'
import { parseDateTime, relativeDayText } from '../core/date'
import brandLogo from '../assets/brand/lifemind-logo.png'

const busy = ref(false)

/* ---------------- 顶部功能区块 ---------------- */

/** 左栏三个功能入口都切顶层独立页，和会话列表互不影响 */
function goPlugins() {
  openPluginLibrary()
}

function goNotice() {
  openNotice()
}

function goFeedback() {
  openFeedback()
}

/* ---------------- 栏底账号菜单 ---------------- */

const accountOpen = ref(false)
const themeOpen = ref(false)
const theme = ref<ThemeKey>(currentTheme())

/* ---------------- 移动端：行操作与账号面板 ---------------- */

/**
 * 手机上会话行的「重命名 / 归档 / 删除」收进底部面板。
 * 桌面靠悬停显形，手指没有悬停；一行 56px 里再塞三个按钮会全部变窄到点不准。
 */
const opsItem = ref<{ id: number; title: string } | null>(null)

function openRowOps(item: { id: number; title: string }) {
  opsItem.value = item
}

function closeSheets() {
  opsItem.value = null
  accountOpen.value = false
  themeOpen.value = false
}

/** 面板里的跳转项：先收面板再切页，否则独立页铺满后底下还压着一层 */
function sheetGo(fn: () => void) {
  closeSheets()
  fn()
}

function sheetRename() {
  const item = opsItem.value
  closeSheets()
  if (item) startRename(item)
}

function sheetArchive() {
  const item = opsItem.value
  closeSheets()
  if (!item) return
  if (isArchivedView.value) void restore(item.id)
  else void archive(item.id)
}

function sheetRemove() {
  const item = opsItem.value
  closeSheets()
  if (item) void remove(item.id)
}

function chooseTheme(key: ThemeKey) {
  theme.value = key
  applyTheme(key)
  themeOpen.value = false
  accountOpen.value = false
}

function goProfile() {
  accountOpen.value = false
  themeOpen.value = false
  openProfile()
}

function doLogout() {
  accountOpen.value = false
  themeOpen.value = false
  logout()
}

function onDocClick(event: MouseEvent) {
  // 手机上面板由遮罩负责关闭：面板是 Teleport 出去的，不在 .me-wrap 里，
  // 这里再判一次会让「点头像打开」在同一次点击里被立刻关掉
  if (isMobile.value) return
  if (!(event.target as HTMLElement).closest('.me-wrap')) {
    accountOpen.value = false
    themeOpen.value = false
  }
}

onMounted(() => document.addEventListener('click', onDocClick))
onBeforeUnmount(() => document.removeEventListener('click', onDocClick))

/**
 * 改名。用双击标题而不是再加一个按钮：会话行只有 34px 高，
 * 悬停时要同时放「归档」「删除」，再挤一个进去三个都会变得难点中。
 * 双击是列表里改名的通用手势，行的 title 上也写了这一句。
 */
const renaming = ref<{ id: number; text: string } | null>(null)
const renamingBusy = ref(false)

function startRename(item: { id: number; title: string }) {
  renaming.value = { id: item.id, text: item.title || '新对话' }
}

function cancelRename() {
  renaming.value = null
}

async function commitRename() {
  const target = renaming.value
  if (!target || renamingBusy.value) return
  const title = target.text.trim()
  if (!title) return cancelRename()
  if (title === state.sessions.find((s) => s.id === target.id)?.title) return cancelRename()

  renamingBusy.value = true
  try {
    await sessionApi.renameSession(target.id, title)
    renaming.value = null
    await loadSessions(true)
  } catch (error) {
    toast(error instanceof Error ? error.message : '改名失败', 'error')
  } finally {
    renamingBusy.value = false
  }
}

const initial = computed(() => (state.account || '我').trim().charAt(0).toUpperCase())

/**
 * 行内操作按钮的悬停意图：停留够久才显形。
 * 原来 hover 立刻出现，用户「想切过去」顺手一点正好落在归档/删除上，
 * 直接把会话归档了。延迟期间按钮不接收点击（CSS 里 pointer-events 还是 none），
 * 误点会落到 .row 上，什么都不会发生。
 */
const OPS_DELAY = 320
const opsRow = ref<number | null>(null)
let opsTimer: number | null = null

function enterRow(id: number) {
  if (opsTimer !== null) window.clearTimeout(opsTimer)
  opsTimer = window.setTimeout(() => {
    opsRow.value = id
    opsTimer = null
  }, OPS_DELAY)
}

function leaveRow(id: number) {
  if (opsTimer !== null) {
    window.clearTimeout(opsTimer)
    opsTimer = null
  }
  if (opsRow.value === id) opsRow.value = null
}

onBeforeUnmount(() => {
  if (opsTimer !== null) window.clearTimeout(opsTimer)
})

/** 当前会话还没发过消息：再点「新对话」只会复用它，按钮给一句说明，免得以为没点上 */
const currentUntouched = computed(
  () => state.sessionId !== null && !state.messages.some((m) => m.role === 'user'),
)
const isArchivedView = computed(() => state.sessionView === 'archived')

async function createSession() {
  if (busy.value) return
  busy.value = true
  try {
    await newSession()
  } finally {
    busy.value = false
  }
}

async function remove(id: number) {
  try {
    await sessionApi.deleteSession(id)
    if (state.sessionId === id) {
      state.sessionId = null
      state.messages = []
    }
    await loadSessions(true)
  } catch (error) {
    toast(error instanceof Error ? error.message : '删除失败', 'error')
  }
}

async function archive(id: number) {
  try {
    await sessionApi.archiveSession(id, true)
    if (state.sessionId === id) {
      state.sessionId = null
      state.messages = []
      state.pending = null
    }
    await loadSessions(true)
  } catch (error) {
    toast(error instanceof Error ? error.message : '归档失败', 'error')
  }
}

async function restore(id: number) {
  try {
    await sessionApi.archiveSession(id, false)
    await loadSessions(true)
    toast('已恢复到会话列表')
  } catch (error) {
    toast(error instanceof Error ? error.message : '恢复失败', 'error')
  }
}

function whenOf(raw: string | null): string {
  const date = parseDateTime(raw)
  return date ? relativeDayText(date) : ''
}
</script>

<template>
  <aside class="rail" :data-mobile="isMobile">
    <!-- 移动端是另一套结构：品牌压成一行、功能入口收进账号面板、
         会话行放大到 56px 并配 ⋯ 面板，新建对话走右下角悬浮钮 -->
    <template v-if="isMobile">
      <header class="m-head">
        <img class="mark" :src="brandLogo" alt="" />
        <span class="m-brand">LifeMind</span>
        <span class="m-grow"></span>
        <button class="m-ic" type="button" aria-label="通知" @click="goNotice">
          <UiIcon name="bell" :size="19" />
          <span v-if="state.noticeUnread" class="m-dot" aria-hidden="true"></span>
        </button>
        <button
          class="m-me"
          type="button"
          :aria-expanded="accountOpen"
          aria-label="账号与设置"
          @click="accountOpen = true"
        >{{ initial }}</button>
      </header>

      <div class="m-seg" role="tablist" aria-label="会话视图">
        <button
          type="button"
          role="tab"
          :aria-selected="!isArchivedView"
          :data-on="!isArchivedView"
          @click="switchSessionView('active')"
        >会话</button>
        <button
          type="button"
          role="tab"
          :aria-selected="isArchivedView"
          :data-on="isArchivedView"
          @click="switchSessionView('archived')"
        >已归档</button>
      </div>

      <ul v-if="state.sessionsLoading" class="m-list" aria-label="会话加载中">
        <li v-for="i in 6" :key="i" class="m-sk"><span class="sk-line"></span></li>
      </ul>

      <ul v-else-if="state.sessions.length" class="m-list">
        <li v-for="item in state.sessions" :key="item.id" class="m-item">
          <form v-if="renaming?.id === item.id" class="m-rename" @submit.prevent="commitRename">
            <input
              v-model="renaming.text"
              class="m-rename-field"
              type="text"
              maxlength="100"
              autofocus
              @keydown.esc="cancelRename"
              @blur="commitRename"
            />
          </form>
          <div
            v-else
            class="m-row"
            :data-active="state.mainView === 'chat' && state.sessionId === item.id"
          >
            <button class="m-open" type="button" @click="openSession(item.id)">
              <span class="m-row-title">{{ item.title || '新对话' }}</span>
              <span class="m-row-when">{{ whenOf(item.update_time) }}</span>
            </button>
            <button
              class="m-more"
              type="button"
              aria-label="这条会话的更多操作"
              @click="openRowOps(item)"
            >⋯</button>
          </div>
        </li>
      </ul>

      <p v-else class="m-empty">
        {{ isArchivedView ? '还没有归档的会话。' : '还没有会话。点右下角的 ＋ 开一条。' }}
      </p>

      <button
        class="m-fab"
        type="button"
        :disabled="busy"
        aria-label="新对话"
        :title="currentUntouched ? '当前对话还没用过，再点还是这条' : '开一个新对话'"
        @click="createSession"
      >＋</button>
    </template>

    <template v-else>
    <!-- 品牌收在左栏顶部：不横跨整个界面，主区域从上到下就是左右两块 -->
    <div class="brand">
      <img class="mark" :src="brandLogo" alt="" />
      <span class="name">LifeMind</span>
    </div>

    <!-- 功能区块：和会话列表分开的一组入口，三个入口各自打开一个独立整页 -->
    <nav class="functions" aria-label="功能">
      <button
        class="fn"
        type="button"
        :data-on="state.mainView === 'plugins'"
        @click="goPlugins"
      >
        <UiIcon name="apps" :size="15" />
        <span>插件服务库</span>
      </button>
      <button
        class="fn"
        type="button"
        :data-on="state.mainView === 'notice'"
        @click="goNotice"
      >
        <UiIcon name="bell" :size="15" />
        <span>通知</span>
        <span v-if="state.noticeUnread" class="fn-badge">{{ state.noticeUnread > 99 ? '99+' : state.noticeUnread }}</span>
      </button>
      <button class="fn" type="button" :data-on="state.mainView === 'feedback'" @click="goFeedback">
        <UiIcon name="feedback" :size="15" />
        <span>意见反馈</span>
      </button>
    </nav>

    <!-- 会话区块属于对话模块：切到插件库/通知等独立页时整块不再点亮（同一时刻只有一处选中），
         点会话本身会切回对话模块。 -->
    <div class="rail-head">
      <h2 class="title">
        <button
          class="view-btn"
          type="button"
          :data-on="state.mainView === 'chat' && !isArchivedView"
          @click="switchSessionView('active')"
        >会话</button>
        <span class="view-sep">/</span>
        <button
          class="view-btn"
          type="button"
          :data-on="state.mainView === 'chat' && isArchivedView"
          @click="switchSessionView('archived')"
        >已归档</button>
      </h2>
      <button
        v-if="!isArchivedView"
        class="btn btn-quiet new"
        type="button"
        :disabled="busy"
        :title="currentUntouched ? '当前对话还没用过，再点还是这条' : '开一个新对话'"
        @click="createSession"
      >
        ＋ 新对话
      </button>
    </div>

    <!-- 拉取中显示骨架，不用空状态顶一帧：刷新时明明有会话，闪一句「还没有会话」很突兀 -->
    <ul v-if="state.sessionsLoading" class="list skeleton" aria-label="会话加载中">
      <li v-for="i in 5" :key="i" class="sk-row">
        <span class="sk-line"></span>
      </li>
    </ul>

    <ul v-else-if="state.sessions.length" class="list">
      <li v-for="item in state.sessions" :key="item.id">
        <div
          class="row"
          :data-active="state.mainView === 'chat' && state.sessionId === item.id"
          @mouseenter="enterRow(item.id)"
          @mouseleave="leaveRow(item.id)"
        >
          <form v-if="renaming?.id === item.id" class="rename" @submit.prevent="commitRename">
            <input
              v-model="renaming.text"
              class="rename-field"
              type="text"
              maxlength="100"
              autofocus
              @keydown.esc="cancelRename"
              @blur="commitRename"
            />
          </form>
          <button
            v-else
            class="open"
            type="button"
            :aria-label="item.title || '新对话'"
            @click="openSession(item.id)"
            @dblclick="startRename(item)"
          >
            <span class="text">{{ item.title || '新对话' }}</span>
          </button>
          <!-- 右侧操作位：常驻固定宽度（时间也放这里面），所以显不显按钮行宽都不变。
               按钮由 enterRow 延迟显形；没显形时 opacity 0 + pointer-events:none，
               点这块空白落到 .row（没有事件），不会误归档、也不会顺手打开会话。 -->
          <div v-if="renaming?.id !== item.id" class="ops" :class="{ ready: opsRow === item.id }">
            <span class="when">{{ whenOf(item.update_time) }}</span>
            <div class="acts">
              <button
                v-if="isArchivedView"
                type="button"
                data-tip="恢复到会话列表"
                aria-label="恢复到会话列表"
                @click="restore(item.id)"
              >
                <SessionOpsIcon name="restore" />
              </button>
              <button
                v-else
                type="button"
                data-tip="归档"
                aria-label="归档"
                @click="archive(item.id)"
              >
                <SessionOpsIcon name="archive" />
              </button>
              <button
                type="button"
                data-tip="删除"
                aria-label="删除"
                class="danger"
                @click="remove(item.id)"
              >
                <SessionOpsIcon name="trash" />
              </button>
            </div>
          </div>
        </div>
      </li>
    </ul>

    <p v-else class="empty">
      {{ isArchivedView ? '还没有归档的会话。' : '还没有会话。点「新对话」，或者直接在中间说一句你要安排的事。' }}
    </p>

    <!-- 栏底账号：主题切换 / 个人主页 / 退出都收在这里；个人主页是独立整页，不占工作区标签 -->
    <div class="me-wrap">
      <button
        class="me"
        type="button"
        :aria-expanded="accountOpen"
        title="账号与设置"
        @click="accountOpen = !accountOpen"
      >
        <span class="me-avatar">{{ initial }}</span>
        <span class="me-name">{{ state.account || '已登录' }}</span>
      </button>

      <Transition name="pop">
        <div v-if="accountOpen" class="me-pop">
          <div class="me-pop-head">
            <span class="me-avatar large">{{ initial }}</span>
            <span class="me-pop-id">{{ state.account || '已登录' }}</span>
          </div>

          <!-- 主题色收成一条入口，点开再弹子菜单，不让三个色块平铺占满账号菜单 -->
          <button
            class="me-pop-item has-sub"
            type="button"
            :aria-expanded="themeOpen"
            @click="themeOpen = !themeOpen"
          >
            <span class="swatch" :style="{ background: THEMES.find((t) => t.key === theme)?.color }"></span>
            <span>主题色</span>
            <span class="sub-current">{{ THEMES.find((t) => t.key === theme)?.name }}</span>
            <ChevronIcon dir="right" :size="13" />
          </button>

          <button
            class="me-pop-item"
            type="button"
            :data-on="state.mainView === 'profile'"
            @click="goProfile"
          >个人主页</button>
          <button class="me-pop-item danger" type="button" @click="doLogout">退出登录</button>
        </div>
      </Transition>

      <!-- 主题色子菜单：从账号菜单右侧弹出，选完两层的关掉 -->
      <Transition name="pop-side">
        <div v-if="accountOpen && themeOpen" class="theme-menu" role="menu" aria-label="主题色">
          <button class="theme-menu-back" type="button" @click="themeOpen = false">
            <ChevronIcon dir="left" :size="13" />主题色
          </button>
          <button
            v-for="item in THEMES"
            :key="item.key"
            class="theme-menu-item"
            type="button"
            role="menuitemradio"
            :aria-checked="theme === item.key"
            :data-on="theme === item.key"
            @click="chooseTheme(item.key)"
          >
            <span class="swatch" :style="{ background: item.color }"></span>
            <span class="theme-menu-name">{{ item.name }}</span>
            <UiIcon v-if="theme === item.key" name="check" :size="14" />
          </button>
        </div>
      </Transition>
    </div>
    </template>

    <!-- 移动端底部面板：会话操作 / 账号与设置共用一层，桌面端永不渲染。
         放在 aside 内部是为了让本组件保持单根节点——两个根节点会让 AppShell 传进来的
         class 落空并触发 Vue 警告；Teleport 实际挂到 body，DOM 位置不受影响 -->
    <Teleport to="body">
    <div v-if="isMobile && (opsItem || accountOpen)" class="m-mask" @click.self="closeSheets">
      <div class="m-sheet" role="dialog" aria-modal="true">
        <template v-if="opsItem">
          <p class="m-sheet-head">{{ opsItem.title || '新对话' }}</p>
          <button class="m-sheet-item" type="button" @click="sheetRename">重命名</button>
          <button class="m-sheet-item" type="button" @click="sheetArchive">
            {{ isArchivedView ? '恢复到会话列表' : '归档' }}
          </button>
          <button class="m-sheet-item danger" type="button" @click="sheetRemove">删除</button>
        </template>

        <template v-else>
          <div class="m-sheet-head m-sheet-me">
            <span class="m-me large">{{ initial }}</span>
            <span>{{ state.account || '已登录' }}</span>
          </div>
          <button class="m-sheet-item" type="button" @click="sheetGo(goPlugins)">插件服务库</button>
          <button class="m-sheet-item" type="button" @click="sheetGo(goNotice)">
            通知
            <span v-if="state.noticeUnread" class="m-sheet-badge">{{ state.noticeUnread > 99 ? '99+' : state.noticeUnread }}</span>
          </button>
          <button class="m-sheet-item" type="button" @click="sheetGo(goFeedback)">意见反馈</button>
          <button class="m-sheet-item" type="button" @click="sheetGo(goProfile)">个人主页</button>

          <div class="m-sheet-themes">
            <span class="m-sheet-label">主题色</span>
            <button
              v-for="item in THEMES"
              :key="item.key"
              class="m-swatch"
              type="button"
              :aria-label="item.name"
              :aria-pressed="theme === item.key"
              :style="{ background: item.color }"
              @click="chooseTheme(item.key)"
            ></button>
          </div>

          <button class="m-sheet-item danger" type="button" @click="doLogout">退出登录</button>
        </template>

        <button class="m-sheet-cancel" type="button" @click="closeSheets">取消</button>
      </div>
    </div>
    </Teleport>
  </aside>
</template>

<style scoped>
.rail {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--rule);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 0 0 auto;
  height: 60px;
  padding: 0 var(--s4);
  border-bottom: 1px solid var(--rule);
}

.mark {
  width: 30px;
  height: 30px;
  object-fit: contain;
}

.name {
  font-family: 'Segoe Script', 'Brush Script MT', cursive;
  font-size: 21px;
  line-height: 1;
  letter-spacing: 0.01em;
  color: var(--ink);
}

/* 功能区块：一条一个入口，排在会话列表上方、和会话用分隔线隔开 */
.functions {
  display: grid;
  gap: 2px;
  flex: 0 0 auto;
  padding: var(--s2);
  border-bottom: 1px solid var(--rule);
}

.fn {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 7px 10px;
  border-radius: var(--r-lg);
  font-size: var(--t-sm);
  color: var(--ink-soft);
  text-align: left;
  transition: background var(--dur) var(--ease), color var(--dur) var(--ease);
}

.fn:hover {
  background: var(--paper-sunken);
  color: var(--ink);
}

/* 插件服务库是顶层视图，进去时这一条点亮，和会话选中态同款语言 */
.fn[data-on='true'] {
  color: var(--ink);
  background: var(--row-active);
  font-weight: 500;
}

.fn svg {
  width: 15px;
  height: 15px;
  flex: 0 0 auto;
}

.fn-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  margin-left: auto;
  padding: 0 4px;
  border-radius: 999px;
  background: var(--signal);
  color: var(--on-signal);
  font-size: 10px;
  line-height: 1;
}

.rail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--s2);
  padding: var(--s3) var(--s3) var(--s3) var(--s4);
  border-bottom: 1px solid var(--rule);
}

.title {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: var(--t-xs);
  font-weight: 500;
  color: var(--muted);
}

.view-btn {
  padding: 2px 0;
  color: var(--muted-soft);
  transition: color 0.15s ease;
}

.view-btn[data-on='true'] {
  color: var(--ink);
}

.view-btn:hover {
  color: var(--ink);
}

.view-sep {
  color: var(--muted-soft);
  opacity: 0.6;
}

.new {
  padding: 5px 12px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  font-size: var(--t-xs);
  color: var(--ink-soft);
}

.new:hover:not(:disabled) {
  border-color: var(--rule-strong);
  background: var(--paper-sunken);
}

.list {
  flex: 1;
  overflow-y: auto;
  padding: var(--s2);
}

/* 空态也要吃掉剩余高度，才能把栏底的账号条顶下去；否则没会话时它会紧跟在提示文字后面。
   视觉（字号/内距/颜色）沿用全局 .empty，这里只补布局。 */
.empty {
  flex: 1;
}

/* 骨架占位：和真实行等高（约 34px），切换时高度不跳 */
.sk-row {
  display: flex;
  align-items: center;
  height: 34px;
  margin-bottom: var(--s1);
  padding: 0 13px;
  border-radius: var(--r-lg);
  background: var(--paper-sunken);
}

.sk-line {
  display: block;
  width: 68%;
  height: 10px;
  border-radius: 3px;
  background: var(--rule);
  animation: sk-pulse 1.1s ease-in-out infinite;
}

.sk-row:nth-child(2) .sk-line {
  width: 78%;
}

.sk-row:nth-child(3) .sk-line {
  width: 54%;
}

.sk-row:nth-child(4) .sk-line {
  width: 72%;
}

.sk-row:nth-child(5) .sk-line {
  width: 61%;
}

@keyframes sk-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.45; }
}

/*
 * 一条会话是一枚 34px 高的圆角长条，但**平时不落底色**：未选中就贴在纸底上，
 * 只有鼠标悬停和选中才浮出色块。整栏五条都铺底色会变成五张卡片，视线没有落点，
 * 反而看不出当前是哪条。
 */
.row {
  position: relative;
  display: flex;
  align-items: center;
  margin-bottom: var(--s1);
  border-radius: var(--r-lg);
  background: transparent;
  transition: background var(--dur) var(--ease);
}

/* 悬停给一档浅底，告诉人这一条可以点；比选中档浅，不与选中抢 */
.row:hover {
  background: var(--paper-sunken);
}

.row::before {
  content: '';
  position: absolute;
  left: 2px;
  top: 8px;
  bottom: 8px;
  width: 3px;
  border-radius: var(--r-pill);
  background: transparent;
}

.row[data-active='true'],
.row[data-active='true']:hover {
  background: var(--row-active);
}

.row[data-active='true']::before {
  background: var(--signal);
}

.open {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
  text-align: left;
  padding: 7px 10px 7px 13px;
  font-size: var(--t-sm);
}

.text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--ink-soft);
}

.row[data-active='true'] .text {
  color: var(--ink);
  font-weight: 500;
}

/* 右侧操作位：宽度固定，时间与两个按钮都收在这 58px 里，
   按钮显不显示都不会挤动标题、也不会把行挤高。 */
.ops {
  position: relative;
  display: flex;
  flex: 0 0 58px;
  align-items: center;
  justify-content: flex-end;
  padding-right: 8px;
}

.when {
  font-size: var(--t-xs);
  line-height: 1;
  color: var(--muted-soft);
  transition: opacity var(--dur) var(--ease);
}

/* 时间让位给按钮：只在按钮真的显形后切换。延迟那 320ms 里时间照常显示，
   否则鼠标一进来时间先消失、按钮还没出来，看着像闪了一下。 */
.ops.ready .when,
.ops:focus-within .when {
  opacity: 0;
}

/* 按钮盖在时间的位置上。未显形时 opacity 0 + pointer-events:none：
   悬停延迟这段时间点下去落到 .row（没有事件），不会误归档、也不会顺手开会话。
   显形由 enterRow 的悬停意图（.ready）驱动；键盘 Tab 聚焦仍可 :focus-within 显出来。 */
.acts {
  position: absolute;
  right: 6px;
  display: flex;
  gap: 2px;
  opacity: 0;
  pointer-events: none;
  transition: opacity var(--dur) var(--ease);
}

.ops.ready .acts,
.ops:focus-within .acts {
  opacity: 1;
  pointer-events: auto;
}

/* 按钮不写 position:relative —— 让 ::after 以 .acts 为定位基准，
   两枚按钮的提示落在同一块（整组左侧），不会盖住旁边那枚按钮。 */
.acts button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: var(--r-sm);
  color: var(--muted-soft);
  transition: color var(--dur) var(--ease), background var(--dur) var(--ease);
}

/* 文字提示：发丝线小标签，落在整组按钮左侧、与按钮同高。
   不用原生 title——延迟长、样式跟着系统走，和这套纸面语言不搭。
   位置收在行高以内（上方会被列表滚动口裁掉，向右会撑出横向滚动）。
   悬停 450ms 才出现：先看清按钮，再给文字，不抢。 */
.acts button::after {
  content: attr(data-tip);
  position: absolute;
  top: 50%;
  right: calc(100% + 7px);
  padding: 3px 7px;
  border: 1px solid var(--rule);
  border-radius: var(--r-sm);
  background: var(--paper-raised);
  color: var(--ink-soft);
  font-size: var(--t-xs);
  line-height: 1.2;
  white-space: nowrap;
  opacity: 0;
  transform: translate(4px, -50%);
  pointer-events: none;
  transition: opacity var(--dur) var(--ease), transform var(--dur) var(--ease);
}

.acts button:hover::after,
.acts button:focus-visible::after {
  opacity: 1;
  transform: translate(0, -50%);
  transition-delay: 0.45s;
}

.acts button:hover {
  color: var(--ink);
  background: var(--paper-sunken);
}

.acts .danger:hover {
  color: var(--alert);
}

/*
 * 触摸设备没有悬停：会话行的「归档 / 重命名 / 删除」原来靠 enterRow 的悬停意图
 * 才显形，手机上永远出不来，等于没法管理会话。这里让按钮常驻、时间让位，
 * 顺便把 24px 的图标撑到 32px——那个尺寸在手机上点不中。
 * 用 (hover: none) 而不是宽度断点：窄窗口的桌面浏览器仍有鼠标，不该跟着变。
 */
@media (hover: none) {
  .ops {
    flex: 0 0 76px;
  }

  .when {
    opacity: 0;
  }

  .acts {
    opacity: 1;
    pointer-events: auto;
    right: 8px;
  }

  .acts button {
    width: 32px;
    height: 32px;
  }
}

/* 改名输入框直接长在行里：高度与 .open 一致，改名时列表不跳 */
.rename {
  flex: 1;
  min-width: 0;
  padding: 4px 8px 4px 13px;
}

.rename-field {
  width: 100%;
  padding: 3px 6px;
  border: 1px solid var(--signal-line);
  border-radius: var(--r-sm);
  background: var(--paper);
  font-size: var(--t-sm);
  color: var(--ink);
}

/* 栏底账号：一行到底，只有头像和名字，不加箭头和提示字样 */
.me-wrap {
  position: relative;
  flex: 0 0 auto;
  margin: 0 var(--s2) var(--s2);
}

.me {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 8px 10px;
  border-radius: var(--r-lg);
  text-align: left;
  transition: background var(--dur) var(--ease);
}

.me:hover,
.me[aria-expanded='true'] {
  background: var(--paper-sunken);
}

.me-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  background: var(--signal);
  color: var(--on-signal);
  font-size: var(--t-xs);
  font-weight: 500;
  line-height: 1;
}

.me-avatar.large {
  width: 34px;
  height: 34px;
  font-size: var(--t-sm);
}

.me-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--t-sm);
  color: var(--ink-soft);
}

/* 账号菜单：贴着账号条上方浮起来，宽度跟着左栏 */
.me-pop {
  position: absolute;
  z-index: var(--z-pop);
  left: 0;
  bottom: calc(100% + 6px);
  width: 100%;
  min-width: 190px;
  padding: 6px;
  border: 1px solid var(--rule);
  border-radius: var(--r-md);
  background: var(--paper-raised);
  box-shadow: 0 8px 24px rgb(0 0 0 / 12%);
  /* 从账号条那一角长出来：位移只有 6px，菜单离触发点本来就近，
     再大就成了「飞进来」；scale 到 .98 是为了给它一点「弹出来」的体积感 */
  transform-origin: left bottom;
}

.pop-enter-active,
.pop-leave-active {
  transition: opacity var(--dur) var(--ease), transform var(--dur) var(--ease);
}

/* 关比开快：走的时候不该让人等 */
.pop-leave-active {
  transition-duration: calc(var(--dur) * 0.7);
}

.pop-enter-from,
.pop-leave-to {
  opacity: 0;
  transform: translateY(6px) scale(0.98);
}

.me-pop-head {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 6px 6px 10px;
}

.me-pop-id {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--t-sm);
  color: var(--ink);
}

/* 主题色入口：账号菜单里只占一行，显示当前档位和右箭头，点开再弹子菜单 */
.me-pop-item.has-sub {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-top: 0;
  border-top: 1px solid var(--rule);
  border-bottom: 1px solid var(--rule);
  border-radius: 0;
}

.me-pop-item.has-sub:hover,
.me-pop-item.has-sub[aria-expanded='true'] {
  color: var(--ink);
  background: var(--paper-sunken);
}

.me-pop-item.has-sub :deep(svg) {
  color: var(--muted-soft);
}

.sub-current {
  margin-left: auto;
  font-size: var(--t-xs);
  color: var(--muted-soft);
}

/* 子菜单：贴在账号菜单右侧、底边对齐，不盖住会话列表 */
.theme-menu {
  position: absolute;
  z-index: var(--z-pop);
  left: calc(100% + 6px);
  bottom: calc(100% + 6px);
  width: 176px;
  padding: 6px;
  border: 1px solid var(--rule);
  border-radius: var(--r-md);
  background: var(--paper-raised);
  box-shadow: 0 8px 24px rgb(0 0 0 / 12%);
  /* 从左侧那条边推开：方向要和它出现的位置一致（在账号菜单右边），
     从下方弹会让人以为它是新的一层而不是上一层的延伸 */
  transform-origin: left bottom;
}

.pop-side-enter-active,
.pop-side-leave-active {
  transition: opacity var(--dur) var(--ease), transform var(--dur) var(--ease);
}

.pop-side-leave-active {
  transition-duration: calc(var(--dur) * 0.7);
}

.pop-side-enter-from,
.pop-side-leave-to {
  opacity: 0;
  transform: translateX(-6px) scale(0.98);
}

.theme-menu-back {
  display: flex;
  align-items: center;
  gap: 5px;
  width: 100%;
  padding: 6px 6px 9px;
  border-bottom: 1px solid var(--rule);
  font-size: var(--t-xs);
  color: var(--muted);
  text-align: left;
}

.theme-menu-back:hover {
  color: var(--ink);
}

.theme-menu-item {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 8px 6px;
  border-radius: var(--r-sm);
  font-size: var(--t-sm);
  color: var(--ink-soft);
  text-align: left;
}

.theme-menu-item:first-of-type {
  margin-top: 4px;
}

.theme-menu-item:hover {
  background: var(--paper-sunken);
}

.theme-menu-item[data-on='true'] {
  color: var(--signal);
  background: var(--signal-soft);
}

.theme-menu-name {
  flex: 1;
}

.swatch {
  display: inline-block;
  flex: 0 0 auto;
  width: 12px;
  height: 12px;
  border: 1px solid var(--rule);
  border-radius: 50%;
}

.me-pop-item {
  display: block;
  width: 100%;
  margin-top: 2px;
  padding: 8px;
  border-radius: var(--r-sm);
  font-size: var(--t-sm);
  color: var(--muted);
  text-align: left;
}

.me-pop-item:hover {
  color: var(--ink);
  background: var(--paper-sunken);
}

.me-pop-item[data-on='true'] {
  color: var(--signal);
  background: var(--signal-soft);
}

.me-pop-item.danger:hover {
  color: var(--alert);
  background: var(--alert-soft);
}

/* ================= 移动端版式 =================
 * 只在 .rail[data-mobile='true'] 下生效，桌面端一行都不命中。
 * 尺寸按手指来：行 56px、点击区 40px、面板项 52px。 */

.rail[data-mobile='true'] {
  position: relative;
  border-right: 0;
  background: var(--paper);
}

.m-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 0 0 auto;
  height: 56px;
  padding: 0 8px 0 var(--s4);
  border-bottom: 1px solid var(--rule);
}

.m-head .mark {
  width: 26px;
  height: 26px;
}

.m-brand {
  font-family: 'Segoe Script', 'Brush Script MT', cursive;
  font-size: 19px;
  line-height: 1;
  color: var(--ink);
}

.m-grow {
  flex: 1;
}

.m-ic {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  color: var(--ink-soft);
}

.m-ic:active {
  background: var(--paper-sunken);
}

/* 未读用一个小点，不挂数字：56px 的头里塞徽章会把铃铛挤扁 */
.m-dot {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--signal);
  box-shadow: 0 0 0 2px var(--paper);
}

.m-me {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  margin-right: 4px;
  border-radius: 50%;
  background: var(--signal-soft);
  color: var(--signal);
  font-size: var(--t-sm);
  font-weight: 500;
}

.m-me.large {
  width: 40px;
  height: 40px;
  font-size: var(--t-md);
}

/* 会话 / 已归档：分段控件比两个下划线页签更好点，也标出了当前段 */
.m-seg {
  display: flex;
  gap: 2px;
  flex: 0 0 auto;
  margin: var(--s3) var(--s4) var(--s2);
  padding: 3px;
  border-radius: var(--r-pill);
  background: var(--paper-sunken);
}

.m-seg button {
  flex: 1;
  padding: 7px 0;
  border-radius: var(--r-pill);
  font-size: var(--t-sm);
  color: var(--muted);
  transition: background var(--dur) var(--ease), color var(--dur) var(--ease);
}

.m-seg button[data-on='true'] {
  background: var(--paper-raised);
  color: var(--ink);
  font-weight: 500;
}

.m-list {
  flex: 1;
  min-height: 0;
  /* 底部留出悬浮钮的位置，最后一条不会被压在下面 */
  padding: 0 0 88px;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.m-item + .m-item {
  border-top: 1px solid var(--rule);
}

.m-row {
  display: flex;
  align-items: center;
  min-height: 56px;
  padding-right: 4px;
}

.m-row[data-active='true'] {
  background: var(--row-active);
  box-shadow: inset 3px 0 0 var(--signal);
}

.m-open {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  flex: 1;
  min-width: 0;
  padding: 12px var(--s3) 12px var(--s4);
  text-align: left;
}

.m-row-title {
  max-width: 100%;
  overflow: hidden;
  font-size: var(--t-md);
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.m-row[data-active='true'] .m-row-title {
  font-weight: 500;
}

.m-row-when {
  font-size: var(--t-xs);
  color: var(--muted);
}

.m-more {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  color: var(--muted);
  font-size: 18px;
  line-height: 1;
}

.m-more:active {
  background: var(--paper-sunken);
  color: var(--ink);
}

.m-rename {
  padding: 10px var(--s4);
}

.m-rename-field {
  width: 100%;
  padding: 9px 12px;
  border: 1px solid var(--signal);
  border-radius: var(--r-lg);
  background: var(--paper-raised);
  font-size: var(--t-md);
  color: var(--ink);
}

.m-sk {
  padding: 18px var(--s4);
}

.m-empty {
  flex: 1;
  padding: var(--s6) var(--s5);
  font-size: var(--t-sm);
  line-height: var(--lh-body);
  color: var(--muted);
}

/* 新建对话：手指够得到的右下角悬浮钮，比顶部那行小按钮好按 */
.m-fab {
  position: absolute;
  right: 16px;
  bottom: 16px;
  z-index: 5;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 52px;
  height: 52px;
  border-radius: 50%;
  background: var(--signal);
  color: var(--on-signal);
  font-size: 26px;
  line-height: 1;
  transition: transform var(--dur) var(--ease);
}

.m-fab:active:not(:disabled) {
  transform: scale(0.94);
}

.m-fab:disabled {
  opacity: 0.5;
}

/* ---------------- 底部面板 ---------------- */

.m-mask {
  position: fixed;
  inset: 0;
  z-index: var(--z-pop);
  display: flex;
  align-items: flex-end;
  background: rgb(0 0 0 / 38%);
  animation: m-fade var(--dur) var(--ease);
}

.m-sheet {
  width: 100%;
  padding-bottom: env(safe-area-inset-bottom);
  border-radius: 20px 20px 0 0;
  background: var(--paper-raised);
  animation: m-rise calc(var(--dur) * 1.6) var(--ease);
}

.m-sheet-head {
  padding: 16px var(--s5) 10px;
  font-size: var(--t-sm);
  color: var(--muted);
}

.m-sheet-me {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: var(--t-md);
  color: var(--ink);
}

.m-sheet-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  min-height: 52px;
  padding: 0 var(--s5);
  font-size: var(--t-md);
  color: var(--ink);
  text-align: left;
}

.m-sheet-item + .m-sheet-item {
  border-top: 1px solid var(--rule);
}

.m-sheet-item:active {
  background: var(--paper-sunken);
}

.m-sheet-item.danger {
  color: var(--alert);
}

.m-sheet-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--signal);
  color: var(--on-signal);
  font-size: 10px;
  line-height: 1;
}

.m-sheet-themes {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 52px;
  padding: 0 var(--s5);
  border-top: 1px solid var(--rule);
}

.m-sheet-label {
  margin-right: auto;
  font-size: var(--t-md);
  color: var(--ink);
}

.m-swatch {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  color: var(--on-signal);
  /* 浅色主题（纸白）在白底面板上会看不见，统一压一条发丝内边 */
  box-shadow: inset 0 0 0 1px var(--rule);
}

/* 选中态用「面板底色的隔离环 + 主色外环」：outline 会贴着圆边啃进去；
   外环用主色而不是墨色，因为「跟随系统」那枚本身就是半黑半白，墨色环会被吃掉 */
.m-swatch[aria-pressed='true'] {
  box-shadow: inset 0 0 0 1px var(--rule), 0 0 0 2px var(--paper-raised), 0 0 0 3.5px var(--signal);
}

.m-sheet-cancel {
  width: 100%;
  min-height: 52px;
  margin-top: 8px;
  border-top: 1px solid var(--rule);
  font-size: var(--t-md);
  color: var(--muted);
}

@keyframes m-fade {
  from { opacity: 0; }
  to { opacity: 1; }
}

@keyframes m-rise {
  from { opacity: 0; transform: translateY(18px); }
  to { opacity: 1; transform: none; }
}
</style>
