/**
 * 视口判定：移动端版式（≤720px）与桌面版式是两个界面，不是同一套的缩放。
 *
 * 断点跟 tokens.css / base.css 里那条 720 保持一致——字号、输入框 16px 都在那儿切，
 * 这里再换一个数就会出现「字号是手机、布局是桌面」的半截状态。
 *
 * 只读导出：外部只能读，不能写，避免有人为了「临时看手机版」把它改掉，
 * 结果 PC 上残留一个手机界面。
 */
import { readonly, ref } from 'vue'

const QUERY = '(max-width: 720px)'

const mql = window.matchMedia(QUERY)
const mobile = ref(mql.matches)

mql.addEventListener('change', (event) => {
  mobile.value = event.matches
})

export const isMobile = readonly(mobile)
