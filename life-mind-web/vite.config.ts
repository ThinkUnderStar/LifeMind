import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

/**
 * 这里只负责「把源码编译成 dist」，不含任何开发服务器配置。
 *
 * 页面和接口都由 nginx 提供：它直接读 dist 发静态文件，再把 /api、/minio 反代出去
 * （见 nginx/life-mind-web.conf.template）。所以不需要 server.proxy，
 * 也不需要 base —— 产物里的资源路径是绝对的 /assets/...，nginx 的 root 正好对上。
 *
 * 想改端口或后端地址，改的是 nginx 那边的占位符（LM_WEB_PORT / LM_GATEWAY / LM_MINIO），
 * 不是这里。
 */
export default defineConfig({
  plugins: [vue()],
  build: {
    outDir: 'dist',
    // 生产排查靠 nginx 的 access.log 与后端日志就够了，sourcemap 只会让产物体积翻倍
    sourcemap: false,
  },
})
