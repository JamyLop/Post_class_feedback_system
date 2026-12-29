<template>
  <view class="page">
    <WorkspaceLink />
    <view class="head">
      <text class="h1">{{ isScheduler ? (stage || '全校') + '课表编排' : '我的课表' }}</text>
      <text class="p">{{ isScheduler ? '按班级查看和安排每周课程。' : '查看每周课程安排。' }}</text>
    </view>
    <view class="tools">
      <button v-if="stage" class="btn-refresh" @click="togglePersonal">{{ personal ? '返回学段排课' : '我的课表' }}</button>
      <button v-if="canReadEvaluations" class="btn-refresh" @click="goObserve()">{{ auth.role === 'admin' ? '听课记录与评价' : '课堂评价' }}</button>
      <button v-if="isScheduler && !showForm" class="btn-refresh" @click="showForm = true">新增课程</button>
    </view>

    <view v-if="isScheduler && showForm" class="card">
      <view class="card-head"><text class="card-title">{{ editingId ? '编辑课程' : '新增课程' }}</text><text class="link" @click="resetForm">取消</text></view>
      <view class="form">
        <view class="field"><text class="label">班级 <text class="required">*</text></text><view v-if="importedLabel" class="picker">{{ importedLabel }}</view><picker v-else :range="classOptions" range-key="name" :value="classIndex" @change="onClassChange"><view class="picker"><text>{{ classLabel }}</text><text>⌄</text></view></picker></view>
        <view class="field"><text class="label">授课教师（选填）</text><picker :range="teacherOptions" range-key="label" :value="teacherIndex" @change="onTeacherChange"><view class="picker"><text>{{ teacherLabel }}</text><text>⌄</text></view></picker><text class="hint">自习等课程可不选教师。</text></view>
        <view class="field"><text class="label">课程名称 <text class="required">*</text></text><input v-model="form.subject" class="input" placeholder="如：数学" /></view>
        <view class="two"><view class="field"><text class="label">星期 <text class="required">*</text></text><picker :range="weekdays" range-key="label" :value="weekdayIndex" @change="onWeekdayChange"><view class="picker"><text>{{ weekdayLabel }}</text><text>⌄</text></view></picker></view><view class="field"><text class="label">节次 <text class="required">*</text></text><view v-if="form.period > 12" class="picker">{{ periodLabel(form.period) }}</view><picker v-else :range="periodOptions" :value="periodIndex" @change="onPeriodChange"><view class="picker"><view><text>第 {{ form.period }} 节</text><text v-if="periodLabel(form.period)" class="picker-time">{{ periodLabel(form.period) }}</text></view><text>⌄</text></view></picker></view></view>
        <view class="field"><text class="label">上课地点</text><input v-model="form.classroom" class="input" placeholder="如：201教室" /></view>
        <button class="btn-primary" :loading="saving" :disabled="saving" @click="save">{{ editingId ? '保存修改' : '保存排课' }}</button>
      </view>
    </view>

    <view class="list-head"><text>{{ isScheduler ? (stage || '全校') + '课程安排' : '本周课程安排' }}</text><button class="btn-refresh" :loading="loading" @click="loadData">刷新</button></view>
    <view class="two filters">
      <picker class="filter" :range="filterClasses" range-key="name" :value="filterClassIndex" @change="pickFilterClass">
        <view class="picker" :class="{ selected: filterClassIndex }"><text class="filter-name">{{ filterClasses[filterClassIndex].name }}</text><text>⌄</text></view>
      </picker>
      <picker class="filter" :range="filterDays" range-key="label" :value="filterDay" @change="pickFilterDay">
        <view class="picker" :class="{ selected: filterDay }"><text>{{ filterDays[filterDay].label }}</text><text>⌄</text></view>
      </picker>
    </view>
    <view v-if="loading" class="loading">加载中...</view>
    <EmptyState v-else-if="loadFailed" title="课表加载失败" desc="请点击刷新重试" />
    <view v-else class="list">
      <view class="result-info">
        <text class="result-count">共 {{ filteredRows.length }} 条课程安排</text>
        <WeekPreview v-if="previewData" :week="previewData" />
        <text v-if="hasFilters" class="link" @click="resetFilters">重置筛选</text>
      </view>
      <EmptyState v-if="!filteredRows.length && hasFilters" title="所选条件下暂无课程" desc="可以切换班级或星期，也可以重置筛选" />
      <EmptyState v-else-if="!filteredRows.length" title="暂无课程安排" :desc="isScheduler ? '点击新增课程开始排课' : '暂时没有安排课程'" />
      <view v-for="row in pageRows" :key="row.id" class="course-card">
        <view class="course-main">
          <text class="course">{{ row.subject }}</text>
          <text class="meta">{{ weekday(row.weekday) }} · {{ row.period <= 12 ? '第' + row.period + '节' : '其他时段' }}<text v-if="periodLabel(row.period, row)"> · {{ periodLabel(row.period, row) }}</text></text>
          <text class="meta">{{ row.class_name }} <text v-if="row.teacher_name">· {{ row.teacher_name }}</text><text v-if="row.classroom"> · {{ row.classroom }}</text></text>
        </view>
        <view v-if="isScheduler" class="actions">
          <text v-if="auth.role === 'admin' && row.teacher_id" class="link" @click="goObserve(row)">去听课</text>
          <text v-if="!row.teacher_id || (row.class_id && row.period <= 12 && canEdit(row))" class="link" @click="startEdit(row)">编辑</text>
          <text class="delete" @click="remove(row)">删除</text>
        </view>
      </view>
      <view v-if="pageCount > 1" class="result-info">
        <button class="btn-refresh" :disabled="page === 1" @click="changePage(-1)">上一页</button>
        <text>{{ page }} / {{ pageCount }}</text>
        <button class="btn-refresh" :disabled="page === pageCount" @click="changePage(1)">下一页</button>
      </view>
    </view>
  </view>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import WorkspaceLink from '../../components/WorkspaceLink.vue'
