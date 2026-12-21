<template>
  <el-button type="primary" :icon="Calendar" @click="open">设置提醒时间</el-button>
  <el-dialog v-model="visible" title="月度评定提醒时间" width="min(510px, 94vw)" append-to-body
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
    <section class="schedule" v-loading="loading">
      <el-form label-position="top">
        <el-form-item label="提醒月份">
          <el-date-picker v-model="month" type="month" format="YYYY 年 M 月" value-format="YYYY-MM"
            :clearable="false" :disabled="loading || saving" @change="load" aria-label="提醒月份" />
        </el-form-item>
        <el-form-item label="主管启动提醒日期">
          <el-date-picker v-model="start" format="M 月 D 日" value-format="YYYY-MM-DD" :clearable="false"
            :disabled="!info || info.locked || saving" :disabled-date="disabledDate" aria-label="主管启动提醒日期" />
        </el-form-item>
      </el-form>
      <template v-if="info && start">
        <div class="plan" aria-live="polite">
          <strong>{{ info.report_month }} 月度评定</strong><span>北京时间</span>
          <dl>
            <dt>未启动主管提醒</dt><dd>{{ label(0) }} 09:00</dd>
          </dl>
          <p v-if="!info.batches.length">尚未启动班级</p>
          <dl v-for="batch in info.batches" :key="batch.scope + batch.batch_no">
            <dt>{{ batch.scope }}第{{ batch.batch_no }}批</dt><dd>{{ batch.class_names.join('、') }}</dd>
            <dt>主管进度</dt><dd>{{ label(0, batch.first_daily) }} 至 {{ label(6, batch.first_daily) }} 每天 17:00</dd>
            <dt>通报李校长</dt><dd>{{ batch.summary_date }} 10:00</dd>
          </dl>
        </div>
        <p v-if="info.locked">本月已有发送记录或已过可调整时间，请切换提醒月份。</p>
        <p v-else-if="start < info.earliest">原定开始时间已过，可重新选择本月尚未到上午 9 点的日期。</p>
        <p v-else>此处只设置启动提醒。主管按班级分批启动，每批独立通知 7 天。</p>
      </template>
      <el-button v-else-if="!loading" @click="load">重新加载</el-button>
    </section>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!info || info.locked || !start || start === info.start_date || start < info.earliest" @click="save">保存时间</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref } from 'vue'
import { Calendar } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { getMonthlySchedule, saveMonthlySchedule } from '../../api/admin'

const visible = ref(false)
const loading = ref(false)
const saving = ref(false)
const info = ref(null)
const start = ref('')
const month = ref(new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit',
}).format(new Date()))

function open() {
  visible.value = true
  load()
}
async function load() {
  if (loading.value) return
  loading.value = true
  info.value = null
  start.value = ''
  try {
    info.value = await getMonthlySchedule(month.value)
    start.value = info.value.start_date
  } catch {
    // 请求拦截器展示错误，保留重试入口。
  } finally { loading.value = false }
}
function disabledDate(date) {
  const iso = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate())).toISOString()
  return !info.value || !iso.startsWith(month.value) || iso.slice(0, 10) < info.value.earliest
}
function label(offset, first = start.value) {
  const date = new Date(first + 'T00:00:00Z')
  date.setUTCDate(date.getUTCDate() + offset)
  return `${date.getUTCMonth() + 1}月${date.getUTCDate()}日`
}
async function save() {
  saving.value = true
  try {
    info.value = await saveMonthlySchedule(month.value, start.value)
    visible.value = false
    ElMessage.success(`${month.value} 提醒时间已保存`)
  } catch (error) {
    if (error.response?.status === 409) await load()
  } finally { saving.value = false }
}
</script>

<style scoped>
.schedule :deep(.el-form) { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.schedule :deep(.el-date-editor) { width: 100%; }
.plan { background: var(--surface-soft); padding: 16px; border: 1px solid var(--line); border-radius: 8px; color: var(--ink); }
.plan span { display: inline-block; margin-left: 10px; color: var(--brand-strong); font-size: 13px; }
dl { display: grid; grid-template-columns: auto 1fr; gap: 14px; margin: 14px 0 0; padding-top: 14px; border-top: 1px solid var(--line); }
dt, p { color: var(--ink-2); }
dd { overflow-wrap: anywhere; margin: 0; text-align: right; font-variant-numeric: tabular-nums; }
p { margin: 12px 0 0; font-size: 13px; line-height: 1.6; }
@media (max-width: 480px) {
  .schedule :deep(.el-form) { grid-template-columns: 1fr; gap: 0; }
  .plan span { display: block; margin: 4px 0 0; }
  dl { grid-template-columns: 1fr; gap: 6px; }
  dd { text-align: left; margin-bottom: 6px; }
}
</style>
