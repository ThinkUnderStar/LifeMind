<script setup lang="ts">
/**
 * 到点提醒。这是「网页内弹窗」的落地形态：不做全屏遮罩，
 * 用户正在读一段回复时，全屏遮罩会把他按在原地；屏幕上方居中的一张卡片更容易被看到。
 *
 * 只显示最新一条。多条堆叠会把屏幕上方糊满，而提醒的价值在「知道有这件事」，
 * 不在「一次看完」——剩下的数量用一行小字说明，点它去通知箱看全量。
 *
 * 形态：一整张圆角纸片，四边同一条发丝线 + 浮层投影。不要左边那条 3px 主色竖条——
 * 竖条会把卡片切成「提示框 + 内容」两块，像十几年前的 alert，也压掉了标题的分量；
 * 主色改由顶栏那颗小圆点承担，级别（level）不同点色不同。
 */
import { computed, onUnmounted } from 'vue'
import { gsap } from 'gsap'
import { dismissNotice, openNotice, state } from '../core/store'
import UiIcon from './UiIcon.vue'

const current = computed(() => state.notices[0])
const rest = computed(() => Math.max(0, state.notices.length - 1))

const TYPE_TEXT: Record<string, string> = {
  reminder: '日程提醒',
  health: '健康提醒',
  system: '系统通知',
  feedback: '反馈回复',
}

function typeText(type: string): string {
  return TYPE_TEXT[type] ?? '通知'
}

/* 动效只负责表现：挂载/卸载仍交给 Vue，GSAP 挂在 Transition 的 JS hook 上 */
function reducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

let activeTl: gsap.core.Timeline | null = null

function onEnter(el: Element, done: () => void) {
  const card = el as HTMLElement
  if (reducedMotion()) {
    done()
    return
  }
  activeTl?.kill()
  activeTl = gsap
    .timeline({ onComplete: done })
    .fromTo(
      card,
      { autoAlpha: 0, y: -18, scale: 0.96 },
      { autoAlpha: 1, y: 0, scale: 1, duration: 0.42, ease: 'back.out(1.5)' },
    )
}

function onLeave(el: Element, done: () => void) {
  const card = el as HTMLElement
  if (reducedMotion()) {
    done()
    return
  }
  activeTl?.kill()
  activeTl = gsap
    .timeline({ onComplete: done })
    .to(card, { autoAlpha: 0, y: -10, scale: 0.98, duration: 0.16, ease: 'power2.in' })
}

onUnmounted(() => activeTl?.kill())
</script>

<template>
  <Transition :css="false" @enter="onEnter" @leave="onLeave">
    <aside v-if="current" class="notice" role="alert">
      <div class="head">
        <span class="kind" :data-level="current.level">
          <i class="pip" aria-hidden="true"></i>{{ typeText(current.type) }}
        </span>
        <button class="close" type="button" aria-label="关闭提醒" @click="dismissNotice(current.id)">
          <UiIcon name="close" :size="11" />
        </button>
      </div>

      <h3 class="title">{{ current.title }}</h3>
      <p v-if="current.content" class="content">{{ current.content }}</p>

      <div class="foot">
        <button v-if="rest" class="more" type="button" @click="openNotice()">
          还有 {{ rest }} 条
        </button>
        <span v-else></span>
        <button class="done" type="button" @click="dismissNotice(current.id)">知道了</button>
      </div>
    </aside>
  </Transition>
</template>

<style scoped>
.notice {
  position: fixed;
  /* 屏幕上方居中：left 50% 加负一半宽度，比 translateX 更稳——
     GSAP 入场要拿 transform 做位移和缩放，两者叠在同一属性上会互相覆盖 */
  top: var(--s4);
  left: 50%;
  /* 600px：一段两三句的提醒基本一行写完，长文案也只折两行；
     再宽会横跨整个对话区，和正文抢视线。
     窄屏必须跟着视口收——固定 600px 在 390 的屏幕上两边各溢出 100px 以上。
     居中仍用负 margin 而不是 translateX：GSAP 入场要拿 transform 做位移，会互相覆盖 */
  width: min(600px, calc(100vw - 2 * var(--s4)));
  margin-left: calc(min(600px, calc(100vw - 2 * var(--s4))) / -2);
  padding: var(--s4);
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper-raised);
  box-shadow: var(--shadow-pop);
  z-index: var(--z-pop);
}

.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--s2);
}

.kind {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--t-xs);
  color: var(--muted);
  letter-spacing: 0.04em;
}

/* 级别：0 普通、1 重要、2 紧急。只换点的颜色，不加粗、不换底——文案已经说明轻重 */
.pip {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--muted-soft);
}

.kind[data-level='1'] .pip {
  background: var(--signal);
}

.kind[data-level='2'] .pip {
  background: var(--alert);
}

.close {
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  /* 负外边距把按钮的点击区域做大，视觉上仍与标题右沿对齐 */
  margin: -5px -5px -5px 0;
  border-radius: var(--r-pill);
  color: var(--muted-soft);
  transition: color var(--dur) var(--ease), background var(--dur) var(--ease);
}

.close:hover {
  color: var(--ink);
  background: var(--paper-sunken);
}

.title {
  margin-top: var(--s2);
  font-size: var(--t-md);
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: -0.01em;
  color: var(--ink);
}

.content {
  margin-top: 6px;
  font-size: var(--t-sm);
  line-height: 1.65;
  color: var(--ink-soft);
  /* 断行优先避头尾和孤字：提醒常是一两句话，末行只落两三个字最显廉价 */
  text-wrap: pretty;
  max-height: 5em;
  overflow-y: auto;
}

.foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--s2);
  margin-top: var(--s4);
}

.more {
  padding: 2px 0;
  font-size: var(--t-xs);
  color: var(--muted);
  transition: color var(--dur) var(--ease);
}

.more:hover {
  color: var(--ink);
}

/* 主操作不做描边方块：描边按钮在这一屏里像一个待填的表单格子 */
.done {
  padding: 6px 16px;
  border-radius: var(--r-pill);
  background: var(--signal-soft);
  /* 字色用墨色而不是主色：深色主题的主色是浅灰白，压在 signal-soft 上发闷 */
  color: var(--ink);
  font-size: var(--t-sm);
  font-weight: 500;
  transition: background var(--dur) var(--ease), color var(--dur) var(--ease);
}

.done:hover {
  background: color-mix(in srgb, var(--signal) 18%, transparent);
}
</style>
