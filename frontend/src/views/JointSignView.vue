<template>
  <section class="page" data-module="joint_sign">
    <header class="page-head">
      <div>
        <h2>区段联签记录</h2>
        <p class="page-desc">
          剖面借用物探解释区段的交接台账：交接、审核请求、撤回、正式用证回执与测线可用区段都在这里核对。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="reload-joint" type="button" @click="reload">刷新台账</button>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>测线编号</span>
        <input v-model="filters['测线编号']" data-testid="filter-line" placeholder="按测线编号检索" />
      </label>
      <label class="filter-item">
        <span>联签编号</span>
        <input v-model="filters['联签编号']" data-testid="filter-sign-no" placeholder="按联签编号检索" />
      </label>
      <button class="btn" data-testid="query-joint" type="submit">查询</button>
      <button class="btn ghost" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th>联签编号</th>
          <th>剖面</th>
          <th>测线</th>
          <th>轮次</th>
          <th>本轮材料</th>
          <th>里程(m)</th>
          <th>状态</th>
          <th>本轮正由材料接受确认</th>
          <th>正式用证</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.id" :data-testid="`joint-row-${row.id}`">
          <td>{{ row['联签编号'] }}</td>
          <td>{{ row['剖面编号'] }}</td>
          <td>{{ row['测线编号'] }}</td>
          <td>{{ row['轮次'] }}</td>
          <td>{{ row['材料编号'] }}</td>
          <td>{{ row['本轮里程(m)'] }}</td>
          <td>{{ row.status }}</td>
          <td>
            <template v-if="row['当前确认材料编号']">
              {{ row['当前确认材料编号'] }}（{{ row['当前确认里程(m)'] }}m）
            </template>
            <template v-else>—</template>
          </td>
          <td>
            <template v-if="row['正式用证编号']">
              {{ row['正式用证编号'] }} / {{ row['用证材料编号'] }} / {{ row['用证里程(m)'] }}m
            </template>
            <template v-else>—</template>
          </td>
          <td class="row-actions">
            <button
              v-for="action in actionsFor(row)"
              :key="action"
              class="link"
              type="button"
              :data-testid="`joint-action-${row.id}-${action}`"
              @click="runRowAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td colspan="10" class="empty-state">暂无区段联签记录</td>
        </tr>
      </tbody>
    </table>

    <section v-if="line" class="line-block">
      <h3>测线 {{ line['测线编号'] }} 的区段情况</h3>
      <p>
        <b>可采用区段</b>：
        <span data-testid="available">{{ availableText || '无' }}</span>
      </p>
      <p>
        <b>可撤回里程(m)</b>：
        <span data-testid="withdrawable">{{ (line['可撤回里程(m)'] || []).join('、') || '无' }}</span>
      </p>
      <p>
        <b>仍在正式剖面中使用的区段</b>：
        <span data-testid="formal-in-use">{{ (line['仍在正式剖面中使用的区段'] || []).join('、') || '无' }}</span>
      </p>
      <p>
        <b>正式用证里程</b>：
        <span data-testid="formal-mileage">{{ formalText || '无' }}</span>
      </p>
    </section>

    <section v-if="message" class="action-result" data-testid="joint-message">
      <p>{{ message }}</p>
    </section>
    <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>

    <details v-if="selected" class="detail-block">
      <summary>回执查询：{{ selected['联签编号'] }}</summary>
      <pre class="receipt">{{ JSON.stringify(selected['回执'] ?? selected, null, 2) }}</pre>
    </details>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  getJointSignReceipt,
  getLineAvailability,
  listJointSigns,
  runAction,
} from '@/api/backend-service'
import type { JointSignRow } from '@/api/backend-service'

const rows = ref<JointSignRow[]>([])
const filters = ref<Record<string, string>>({})
const line = ref<Record<string, any> | null>(null)
const message = ref('')
const errorMessage = ref('')
const selected = ref<Record<string, any> | null>(null)

const availableText = computed(() =>
  ((line.value?.['可采用区段'] ?? []) as Record<string, any>[])
    .map((item) => `${item['材料编号']}（${item['里程(m)']}m）`)
    .join('、'),
)
const formalText = computed(() =>
  ((line.value?.['正式用证里程'] ?? []) as Record<string, any>[])
    .map((item) => `${item['正式用证编号']} ${item['用证材料编号']} ${item['用证里程(m)']}m`)
    .join('、'),
)

function actionsFor(row: JointSignRow): string[] {
  const status = String(row.status)
  const actions: string[] = []
  if (status === '待交接') actions.push('交接区段')
  if (status === '已交接') actions.push('发出审核请求')
  if (status === '审核中' || status === '已交接') actions.push('撤回申请')
  if (status === '撤回申请中') actions.push('确认撤回')
  if (status === '待回执') actions.push('联签回执')
  // 本轮仍在确认中的解释不能一边归还一边充当签发依据。
  if (['待交接', '已交接', '已撤回'].includes(status)
      && row['归还状态'] !== '已归还') {
    actions.push('归还区段')
  }
  actions.push('回执查询')
  return actions
}

async function runRowAction(action: string, row: JointSignRow) {
  message.value = ''
  errorMessage.value = ''
  try {
    if (action === '回执查询') {
      selected.value = await getJointSignReceipt(Number(row.id))
      return
    }
    const result = await runAction('joint_sign', Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    message.value = result.message
    await reload()
    const currentLine = line.value?.['测线编号'] || String(row['测线编号'])
    if (currentLine) line.value = await getLineAvailability(currentLine)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '联签操作失败'
  }
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listJointSigns(filters.value)
    rows.value = payload.items as JointSignRow[]
    const lineNo = filters.value['测线编号'] || String(rows.value[0]?.['测线编号'] ?? '')
    line.value = lineNo ? await getLineAvailability(lineNo) : null
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '区段联签读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.line-block {
  margin-top: 16px;
  padding: 12px 16px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
}
.line-block h3 { margin: 0 0 8px; font-size: 15px; }
.line-block p { margin: 4px 0; font-size: 13px; }
.detail-block { margin-top: 12px; }
.receipt {
  background: #f6f8fb;
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 12px;
  font-size: 12px;
  overflow: auto;
}
.action-result {
  margin-top: 12px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-left: 3px solid var(--brand);
  border-radius: 6px;
  background: #fff;
  font-size: 13px;
}
</style>
