import { createApp } from 'vue'
import App from './App.vue'
import './styles/tokens.css'
import './styles/base.css'
// markdown 正文样式必须是全局的：AI 回复经 v-html 插入，节点由 marked 运行时生成，
// 拿不到组件的 data-v 属性，写在 scoped 里一条都不会命中（曾导致列表无圆点、无缩进）
import './styles/markdown.css'
import { initTheme } from './core/theme'

// 挂载前先定主题，避免首屏闪一下默认色
initTheme()

createApp(App).mount('#app')
