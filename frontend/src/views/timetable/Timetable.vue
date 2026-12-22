<template>
  <section class="timetable-page" :class="{ page: !stageScheduling }">
    <header class="page-header" :class="{ 'compact-header': !canSchedule || stageScheduling }">
      <div>
        <h1 v-if="!stageScheduling">{{ canSchedule ? '全校课表编排' : '个人周课表' }}</h1>
        <p v-if="canSchedule">按班级或教师筛选周课表，同一时段的课程会一起显示。</p>
      </div>
      <div class="toolbar">
        <el-button v-if="canReadEvaluations" @click="observations.open()">{{ principal ? '听课记录与评价' : '课堂评价' }}</el-button>
        <el-button v-if="canSchedule && !filters.class_label" type="primary" :icon="Plus" @click="openCell(1, 1)">新增课程</el-button>
      </div>
    </header>

    <div v-if="canSchedule" class="filters">
      <el-select v-model="classFilter" clearable filterable placeholder="全部班级" @change="load"><el-option v-for="item in classes" :key="item.id" :label="item.name" :value="item.id" /><el-option v-for="name in classLabels" :key="name" :label="name" :value="name" /></el-select>
      <el-select v-model="filters.teacher_id" clearable filterable placeholder="全部任课老师" @change="load"><el-option v-for="item in subjectTeachers" :key="item.id" :label="teacherLabel(item)" :value="item.id" /></el-select>
      <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
    </div>

    <PersonalTimetable v-if="!canSchedule" v-loading="loading" :entries="entries" :weekdays="weekdays"
      :period-times="periodTimesMap" :loading="loading" />
    <div v-else class="schedule-card" v-loading="loading">
      <div class="schedule-title">
        <div><strong>周课表</strong><span v-if="!filters.class_label" class="schedule-tip">点击空白格可直接排课</span></div>
        <div class="schedule-summary">
          <span class="schedule-field"><b>班级</b>{{ selectedClass?.name || filters.class_label || '全部班级' }}</span>
          <span class="schedule-field selected-room"><b>班级教室</b>{{ selectedClassroom || '全部教室' }}</span>
          <span>共 {{ entries.length }} 节课</span>
        </div>
      </div>
      <div class="timetable-grid-wrap">
        <table class="timetable-grid">
          <thead><tr><th class="period-heading">节次</th><th v-for="day in weekdays" :key="day.value">{{ day.short }}</th></tr></thead>
          <tbody>
            <tr v-for="period in periodRows" :key="period">
              <th scope="row" class="period-cell">
                <strong>{{ periodTitle(period) }}</strong>
                <template v-if="schoolManager && editingPeriod === period">
                  <input v-model="periodForm.start_time" class="period-time-input" type="time" aria-label="开始时间" @click.stop>
                  <input v-model="periodForm.end_time" class="period-time-input" type="time" aria-label="结束时间" @click.stop>
                  <div class="period-edit-actions"><el-button link type="primary" size="small" :loading="periodSaving" @click.stop="savePeriod(period)">保存</el-button><el-button link size="small" @click.stop="cancelPeriodEdit">取消</el-button></div>
                </template>
                <template v-else>
                  <span>{{ getPeriodTime(period) || '时间未配置' }}</span>
                  <el-button v-if="schoolManager && period <= 12" link type="primary" size="small" class="period-edit-trigger" @click.stop="startPeriodEdit(period)">修改时间</el-button>
                </template>
              </th>
              <td v-for="day in weekdays" :key="day.value" :class="['course-cell', { 'has-course': coursesAt(day.value, period).length }]">
                <div v-for="row in coursesAt(day.value, period)" :key="row.id" class="lesson">
                  <div class="course-subject">{{ row.subject }}<span v-if="row.teacher_name"> · {{ row.teacher_name }}</span></div>
                  <div class="course-meta">{{ row.class_name }}{{ row.classroom ? ' · ' + row.classroom : '' }}</div>
                  <div class="course-actions">
                    <el-button v-if="principal && row.teacher_id" link type="primary" size="small" @click="observations.open(row)">去听课</el-button>
                    <el-button v-if="!row.teacher_id || (row.class_id && period <= 12 && classes.find(c => c.id === row.class_id)?.teacher_ids.includes(row.teacher_id))" link size="small" @click="openEdit(row)">编辑</el-button>
                    <el-button link type="danger" size="small" @click="remove(row)">删除</el-button>
                  </div>
                </div>
                <button v-if="period <= 12 && !filters.class_label && !coursesAt(day.value, period).length" class="empty-slot" type="button" aria-label="新增课程" @click="openCell(day.value, period)"><span>＋</span><small>排课</small></button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <ObservationDrawer v-if="canReadEvaluations" ref="observations" :principal="principal" />
    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑课程' : '新增课程'" width="min(500px, 94vw)" destroy-on-close>
      <el-form :model="form" label-position="top">
        <el-form-item label="班级" required><span v-if="importedLabel">{{ importedLabel }}</span><el-select v-else v-model="form.class_id" @change="checkTeacher" filterable placeholder="选择班级" style="width:100%"><el-option v-for="item in classes" :key="item.id" :label="item.name" :value="item.id" /></el-select></el-form-item>
        <el-form-item label="授课老师（选填）"><el-select v-model="form.teacher_id" clearable filterable placeholder="可留空，如自习课" style="width:100%" :disabled="!form.class_id"><el-option v-for="item in assignedTeachers" :key="item.id" :label="teacherLabel(item)" :value="item.id" /></el-select></el-form-item>
        <div class="form-grid"><el-form-item label="课程名称" required><el-input v-model="form.subject" placeholder="如：数学" /></el-form-item><el-form-item label="上课地点"><el-input v-model="form.classroom" placeholder="如：201教室" /></el-form-item></div>
        <div class="form-grid"><el-form-item label="星期" required><el-select v-model="form.weekday"><el-option v-for="day in weekdays" :key="day.value" :label="day.label" :value="day.value" /></el-select></el-form-item><el-form-item label="节次" required><el-input-number v-if="form.period <= 12" v-model="form.period" :min="1" :max="12" style="width:100%" /><div class="period-time-hint" v-if="getPeriodTime(form.period)">{{ getPeriodTime(form.period) }}</div></el-form-item></div>
      </el-form>
      <template #footer><el-button @click="dialogVisible=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
    </el-dialog>
  </section>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh } from '@element-plus/icons-vue'
