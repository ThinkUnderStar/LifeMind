<script setup lang="ts">
/**
 * 外壳：顶栏 + 三个顶层界面。
 *
 * chat（默认）= 左栏（功能区块 + 会话）｜对话｜右侧工作区；
 * plugins / notice / feedback / profile = 左栏四个入口对应的独立整页，对话侧整块收起。
 * 五个大模块由左栏切换，彼此不互相跳转：页内不再放「返回对话」，回对话只走左栏
 * （点会话、点会话/已归档、点新对话都会切回对话模块）。工作区属于对话模块。
 * 左栏同一时刻只有一处选中：在独立页时，会话行与会话/已归档两个页签都不点亮。
 *
 * 没有横跨的顶栏：品牌在左栏顶部，工作区开合与清空记录由 TopActions 在中间列
 * 顶部单独占一行，不浮在内容上；工作区展开时停在其左边，切独立页也不消失。
 * 工作区宽度可拖、开合与宽度都记在本地；窄屏（≤1180）换成底部三段切换。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { backToChat, openWorkspace, startNoticeWatch, state, stopNoticeWatch } from '../core/store'
import SessionRail from './SessionRail.vue'
import ChatColumn from './ChatColumn.vue'
import PanelHost from './PanelHost.vue'
import PluginLibrary from './PluginLibrary.vue'
import NoticePage from './NoticePage.vue'
import ProfilePage from './ProfilePage.vue'
import FeedbackPage from './FeedbackPage.vue'
import TopActions from '../components/TopActions.vue'
import ToastLayer from '../components/ToastLayer.vue'
import NoticeLayer from '../components/NoticeLayer.vue'

const pane = ref<'rail' | 'chat' | 'panel'>('chat')

/* ---------------- 中间内容区与工作区 ---------------- */

function showWorkspace() {
  openWorkspace()
  pane.value = 'panel'
}

/**
 * 底部三段导航在窄屏是唯一的出口。
 *
 * 四个独立页（插件服务库 / 通知 / 意见反馈 / 个人主页）在窄屏会把左栏藏掉，
 * 桌面还能靠左栏点回去，手机上就没有任何返回入口——进去了只能刷新页面。
 * 所以独立页里点这三段中的任何一段，都先把 mainView 拉回对话，再切对应的段。
 */
function toPane(next: 'rail' | 'chat' | 'panel') {
  if (state.mainView !== 'chat') backToChat()
  pane.value = next
}

/* ---------------- 工作区宽度（拖拽） ---------------- */

const OPEN_KEY = 'lm.panel.open'
const WIDTH_KEY = 'lm.panel.width'

function clampWidth(value: number): number {
  const max = Math.min(760, Math.max(360, window.innerWidth - 420))
  return Math.max(320, Math.min(max, value))
}

const panelWidth = ref(clampWidth(Number(localStorage.getItem(WIDTH_KEY)) || 420))
const dragging = ref(false)
let dragStartX = 0
let dragStartWidth = 0

function startDrag(event: PointerEvent) {
  if (!state.workspaceOpen || window.innerWidth <= 1180) return
  dragging.value = true
  dragStartX = event.clientX
  dragStartWidth = panelWidth.value
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  document.body.style.cursor = 'col-resize'
  document.body.style.userSelect = 'none'
}

function moveDrag(event: PointerEvent) {
  if (!dragging.value) return
  panelWidth.value = clampWidth(dragStartWidth + (dragStartX - event.clientX))
}

function endDrag(event: PointerEvent) {
  if (!dragging.value) return
  dragging.value = false
  const el = event.currentTarget as HTMLElement
  if (el.hasPointerCapture?.(event.pointerId)) el.releasePointerCapture(event.pointerId)
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
  localStorage.setItem(WIDTH_KEY, String(Math.round(panelWidth.value)))
}

function nudge(delta: number) {
  panelWidth.value = clampWidth(panelWidth.value + delta)
  localStorage.setItem(WIDTH_KEY, String(Math.round(panelWidth.value)))
}

