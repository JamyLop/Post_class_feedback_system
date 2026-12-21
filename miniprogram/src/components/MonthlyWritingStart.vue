<template>
  <view v-if="period" class="period">
    <text class="heading">{{ period.report_month }} · {{ period.scope }}月度评定</text>
    <text>{{ period.batches.length }} 批已启动 · {{ pending.length }} 个班待启动</text>
    <text>一次勾选的班级合并统计，连续 7 天每天 17:00 通知进度，第 8 天 10:00 通报李校长。</text>
    <button v-if="!visible && pending.length" class="primary" size="mini" @click="visible = true">选择班级启动</button>
    <view v-if="visible" class="selection">
      <view class="filters">
        <picker :range="gradeOptions" :value="gradeOptions.indexOf(grade) > 0 ? gradeOptions.indexOf(grade) : 0" @change="changeGrade">
          <view class="field">{{ grade || '全部年级' }} ▾</view>
        </picker>
        <input class="field" v-model="keyword" placeholder="搜索班级或学年" />
      </view>
      <view class="bar">
        <text @click="selectMatches">全选筛选结果（{{ matches.length }}）</text>
        <text @click="selected = []">清空已选</text>
      </view>
      <scroll-view scroll-y class="options">
        <view v-for="c in matches" :key="c.id" class="option" :class="{ chosen: selected.includes(c.id) }" @click="toggle(c.id)">
          <text class="check">{{ selected.includes(c.id) ? '✓' : '' }}</text>
          <view><text>{{ c.name }}</text><text class="meta">{{ c.grade }} · {{ c.school_year }}</text></view>
        </view>
        <text v-if="!matches.length">没有符合条件的待启动班级</text>
      </scroll-view>
      <text>已选 {{ selected.length }} 个班{{ chosenNames ? ' · ' + chosenNames : '' }}</text>
      <view class="bar">
        <button size="mini" :disabled="saving" @click="cancel">取消</button>
        <button size="mini" class="primary" :disabled="!selected.length || saving" :loading="saving" @click="start">启动所选班级</button>
      </view>
    </view>
    <view v-for="batch in period.batches" :key="batch.batch_no" class="batch">
      <text class="heading">第{{ batch.batch_no }}批 · {{ batch.class_names.join('、') }}</text>
      <text>{{ batch.first_daily }} 至 {{ batch.last_daily }} 每天 17:00 通知进度</text>
      <text>{{ batch.summary_date }} 10:00 通报李校长</text>
    </view>
  </view>
  <button v-else-if="failed" size="mini" @click="load">重新加载月度评定</button>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { getManagedPeriod, startWritingPeriod } from '../api/monthlyReports'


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
const gradeOptions = computed(() => ['全部年级', ...grades.value])
function changeGrade(e) { grade.value = Number(e.detail.value) ? gradeOptions.value[e.detail.value] : '' }
function cancel() { visible.value = false; reset() }
function toggle(id) {
  if (saving.value) return
  selected.value = selected.value.includes(id) ? selected.value.filter(v => v !== id) : [...selected.value, id]
}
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
  const answer = await uni.showModal({ title: '确认启动班级', confirmText: '确认启动', content })
  if (!answer.confirm) return
  saving.value = true
  try {
    period.value = await startWritingPeriod(current, ids)
    uni.showToast({ title: '已开放填写', icon: 'success' })
  } catch { await load() } finally { saving.value = false; visible.value = false; reset() }
}
onMounted(load)
</script>

<style scoped>
.period, .selection, .batch { display: flex; flex-direction: column; gap: 14rpx; }
.period { padding: 26rpx; background: white; border: 1rpx solid var(--mp-line); border-radius: 16rpx; color: var(--mp-body); font-size: 26rpx; line-height: 1.5; overflow-wrap: anywhere; }
.heading { font-size: 30rpx; font-weight: 600; color: var(--mp-ink); }
.batch, .selection { border-top: 1rpx solid var(--mp-line); padding-top: 20rpx; }
.filters, .bar, .option { display: flex; align-items: center; gap: 14rpx; }
.bar { justify-content: space-between; color: var(--mp-primary); flex-wrap: wrap; }
.field { height: 70rpx; line-height: 70rpx; border: 1rpx solid var(--mp-line); border-radius: 10rpx; padding: 0 14rpx; }
input.field { min-width: 0; flex: 1; }
.options { max-height: 420rpx; }
.option { padding: 14rpx; border-bottom: 1rpx solid var(--mp-line); }
.meta { display: block; color: var(--mp-muted); font-size: 24rpx; }
.check { flex-shrink: 0; width: 36rpx; height: 36rpx; line-height: 36rpx; text-align: center; border: 2rpx solid var(--mp-line); border-radius: 6rpx; }
.period button { margin: 0; }
.period .primary, .chosen .check { background: var(--mp-primary); color: white; }
.period .primary[disabled] { opacity: .5; }
</style>