import { useAuthStore } from '../../stores/auth'
import ObservationDrawer from './ObservationDrawer.vue'
import PersonalTimetable from './PersonalTimetable.vue'
import { timetableOptions, createTimetableEntry, deleteTimetableEntry, listTimetable, myTimetable, updateTimetableEntry } from '../../api/timetables'
import { listPeriodTimes, updatePeriodTime } from '../../api/period_times'

const props = defineProps({ stageScheduling: Boolean })
const auth = useAuthStore()
const observations = ref(null)
const principal = computed(() => auth.role === 'admin')
const canReadEvaluations = computed(() => ['admin', 'subject_teacher', 'teacher'].includes(auth.role))
const schoolManager = computed(() => principal.value || auth.role === 'deyu_director')
const canSchedule = computed(() => schoolManager.value || (
  props.stageScheduling && auth.role === 'subject_teacher' && ['初中', '高中'].includes(auth.user?.supervisor_stage)
))
const entries = ref([]), classes = ref([]), teachers = ref([]), periodTimesMap = ref({}), loading = ref(false), saving = ref(false), periodSaving = ref(false), dialogVisible = ref(false), editingId = ref(null), editingPeriod = ref(null)
const filters = reactive({ class_id: null, teacher_id: null, class_label: null })
const classLabels = ref([])
const classFilter = computed({
  get: () => filters.class_id ?? filters.class_label,
  set: value => {
    filters.class_id = typeof value === 'number' ? value : null
    filters.class_label = typeof value === 'string' && value ? value : null
  },
})
const periodTitle = period => period <= 12 ? '第 ' + period + ' 节' : '其他时段'
const importedLabel = ref('')
const form = reactive({ class_id: null, teacher_id: null, subject: '', weekday: 1, period: 1, classroom: '' })
const periodForm = reactive({ start_time: '', end_time: '' })
const weekdays = [{ value: 1, label: '星期一', short: '周一' }, { value: 2, label: '星期二', short: '周二' }, { value: 3, label: '星期三', short: '周三' }, { value: 4, label: '星期四', short: '周四' }, { value: 5, label: '星期五', short: '周五' }, { value: 6, label: '星期六', short: '周六' }, { value: 7, label: '星期日', short: '周日' }]
const weekdayLabel = (value) => weekdays.find(day => day.value === value)?.label || `星期${value}`
// 筛选只列任课老师。排课表单仍需保留本班班主任，供班会等课程使用。
const subjectTeachers = computed(() => teachers.value.filter(teacher => teacher.role === 'subject_teacher'))
const teacherLabel = (teacher) => {
  const label = teacher.role === 'teacher' ? '班主任' : teacher.subject
  return label ? `${teacher.name}（${label}）` : teacher.name
}
const assignedTeachers = computed(() => {
  const cls = classes.value.find(item => item.id === form.class_id)
  return teachers.value.filter(t => cls?.teacher_ids.includes(t.id))
})
function checkTeacher() {
  if (!assignedTeachers.value.some(t => t.id === form.teacher_id)) form.teacher_id = null
}
const selectedClass = computed(() => classes.value.find(item => item.id === filters.class_id) || null)
const selectedClassroom = computed(() => {
  const rooms = [...new Set(entries.value.map(item => item.classroom).filter(Boolean))]
  return selectedClass.value ? rooms.join('、') : ''
})
const getPeriodTime = (period) => {
  const pt = periodTimesMap.value[period]
  return pt ? `${pt.start_time}-${pt.end_time}` : ''
}
const periodRows = computed(() => {
  const periods = new Set([...Object.keys(periodTimesMap.value).map(Number).filter(p => p <= 12), ...entries.value.map(item => item.period)])
  return (periods.size ? [...periods] : Array.from({ length: 8 }, (_, index) => index + 1)).sort((a, b) => (periodTimesMap.value[a]?.start_time || '99:99').localeCompare(periodTimesMap.value[b]?.start_time || '99:99') || a - b)
})
const slots = computed(() => {
  const map = new Map()
  for (const row of entries.value) {
    const key = row.weekday + '-' + row.period
    if (!map.has(key)) map.set(key, [])
    map.get(key).push(row)
  }
  return map
})
const coursesAt = (weekday, period) => slots.value.get(weekday + '-' + period) || []