import EmptyState from '../../components/EmptyState.vue'
import WeekPreview from './WeekPreview.vue'
import { useAuthStore } from '../../stores/auth'
import { createTimetableEntry, deleteTimetableEntry, timetableOptions, listTimetable, myTimetable, updateTimetableEntry } from '../api/classes'
import { listPeriodTimes } from '../api/periodTimes'

const auth = useAuthStore()
const canReadEvaluations = computed(() => ['admin', 'subject_teacher', 'teacher'].includes(auth.role))
const stage = computed(() => auth.role === 'subject_teacher' && ['初中', '高中'].includes(auth.user?.supervisor_stage) ? auth.user.supervisor_stage : '')
const personal = ref(false), showForm = ref(false)
const isScheduler = computed(() => ['admin', 'deyu_director'].includes(auth.role) || (!!stage.value && !personal.value))
function togglePersonal() {
  if (saving.value || loading.value) return
  resetForm()
  resetFilters()
  personal.value = !personal.value
  loadData()
}
function goObserve(row) {
  const query = row ? '?entry=' + row.id : ''
  uni.navigateTo({ url: '/subTeacher/timetable/observations' + query })
}
const loading = ref(false), saving = ref(false), rows = ref([]), editingId = ref(null)
const classOptions = ref([{ id: null, name: '请选择班级' }])
const teachers = ref([])
const teacherOptions = computed(() => {
  const ids = classOptions.value[classIndex.value]?.teacher_ids || []
  return [{ id: null, label: form.class_id ? '不指定教师' : '请先选择班级' }, ...teachers.value.filter(t => ids.includes(t.id))]
})
const weekdays = [{ value: 1, label: '星期一' }, { value: 2, label: '星期二' }, { value: 3, label: '星期三' }, { value: 4, label: '星期四' }, { value: 5, label: '星期五' }, { value: 6, label: '星期六' }, { value: 7, label: '星期日' }]
const loadFailed = ref(false)
const filterClass = ref(null)
const filterDays = [{ value: 0, label: '全部星期' }, ...weekdays]
const filterDay = ref(0)
// 导入课表可能只有班名。保留数字 ID 和文本班名的区别，避免同名班级串课。
const classKey = row => row.class_id ?? row.class_name
const filterClasses = computed(() => {
  const classes = new Map()
  if (isScheduler.value) {
    for (const item of classOptions.value) {
      if (item.id != null) classes.set(item.id, item.name)
    }
  }
  for (const row of rows.value) {
    if (row.class_name) classes.set(classKey(row), row.class_name)
  }
  const names = new Set([...classes].filter(([key]) => typeof key === 'number').map(([, name]) => name))
  return [{ key: null, name: '全部班级' }, ...Array.from(classes, ([key, name]) => ({
    key, name: typeof key === 'string' && names.has(name) ? name + '（导入）' : name,
  }))]
})
const filterClassIndex = computed(() => Math.max(0, filterClasses.value.findIndex(item => item.key === filterClass.value)))
const hasFilters = computed(() => filterClass.value !== null || filterDay.value !== 0)
// 整周预览与列表共用当前权限内的班级数据，星期筛选和分页只影响列表。
const classRows = computed(() => filterClass.value === null
  ? rows.value
  : rows.value.filter(row => classKey(row) === filterClass.value))