const mainStyle = computed(() => ({
  gridTemplateColumns:
    state.mainView !== 'chat'
      ? `var(--w-rail) minmax(0, 1fr)`
      : state.workspaceOpen
        ? `var(--w-rail) minmax(0, 1fr) ${panelWidth.value}px`
        : `var(--w-rail) minmax(0, 1fr) 0px`,
}))

onMounted(() => {
  // 通知的拉取时机由 store 统一管：可见时 5s 一拍，不可见时停，
  // 重新可见/获得焦点/网络恢复立刻补一拍（原来这里是死板的 30s setInterval）
  startNoticeWatch()
})

onBeforeUnmount(() => {
  stopNoticeWatch()
})
</script>

<template>
  <div class="shell" :data-pane="pane">
    <!-- 左栏是全局导航，五个顶层视图都留着它，才能在独立页里切回对话 -->
    <div class="main" :style="mainStyle" :data-view="state.mainView" :data-dragging="dragging">
      <SessionRail class="rail" />

      <!-- 中间列：清空记录 / 工作区只属于对话，独立页不占这一行 -->
      <div class="center">
        <TopActions v-if="state.mainView === 'chat'" />

        <ChatColumn v-if="state.mainView === 'chat'" class="view chat" />
        <PluginLibrary v-else-if="state.mainView === 'plugins'" class="view library" />
        <NoticePage v-else-if="state.mainView === 'notice'" class="view notice-view" />
        <ProfilePage v-else-if="state.mainView === 'profile'" class="view profile-view" />
        <FeedbackPage v-else class="view feedback-view" />
      </div>

      <div v-if="state.mainView === 'chat' && state.workspaceOpen" class="panel-slot">
        <div
          class="resizer"
          role="separator"
          aria-label="拖动调整工作区宽度"
          aria-orientation="vertical"
          tabindex="0"
          @pointerdown="startDrag"
          @pointermove="moveDrag"
          @pointerup="endDrag"
          @pointercancel="endDrag"
          @keydown.left.prevent="nudge(24)"
          @keydown.right.prevent="nudge(-24)"
        >
          <span class="grip"></span>
        </div>
        <PanelHost class="panel" />
      </div>
    </div>

    <!-- 窄屏底部三段导航。独立页里也要显示——那是手机上唯一的返回入口，
         桌面靠 .tabs{display:none} 收掉，不受影响 -->
    <nav class="tabs" aria-label="切换区域">
      <button type="button" :aria-current="pane === 'rail' && state.mainView === 'chat'" @click="toPane('rail')">会话</button>
      <button type="button" :aria-current="pane === 'chat' && state.mainView === 'chat'" @click="toPane('chat')">对话</button>
      <button type="button" :aria-current="pane === 'panel' && state.mainView === 'chat'" @click="showWorkspace">工作区</button>
    </nav>

    <ToastLayer />
    <NoticeLayer />
  </div>
</template>

<style scoped>
.shell {
  display: grid;
  grid-template-rows: minmax(0, 1fr) auto;
  height: 100%;
  overflow: hidden;
  /*
   * 刘海屏/圆角屏：内容要退到安全区以内，否则左栏顶部的品牌和右栏的标签会被遮住。
   * 底部那条由 .tabs 自己吃（它就在最下面，padding 长在这里才不会被裁）。
   * 没有安全区的设备上 env() 全是 0，等于没写。
   */
  padding-top: env(safe-area-inset-top);
  padding-left: env(safe-area-inset-left);
  padding-right: env(safe-area-inset-right);
}

/* ---------------- 主体 ---------------- */

/*
 * 行高必须写成 minmax(0, 1fr)，不能留给 auto。
 *
 * grid 的隐式行是 auto，而行高由「该行 item 的 min-content」决定；grid item 的
 * min-height 默认又是 auto，于是链条变成：面板内容多高 → .panel-slot 多高 →
 * 整行多高。.main 的 overflow:hidden 只裁掉溢出部分，**裁不住行高本身**——
 * 同一行的 .center 和 .rail 会被一起拉高，对话列的输入框被推到几千像素以外，
 * 面板自己的 .body 因为 clientHeight 等于内容高度，反而滚不动了。
 *
 * 这一条把行高锁死在容器内，配合下面 .panel-slot 的 min-height:0 断开传递。
 */
