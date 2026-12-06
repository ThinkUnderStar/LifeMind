<script setup lang="ts">
/**
 * 待办清单。待办是一份「有空就做掉」的清单，不按日期摊开：
 * 设了截止时间的排在上面（临近的在前、逾期的最前），没设时间的挂在最后。
 * 与日程的区别：这里只查 todo，日程只出现在月历和今天页的上半段。
 *
 * 完成度按「已完成」算；逾期按天判——过了截止那天还没勾完才算逾期，
 * 当天的截止时间过了只标时刻，不标红，免得把整个下午都变成催办。
 */
import { computed, ref, watch } from 'vue'
import { completeItem, deleteItem, pageItems } from '../../api/schedule'
import type { Item } from '../../core/types'
import { dayText, parseDateTime, toDateString } from '../../core/date'
import { toast } from '../../core/store'

const props = defineProps<{ epoch: number }>()
const emit = defineEmits<{
  (e: 'edit', id: number): void
  (e: 'create'): void
}>()

const todos = ref<Item[]>([])
const loading = ref(false)
const busy = ref<number[]>([])
const today = toDateString(new Date())

const overdue = computed(() =>
  todos.value.filter((item) => item.status === 0 && isOverdue(item)),
)
const pending = computed(() =>
  todos.value.filter((item) => item.status === 0 && !isOverdue(item)),
)
const done = computed(() => todos.value.filter((item) => item.status === 1))

/** 没时间的排最后；有时间的按截止升序，逾期自然排到最前 */
function byDue(a: Item, b: Item): number {
  const at = parseDateTime(a.dueTime)?.getTime() ?? Number.MAX_SAFE_INTEGER
  const bt = parseDateTime(b.dueTime)?.getTime() ?? Number.MAX_SAFE_INTEGER
  return at - bt
}

function isOverdue(item: Item): boolean {
  if (item.status !== 0) return false
  const due = parseDateTime(item.dueTime)
  return due ? toDateString(due) < today : false
}

function dueText(item: Item): string {
  if (!item.dueTime) return '有空再做'
  const due = parseDateTime(item.dueTime)!
  const day = toDateString(due)
  if (day === today) return `今天 ${String(due.getHours()).padStart(2, '0')}:${String(due.getMinutes()).padStart(2, '0')}`
  return dayText(due)
}

async function toggle(item: Item) {
  if (busy.value.includes(item.id)) return
  busy.value.push(item.id)
  try {
    await completeItem(item.id, item.status !== 1)
    await load()
  } catch (error) {
    toast(error instanceof Error ? error.message : '没改成', 'error')
  } finally {
    busy.value = busy.value.filter((id) => id !== item.id)
  }
}

async function remove(item: Item) {
  if (busy.value.includes(item.id)) return
  busy.value.push(item.id)
  try {
    await deleteItem(item.id)
    await load()
  } catch (error) {
    toast(error instanceof Error ? error.message : '没删掉', 'error')
  } finally {
    busy.value = busy.value.filter((id) => id !== item.id)
  }
}

async function load() {
  loading.value = true
  try {
    const all: Item[] = []
    for (let page = 1; page <= 20; page += 1) {
      const res = await pageItems({ itemType: 'todo', pageSize: 100, pageNum: page })
      all.push(...res.records.filter((item) => item.status !== 2))
      const pages = res.pages ?? Math.ceil(res.total / 100)
      if (page >= pages) break
    }
    todos.value = all
  } catch (error) {
    toast(error instanceof Error ? error.message : '待办没取到', 'error')
  } finally {
    loading.value = false
  }
}

watch(() => props.epoch, load, { immediate: true })
</script>

<template>
  <div class="todos">
    <header class="head">
      <div>
        <h2>待办</h2>
        <p class="meta">
          {{ pending.length + overdue.length }} 件要做 · {{ done.length }} 件已完成
          <span v-if="overdue.length" class="warn">{{ overdue.length }} 件逾期</span>
        </p>
      </div>
    </header>

    <p v-if="loading" class="empty">正在取待办…</p>

    <template v-else>
      <template v-if="todos.length">
        <section v-if="overdue.length">
          <h3 class="sec warn">逾期</h3>
          <ul>
            <li v-for="item in [...overdue].sort(byDue)" :key="item.id" class="todo" data-overdue="true">
              <button class="check" type="button" :aria-label="`完成 ${item.title}`" @click="toggle(item)" />
              <button class="content open" type="button" @click="emit('edit', item.id)">
                <span class="title">{{ item.title }}</span>
                <span class="sub">{{ dueText(item) }}</span>
              </button>
              <button class="kill" type="button" title="删除" @click="remove(item)">×</button>
            </li>
          </ul>
        </section>

        <section v-if="pending.length">
          <h3 class="sec">要做</h3>
          <ul>
            <li v-for="item in [...pending].sort(byDue)" :key="item.id" class="todo">
              <button class="check" type="button" :aria-label="`完成 ${item.title}`" @click="toggle(item)" />
              <button class="content open" type="button" @click="emit('edit', item.id)">
                <span class="title">{{ item.title }}</span>
                <span class="sub">{{ dueText(item) }}</span>
              </button>
              <button class="kill" type="button" title="删除" @click="remove(item)">×</button>
            </li>
          </ul>
        </section>

        <section v-if="done.length">
          <h3 class="sec">已完成</h3>
          <ul>
            <li v-for="item in done" :key="item.id" class="todo" data-done="true">
              <button class="check" type="button" data-on="true" :aria-label="`取消完成 ${item.title}`" @click="toggle(item)" />
              <button class="content open" type="button" @click="emit('edit', item.id)">
                <span class="title">{{ item.title }}</span>
                <span v-if="item.completedTime" class="sub">{{ item.completedTime.slice(0, 10) }} 完成</span>
              </button>
              <button class="kill" type="button" title="删除" @click="remove(item)">×</button>
            </li>
          </ul>
        </section>
      </template>

      <div v-else class="blank">
        <p>还没有待办。待办是一件「有空做掉就行」的事，和日程分开。</p>
        <button type="button" @click="emit('create')">＋ 新建待办</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.todos {
  padding: var(--s4) var(--s4) var(--s6);
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: var(--s4);
}