const filteredRows = computed(() => filterDay.value
  ? classRows.value.filter(row => row.weekday === filterDay.value)
  : classRows.value)

const previewData = computed(() => filterClassIndex.value ? {
  className: filterClasses.value[filterClassIndex.value].name,
  personal: !isScheduler.value,
  entries: classRows.value,
  periodTimes: periodTimes.value,
} : null)

// 在完整课表上先筛选，再限制单次渲染的卡片数，避免微信长列表超限。
const pageSize = 30
const page = ref(1)
const pageCount = computed(() => Math.max(1, Math.ceil(filteredRows.value.length / pageSize)))
const pageRows = computed(() => filteredRows.value.slice((page.value - 1) * pageSize, page.value * pageSize))
function changePage(delta) {
  page.value = Math.min(pageCount.value, Math.max(1, page.value + delta))
  uni.pageScrollTo({ scrollTop: 0, duration: 0 })
}
function pickFilterClass(e) {
  filterClass.value = filterClasses.value[Number(e.detail.value)]?.key ?? null
  page.value = 1
}
function pickFilterDay(e) {
  filterDay.value = filterDays[Number(e.detail.value)]?.value ?? 0
  page.value = 1
}
function resetFilters() {
  filterClass.value = null
  filterDay.value = 0
  page.value = 1
}
const periodTimes = ref([])
const periodOptions = computed(() => periodTimes.value.length ? periodTimes.value.map(item => item.period).filter(p => p <= 12) : Array.from({ length: 12 }, (_, index) => index + 1))
const importedLabel = ref('')
const form = reactive({ class_id: null, teacher_id: null, subject: '', weekday: 1, period: 1, classroom: '' })
const classIndex = computed(() => Math.max(0, classOptions.value.findIndex(item => item.id === form.class_id)))
const teacherIndex = computed(() => Math.max(0, teacherOptions.value.findIndex(item => item.id === form.teacher_id)))
const weekdayIndex = computed(() => Math.max(0, weekdays.findIndex(item => item.value === form.weekday)))
const periodIndex = computed(() => Math.max(0, periodOptions.value.indexOf(form.period)))
const classLabel = computed(() => classOptions.value[classIndex.value]?.name || '请选择班级')
const teacherLabel = computed(() => teacherOptions.value[teacherIndex.value]?.label || '请选择授课教师')
const weekdayLabel = computed(() => weekdays[weekdayIndex.value]?.label || '星期一')
const weekday = value => weekdays.find(item => item.value === value)?.label || `星期${value}`
function periodLabel(period, entry) {
  const time = entry?.start_time ? entry : periodTimes.value.find(item => item.period === period)
  return time?.start_time && time?.end_time ? `${time.start_time}-${time.end_time}` : ''
}
function onClassChange(e) {
  form.class_id = classOptions.value[Number(e.detail.value)]?.id || null
  if (!teacherOptions.value.some(t => t.id === form.teacher_id)) form.teacher_id = null
}
function onTeacherChange(e) { const item = teacherOptions.value[Number(e.detail.value)]; form.teacher_id = item?.id || null; if (!form.subject && item?.subject) form.subject = item.subject }
function onWeekdayChange(e) { form.weekday = weekdays[Number(e.detail.value)]?.value || 1 }
function onPeriodChange(e) { form.period = periodOptions.value[Number(e.detail.value)] || 1 }
async function loadOptions() {
  // 时间配置不可用时仍保留 1-12 节，避免旧服务端阻断课表读取。
  const timeTask = listPeriodTimes().catch(() => [])
  if (!isScheduler.value && !stage.value) { periodTimes.value = await timeTask; return }
  const [times, options] = await Promise.all([timeTask, timetableOptions()])
  periodTimes.value = times || []
  classOptions.value = [{ id: null, name: '请选择班级' }, ...options.classes]
  teachers.value = options.teachers.map(item => ({
    ...item, label: item.name + '（' + (item.role === 'teacher' ? '班主任' : item.subject || '任课老师') + '）',
  }))
}
async function loadData() {
  loading.value = true
  try {
    rows.value = isScheduler.value ? await listTimetable() : await myTimetable()
    if (!filterClassIndex.value) filterClass.value = null
    page.value = Math.min(page.value, pageCount.value)
    loadFailed.value = false
  } catch (_) {
    rows.value = []
    loadFailed.value = true
  } finally {
    loading.value = false
  }
}
function resetForm() { importedLabel.value = ''; showForm.value = false; editingId.value = null; Object.assign(form, { class_id: null, teacher_id: null, subject: '', weekday: 1, period: 1, classroom: '' }) }
function canEdit(row) { return classOptions.value.find(c => c.id === row.class_id)?.teacher_ids.includes(row.teacher_id) }
function startEdit(row) { importedLabel.value = row.class_id ? '' : row.class_name; showForm.value = true; editingId.value = row.id; Object.assign(form, { class_id: row.class_id, teacher_id: row.teacher_id, subject: row.subject, weekday: row.weekday, period: row.period, classroom: row.classroom || '' }); uni.pageScrollTo({ scrollTop: 0, duration: 200 }) }
async function save() { if ((!form.class_id && !importedLabel.value) || !form.subject.trim()) return uni.showToast({ title: '请填写班级和课程名称', icon: 'none' }); saving.value = true; try { const payload = { ...form, teacher_id: form.teacher_id ?? null, subject: form.subject.trim(), classroom: form.classroom.trim() }; if (importedLabel.value) delete payload.class_id; if (payload.period > 12) delete payload.period; if (editingId.value) await updateTimetableEntry(editingId.value, payload); else await createTimetableEntry(payload); uni.showToast({ title: '课表已保存', icon: 'success' }); resetForm(); await loadData() } catch (_) {} finally { saving.value = false } }
function remove(row) { uni.showModal({ title: '删除课程', content: `确认删除“${row.class_name} ${weekday(row.weekday)}第${row.period}节 ${row.subject}”吗？`, success: async ({ confirm }) => { if (!confirm) return; try { await deleteTimetableEntry(row.id); uni.showToast({ title: '已删除', icon: 'success' }); await loadData() } catch (_) {} } }) }
function guardRole() { if (!auth.isLoggedIn) { uni.reLaunch({ url: '/pages/login/index' }); return false }; if (!['teacher', 'subject_teacher', 'deyu_director', 'admin'].includes(auth.role)) { uni.showToast({ title: '当前角色无权限', icon: 'none' }); return false }; return true }
onShow(async () => {
  if (!guardRole()) return
  try {
    if (auth.role === 'subject_teacher') {
      const previousStage = stage.value
      await auth.refreshMe()
      if (previousStage !== stage.value) {
        resetForm()
        resetFilters()
        personal.value = false
        rows.value = []
        classOptions.value = [{ id: null, name: '请选择班级' }]
        teachers.value = []
      }
    }
    await loadOptions()
  } catch (_) {
    if (auth.role === 'subject_teacher') {
      resetForm()
      resetFilters()
      classOptions.value = [{ id: null, name: '请选择班级' }]
      teachers.value = []
      personal.value = true
    }
    uni.showToast({ title: '课表基础数据加载失败，请重新进入', icon: 'none' })
  }
  await loadData()
})
</script>

