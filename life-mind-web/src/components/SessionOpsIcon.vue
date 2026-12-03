<script setup lang="ts">
/**
 * 会话行操作区的细线图标：归档 / 删除 / 恢复。
 * 与 ChevronIcon 同一套语言（24 viewBox、1.7 描边、圆头圆角），
 * 比 iconfont 的 1024 实心图标更轻，放在窄行的右侧不抢标题。
 */
withDefaults(
  defineProps<{
    name: 'archive' | 'trash' | 'restore'
    size?: number
  }>(),
  { size: 15 },
)
</script>

<template>
  <svg
    class="ops-icon"
    viewBox="0 0 24 24"
    :style="{ width: `${size}px`, height: `${size}px` }"
    aria-hidden="true"
  >
    <template v-if="name === 'archive'">
      <rect x="3.2" y="4.6" width="17.6" height="4.2" rx="1.3" />
      <path d="M5.1 8.8v9.1a1.8 1.8 0 0 0 1.8 1.8h10.2a1.8 1.8 0 0 0 1.8-1.8V8.8" />
      <path d="M10 12.6h4" />
    </template>
    <template v-else-if="name === 'trash'">
      <path d="M4.2 7h15.6" />
      <path d="M9.6 7V5.3c0-.9.7-1.6 1.6-1.6h1.6c.9 0 1.6.7 1.6 1.6V7" />
      <path d="M6.4 7l.7 12a1.8 1.8 0 0 0 1.8 1.7h6.2a1.8 1.8 0 0 0 1.8-1.7l.7-12" />
      <path d="M10.2 10.8v6.2M13.8 10.8v6.2" />
    </template>
    <template v-else>
      <path d="M4.6 10.2a7.6 7.6 0 1 1 .6 5.4" />
      <path d="M4.3 5.6v4.7h4.7" />
    </template>
  </svg>
</template>

<style scoped>
.ops-icon {
  display: inline-block;
  flex: 0 0 auto;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.7;
  stroke-linecap: round;
  stroke-linejoin: round;
}
</style>
