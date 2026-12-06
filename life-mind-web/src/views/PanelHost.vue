<script setup lang="ts">
/**
 * 右侧工作区：一组浏览器式的页面。
 *
 * 空白页是入口，只列出**已绑定**且前端已做好的插件，点一张就在**当前页**打开；
 * 「＋」新建空白页，再去开别的插件，同一个插件也能开多张页。
 * 这里只放插件面板；左栏里的四个入口都是独立界面，不占这里的标签。绑定/解绑统一在插件服务库做。
 */
import { computed } from 'vue'
import {
  addWorkspacePage,
  closeWorkspacePage,
  openKnowledgePage,
  openPluginHere,
  selectWorkspacePage,
  state,
} from '../core/store'
import type { WorkspacePage } from '../core/types'
import { PLUGIN_MANIFESTS, resolvePlugin } from '../core/plugin-registry'
import { isMobile } from '../core/viewport'
import KnowledgePanel from '../plugins/kb/KnowledgePanel.vue'
import ChevronIcon from '../components/ChevronIcon.vue'
import UiIcon from '../components/UiIcon.vue'
import type { ICON_PATHS } from '../core/icons'

const current = computed(() => state.workspacePages.find((p) => p.key === state.workspacePage))
const isKbPage = computed(() => current.value?.kind === 'kb')
const manifest = computed(() =>
  current.value?.kind === 'plugin' && current.value.pluginKey
    ? resolvePlugin(current.value.pluginKey)
    : undefined,
)

type IconName = keyof typeof ICON_PATHS

function iconOf(page: WorkspacePage): IconName {
  if (page.kind === 'kb') return 'copy'
  return page.pluginKey ? (resolvePlugin(page.pluginKey)?.icon ?? 'apps') : 'apps'
}

/**
 * 工作区只列**已绑定**的插件：解绑后这里看不见，是插件服务库统一管理绑定的直接结果。
 * 启停开关不放在这里——要去插件服务库解绑，避免两处入口各说各话。
 */
const entries = computed(() =>
  PLUGIN_MANIFESTS.map((m) => {
    const info = state.plugins.find((p) => p.pluginKey === m.key)
    return {
      key: m.key,
      name: info?.name || m.name,
      desc: info?.description || m.hint,
      icon: m.icon,
    }
  }).filter((e) => {
    const info = state.plugins.find((p) => p.pluginKey === e.key)
    // 没配过（info 为空）时按 manifest 默认可点；明确解绑的才排除
    return !info || info.enabled
  }),
)

const soon = computed(() =>
  state.plugins
    .filter((p) => p.enabled && !PLUGIN_MANIFESTS.some((m) => m.key === p.pluginKey))
    .map((p) => p.name),
)

/* ---------------- 移动端：入口列表 ↔ 全屏详情 ---------------- */

/**
 * 手机上不摆浏览器式标签栏：屏幕只有 390px，标签一多就横滚，
 * 关页面的小 × 更是难点。改成「列表 → 详情 → 返回」两级，一次只在一页。
 */
const detailOpen = computed(() => isKbPage.value || !!manifest.value)

function backToList() {
  if (state.workspacePage) closeWorkspacePage(state.workspacePage)
}

</script>

