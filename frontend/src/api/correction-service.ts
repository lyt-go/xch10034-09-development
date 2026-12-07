import { request } from './client'

/** 年度总结更正台账的三类凭据与接口回执类型。 */

export type PublishedVersion = {
  version_no: string
  year: string
  receiver_code: string
  receiver: string
  issuer: string
  summary_ref: string
  reporting_ref: string | null
  status: 'current' | 'withdrawn' | 'superseded'
  current: boolean
  published_at: string
  withdrawal_no: string | null
  replaced_by: string | null
  changes?: string
}

export type SignoffReceipt = {
  signoff_no: string
  version_no: string
  year: string
  receiver_code: string
  receiver: string
  reporting_ref: string | null
  status: 'effective' | 'invalidated' | 'stale_late' | 'effective_new'
  effective: boolean
  current_version: boolean
  signed_at: string | null
  withdrawal_no: string | null
  invalid_reason: string | null
}

export type WithdrawalReceipt = {
  withdrawal_no: string
  version_no: string
  year: string
  receiver_code: string
  receiver: string
  reason: string
  operator: string
  issued_at: string
  status: 'issued' | 'retrieved' | 'correction_filed'
  resolved_at: string | null
  resolution: string | null
  evidence_signoff: string | null
  new_version_no: string | null
  handler?: string
}

export type CorrectionEnvelope<T> = {
  ok: boolean
  message: string
  data: T
}

type OverviewData = {
  versions: PublishedVersion[]
  signoffs: SignoffReceipt[]
  withdrawals: WithdrawalReceipt[]
}

type ArchiveData = {
  items: Array<PublishedVersion & { usable_as_current: boolean; signoffs: string[] }>
  current_count: number
  rule: string
}

type LookupData = {
  query: string
  signoff?: SignoffReceipt
  withdrawal?: WithdrawalReceipt
  version?: PublishedVersion
  reporting?: Record<string, string | number | boolean> | null
  current_version?: PublishedVersion | null
}

async function post<T>(path: string, body: Record<string, unknown>): Promise<CorrectionEnvelope<T>> {
  const response = await request(`/api/summary-correction${path}`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return (await response.json()) as CorrectionEnvelope<T>
}

async function get<T>(path: string): Promise<CorrectionEnvelope<T>> {
  const response = await request(`/api/summary-correction${path}`)
  if (!response.ok) throw new Error('更正台账读取失败')
  return (await response.json()) as CorrectionEnvelope<T>
}

export async function loadCorrectionOverview(): Promise<OverviewData> {
  const result = await get<OverviewData>('/overview')
  return result.data
}

export async function loadArchive(year = '', receiver = ''): Promise<ArchiveData> {
  const query = new URLSearchParams()
  if (year) query.set('year', year)
  if (receiver) query.set('receiver', receiver)
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const result = await get<ArchiveData>(`/archive${suffix}`)
  return result.data
}

export function issueWithdrawal(body: {
  year: string
  receiver_code: string
  reason?: string
  operator?: string
}) {
  return post<{ receipt: WithdrawalReceipt; version: PublishedVersion }>('/withdrawals', body)
}

export function recordSignoff(body: {
  year: string
  receiver_code: string
  version_no?: string
}) {
  return post<{ receipt: SignoffReceipt; version: PublishedVersion; message?: string }>(
    '/signoffs',
    body,
  )
}

export function settleLateSignoff(signoff_no: string) {
  return post<{ receipt: SignoffReceipt; message?: string }>('/signoffs/settle-late', {
    signoff_no,
  })
}

export function resolveWithdrawal(body: {
  withdrawal_no: string
  resolution: 'retrieved' | 'correction_filed'
  evidence_signoff?: string
  operator?: string
}) {
  return post<{ receipt: WithdrawalReceipt; evidence: SignoffReceipt | null }>(
    '/withdrawals/resolve',
    body,
  )
}

export function publishCorrected(body: {
  year: string
  receiver_code: string
  summary_ref: string
  reporting_ref?: string
  changes?: string
}) {
  return post<{ version: PublishedVersion; replaces: string }>('/corrected-versions', body)
}

export function lookupReceipt(receipt_no: string) {
  return post<LookupData>('/lookup', { receipt_no })
}