.head h2 {
  font-size: var(--t-lg);
  letter-spacing: -0.01em;
}

.meta {
  margin-top: 2px;
  font-size: var(--t-xs);
  color: var(--muted);
}

.warn {
  color: var(--warn-strong);
}

section + section {
  margin-top: var(--s4);
}

.sec {
  display: flex;
  align-items: baseline;
  gap: var(--s2);
  font-size: var(--t-xs);
  font-weight: 500;
  color: var(--muted);
  padding-bottom: var(--s2);
  margin-bottom: var(--s2);
  border-bottom: 1px solid var(--rule);
}

.todo {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr) 18px;
  align-items: start;
  gap: 0;
  padding: 6px 0;
}

.todo + .todo {
  border-top: 1px solid var(--rule);
}

.check {
  width: 11px;
  height: 11px;
  margin-top: 5px;
  border: 1.5px solid var(--rule-strong);
  border-radius: 50%;
  position: relative;
  flex: none;
  transition: border-color var(--dur) var(--ease), background var(--dur) var(--ease);
}

.check:hover {
  border-color: var(--signal);
}

.check[data-on='true'] {
  background: var(--done);
  border-color: var(--done);
}

.check[data-on='true']::after {
  content: '';
  position: absolute;
  left: 3px;
  top: 0;
  width: 3px;
  height: 6px;
  border: solid var(--on-signal);
  border-width: 0 1.5px 1.5px 0;
  transform: rotate(42deg);
}

button.open {
  min-width: 0;
  border: 0;
  background: none;
  font: inherit;
  color: inherit;
  text-align: left;
  cursor: pointer;
}

button.open:hover .title {
  color: var(--ink-soft);
}

.content {
  padding-left: 11px;
}

.title {
  display: block;
  font-size: var(--t-sm);
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.sub {
  margin-top: 1px;
  font-size: var(--t-xs);
  line-height: 1.5;
  color: var(--muted);
}

.todo[data-overdue='true'] .sub {
  color: var(--warn-strong);
}

.todo[data-done='true'] .title,
.todo[data-done='true'] .sub {
  color: var(--muted-soft);
}

.todo[data-done='true'] .title {
  text-decoration: line-through;
}

.kill {
  font-size: var(--t-md);
  color: var(--muted-soft);
  line-height: 1;
  padding: 2px;
  opacity: 0;
  transition: opacity var(--dur) var(--ease), color var(--dur) var(--ease);
}

.todo:hover .kill,
.todo:focus-within .kill {
  opacity: 1;
}

.kill:hover {
  color: var(--alert);
}

/* 触摸设备没有悬停：删除入口必须常驻，点击区撑到 30px（见 DaySpine 同一处说明） */
@media (hover: none) {
  .todo {
    grid-template-columns: 18px minmax(0, 1fr) 30px;
  }

  .kill {
    opacity: 1;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    margin: -6px 0 -6px -2px;
  }

  .check {
    width: 18px;
    height: 18px;
    margin-top: 1px;
    justify-self: center;
  }

  .check[data-on='true']::after {
    left: 6px;
    top: 3px;
  }

  /* 标题写满时右边界正好顶到删除钮，中间零间隙，看起来像被压住 */
  .content {
    padding-right: var(--s2);
  }
}

.empty,
.blank {
  font-size: var(--t-sm);
  line-height: 1.7;
  color: var(--muted);
  padding: var(--s6) 0;
}

.blank {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--s3);
}

.blank button {
  padding: 5px 12px;
  font-size: var(--t-xs);
  color: var(--signal);
  border: 1px solid var(--signal-line);
  border-radius: var(--r-pill);
  background: var(--signal-soft);
}
</style>
