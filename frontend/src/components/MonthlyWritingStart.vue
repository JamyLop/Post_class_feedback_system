<template>
  <section v-if="period" class="period">
    <div class="bar">
      <div>
        <strong>{{ period.report_month }} · {{ period.scope }}月度评定</strong>
        <p>{{ period.batches.length }} 批已启动 · {{ pending.length }} 个班待启动</p>
      </div>
      <el-button type="primary" :disabled="!pending.length || saving" @click="visible = true">选择班级启动</el-button>
    </div>
    <p>一次勾选的班级合并统计，连续 7 天每天 17:00 通知进度，第 8 天 10:00 通报李校长。</p>
    <div v-for="batch in period.batches" :key="batch.batch_no" class="batch">
      <strong>第{{ batch.batch_no }}批 · {{ batch.class_names.join('、') }}</strong>
      <p>{{ batch.first_daily }} 至 {{ batch.last_daily }} 每天 17:00 通知进度 · {{ batch.summary_date }} 10:00 通报李校长</p>
    </div>
    <el-dialog v-model="visible" title="选择启动班级" width="min(610px, 94vw)" append-to-body
      :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving" @closed="reset">
      <div class="selection">
        <strong>{{ period.report_month }} · {{ period.scope }} · 仅显示未启动班级</strong>
        <div class="filters">
          <el-select v-model="grade" placeholder="全部年级" clearable aria-label="年级">
            <el-option v-for="g in grades" :key="g" :value="g" :label="g" />
          </el-select>
          <el-input v-model="keyword" clearable placeholder="搜索班级或学年" />
        </div>
        <div class="bar">
          <el-button link type="primary" :disabled="!matches.length" @click="selectMatches">全选筛选结果（{{ matches.length }}）</el-button>
          <el-button link :disabled="!selected.length" @click="selected = []">清空已选</el-button>
        </div>
        <el-checkbox-group v-model="selected" class="options" :disabled="saving">
          <el-checkbox v-for="c in matches" :key="c.id" :value="c.id">
            <span>{{ c.name }}</span><small>{{ c.grade }} · {{ c.school_year }}</small>
          </el-checkbox>
          <span v-if="!matches.length">没有符合条件的待启动班级</span>
        </el-checkbox-group>
        <div>已选 {{ selected.length }} 个班{{ chosenNames ? ' · ' + chosenNames : '' }}</div>
      </div>
      <template #footer>
        <el-button :disabled="saving" @click="visible = false">取消</el-button>
        <el-button type="primary" :disabled="!selected.length" :loading="saving" @click="start">启动所选班级</el-button>
      </template>
    </el-dialog>
  </section>
  <el-button v-else-if="failed" @click="load">重新加载月度评定</el-button>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { getManagedPeriod, startWritingPeriod } from '../api/monthlyReports'
import { ElMessage, ElMessageBox } from 'element-plus'

const period = ref(null)
const saving = ref(false)
const failed = ref(false)
const visible = ref(false)
const selected = ref([])
const grade = ref('')
const keyword = ref('')
const pending = computed(() => period.value?.classes.filter(c => !c.batch_no) || [])
const grades = computed(() => [...new Set(pending.value.map(c => c.grade))])
const matches = computed(() => pending.value.filter(c => (!grade.value || grade.value === c.grade)
  && (c.name + c.school_year).includes(keyword.value.trim())))
const chosenNames = computed(() => pending.value.filter(c => selected.value.includes(c.id)).map(c => c.name).join('、'))
function selectMatches() {
  selected.value = [...new Set([...selected.value, ...matches.value.map(c => c.id)])]
}
function reset() { selected.value = []; keyword.value = ''; grade.value = '' }
async function load() {
  failed.value = false
  try { period.value = await getManagedPeriod() } catch { period.value = null; failed.value = true }
}
async function start() {
  if (saving.value || !selected.value.length) return
  const current = period.value
  const ids = [...selected.value]
  const content = `为${chosenNames.value}共 ${ids.length} 个班开放 ${current.report_month} 的${current.scope}评定？本批合并统计，已启动的班级本期不能重复启动。`
  try {
    await ElMessageBox.confirm(content, '确认启动班级', { confirmButtonText: '确认启动', cancelButtonText: '取消' })
  } catch { return }
  saving.value = true
  try {
    period.value = await startWritingPeriod(current, ids)
    ElMessage.success(`已为 ${ids.length} 个班开放填写`)
  } catch { await load() } finally { saving.value = false; visible.value = false; reset() }
}
onMounted(load)
</script>

<style scoped>
.period { padding: 18px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface, white); overflow-wrap: anywhere; }
.bar { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.period p, small { display: block; margin: 6px 0 0; color: var(--ink-secondary, #526174); font-size: 14px; line-height: 1.5; }
.batch { margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line); }
.selection { display: grid; gap: 14px; overflow-wrap: anywhere; }
.filters { display: grid; gap: 12px; grid-template-columns: 2fr 3fr; }
.options { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(210px, 100%),1fr)); gap: 10px; max-height: 34vh; overflow-y: auto; font-size: 14px; }
.options :deep(.el-checkbox) { height: auto; padding: 10px; margin: 0; white-space: normal; border-radius: 6px; background: var(--surface-soft, #f6f8fb); }
small { font-size: 12px; margin-top: 2px; }
</style>
