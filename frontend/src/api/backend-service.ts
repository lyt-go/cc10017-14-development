import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

export async function getEntry(key: string, id: number): Promise<EntryRow> {
  const response = await request(`/api/${key}/${id}`)
  if (!response.ok) throw new Error('业务详情读取失败')
  return await response.json()
}

export type JointSignRow = EntryRow & {
  本轮材料编号: string
  '本轮里程(m)': string
  当前确认材料编号: string
  '当前确认里程(m)': string
  正式用证编号: string
  '用证里程(m)': string
  用证材料编号: string
  是否正式剖面依据: boolean
  是否已归还: boolean
  是否已用于正式交付: boolean
}

export async function listJointSigns(
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/joint_sign?${query}`)
  if (!response.ok) throw new Error('区段联签读取失败')
  return await response.json()
}

export async function getJointSign(id: number): Promise<JointSignRow> {
  const response = await request(`/api/joint_sign/${id}`)
  if (!response.ok) throw new Error('区段联签读取失败')
  return await response.json()
}

export async function getLineAvailability(line: string): Promise<Record<string, any>> {
  const response = await request(`/api/joint_sign/availability?line=${encodeURIComponent(line)}`)
  if (!response.ok) throw new Error('测线可用区段读取失败')
  return await response.json()
}

export async function getJointSignReceipt(id: number): Promise<Record<string, any>> {
  const response = await request(`/api/joint_sign/${id}/receipt`)
  if (!response.ok) throw new Error('联签回执读取失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
