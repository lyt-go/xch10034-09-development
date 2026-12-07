<template>
  <section class="page correction-page" data-module="summary_correction">
    <header class="page-head">
      <div>
        <h2>年度总结更正</h2>
        <p class="page-desc">
          总结发布后发起更正：编制人只撤回指定年度、指定接收单位的发布版本并签发撤回签领回执；
          接收员凭原签领凭据办完追回或更正归档后，才能签领更正版。每家、每年度仅一份材料可作为现行版本。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="reload-correction" @click="reload">刷新台账</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">发布版本</span>
        <strong class="stat-value">{{ versions.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">现行版本</span>
        <strong class="stat-value">{{ versions.filter((v) => v.current).length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">撤回回执待办结</span>
        <strong class="stat-value">{{ withdrawals.filter((w) => w.status === 'issued').length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">晚到/失效签领</span>
        <strong class="stat-value">{{ signoffs.filter((s) => !s.effective).length }}</strong>
      </article>
    </div>

    <p v-if="message" class="feedback" :class="{ 'feedback-error': !lastOk }" data-testid="feedback">
      {{ message }}
    </p>

    <div class="correction-grid">
      <!-- 编制人：撤回 + 发布更正版 -->
      <form class="modal correction-panel" @submit.prevent="submitWithdrawal">
        <h3>① 编制人发起更正（签发撤回签领回执）</h3>
        <label class="create-field"><span>总结年份</span>
          <input v-model="withdrawForm.year" data-testid="withdraw-year" placeholder="如 2026年度" required />
        </label>
        <label class="create-field"><span>接收单位代号</span>
          <input v-model="withdrawForm.receiver_code" data-testid="withdraw-receiver" placeholder="A 或 B" required />
        </label>
        <label class="create-field"><span>更正原因</span>
          <input v-model="withdrawForm.reason" data-testid="withdraw-reason" placeholder="如 防控数据更正" />
        </label>
        <button class="btn primary" type="submit" data-testid="submit-withdrawal">撤回指定发布版本</button>
      </form>

      <form class="modal correction-panel" @submit.prevent="submitCorrected">
        <h3>④ 撤回办结后发布更正版</h3>
        <label class="create-field"><span>总结年份</span>
          <input v-model="correctedForm.year" placeholder="如 2026年度" required />
        </label>
        <label class="create-field"><span>接收单位代号</span>
          <input v-model="correctedForm.receiver_code" placeholder="A 或 B" required />
        </label>
        <label class="create-field"><span>关联总结（summary_ref）</span>
          <input v-model="correctedForm.summary_ref" placeholder="如 annual_summary#1" required />
        </label>
        <label class="create-field"><span>更正说明</span>
          <input v-model="correctedForm.changes" placeholder="修订内容" />
        </label>
        <button class="btn primary" type="submit" data-testid="submit-corrected">发布更正版本</button>
      </form>

      <!-- 接收方：签领与晚到处理 -->
      <form class="modal correction-panel" @submit.prevent="submitSignoff">
        <h3>⑤ 接收方签领现行版本</h3>
        <label class="create-field"><span>总结年份</span>
          <input v-model="signoffForm.year" placeholder="如 2026年度" required />
        </label>
        <label class="create-field"><span>接收单位代号</span>
          <input v-model="signoffForm.receiver_code" placeholder="A 或 B" required />
        </label>
        <label class="create-field"><span>指定版本号（留空签现行；填旧号模拟晚到签领）</span>
          <input v-model="signoffForm.version_no" placeholder="如 PUB-2026-B" />
        </label>
        <button class="btn primary" type="submit" data-testid="submit-signoff">办理签领</button>
      </form>

      <!-- 原号查询 -->
      <form class="modal correction-panel" @submit.prevent="submitLookup">
        <h3>⑥ 凭原编号查撤回关联与归档去向</h3>
        <label class="create-field"><span>原签领号 / 撤回号</span>
          <input v-model="lookupNo" data-testid="lookup-no" placeholder="如 SIGN-2026-A-1 或 WD-2026-B-001" required />
        </label>
        <button class="btn primary" type="submit" data-testid="submit-lookup">查询关联接收事项</button>
        <dl v-if="lookupResult" class="lookup-box" data-testid="lookup-result">
          <template v-if="lookupResult.signoff">
            <dt>签领凭据</dt><dd>{{ lookupResult.signoff.signoff_no }}（{{ signoffStatusText(lookupResult.signoff.status) }}）</dd>
            <dt>原发布版本</dt><dd>{{ lookupResult.signoff.version_no }}</dd>
            <dt>关联撤回</dt><dd>{{ lookupResult.signoff.withdrawal_no ?? '—' }}</dd>
          </template>
          <template v-if="lookupResult.withdrawal">
            <dt>撤回回执</dt><dd>{{ lookupResult.withdrawal.withdrawal_no }}（{{ withdrawalStatusText(lookupResult.withdrawal.status) }}）</dd>
          </template>
          <dt>接收事项</dt>
          <dd>{{ lookupResult.reporting ? `${lookupResult.reporting['报送内容']}（${lookupResult.reporting['status']}）` : '—' }}</dd>
          <dt>现行版本去向</dt><dd>{{ lookupResult.current_version?.version_no ?? '暂无现行版本' }}</dd>
        </dl>
      </form>
    </div>

    <!-- 撤回签领回执：接收员办结入口 -->
    <h3>② 撤回签领回执（接收员凭原签领凭据办理）</h3>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>撤回编号</th><th>年度</th><th>接收单位</th><th>撤回版本</th><th>状态</th>
          <th>原签领凭据</th><th>更正版去向</th><th>办理</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="w in withdrawals" :key="w.withdrawal_no" :data-testid="`wd-row-${w.withdrawal_no}`">
          <td>{{ w.withdrawal_no }}</td>
          <td>{{ w.year }}</td>
          <td>{{ w.receiver_code }} {{ w.receiver }}</td>
          <td>{{ w.version_no }}</td>
          <td><span class="badge" :class="`badge-${w.status}`">{{ withdrawalStatusText(w.status) }}</span></td>
          <td>{{ evidenceOf(w) ?? '—' }}</td>
          <td>{{ w.new_version_no ?? '—' }}</td>
          <td class="row-actions">
            <template v-if="w.status === 'issued'">
              <button class="link" type="button" :data-testid="`retrieve-${w.withdrawal_no}`"
                      @click="submitResolve(w, 'retrieved')">凭原凭据追回</button>
              <button class="link" type="button" :data-testid="`file-${w.withdrawal_no}`"
                      @click="submitResolve(w, 'correction_filed')">凭原凭据更正归档</button>
            </template>
            <span v-else class="muted">{{ w.resolution }} · {{ w.resolved_at }}</span>
          </td>
        </tr>
        <tr v-if="!withdrawals.length"><td colspan="8" class="empty-state">暂无撤回回执</td></tr>
      </tbody>
    </table></div>

    <!-- 签领回执：晚到处理 -->
    <h3>③ 签领回执（含撤回前点击、应答迟到的在途签领）</h3>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>签领编号</th><th>年度</th><th>接收单位</th><th>版本</th><th>状态</th>
          <th>签领时间</th><th>撤回关联</th><th>处理</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="s in signoffs" :key="s.signoff_no" :data-testid="`sign-row-${s.signoff_no}`">
          <td>{{ s.signoff_no }}</td>
          <td>{{ s.year }}</td>
          <td>{{ s.receiver_code }}</td>
          <td>{{ s.version_no }}</td>
          <td><span class="badge" :class="`badge-${s.status}`">{{ signoffStatusText(s.status) }}</span></td>
          <td>{{ s.signed_at ?? '应答在途' }}</td>
          <td>{{ s.withdrawal_no ?? '—' }}</td>
          <td class="row-actions">
            <button v-if="s.status === 'stale_late' && !s.signed_at" class="link" type="button"
                    :data-testid="`settle-${s.signoff_no}`" @click="submitSettle(s.signoff_no)">
              迟到应答到达，定性
            </button>
            <span v-else class="muted">{{ s.invalid_reason ?? '已生效' }}</span>
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 归档核对 -->
    <h3>⑦ 已完成归档核对（每家每年仅一份现行可用）</h3>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>版本编号</th><th>年度</th><th>接收单位</th><th>版本状态</th>
          <th>可作现行</th><th>撤回编号</th><th>替代去向</th><th>关联签领</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in archiveItems" :key="item.version_no" :data-testid="`archive-row-${item.version_no}`">
          <td>{{ item.version_no }}</td>
          <td>{{ item.year }}</td>
          <td>{{ item.receiver_code }} {{ item.receiver }}</td>
          <td>{{ versionStatusText(item.status) }}</td>
          <td>
            <span class="badge" :class="item.usable_as_current ? 'badge-effective' : 'badge-invalidated'">
              {{ item.usable_as_current ? '现行版本' : '留痕只读' }}
            </span>
          </td>
          <td>{{ item.withdrawal_no ?? '—' }}</td>
          <td>{{ item.replaced_by ?? '—' }}</td>
          <td>{{ item.signoffs.join('、') || '—' }}</td>
        </tr>
      </tbody>
    </table></div>
    <footer class="page-foot">
      <span>{{ archiveRule }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  issueWithdrawal,
  loadArchive,
  loadCorrectionOverview,
  lookupReceipt,
  publishCorrected,
  recordSignoff,
  resolveWithdrawal,
  settleLateSignoff,
} from '@/api/correction-service'
import type {
  PublishedVersion,
  SignoffReceipt,
  WithdrawalReceipt,
} from '@/api/correction-service'

const versions = ref<PublishedVersion[]>([])
const signoffs = ref<SignoffReceipt[]>([])
const withdrawals = ref<WithdrawalReceipt[]>([])
const archiveItems = ref<Array<PublishedVersion & { usable_as_current: boolean; signoffs: string[] }>>([])
const archiveRule = ref('')
const message = ref('')
const lastOk = ref(true)
const errorMessage = ref('')
const lookupNo = ref('SIGN-2026-A-1')
const lookupResult = ref<Awaited<ReturnType<typeof lookupReceipt>>['data'] | null>(null)

const withdrawForm = ref({ year: '2026年度', receiver_code: '', reason: '年度总结数据更正', operator: '年总编' })
const correctedForm = ref({
  year: '2026年度',
  receiver_code: '',
  summary_ref: 'annual_summary#1',
  changes: '更正后重新发布',
})
const signoffForm = ref({ year: '2026年度', receiver_code: '', version_no: '' })

function versionStatusText(status: string): string {
  return { current: '现行', withdrawn: '已撤回', superseded: '已被替代' }[status] ?? status
}
function signoffStatusText(status: string): string {
  return {
    effective: '有效',
    effective_new: '新版有效',
    invalidated: '已作废留痕',
    stale_late: '晚到失效/在途',
  }[status] ?? status
}
function withdrawalStatusText(status: string): string {
  return { issued: '待办结', retrieved: '已追回', correction_filed: '已更正归档' }[status] ?? status
}
function evidenceOf(w: WithdrawalReceipt): string | null {
  return w.evidence_signoff
}

async function reload() {
  errorMessage.value = ''
  try {
    const [overview, archive] = await Promise.all([loadCorrectionOverview(), loadArchive()])
    versions.value = overview.versions
    signoffs.value = overview.signoffs
    withdrawals.value = overview.withdrawals
    archiveItems.value = archive.items
    archiveRule.value = archive.rule
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '更正台账读取失败'
  }
}

function notify(ok: boolean, text: string) {
  lastOk.value = ok
  message.value = text
}

async function submitWithdrawal() {
  const result = await issueWithdrawal(withdrawForm.value)
  notify(result.ok, result.message)
  if (result.ok) await reload()
}

async function submitCorrected() {
  const result = await publishCorrected(correctedForm.value)
  notify(result.ok, result.message)
  if (result.ok) await reload()
}

async function submitSignoff() {
  const result = await recordSignoff(signoffForm.value)
  notify(result.ok, result.message)
  if (result.ok) await reload()
}

async function submitSettle(no: string) {
  const result = await settleLateSignoff(no)
  notify(result.ok, result.message)
  if (result.ok) await reload()
}

async function submitResolve(w: WithdrawalReceipt, resolution: 'retrieved' | 'correction_filed') {
  const evidence = signoffs.value.find(
    (s) =>
      s.year === w.year &&
      s.receiver_code === w.receiver_code &&
      s.withdrawal_no === w.withdrawal_no,
  )?.signoff_no
  const result = await resolveWithdrawal({
    withdrawal_no: w.withdrawal_no,
    resolution,
    evidence_signoff: evidence,
  })
  notify(result.ok, result.message)
  if (result.ok) await reload()
}

async function submitLookup() {
  const result = await lookupReceipt(lookupNo.value)
  notify(result.ok, result.message)
  if (result.ok) lookupResult.value = result.data
}

onMounted(reload)
</script>

<style scoped>
.correction-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.correction-panel {
  padding: 14px;
  box-shadow: none;
}
.correction-panel h3 {
  margin: 0 0 10px;
  font-size: 14px;
}
.badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 12px;
  color: #fff;
  background: #94a3b8;
}
.badge-effective, .badge-effective_new, .badge-correction_filed { background: #16a34a; }
.badge-invalidated, .badge-retrieved { background: #d97706; }
.badge-stale_late, .badge-issued { background: #dc2626; }
.badge-withdrawn { background: #64748b; }
.feedback {
  padding: 8px 12px;
  border-radius: 6px;
  background: #ecfdf3;
  color: #166534;
  font-size: 13px;
}
.feedback-error {
  background: #fef3f2;
  color: #b42318;
}
.lookup-box {
  display: grid;
  grid-template-columns: 96px 1fr;
  gap: 4px 8px;
  margin: 10px 0 0;
  font-size: 12px;
}
.lookup-box dt { color: #64748b; }
.lookup-box dd { margin: 0; }
.muted { color: #94a3b8; font-size: 12px; }
h3 { font-size: 15px; margin: 18px 0 8px; }
</style>
