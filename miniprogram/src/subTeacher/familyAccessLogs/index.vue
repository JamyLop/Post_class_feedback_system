<template>
  <view class="page">
    <WorkspaceLink />
    <view class="search">
      <input v-model="keyword" class="search-input" maxlength="64" placeholder="家长或学生姓名"
        confirm-type="search" @confirm="search" />
      <button class="search-button" @click="search">查询</button>
    </view>
    <view class="filters">
      <button v-for="opt in options" :key="opt.label" size="mini" :class="{ selected: opt.value === event }"
        @click="selectEvent(opt.value)">{{ opt.label }}</button>
    </view>
    <view class="dates">
      <picker mode="date" :value="startDate" :end="endDate || '2100-12-31'" @change="setDate('start', $event.detail.value)">
        <view class="date-field">{{ startDate || '开始日期' }}</view>
      </picker>
      <text>至</text>
      <picker mode="date" :value="endDate || startDate" :start="startDate || '1970-01-01'" @change="setDate('end', $event.detail.value)">
        <view class="date-field">{{ endDate || '结束日期' }}</view>
      </picker>
      <button v-if="startDate || endDate" size="mini" @click="clearDates">清除日期</button>
    </view>
    <LoadState :loading="loading" :error="error" @retry="load" />
    <template v-if="!loading && !error">
      <view v-if="rows.length" class="list">
        <view v-for="row in rows" :key="row.id" class="entry">
          <text class="name">{{ row.actor_name }} · {{ row.event === 'login' ? '登录' : '查阅' }}</text>
          <text>{{ row.content }}</text>
          <text class="meta">{{ row.actor_role === 'student' ? '学生学号' : '家长账号' }} #{{ row.actor_id }}</text>
          <text v-if="row.student_name" class="meta">关联学生：{{ row.student_name }}</text>
          <text class="meta">{{ formatTime(row.created_at) }} 北京时间</text>
        </view>
      </view>
      <text v-else class="empty">{{ appliedKeyword || event || startDate || endDate ? '未找到符合条件的记录' : '暂无家长登录或查阅记录' }}</text>
      <view v-if="total > size" class="pager">
        <button size="mini" :disabled="page <= 1" @click="move(-1)">上一页</button>
        <text>{{ page }} / {{ Math.ceil(total / size) }}</text>
        <button size="mini" :disabled="page * size >= total" @click="move(1)">下一页</button>
      </view>
    </template>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import WorkspaceLink from '../../components/WorkspaceLink.vue'
import LoadState from '../../components/LoadState.vue'
import { useAuthStore } from '../../stores/auth'
import { listFamilyAccessLogs } from '../../api/studentCases'

const auth = useAuthStore()
const options = [{ label: '全部行为', value: '' }, { label: '登录', value: 'login' }, { label: '查阅', value: 'view' }]
const keyword = ref('')
const appliedKeyword = ref('')
const event = ref('')
const startDate = ref('')
const endDate = ref('')
const rows = ref([])
const loading = ref(true)
const error = ref('')
const page = ref(1)
const total = ref(0)
const size = 20
let latest = 0

function formatTime(value) {
  return new Date(Date.parse(value) + 8 * 3600000).toISOString().slice(0, 19).replace('T', ' ')
}
async function load() {
  const request = ++latest
  loading.value = true
  error.value = ''
  try {
    const params = { keyword: appliedKeyword.value, offset: (page.value - 1) * size, limit: size }
    if (event.value) params.event = event.value
    if (startDate.value) params.start_date = startDate.value
    if (endDate.value) params.end_date = endDate.value
    const data = await listFamilyAccessLogs(params)
    if (request !== latest) return
    rows.value = data.items
    total.value = data.total
  } catch {
    if (request === latest) error.value = '家长登录日志读取失败'
  } finally {
    if (request === latest) loading.value = false
  }
}
function selectEvent(value) {
  event.value = value
  search()
}
function setDate(bound, value) {
  if (bound === 'start') startDate.value = value
  else endDate.value = value
  search()
}
function clearDates() {
  startDate.value = ''
  endDate.value = ''
  search()
}
function search() {
  appliedKeyword.value = keyword.value.trim()
  page.value = 1
  load()
}
function move(step) {
  page.value += step
  uni.pageScrollTo({ scrollTop: 0, duration: 0 })
  load()
}
onShow(() => {
  if (!auth.isLoggedIn) return uni.reLaunch({ url: '/pages/login/index' })
  if (auth.role !== 'admin') return uni.reLaunch({ url: '/pages/index/index' })
  load()
})
</script>

<style scoped>
.page { padding: 24rpx; display: flex; flex-direction: column; gap: 20rpx; }
.search, .filters, .pager { display: flex; align-items: center; gap: 12rpx; }
.dates { display: flex; flex-wrap: wrap; align-items: center; gap: 12rpx; font-size: 25rpx; }
.date-field { padding: 14rpx 20rpx; background: var(--mp-surface); border: 1rpx solid var(--mp-line); border-radius: 8rpx; }
.search-input, .search-button { box-sizing: border-box; height: 88rpx; min-height: 44px; border-radius: 10rpx; font-size: 28rpx; }
.search-input { flex: 1; min-width: 0; padding: 0 20rpx; color: var(--mp-ink); background: var(--mp-surface); border: 1rpx solid var(--mp-line); }
.search-button { flex: none; display: flex; align-items: center; justify-content: center; padding: 0 28rpx; font-weight: 600; color: white; background: var(--mp-primary); }
button { margin: 0; }
.selected { background: var(--mp-primary); color: white; }
.list { background: var(--mp-surface); border-radius: 12rpx; }
.entry { padding: 20rpx 24rpx; display: flex; flex-direction: column; gap: 6rpx; font-size: 26rpx; overflow-wrap: anywhere; }
.entry + .entry { border-top: 1rpx solid var(--mp-line); }
.name { font-weight: 600; }
.meta, .empty, .pager { font-size: 24rpx; color: var(--mp-muted); }
.empty, .pager { padding: 24rpx 0; text-align: center; justify-content: center; }
</style>