let requestId = 0
async function load() {
  const id = ++requestId
  loading.value = true
  entries.value = []
  try {
    const result = canSchedule.value ? await listTimetable(filters) : await myTimetable()
    if (id === requestId) entries.value = result
  } finally { if (id === requestId) loading.value = false }
}
async function loadOptions() {
  const [times, options] = await Promise.all([
    listPeriodTimes().catch(() => []),
    canSchedule.value ? timetableOptions() : null,
  ])
  periodTimesMap.value = Object.fromEntries(times.map(pt => [pt.period, pt]))
  classLabels.value = options?.class_labels || []
  classes.value = options?.classes || []
  teachers.value = options?.teachers || []
}
function openCell(weekday, period) {
  editingId.value = null
  importedLabel.value = ''
  Object.assign(form, { class_id: filters.class_id || null, teacher_id: filters.teacher_id || null, subject: '', weekday, period, classroom: '' })
  if (form.class_id) checkTeacher()
  dialogVisible.value = true
}
function openEdit(row) { importedLabel.value = row.class_id ? '' : row.class_name; editingId.value = row.id; Object.assign(form, { class_id: row.class_id, teacher_id: row.teacher_id, subject: row.subject, weekday: row.weekday, period: row.period, classroom: row.classroom || '' }); dialogVisible.value = true }
function startPeriodEdit(period) { const current = periodTimesMap.value[period]; if (!current) return ElMessage.warning('请先配置该节次时间'); editingPeriod.value = period; Object.assign(periodForm, { start_time: current.start_time, end_time: current.end_time }) }
function cancelPeriodEdit() { editingPeriod.value = null }
async function savePeriod(period) {
  if (!periodForm.start_time || !periodForm.end_time || periodForm.start_time >= periodForm.end_time) return ElMessage.warning('结束时间必须晚于开始时间')
  periodSaving.value = true
  try { periodTimesMap.value[period] = await updatePeriodTime(period, periodForm); editingPeriod.value = null; ElMessage.success('节次时间已更新') }
  finally { periodSaving.value = false }
}
async function save() {
  if ((!form.class_id && !importedLabel.value) || !form.subject.trim()) return ElMessage.warning('请填写班级和课程名称')
  const payload = { ...form, teacher_id: form.teacher_id ?? null, subject: form.subject.trim() }
  // 仅有班名的导入记录和特殊时段沿用原值，不把它们改成普通班级或常规节次。
  if (importedLabel.value) delete payload.class_id
  if (payload.period > 12) delete payload.period
  saving.value = true
  try { if (editingId.value) await updateTimetableEntry(editingId.value, payload); else await createTimetableEntry(payload); ElMessage.success('课程已保存'); dialogVisible.value = false; await load() }
  finally { saving.value = false }
}
async function remove(row) { try { await ElMessageBox.confirm(`确认删除「${row.class_name} ${weekdayLabel(row.weekday)}第${row.period}节 ${row.subject}」？`, '删除课程', { type: 'warning' }); await deleteTimetableEntry(row.id); ElMessage.success('课程已删除'); await load() } catch {} }
onMounted(async () => {
  await Promise.all([loadOptions(), load()])
})
</script>