<template>
  <aside class="workspace" :data-mobile="isMobile">
    <!-- 移动端只有一条页头：列表态是「工作区」，详情态多一个返回箭头 -->
    <header v-if="isMobile" class="m-head">
      <button
        v-if="detailOpen"
        class="m-back"
        type="button"
        aria-label="返回工作区"
        @click="backToList"
      >‹</button>
      <span class="m-title">{{ detailOpen ? (current?.label || '工作区') : '工作区' }}</span>
    </header>

    <!-- 浏览器式标签栏：只有桌面端才有 -->
    <nav v-if="!isMobile" class="tabbar" aria-label="工作区页面">
      <div class="tabs">
        <button
          v-for="page in state.workspacePages"
          :key="page.key"
          class="tab"
          type="button"
          :data-active="state.workspacePage === page.key"
          :title="page.label"
          @click="selectWorkspacePage(page.key)"
        >
          <UiIcon class="favicon" :name="iconOf(page)" :size="14" />
          <span class="tab-label">{{ page.label }}</span>
          <span
            class="tab-close"
            role="button"
            tabindex="0"
            title="关闭这一页"
            @click.stop="closeWorkspacePage(page.key)"
            @keydown.enter.stop="closeWorkspacePage(page.key)"
          >×</span>
        </button>
        <button class="tab-new" type="button" title="新建空白页" aria-label="新建空白页" @click="addWorkspacePage()">＋</button>
      </div>
    </nav>

    <div class="content">
      <KnowledgePanel v-if="isKbPage" :key="`kb-${state.sessionId ?? 0}`" />
      <component :is="manifest.panel" v-else-if="manifest" :key="state.workspacePage" />

      <div v-else class="blank" :data-mobile="isMobile">
        <div class="intro">
          <h2>工作区</h2>
          <p>下面只列已绑定的服务，绑定或解绑去左侧插件服务库。知识库不是插件，跟着当前会话走。</p>
        </div>

        <!-- 知识库不是插件服务，所以不放进下面的 entries（那批来自插件清单、可启停）。
             形态也刻意不同：插件是「可启停的服务卡片」，这里是一条跟着会话走的资料带——
             左侧竖线 + 无边框，一眼就能看出它不是同一类东西 -->
        <section class="kb-strip">
          <span class="group-label">本会话资料</span>
          <button class="kb-open" type="button" title="打开本会话的知识库" @click="openKnowledgePage()">
            <span class="kb-mark">
              <UiIcon name="list" :size="16" />
            </span>
            <span class="kb-body">
              <span class="kb-line">
                <strong>知识库</strong>
                <em>跟随本会话</em>
              </span>
              <span class="kb-desc">本会话上传的资料，可直接在对话里问</span>
            </span>
            <span class="kb-go">打开<ChevronIcon :size="13" /></span>
          </button>
        </section>

        <div v-if="!entries.length" class="none">
          还没有绑定任何服务。去插件服务库绑定一个，它就会出现在这里。
        </div>

        <section v-else class="plugins">
          <span class="group-label">已绑定服务</span>
          <div class="cards">
            <div v-for="item in entries" :key="item.key" class="card">
              <button class="open" type="button" :title="`打开${item.name}`" @click="openPluginHere(item.key)">
                <span class="card-icon">
                  <UiIcon :name="item.icon" :size="17" />
                </span>
                <span class="card-text">
                  <strong>{{ item.name }}</strong>
                  <span class="desc">{{ item.desc }}</span>
                </span>
                <span class="state">打开<ChevronIcon :size="13" /></span>
              </button>
            </div>
          </div>
        </section>

        <p v-if="soon.length" class="soon">即将开放：{{ soon.join('、') }}</p>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.workspace {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--paper);
}

/* 浏览器顶部：深一档的 chrome 底 + 抬起的纸白活动标签 */
.tabbar {
  display: flex;
  align-items: flex-end;
  flex: 0 0 auto;
  height: 44px;
  padding: 0 8px;
  background: var(--chrome);
}

.tabs {
  display: flex;
  align-items: flex-end;
  flex: 1;
  min-width: 0;
  overflow-x: auto;
  scrollbar-width: none;
}

.tabs::-webkit-scrollbar {
  display: none;
}

.tab {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 34px;
  max-width: 176px;
  flex: 0 0 auto;
  padding: 0 8px 0 12px;
  border: 1px solid transparent;
  border-bottom: none;
  /* 左边沿保持直边，只把右侧做成弧线 */
  border-radius: 0 var(--r-lg) 0 0;
  color: var(--muted);
  font-size: var(--t-xs);
  white-space: nowrap;
}