<style scoped>
.filter { flex:1; min-width:0; }
.filter:first-child { flex:1.5; }
.filter-name { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-right:8rpx; }
.filters .selected { color:var(--mp-primary); border-color:var(--mp-primary); }
.result-info { display:flex; align-items:center; justify-content:space-between; font-size:24rpx; color:var(--mp-muted); }
.result-count { flex:1; }
.result-info .link { padding:8rpx 0 8rpx 20rpx; }
.result-info .btn-refresh[disabled] { color:var(--mp-muted); opacity:.55; }
.tools { display:flex; flex-wrap:wrap; gap:16rpx; }
.page { padding:28rpx; padding-bottom:48rpx; display:flex; flex-direction:column; gap:20rpx; }.h1 { display:block; color:var(--mp-ink); font-size:34rpx; font-weight:700; }.p,.meta,.hint { display:block; color:var(--mp-muted); font-size:24rpx; margin-top:6rpx; }.card,.course-card { background:#fff; border:1rpx solid var(--mp-line); border-radius:12rpx; padding:24rpx; }.card-head,.list-head { display:flex; align-items:center; justify-content:space-between; }.card-title,.list-head > text { color:var(--mp-ink); font-size:28rpx; font-weight:600; }.link { color:var(--mp-primary); font-size:24rpx; }.form { display:flex; flex-direction:column; gap:18rpx; margin-top:20rpx; }.field { display:flex; flex:1; flex-direction:column; gap:8rpx; }.two { display:flex; gap:16rpx; }.label { color:var(--mp-body); font-size:24rpx; }.required,.delete { color:#a33e39; }.picker,.input { display:flex; align-items:center; justify-content:space-between; min-height:42rpx; padding:16rpx 20rpx; color:var(--mp-ink); background:#fff; border:1rpx solid #c6d0de; border-radius:8rpx; font-size:28rpx; }.picker-time { display:block; margin-top:3rpx; color:var(--mp-muted); font-size:20rpx; }.hint { font-size:22rpx; }.btn-primary { margin-top:4rpx; color:#fff; background:var(--mp-primary); border:0; border-radius:8rpx; font-size:29rpx; font-weight:600; }.btn-primary::after,.btn-refresh::after { border:0; }.btn-refresh { margin:0; padding:8rpx 20rpx; color:var(--mp-primary); background:#fff; border:1rpx solid #c6d0de; border-radius:8rpx; font-size:24rpx; }.loading { padding:48rpx; color:var(--mp-muted); text-align:center; }.list { display:flex; flex-direction:column; gap:14rpx; }.course-card { display:flex; align-items:center; justify-content:space-between; }.course-main { flex:1; }.course { display:block; color:var(--mp-ink); font-size:29rpx; font-weight:600; }.actions { display:flex; flex-direction:column; gap:14rpx; align-items:flex-end; margin-left:20rpx; }
</style>
