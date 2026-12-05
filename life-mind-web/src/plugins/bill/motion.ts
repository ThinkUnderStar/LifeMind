/**
 * 账单插件弹窗的动效。
 *
 * 只做三件事，且都是「有信息量」的动效，不是为了动而动：
 *   1) 开：遮罩淡入 + 面板从下方 14px 抬起并轻微放大，字段行错峰跟上——
 *      视线会自然从标题落到第一个输入框，而不是一整块突然砸在眼前。
 *   2) 关：反向 0.16s 收掉，收完再真正卸载（v-if 直接消失会「啪」一下断掉）。
 *   3) 校验失败：面板横向回弹一次，把「你刚才那下没成」说清楚。
 *
 * 时间尺度跟项目里其它动效对齐（NoticeLayer 0.42s、健康月历 0.44s），
 * 弹窗属于高频操作，取更短的 0.34s，别让人等。
 *
 * 尊重 prefers-reduced-motion：命中时全部改成瞬时到位，只保留最终状态。
 */
import { ref } from 'vue'
import { gsap } from 'gsap'

const REDUCED = typeof window !== 'undefined'
  && window.matchMedia('(prefers-reduced-motion: reduce)').matches

export function useDialogMotion() {
  const maskRef = ref<HTMLElement | null>(null)
  const panelRef = ref<HTMLElement | null>(null)
  /** 正在播的退出动画：重新打开时要能掐掉，否则它播完会把刚打开的弹窗又关掉 */
  let leaveTl: ReturnType<typeof gsap.timeline> | null = null

  /** 打开后调用（放在 nextTick 里，等 DOM 挂上） */
  function playEnter() {
    const mask = maskRef.value
    const panel = panelRef.value
    if (!mask || !panel) return

    leaveTl?.kill()
    leaveTl = null

    if (REDUCED) {
      gsap.set([mask, panel], { clearProps: 'all' })
      return
    }

    // 只让「字段行」错峰，标题和底部按钮跟着面板一起到，避免整体碎成一地
    const rows = panel.querySelectorAll('.bill-frow')

    const tl = gsap.timeline()
    tl.fromTo(mask, { opacity: 0 }, { opacity: 1, duration: 0.18, ease: 'power2.out' })
      .fromTo(
        panel,
        { opacity: 0, y: 14, scale: 0.97 },
        { opacity: 1, y: 0, scale: 1, duration: 0.34, ease: 'power3.out' },
        0.02,
      )
      .fromTo(
        rows,
        { opacity: 0, y: 6 },
        { opacity: 1, y: 0, duration: 0.24, ease: 'power2.out', stagger: 0.022 },
        0.1,
      )
    return tl
  }

  /** 关闭：播完再卸载，done 里做 showForm = false */
  function playLeave(done: () => void) {
    const mask = maskRef.value
    const panel = panelRef.value
    if (!mask || !panel || REDUCED) {
      done()
      return
    }

    leaveTl?.kill()
    leaveTl = gsap.timeline({
      onComplete: () => {
        leaveTl = null
        done()
      },
    })
    leaveTl
      .to(panel, { opacity: 0, y: 8, scale: 0.98, duration: 0.16, ease: 'power2.in' }, 0)
      .to(mask, { opacity: 0, duration: 0.18, ease: 'power2.in' }, 0.02)
  }

  /** 校验失败：面板横向回弹，幅度小、收得快，别做成廉价抖屏 */
  function shakePanel() {
    const panel = panelRef.value
    if (!panel || REDUCED) return
    gsap.fromTo(panel, { x: -6 }, { x: 0, duration: 0.42, ease: 'elastic.out(1, 0.35)' })
  }

  /** 某个输入框闪一下红边：告诉用户是哪一格的问题 */
  function flagField(el: HTMLElement | null) {
    if (!el || REDUCED) return
    gsap.fromTo(
      el,
      { borderColor: 'var(--alert)', boxShadow: '0 0 0 3px var(--alert-soft)' },
      {
        borderColor: 'var(--rule)',
        boxShadow: '0 0 0 3px transparent',
        duration: 0.9,
        ease: 'power2.out',
        clearProps: 'borderColor,boxShadow',
      },
    )
  }

  return { maskRef, panelRef, playEnter, playLeave, shakePanel, flagField }
}