.tab + .tab {
  margin-left: 2px;
}

.tab:hover {
  color: var(--ink);
  background: var(--paper-sunken);
}

.tab[data-active='true'] {
  position: relative;
  z-index: 1;
  height: 38px;
  border-color: var(--rule);
  background: var(--paper);
  color: var(--ink);
}

.tab-label {
  overflow: hidden;
  text-overflow: ellipsis;
}


.tab-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  flex: 0 0 auto;
  border-radius: 50%;
  font-size: 13px;
  line-height: 1;
  color: var(--muted-soft);
}

.tab:not([data-active='true']) .tab-close {
  visibility: hidden;
}

.tab:hover .tab-close,
.tab:focus-within .tab-close {
  visibility: visible;
}

.tab-close:hover {
  color: var(--alert);
  background: var(--alert-soft);
}

/*
 * 触摸设备没有悬停：非活动页签的 × 靠 .tab:hover 才可见，手机上等于关不掉标签页。
 * 这里让 × 常驻并撑到 28px，＋ 撑到 36px——16px 的 × 在手机上点不中。
 */
@media (hover: none) {
  .tab:not([data-active='true']) .tab-close {
    visibility: visible;
  }

  .tab-close {
    width: 28px;
    height: 28px;
    font-size: 15px;
  }

  .tab-new {
    width: 36px;
    height: 36px;
  }

  /* 手机上一次只看得见两三个页签，把单个页签收窄，多留一个出来 */
  .tab {
    max-width: 132px;
    padding: 0 6px 0 10px;
    gap: 5px;
  }
}

.tab-new {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  flex: 0 0 auto;
  margin: 0 0 4px 6px;
  border-radius: 50%;
  font-size: 17px;
  color: var(--muted);
}

.tab-new:hover {
  color: var(--ink);
  background: var(--paper-sunken);
}

.content {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  min-width: 0;
}

.blank {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: var(--s6) var(--s5);
}

.intro h2 {
  font-size: 19px;
  font-weight: 500;
  letter-spacing: -0.01em;
}

.intro p {
  margin-top: 7px;
  font-size: var(--t-xs);
  line-height: 1.7;
  color: var(--muted);
}

/* 插件入口是横着的长条，不是方块：图标 | 名称+说明 | 打开 */
.cards {
  display: grid;
  gap: var(--s2);
}

/* 分组小标题：知识库那块叫「本会话资料」，插件那块叫「已绑定服务」，
   先把「两类东西」说清楚，再靠形态拉开差别 */
.group-label {
  display: block;
  margin-bottom: var(--s2);
  font-size: 11px;
  line-height: 1.6;
  letter-spacing: 0.08em;
  color: var(--muted-soft);
}

.plugins {
  margin-top: var(--s5);
}

/* —— 知识库：资料带，不是卡片 ——
   左侧 2px 竖线 + 无边框 + 浅底，和下面那些描边卡片一眼分得开；
   悬浮时竖线变主色、整条轻微右移，动静都不大，但和卡片的浮起明显不同 */
.kb-strip {
  margin-top: var(--s5);
}

.kb-open {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 11px 14px 11px 12px;
  border: 0;
  border-left: 2px solid var(--signal-line);
  border-radius: 0 var(--r-md) var(--r-md) 0;
  background: var(--signal-soft);
  text-align: left;
  transition: border-color var(--dur) var(--ease), background var(--dur) var(--ease),
    padding-left var(--dur) var(--ease);
}

.kb-open:hover {
  border-left-color: var(--signal);
  background: var(--paper-raised);
  padding-left: 16px;
}

.kb-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 50%;
  color: var(--signal);
}

