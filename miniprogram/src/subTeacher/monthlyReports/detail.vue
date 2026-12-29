<template>
  <view class="page">
    <WorkspaceLink />
    <view class="head">
      <text class="h1">月度评定详情</text>
      <text class="p">{{ report?.student_name || '' }} · {{ report?.month_label || '' }}</text>
    </view>

    <view v-if="loading" class="loading-bar">
      <text class="loading-text">加载中...</text>
    </view>
    <template v-else-if="report">
      <DormReference v-if="['teacher','admin'].includes(auth.role)" :student="report.student_id" :month="report.month_label" />
      <!-- 状态信息 -->
      <view v-if="!isDeyu" class="card">
        <view class="status-row">
          <view class="status-tag" :class="`is-${report.status}`">
            <text class="status-text">{{ statusLabel(report.status) }}</text>
          </view>
          <text class="gen-time" v-if="report.updated_at">更新于 {{ formatTime(report.updated_at) }}</text>
        </view>
        <text v-if="report.error_message" class="error-msg">{{ report.error_message }}</text>
      </view>

      <!-- 德育由本班班主任填写 -->
      <view class="card">
        <view class="card-header-row">
          <text class="card-title">德育月度评定（班主任填写）</text>
          <text v-if="isEditing" class="edit-hint">编辑模式</text>
        </view>
        <view v-if="isEditing" class="edit-area">
      <MonthlyReviewForm v-model="editContent" :disabled="saving" />
        </view>
        <view v-else class="content-area">
          <text class="content-text">{{ report.final_content || (canManage ? '请点击编辑填写评定内容' : '暂无德育评定') }}</text>
        </view>
      </view>

      <!-- 对应任课老师填写学科评定 -->
      <view v-if="!isDeyu" class="card">
        <text class="card-title">学科评价</text>
        <MonthlyReportEvaluations :report="report" @saved="(updated) => { report = updated }" />
      </view>

      <!-- 操作按钮 -->
      <view v-if="report.can_publish" class="action-bar">
        <template v-if="['generated', 'published', 'generating', 'failed'].includes(report.status)">
          <button v-if="canManage && !isEditing" class="btn-outline" @click="startEdit">编辑</button>
          <template v-if="isEditing && canManage">
            <button class="btn-outline" @click="cancelEdit">取消</button>
            <button class="btn-primary" @click="saveEdit" :loading="saving" :disabled="saving">保存</button>
          </template>
          <button v-if="report.can_publish && report.status === 'generated' && !isEditing" class="btn-primary" @click="handlePublish" :loading="publishing" :disabled="publishing">发布</button>
        </template>
      </view>
    </template>
  </view>
</template>

<script setup>
import DormReference from '../DormReference.vue'
import MonthlyReviewForm from '../../components/MonthlyReviewForm.vue'
import { completeReview, reviewError } from '../../utils/monthlyReview'
import WorkspaceLink from '../../components/WorkspaceLink.vue'
import MonthlyReportEvaluations from '../../components/MonthlyReportEvaluations.vue'
import { ref, computed, onMounted } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { useAuthStore } from '../../stores/auth'
import { getMonthlyReport, updateMonthlyReport, publishMonthlyReport } from '../../api/monthlyReports'

const auth = useAuthStore()
const isDeyu = computed(() => auth.role === 'deyu_director')
const report = ref(null)
const readOnly = ref(false)
const loading = ref(false)
const isEditing = ref(false)
const editContent = ref('')
const saving = ref(false)
const publishing = ref(false)
// 服务端根据本班班主任身份控制德育填写权限。
const canManage = computed(() => report.value?.can_manage)

function statusLabel(s) {
  return { generating: '待填写', generated: '待发布', published: '已发布', failed: '待补充' }[s] || s
}

function formatTime(t) {
  if (!t) return ''
  return t.replace('T', ' ').slice(0, 16)
}

onLoad((options) => {
  readOnly.value = isDeyu.value || options.readonly === '1'
  if (!auth.isLoggedIn) { uni.reLaunch({ url: '/pages/login/index' }); return }
  if (!['teacher', 'admin', 'subject_teacher', 'deyu_director'].includes(auth.role)) {
    uni.showToast({ title: '当前角色无权限', icon: 'none' })
    uni.reLaunch({ url: '/pages/index/index' })
    return
  }
  // 兼容旧入口，管理员统一从科目列表逐层查阅；教师仍使用原填写页。
  if (auth.role === 'admin') {
    uni.redirectTo({ url: `/subTeacher/monthlyReports/subjects?id=${Number(options.id)}${readOnly.value ? '&readonly=1' : ''}` })
    return
  }
  loadReport(Number(options.id))
})

