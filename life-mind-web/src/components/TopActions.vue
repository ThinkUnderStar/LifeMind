<script setup lang="ts">
/**
 * 对话区右上角的操作组：清空当前会话 + 工作区开合。
 *
 * 放在 AppShell 中间列的顶部：独占一行的高度，行内只有一个贴右上角（工作区
 * 左边界外）的窄条盒子，既不在视口最右压住工作区，也不占满整行挤对话正文。
 * 只有对话页才渲染这一组；插件库/通知/个人主页等独立页由 AppShell 条件挂载。
 * 清空按钮恒定存在、不隐藏；没有会话、没有消息或正在流式输出时禁用（点不了）。
 */
import { onUnmounted, ref, watch } from 'vue'
import { gsap } from 'gsap'
import { clearConversation, state, toast, toggleWorkspace } from '../core/store'
import UiIcon from './UiIcon.vue'

const confirmingClear = ref(false)
const clearing = ref(false)

/* 动效只负责表现：v-if 的挂载/卸载仍交给 Vue，GSAP 挂在 Transition 的 JS hook 上。
   与 tokens.css:138 的 prefers-reduced-motion 策略对齐——系统要求减少动效时直接 done()。*/
function reducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

let activeTl: gsap.core.Timeline | null = null

function onModalEnter(el: Element, done: () => void) {
  const mask = el as HTMLElement
  const modal = mask.querySelector('.modal') as HTMLElement | null
  if (reducedMotion() || !modal) {
    done()
    return
  }
  activeTl?.kill()
  activeTl = gsap.timeline({ onComplete: done })
    .fromTo(mask, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.18, ease: 'none' })
    .fromTo(
      modal,
      { autoAlpha: 0, y: 16, scale: 0.96 },
      { autoAlpha: 1, y: 0, scale: 1, duration: 0.34, ease: 'back.out(1.6)' },
      '<0.02',
    )
}

function onModalLeave(el: Element, done: () => void) {
  const mask = el as HTMLElement
  const modal = mask.querySelector('.modal') as HTMLElement | null
  if (reducedMotion() || !modal) {
    done()
    return
  }
  activeTl?.kill()
  activeTl = gsap.timeline({ onComplete: done })
    .to(modal, { autoAlpha: 0, y: 8, scale: 0.98, duration: 0.16, ease: 'power2.in' })
    .to(mask, { autoAlpha: 0, duration: 0.16, ease: 'none' }, '<')
}

onUnmounted(() => activeTl?.kill())

watch(
  () => state.sessionId,
  () => {
    confirmingClear.value = false
  },
)

function askClear() {
  if (state.streaming) return toast('正在回答，稍后再清空', 'error')
  if (state.sessionId === null || !state.messages.length) {
    return toast('先选一条有记录的会话', 'error')
  }
  confirmingClear.value = true
}

async function doClear() {
  if (state.sessionId === null || clearing.value) return
  clearing.value = true
  try {
    await clearConversation(state.sessionId)
    confirmingClear.value = false
    toast('已清空这个会话的记录')
  } catch (error) {
    toast(error instanceof Error ? error.message : '清空失败', 'error')
  } finally {
    clearing.value = false
  }
}

function onWorkspace() {
  toggleWorkspace()
}
</script>

<template>
  <!-- 顶部第一行：整行占位，里面只放一个贴右上角的窄条盒子，不压正文 -->
  <div class="ops-row">
    <div class="ops-box">
      <button
        class="top-op"
        type="button"
        :disabled="state.sessionId === null || !state.messages.length || state.streaming"
        @click="askClear"
      >
        清空记录
      </button>

      <button class="top-op workspace-op" type="button" title="打开或收起工作区" @click="onWorkspace">
        <UiIcon name="apps" :size="14" />
        工作区
      </button>
    </div>
  </div>

  <Teleport to="body">
    <Transition :css="false" @enter="onModalEnter" @leave="onModalLeave">
      <div v-if="confirmingClear" class="modal-mask" @click.self="confirmingClear = false">
        <div class="modal" role="dialog" aria-modal="true" aria-labelledby="clear-title">
          <h2 id="clear-title">清空这个会话的记录？</h2>
          <p>这条会话的全部消息会被删除，且不可恢复。会话本身保留，还能继续对话。</p>
          <div class="modal-acts">
            <button class="top-op" type="button" @click="confirmingClear = false">取消</button>
            <button class="top-op danger" type="button" :disabled="clearing" @click="doClear">
              {{ clearing ? '清空中…' : '确认清空' }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
/* 顶部第一行：整行占位，但只把窄盒子推到右上角；盒子不占满整行，也不压正文 */
.ops-row {
  display: flex;
  justify-content: flex-end;
  flex: 0 0 auto;
  padding: 12px 18px 6px;
  box-sizing: border-box;
}

/* 贴右上角的窄条盒子：工作区展开时自然停在工作区左边界外，不盖标签栏 */
.ops-box {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--rule);
  border-radius: var(--r-pill);
  background: var(--paper-raised);
}

/* 两个按钮共用一套：同高、同圆角、同字号；盒内不重复描边 */
.top-op {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 11px;
  border: 0;
  border-radius: var(--r-pill);
  background: transparent;
  font-size: var(--t-xs);
  color: var(--muted);
  white-space: nowrap;
  transition: color var(--dur) var(--ease), background var(--dur) var(--ease);
}

.top-op:hover:not(:disabled) {
  color: var(--ink);
  background: var(--paper-sunken);
}

.top-op:disabled {
  opacity: 0.5;
  cursor: default;
}

.top-op.danger:hover:not(:disabled) {
  color: var(--alert);
}

/* 弹窗里的按钮不在窄盒子里，补回描边保持独立可见 */
.modal-acts .top-op {
  border: 1px solid var(--rule);
  background: var(--paper-raised);
}

.modal-acts .top-op.danger:hover:not(:disabled) {
  border-color: var(--alert);
}

/* 确认弹窗：纸白实底 + 发丝边框，不用毛玻璃和发光 */
.modal-mask {
  position: fixed;
  inset: 0;
  z-index: var(--z-pop);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgb(0 0 0 / 38%);
}

.modal {
  width: min(420px, 100%);
  padding: var(--s6);
  border: 1px solid var(--rule);
  border-radius: var(--r-lg);
  background: var(--paper-raised);
  box-shadow: 0 16px 44px rgb(0 0 0 / 18%);
}

.modal h2 {
  font-size: 17px;
  font-weight: 500;
  color: var(--ink);
}

.modal p {
  margin-top: var(--s3);
  font-size: var(--t-sm);
  line-height: 1.7;
  color: var(--muted);
}

.modal-acts {
  display: flex;
  justify-content: flex-end;
  gap: var(--s3);
  margin-top: var(--s5);
}
</style>
