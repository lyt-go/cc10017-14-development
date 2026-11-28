<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in actionsFor(row)"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runRowAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            :required="!OPTIONAL_CREATE_FIELDS.includes(field)"
          />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>

    <section v-if="actionMessage || errorMessage" class="action-result" data-testid="action-result">
      <p>{{ actionMessage || errorMessage }}</p>
      <div v-if="actionValues.length" class="action-values">
        <span v-for="item in actionValues" :key="item.label" class="action-value">
          <b>{{ item.label }}</b>：{{ item.value || '—' }}
        </span>
      </div>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

// 联签动作只在这些模块上出现，且需要携带材料/联签信息。
// 交接在「区段联签」台账里办理；制图员从剖面端发审核请求，物探端负责撤回和正式用证回执。
const JOINT_ACTIONS: Record<string, string[]> = {
  profile_section: ['发出审核请求'],
  seismic_survey: ['撤回申请', '联签回执'],
}
// 新建时可留空的关联字段：物探解释在登记区段联签时回填，不强制填写。
const OPTIONAL_CREATE_FIELDS = ['联签编号', '备注说明']

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const actionMessage = ref('')
const actionValues = ref<{ label: string; value: string }[]>([])
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

/** 联签相关动作需要物探提供的区段信息，先按模块和行状态过滤展示。 */
function actionsFor(row: EntryRow): string[] {
  const joint = JOINT_ACTIONS[meta.key]
  if (!joint) return meta.actions
  const tracked = Boolean(row['联签编号']) || meta.key === 'seismic_survey'
  if (!tracked) return meta.actions
  return [...meta.actions, ...joint]
}

/** 物探/剖面两端在回复前都要能辨认本轮正由哪份材料接受确认。 */
function reportAction(message: string, entry: Record<string, unknown> | null | undefined) {
  actionMessage.value = message
  if (!entry) {
    actionValues.value = []
    return
  }
  const brief = (entry['区段情况'] ?? {}) as Record<string, unknown>
  const items: { label: string; value: string }[] = []
  const seen = new Set<string>()
  const push = (label: string, value: unknown) => {
    if (value === undefined || value === null || String(value) === '' || seen.has(label)) return
    seen.add(label)
    items.push({ label, value: String(value) })
  }
  const joinItems = (value: unknown, fields: string[]) =>
    Array.isArray(value)
      ? (value as Record<string, unknown>[])
          .map((item) => fields.map((field) => item[field]).filter(Boolean).join(' '))
          .filter(Boolean)
          .join('、')
      : value
  push('联签编号', entry['联签编号'] ?? entry['本轮联签编号'])
  push('本轮正由材料接受确认', entry['当前确认材料编号'])
  push('确认里程(m)', entry['当前确认里程(m)'])
  push('可采用区段', joinItems(entry['可采用区段'], ['材料编号', '里程(m)']))
  push('正式用证编号', entry['正式用证编号'])
  push('正式用证里程(m)', joinItems(entry['正式用证里程'], ['用证里程(m)']))
  push('正式用证里程(m)', entry['用证里程(m)'])
  push('正式用证材料编号', entry['用证材料编号'])
  push('仍在正式剖面中使用的区段', joinItems(entry['仍在正式剖面中使用的区段'], []))
  push('可撤回里程(m)', joinItems(entry['可撤回里程(m)'], []))
  push('可撤回里程(m)', joinItems(brief['可撤回里程(m)'], []))
  push('仍在正式剖面中使用的区段', joinItems(brief['仍在正式剖面中使用的区段'], []))
  actionValues.value = items
}

async function runRowAction(action: string, row: EntryRow) {
  const jointSignActions = JOINT_ACTIONS[meta.key] ?? []
  if (!jointSignActions.includes(action)) {
    await runAction(action, row)
    return
  }
  const values: Record<string, string> = {}
  // 物探行没有联签字段时，用测线编号让后端定位本轮联签。
  if (action === '发出审核请求' || action === '撤回申请' || action === '联签回执') {
    values['联签编号'] = String(row['联签编号'] ?? '')
  }
  if (action === '撤回申请') {
    values['材料编号'] = String(row['材料编号'] ?? '')
  }
  await runAction(action, row, values)
}

async function runAction(action: string, row: EntryRow, values: Record<string, string> = {}) {
  errorMessage.value = ''
  actionMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message)
    reportAction(result.message, result.entry as Record<string, unknown> | undefined)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
