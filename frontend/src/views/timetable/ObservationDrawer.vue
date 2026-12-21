<template>
  <el-drawer v-model="visible" :title="current || !principal ? '课堂评价' : course ? '去听课' : '听课记录与评价'"
    size="min(480px, 100vw)" :close-on-click-modal="false" :before-close="close">
    <section v-if="lesson" class="summary">
      <strong>{{ lesson.subject }} · {{ lesson.teacher_name }}</strong>
      <p>{{ lesson.class_name }}<template v-if="principal && lesson.classroom && lesson.classroom !== lesson.class_name"> · {{ lesson.classroom }}</template></p>
      <p>{{ current?.lesson_date || '周' + '一二三四五六日'[course.weekday - 1] }} · 第 {{ lesson.period }} 节
        <span v-if="lesson.start_time">{{ lesson.start_time }}–{{ lesson.end_time }}</span>
      </p>
    </section>
    <template v-if="current && principal && current.can_edit">
      <p v-if="current.lesson_date > today">已安排听课，听课当天起可填写评价。</p>
      <el-form v-else label-position="top" @submit.prevent>
        <el-form-item label="课堂评分（选填）"><el-rate v-model="rating" clearable /></el-form-item>
        <el-form-item label="课堂评价" required>
          <el-input v-model="comment" type="textarea" :rows="7" placeholder="记录课堂亮点、学生参与情况和改进建议" maxlength="2000" show-word-limit />
        </el-form-item>
        <p>保存后，其他校长、对应学段主管和本节授课老师可查看评价。</p>
        <el-button type="primary" :loading="busy" :disabled="!comment.trim()" @click="save">保存评价</el-button>
      </el-form>
      <div class="links">
        <el-button link type="primary" :disabled="busy" @click="history">返回听课记录</el-button>
        <el-button v-if="!current.comment" link type="danger" :disabled="busy" @click="cancel">取消听课</el-button>
      </div>
    </template>
    <template v-else-if="course && principal">
      <el-form label-position="top">
        <el-form-item label="听课日期">
          <el-date-picker v-model="date" type="date" value-format="YYYY-MM-DD" :clearable="false" :disabled-date="disabledDate" />
        </el-form-item>
        <el-button type="primary" :loading="busy" :disabled="!date" @click="plan">确认听课</el-button>
      </el-form>
    </template>
    <div v-else v-loading="busy">
      <el-radio-group v-if="principal" v-model="filter">
        <el-radio-button value="all">全部</el-radio-button>
        <el-radio-button value="pending">待评价</el-radio-button>
        <el-radio-button value="done">已评价</el-radio-button>
      </el-radio-group>
      <el-empty v-if="!busy && !filtered.length" :description="principal ? '暂无听课记录' : '暂无课堂评价'" />
      <article v-for="item in filtered" :key="item.id">
        <strong>{{ item.subject }} · {{ item.teacher_name }} · {{ item.class_name }}</strong>
        <p>{{ item.lesson_date }} · 第 {{ item.period }} 节<template v-if="principal && item.classroom && item.classroom !== item.class_name"> · {{ item.classroom }}</template></p>
        <template v-if="item.comment">
          <p>评价人　{{ item.observer_name }}{{ item.rating ? ' · ' + item.rating + ' / 5 分' : '' }}</p>
          <p class="comment">{{ item.comment }}</p>
        </template>
        <el-button v-if="principal && item.can_edit" link type="primary" @click="edit(item)">{{ item.comment ? '修改评价' : item.lesson_date > today ? '查看听课安排' : '课堂评价' }}</el-button>
      </article>
    </div>
  </el-drawer>
</template>

<script setup>
import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listObservations, planObservation, evaluateLesson, cancelObservation } from '../../api/timetables'

const props = defineProps({ principal: Boolean })
const visible = ref(false), busy = ref(false), course = ref(null), current = ref(null)
const lesson = computed(() => current.value || course.value)
const today = ref(''), date = ref(''), comment = ref(''), rating = ref(0)
const records = ref([]), filter = ref('all')
const filtered = computed(() => records.value.filter(item =>
  filter.value === 'all' || (filter.value === 'done') === Boolean(item.comment)))
const disabledDate = day => (day.getDay() || 7) !== course.value?.weekday

async function open(row = null) {
  const schoolDay = new Date(Date.now() + 8 * 3600000)
  today.value = schoolDay.toISOString().slice(0, 10)
  visible.value = true
  filter.value = 'all'
  if (!row || !props.principal) return history()
  current.value = null
  course.value = row
  schoolDay.setUTCDate(schoolDay.getUTCDate() + (row.weekday - schoolDay.getUTCDay() + 7) % 7)
  date.value = schoolDay.toISOString().slice(0, 10)
}
defineExpose({ open })

async function history() {
  course.value = current.value = null
  records.value = []
  busy.value = true
  try { records.value = await listObservations() }
  finally { busy.value = false }
}
function edit(record) {
  if (!props.principal || !record.can_edit) return
  current.value = record
  rating.value = record.rating || 0
  comment.value = record.comment
}
async function plan() {
  busy.value = true
  try { edit(await planObservation({ entry_id: course.value.id, lesson_date: date.value })) }
  finally { busy.value = false }
}
async function save() {
  busy.value = true
  try {
    await evaluateLesson(current.value.id, { rating: rating.value || null, comment: comment.value.trim() })
    ElMessage.success('课堂评价已保存')
    filter.value = 'all'
    await history()
  } finally { busy.value = false }
}
async function cancel() {
  try { await ElMessageBox.confirm('确认取消本次听课安排？', '取消听课') } catch { return }
  busy.value = true
  try { await cancelObservation(current.value.id); await history() }
  finally { busy.value = false }
}
function close(done) {
  if (!busy.value) done()
}
</script>

<style scoped>
.summary { margin-bottom:22px; padding:14px; background:#f2f6fa; border-left:3px solid var(--el-color-primary); }
strong { color:var(--ink); font-size:16px; }
p { margin:6px 0; line-height:1.6; font-size:14px; color:#53657b; }
article { padding:18px 0; border-bottom:1px solid #dce4eb; }
.comment { white-space:pre-wrap; overflow-wrap:anywhere; color:var(--ink); }
.links { margin-top:24px; display:flex; justify-content:space-between; }
</style>