async function loadReport(id) {
  loading.value = true
  try {
    report.value = await getMonthlyReport(id)
    if (readOnly.value) Object.assign(report.value, { can_manage: false, can_publish: false, can_evaluate: false })
  } catch (e) {
    uni.showToast({ title: '加载失败', icon: 'none' })
  } finally {
    loading.value = false
  }
}

function startEdit() {
  editContent.value = report.value.final_content || ''
  isEditing.value = true
}

function cancelEdit() {
  isEditing.value = false
  editContent.value = ''
}

async function saveEdit() {
  if (!completeReview(editContent.value)) {
    uni.showToast({ title: reviewError(editContent.value), icon: 'none' })
    return
  }
  saving.value = true
  try {
    report.value = await updateMonthlyReport(report.value.id, { final_content: editContent.value.trim() })
    isEditing.value = false
    uni.showToast({ title: '保存成功', icon: 'success' })
  } catch (e) {
    // 错误已处理
  } finally {
    saving.value = false
  }
}

async function handlePublish() {
  uni.showModal({
    title: '确认发布',
    content: '发布后学生和家长可查看此评定，确认发布？',
    success: async (res) => {
      if (!res.confirm) return
      publishing.value = true
      try {
        report.value = await publishMonthlyReport(report.value.id)
        uni.showToast({ title: '发布成功', icon: 'success' })
      } catch (e) {
        // 错误已处理
      } finally {
        publishing.value = false
      }
    }
  })
}
</script>

<style scoped>
.page { padding: 28rpx; display: flex; flex-direction: column; gap: 20rpx; }
.h1 { font-size: 34rpx; font-weight: 700; color: var(--mp-ink); display: block; }
.p { font-size: 24rpx; color: var(--mp-muted); display: block; margin-top: 6rpx; }

.loading-bar { text-align: center; padding: 48rpx; }
.loading-text { color: var(--mp-muted); font-size: 26rpx; }

.card {
  background: #fff; border-radius: 10rpx; padding: 24rpx;
  border: 1rpx solid var(--mp-line);
}
.card-header-row { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14rpx; }
.card-title { font-size: 26rpx; font-weight: 600; color: var(--mp-ink); }
.edit-hint { font-size: 24rpx; color: #865C1E; }

.status-row { display: flex; align-items: center; gap: 12rpx; }
.status-tag {
  padding: 6rpx 16rpx; border-radius: 14rpx;
  font-size: 24rpx; font-weight: 500;
}
.status-tag.is-generated { background: #EAF3EE; color: #286349; }
.status-tag.is-published { background: var(--mp-soft); color: var(--mp-primary); }
.status-tag.is-generating { background: #FBF1DF; color: #865C1E; }
.status-tag.is-failed { background: #FAECE9; color: #A33E39; }
.status-text { white-space: nowrap; }
.gen-time { font-size: 24rpx; color: var(--mp-muted); }

.error-msg {
  font-size: 24rpx; color: #A33E39; background: #FEF2F2;
  border: 2rpx solid #FECACA; border-radius: 12rpx;
  padding: 16rpx; margin-top: 12rpx; display: block;
}

.content-area { min-height: 200rpx; }
.content-text { font-size: 26rpx; color: var(--mp-body); line-height: 1.8; white-space: pre-wrap; }

.edit-area { display: flex; flex-direction: column; gap: 8rpx; }
.textarea {
  width: 100%; min-height: 400rpx;
  border: 1rpx solid #C6D0DE; border-radius: 8rpx;
  padding: 18rpx; font-size: 26rpx; line-height: 1.8;
  background: #F7F8FA;
}
.char-count { font-size: 24rpx; color: var(--mp-muted); text-align: right; }

.action-bar { display: flex; gap: 16rpx; }
.btn-primary {
  flex: 1; background: var(--mp-primary); color: #fff; border-radius: 8rpx;
  padding: 18rpx 0; font-size: 28rpx; font-weight: 600; border: none;
}
.btn-primary::after { border: none; }
.btn-outline {
  flex: 1; background: #fff; color: var(--mp-primary); border: 1rpx solid #C6D0DE;
  border-radius: 8rpx; padding: 18rpx 0; font-size: 28rpx;
}
.btn-outline::after { border: none; }
</style>
