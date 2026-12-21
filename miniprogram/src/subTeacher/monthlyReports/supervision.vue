<template>
  <view class="page">
    <WorkspaceLink />
    <text class="title">德育月度评定填写情况</text>
    <view v-if="error">
      <text>班级和评定月份加载失败</text>
      <button size="mini" @click="load">重新加载</button>
    </view>
    <MonthlyWritingStatus v-else-if="period" scope="supervision" :classes="period.classes" :initial-month="period.report_month" />
    <text v-else>加载中…</text>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { useAuthStore } from '../../stores/auth'
import { getManagedPeriod } from '../../api/monthlyReports'
import WorkspaceLink from '../../components/WorkspaceLink.vue'
import MonthlyWritingStatus from '../../components/MonthlyWritingStatus.vue'

const auth = useAuthStore()
const period = ref(null)
const error = ref(false)

async function load() {
  if (!auth.isLoggedIn) return uni.reLaunch({ url: '/pages/login/index' })
  if (auth.role !== 'deyu_director') return uni.reLaunch({ url: '/pages/index/index' })
  error.value = false
  try {
    period.value = await getManagedPeriod()
  } catch {
    error.value = true
  }
}
onLoad(load)
</script>

<style scoped>
.page { padding: 28rpx; display: flex; flex-direction: column; gap: 24rpx; }
.title { font-size: 34rpx; font-weight: 600; }
</style>
