<template>
  <view class="page">
    <view v-if="lesson" class="summary">
      <text class="title">{{ lesson.subject }} · {{ lesson.teacher_name }}</text>
      <text class="meta">{{ lesson.class_name }} · {{ lesson.classroom || '教室未填写' }}</text>
      <text class="meta">{{ lessonDay }} · 第{{ lesson.period }}节 <text v-if="lesson.start_time">{{ lesson.start_time }}–{{ lesson.end_time }}</text></text>
    </view>
    <view v-if="current && principal && current.can_edit" class="form">
      <text v-if="current.lesson_date > today" class="meta">已安排听课，听课当天起可填写评价。</text>
      <template v-else>
        <text class="title">课堂评价</text>
        <picker :range="scores" :value="rating" @change="rating = Number($event.detail.value)">
          <view class="picker">{{ scores[rating] }}　⌄</view>
        </picker>
        <textarea v-model="comment" class="notes" maxlength="2000" placeholder="记录课堂亮点、学生参与情况和改进建议" />
        <text class="meta">{{ comment.length }} / 2000</text>
        <text class="meta">保存后，其他校长、对应学段主管和本节授课老师可查看评价。</text>
        <button class="primary" :loading="busy" :disabled="busy || !comment.trim()" @click="save">保存评价</button>
      </template>
      <button :disabled="busy" @click="history">返回听课记录</button>
      <button v-if="!current.comment" class="danger" :disabled="busy" @click="cancel">取消听课</button>
    </view>
    <view v-else-if="course && principal" class="form">
      <text class="title">听课日期</text>
      <picker mode="date" :value="date" @change="pickDate"><view class="picker">{{ date }}　⌄</view></picker>
      <button class="primary" :disabled="busy" :loading="busy" @click="plan">确认听课</button>
    </view>
    <view v-else>
      <view v-if="principal" class="filters">
        <button v-for="(label, index) in labels" :key="label" :class="{ primary: filter === index }" @click="filter = index">{{ label }}</button>
      </view>
      <text v-if="busy" class="meta">加载中…</text>
      <text v-else-if="!filtered.length" class="meta">{{ principal ? '暂无听课记录' : '暂无课堂评价' }}</text>
      <view v-for="item in filtered" :key="item.id" class="record">
        <text class="title">{{ item.subject }} · {{ item.teacher_name }} · {{ item.class_name }}</text>
        <text class="meta">{{ item.lesson_date }} · 第{{ item.period }}节 · {{ item.classroom || '教室未填写' }}</text>
        <template v-if="item.comment">
          <text class="meta">评价人　{{ item.observer_name }}{{ item.rating ? ' · ' + item.rating + ' / 5 分' : '' }}</text>
          <text class="comment">{{ item.comment }}</text>
        </template>
        <button v-if="principal && item.can_edit" @click="edit(item)">{{ item.comment ? '修改评价' : item.lesson_date > today ? '查看听课安排' : '课堂评价' }}</button>
      </view>
    </view>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { useAuthStore } from '../../stores/auth'
import { listTimetable, listObservations, planObservation, evaluateLesson, cancelObservation } from '../api/classes'

const auth = useAuthStore()
const principal = computed(() => auth.role === 'admin')
const busy = ref(false), course = ref(null), current = ref(null)
const lesson = computed(() => current.value || course.value)
const lessonDay = computed(() => current.value?.lesson_date || '周' + '一二三四五六日'[course.value?.weekday - 1])
const date = ref(''), comment = ref(''), rating = ref(0)
const scores = ['课堂评分（选填）', '1 分', '2 分', '3 分', '4 分', '5 分']
const schoolDay = new Date(Date.now() + 8 * 3600000)
const today = schoolDay.toISOString().slice(0, 10)
const labels = ['全部', '待评价', '已评价']
const records = ref([]), filter = ref(0)
const filtered = computed(() => records.value.filter(item =>
  filter.value === 0 || (filter.value === 2) === Boolean(item.comment)))

function pickDate(e) {
  const value = e.detail.value
  if ((new Date(value + 'T00:00:00Z').getUTCDay() || 7) !== course.value.weekday) {
    uni.showToast({ title: '请选择' + lessonDay.value + '的日期', icon: 'none' })
    return
  }
  date.value = value
}
async function history() {
  course.value = current.value = null
  records.value = []
  busy.value = true
  try { records.value = await listObservations() }
  catch (_) {} finally { busy.value = false }
}
function edit(item) {
  if (!principal.value || !item.can_edit) return
  current.value = item
  rating.value = item.rating || 0
  comment.value = item.comment
  uni.pageScrollTo({ scrollTop: 0, duration: 150 })
}
async function plan() {
  if (!principal.value || !course.value) return
  busy.value = true
  try { edit(await planObservation({ entry_id: course.value.id, lesson_date: date.value })) }
  catch (_) {} finally { busy.value = false }
}
async function save() {
  if (!principal.value || !current.value?.can_edit || !comment.value.trim()) return
  busy.value = true
  try {
    await evaluateLesson(current.value.id, { rating: rating.value || null, comment: comment.value.trim() })
    uni.showToast({ title: '评价已保存' })
    filter.value = 0
    await history()
  } catch (_) {} finally { busy.value = false }
}
async function cancel() {
  if (!principal.value || !current.value?.can_edit || current.value.comment) return
  const result = await uni.showModal({ title: '取消听课', content: '确认取消本次听课安排？' })
  if (!result.confirm) return
  busy.value = true
  try { await cancelObservation(current.value.id); await history() }
  catch (_) {} finally { busy.value = false }
}
onLoad(async query => {
  if (!['admin', 'teacher', 'subject_teacher'].includes(auth.role)) return uni.reLaunch({ url: '/pages/login/index' })
  if (!principal.value || !query.entry) return history()
  busy.value = true
  try {
    const [entry] = await listTimetable({ entry_id: Number(query.entry) })
    if (!entry || entry.id !== Number(query.entry)) {
      uni.showToast({ title: '课程已变更，请刷新课表', icon: 'none' })
      return history()
    }
    course.value = entry
    schoolDay.setUTCDate(schoolDay.getUTCDate() + (entry.weekday - schoolDay.getUTCDay() + 7) % 7)
    date.value = schoolDay.toISOString().slice(0, 10)
  } catch (_) {} finally { busy.value = false }
})
</script>

<style scoped>
.page { padding:28rpx; color:var(--mp-ink); font-size:28rpx; }
.summary, .record, .form { display:flex; flex-direction:column; gap:18rpx; padding:26rpx; margin-bottom:22rpx; background:white; border:1rpx solid var(--mp-line); border-radius:12rpx; }
.summary { border-left:6rpx solid var(--mp-primary); }
.title { font-size:31rpx; font-weight:600; }
.meta { font-size:25rpx; color:var(--mp-muted); }
.filters { display:flex; gap:12rpx; margin-bottom:24rpx; }
.notes, .picker { box-sizing:border-box; width:100%; padding:18rpx; border:1rpx solid #c6d0de; border-radius:8rpx; }
.notes { height:310rpx; }
.comment { white-space:pre-wrap; word-break:break-all; line-height:1.65; }
button { width:100%; font-size:28rpx; color:var(--mp-primary); background:white; }
button.primary { color:white; background:var(--mp-primary); }
button[disabled] { opacity:.6; }
.danger { color:#a33e39; }
</style>