.main {
  display: grid;
  grid-template-rows: minmax(0, 1fr);
  min-height: 0;
  overflow: hidden;
  /*
   * 工作区开合靠列宽从 0 长到 N（或收回去），过渡写在这里而不是给面板本身做位移：
   * 面板是被列宽「让」出来的，跟手的是分栏线，视觉上才是抽屉拉开而不是浮层飘入。
   * 拖拽手柄期间必须关掉——指针已经在拖、宽度还追着动画跑，手感会发飘。
   */
  transition: grid-template-columns calc(var(--dur) * 1.7) var(--ease);
}

.main[data-dragging='true'] {
  transition: none;
}

.view {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

/* 中间列：操作组占顶部一行，视图吃掉剩下的高度，两者互不覆盖 */
.center {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.center > .view {
  flex: 1;
  min-height: 0;
}

/* 面板槽是 grid item：不显式给 min-height:0 的话默认 auto，
   内容一长就把整行撑高（详见上面 .main 的注释） */
.panel-slot {
  position: relative;
  display: flex;
  min-width: 0;
  min-height: 0;
  /* 挂载时内容淡入 + 右移 10px：宽度由列宽过渡带着展开，这里只补内容层，
     否则面板会在 0 宽的容器里「啪」一下整块出现 */
  animation: panel-in calc(var(--dur) * 1.7) var(--ease) both;
}

@keyframes panel-in {
  from {
    opacity: 0;
    transform: translateX(10px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

.panel {
  flex: 1;
  min-width: 0;
}

.resizer {
  position: absolute;
  z-index: 8;
  left: -5px;
  top: 0;
  bottom: 0;
  width: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: col-resize;
  touch-action: none;
}

.grip {
  width: 2px;
  height: 28px;
  border-radius: 2px;
  background: var(--rule-strong);
  transition: background var(--dur) var(--ease);
}

.resizer:hover .grip,
.resizer:focus-visible .grip {
  background: var(--signal);
}

/* ---------------- 窄屏 ---------------- */

.tabs {
  display: none;
}

@media (max-width: 1180px) {
  .main {
    grid-template-columns: minmax(0, 1fr) !important;
  }

  /* 窄屏工作区是整屏，没有分栏可拖；手柄留着只会露一条毛边在左边缘，
     而且 startDrag 里已经对 ≤1180 直接返回，拖了也没反应 */
  .resizer {
    display: none;
  }

  .rail,
  .center,
  .panel-slot {
    display: none;
  }

  .shell[data-pane='rail'] .rail,
  .shell[data-pane='chat'] .center,
  .shell[data-pane='panel'] .panel-slot {
    display: flex;
    flex: 1;
    min-width: 0;
  }

  /* 四个独立页：窄屏下整页铺满，不受三段切换影响 */
  .main:not([data-view='chat']) .rail {
    display: none;
  }

  .main:not([data-view='chat']) .center {
    display: flex;
    flex: 1;
    min-width: 0;
  }

  .main[data-view='plugins'] .library,
  .main[data-view='notice'] .notice-view,
  .main[data-view='profile'] .profile-view,
  .main[data-view='feedback'] .feedback-view {
    display: flex;
  }

  .tabs {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    border-top: 1px solid var(--rule);
    background: var(--paper-raised);
    padding-bottom: env(safe-area-inset-bottom);
  }

  .tabs button {
    margin: 6px 5px;
    padding: 9px 0;
    border-radius: var(--r-pill);
    font-size: var(--t-xs);
    color: var(--muted);
  }

  .tabs button[aria-current='true'] {
    color: var(--ink);
    background: var(--signal-soft);
    box-shadow: inset 0 0 0 1px var(--signal-line);
  }
}

</style>