.kb-body {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.kb-line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.kb-line strong {
  font-size: var(--t-sm);
  font-weight: 500;
  color: var(--ink);
}

/* 「跟随本会话」这枚小签是知识库与插件最直接的区别：插件跟着账号走，它跟着会话走 */
.kb-line em {
  flex: 0 0 auto;
  padding: 1px 7px;
  border: 1px solid var(--signal-line);
  border-radius: var(--r-pill);
  font-style: normal;
  font-size: 10px;
  line-height: 1.6;
  color: var(--signal);
}

.kb-desc {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--t-xs);
  color: var(--muted);
}

.kb-go {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex: 0 0 auto;
  font-size: var(--t-xs);
  color: var(--signal);
}

.kb-go svg,
.state svg {
  transition: transform var(--dur) var(--ease);
}

.kb-open:hover .kb-go svg,
.card:hover .state svg {
  transform: translateX(3px);
}

/* —— 插件卡片 ——
   悬浮三件事同时发生：整块抬起 2px、左侧主色竖条从中间展开、图标块翻成实心。
   都用 transform / 颜色过渡，不碰布局，所以不会带着下面的卡片一起抖 */
.card {
  position: relative;
  display: flex;
  align-items: center;
  gap: 2px;
  overflow: hidden;
  padding-right: 10px;
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  transition: transform var(--dur) var(--ease), border-color var(--dur) var(--ease),
    background var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}

.card::before {
  content: '';
  position: absolute;
  inset: 0 auto 0 0;
  width: 2px;
  background: var(--signal);
  transform: scaleY(0);
  transition: transform var(--dur) var(--ease);
}

.card:hover {
  transform: translateY(-2px);
  border-color: var(--signal-line);
  background: var(--paper-raised);
  box-shadow: var(--shadow-pop);
}

.card:hover::before {
  transform: scaleY(1);
}

.open {
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  flex: 1;
  min-width: 0;
  padding: 12px 6px 12px 14px;
  text-align: left;
}

.card-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border-radius: var(--r-md);
  background: var(--signal-soft);
  color: var(--signal);
  transition: background var(--dur) var(--ease), color var(--dur) var(--ease),
    transform var(--dur) var(--ease);
}

/* 图标块翻成实心并轻微倾斜：比整块变色更有「被指到」的手感 */
.card:hover .card-icon {
  background: var(--signal);
  color: var(--on-signal);
  transform: rotate(-4deg) scale(1.05);
}

.card-text {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}


.card strong {
  font-size: var(--t-sm);
  font-weight: 500;
  color: var(--ink);
}

.desc {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--t-xs);
  color: var(--muted);
}

.state {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex: 0 0 auto;
  font-size: var(--t-xs);
  color: var(--signal);
}

.none {
  margin-top: var(--s4);
  font-size: var(--t-xs);
  color: var(--muted);
}

.soon {
  margin-top: var(--s6);
  padding-top: var(--s4);
  border-top: 1px solid var(--rule);
  font-size: var(--t-xs);
  color: var(--muted-soft);
}

/* ================= 移动端版式 ================= */

.m-head {
  display: flex;
  align-items: center;
  gap: 2px;
  flex: 0 0 auto;
  height: 56px;
  padding: 0 var(--s4) 0 var(--s2);
  border-bottom: 1px solid var(--rule);
  background: var(--paper);
}

.m-back {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  color: var(--ink);
  font-size: 26px;
  line-height: 1;
  /* 单书名号箭头字形本身偏右，补 2px 让它在圆里看起来居中 */
  padding-bottom: 2px;
}

.m-back:active {
  background: var(--paper-sunken);
}

.m-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  font-size: var(--t-lg);
  font-weight: 500;
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 入口列表：页头已经写了「工作区」，桌面那句长说明在手机上只会把卡片挤下去 */
.blank[data-mobile='true'] {
  padding: var(--s4);
}

.blank[data-mobile='true'] .intro {
  display: none;
}

.blank[data-mobile='true'] .kb-strip {
  margin-top: 0;
}

.blank[data-mobile='true'] .plugins {
  margin-top: var(--s5);
}
</style>
