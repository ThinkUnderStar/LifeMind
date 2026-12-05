<script setup lang="ts">
/**
 * 账单插件面板根。**只有三个模块**：
 *
 *   ① 账单      记一笔 / 查账 / 改账 / 红冲 + 统计 + 现金流预演（后两个是账单的视图）
 *   ② 订阅哨兵  周期扣款 / 试用到期两类提醒；到扣款日生成待确认账，不自动记账
 *   ③ 待确认    先声明未付款，到期转正
 *
 * 余额预警**不在这里**：它是后端每天 09:00 跑一次的定时任务，
 * 扫现金流预演、发现未来某天余额跌破安全线就落库并投一条站内信，
 * 用户在「通知」页看结果。插件不该再给它一个 tab——那不是模块，
 * 是后台能力，放在模块导航里会让人误以为要手动维护。
 *
 * 分段状态仍走全局 state.activeTab——工作区切页时靠它还原，别改成组件内 ref。
 */
import { computed } from 'vue'
import { state } from '../../core/store'
import { resolvePlugin } from '../../core/plugin-registry'
import LedgerModule from './LedgerModule.vue'
import SubscriptionModule from './SubscriptionModule.vue'
import PendingModule from './PendingModule.vue'

const manifest = resolvePlugin('bill')!

const MODULES = [
  { key: 'ledger', label: '账单' },
  { key: 'subscription', label: '订阅哨兵' },
  { key: 'pending', label: '待确认' },
]

const active = computed(() => {
  const tab = state.activeTab || manifest.defaultTab
  return MODULES.some((m) => m.key === tab) ? tab : manifest.defaultTab
})

function go(tab: string) {
  if (tab === active.value) return
  state.activeTab = tab
  state.panelEpoch += 1
}
</script>

<template>
  <div class="wrap">
    <nav class="sub" aria-label="账单服务模块">
      <button
        v-for="m in MODULES"
        :key="m.key"
        type="button"
        class="mod"
        :aria-current="active === m.key"
        @click="go(m.key)"
      >
        {{ m.label }}
      </button>
    </nav>

    <div class="body">
      <LedgerModule v-if="active === 'ledger'" />
      <SubscriptionModule v-else-if="active === 'subscription'" />
      <PendingModule v-else />
    </div>
  </div>
</template>

<style scoped>
.wrap { display: flex; flex-direction: column; min-height: 0; flex: 1; }

/* 模块导航：与日程/健康同一套「下划线分段」 */
.sub {
  display: flex;
  align-items: center;
  gap: var(--s4);
  padding: 0 var(--s4);
  border-bottom: 1px solid var(--rule);
}

.sub button {
  padding: 9px 0;
  font-size: var(--t-xs);
  color: var(--muted);
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
}

.sub button[aria-current='true'] { color: var(--ink); border-bottom-color: var(--signal); }

.body { flex: 1; min-height: 0; overflow-y: auto; }
</style>