<style scoped>
.timetable-page { display:flex; flex-direction:column; gap:18px; }
.page-header { display:flex; align-items:flex-start; justify-content:space-between; gap:16px; }
h1 { margin:0 0 6px; color:var(--ink); font-size:22px; } p { margin:0; color:#64748b; font-size:13.5px; }
.filters, .schedule-card { background:#fff; border:1px solid #cbd5e1; border-radius:var(--radius); padding:14px 18px; }
.filters { display:flex; flex-wrap:wrap; gap:10px; }.filters .el-select { width:200px; }
.schedule-card { padding:0; overflow:hidden; }.schedule-title { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:12px 16px; border-bottom:1px solid #cbd5e1; color:var(--ink); }.schedule-title span { color:#64748b; font-size:12px; }.schedule-title > div { display:flex; align-items:center; gap:12px; }.schedule-tip { color:#64748b; }.schedule-summary { justify-content:flex-end; }.schedule-field { display:flex; align-items:center; gap:5px; color:#475569 !important; }.schedule-field b { color:#123a64; font-weight: var(--font-weight-heading); }.selected-room { padding-left:12px; border-left:1px solid #cbd5e1; }
.timetable-grid-wrap { overflow:auto; background:#fff; }
.timetable-grid { width:100%; min-width:980px; border-collapse:separate; border-spacing:0; table-layout:fixed; }
.timetable-grid th { height:38px; color:#475569; background:#f1f5f9; font-size:13px; font-weight: var(--font-weight-heading); text-align:center; border-bottom:1px solid #cbd5e1; border-right:1px solid #cbd5e1; }.timetable-grid th:last-child { border-right:0; }
.timetable-grid .period-heading { width:112px; }
.timetable-grid td { height:104px; padding:7px 8px; vertical-align:top; border-right:1px solid #cbd5e1; border-bottom:1px solid #cbd5e1; background:#fff; }.timetable-grid td:last-child { border-right:0; }.timetable-grid tbody tr:last-child td { border-bottom:0; }
.timetable-grid .period-cell { width:112px; padding:8px 6px; vertical-align:middle; }.period-cell strong, .period-cell span { display:block; }.period-cell strong { color:#334155; font-size:13px; }.period-cell span { margin-top:2px; color:#64748b; font-size:11px; font-weight:400; }.period-edit-trigger { height:auto; margin-top:2px; padding:0; font-size:11px; }.period-time-input { box-sizing:border-box; width:98px; height:22px; margin-top:3px; padding:1px 3px; color:#334155; background:#fff; border:1px solid #94a3b8; border-radius:3px; font-size:11px; }.period-edit-actions { display:flex; justify-content:center; gap:6px; margin-top:2px; }.period-edit-actions .el-button { height:auto; padding:0; font-size:11px; }
.course-cell { transition:background-color .16s ease; }.course-cell:hover { background:#f8fafc; }.course-cell.has-course { background:#f7faff; }
.course-subject { overflow:hidden; color:#123a64; font-size:13.5px; font-weight: var(--font-weight-heading); line-height:19px; text-overflow:ellipsis; white-space:nowrap; }.course-meta { overflow:hidden; margin-top:2px; color:#475569; font-size:12px; line-height:16px; text-overflow:ellipsis; white-space:nowrap; }.course-actions { display:flex; gap:8px; margin-top:5px; }.course-actions .el-button { padding:0; font-size:12px; }
.empty-slot { display:flex; width:100%; height:100%; min-height:82px; align-items:center; justify-content:center; gap:5px; color:#94a3b8; background:transparent; border:0; cursor:pointer; font:inherit; opacity:0; transition:opacity .16s ease, color .16s ease; }.empty-slot span { font-size:16px; line-height:1; }.empty-slot small { font-size:12px; }.course-cell:hover .empty-slot, .empty-slot:focus-visible { opacity:1; color:#2563a8; outline:0; }
.toolbar, .course-actions { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.toolbar .el-button, .course-actions .el-button { margin:0; }
.lesson + .lesson { border-top:1px solid #dce5f0; margin-top:6px; padding-top:6px; }
.lesson .course-subject, .lesson .course-meta { white-space:normal; overflow-wrap:anywhere; }
.form-grid { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
.period-time-hint { margin-top:4px; font-size:12px; color:#64748b; }
.compact-header { margin-bottom:0; align-items:center; flex-wrap:wrap; }
.compact-header h1 { margin:0; }
@media (prefers-reduced-motion: reduce) { .course-cell, .empty-slot { transition:none; } }
@media (max-width: 680px) { .page-header { display:grid; }.form-grid { grid-template-columns:1fr; }.schedule-title > div { align-items:flex-start; flex-direction:column; gap:3px; } }
@media (max-width: 680px) { .compact-header { display:flex; gap:10px; } }
</style>
