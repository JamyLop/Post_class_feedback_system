<template>
  <view class="page">
    <WorkspaceLink />
    <view class="tabs">
      <view class="tab-bar">
        <text class="tab" :class="{ active: tab==='users' }" @click="tab='users'">用户管理</text>
        <text class="tab" :class="{ active: tab==='invite' }" @click="tab='invite'">邀请码</text>
      </view>

      <view v-if="tab==='users'" class="tab-panel">
        <view class="filters">
          <view class="role-filter">
          <picker :range="roleOptions" :value="roleIndex" range-key="label" @change="onRoleChange">
            <view class="filter-btn">
              <text class="filter-text">{{ currentRoleLabel }}</text>
              <text class="filter-arrow">›</text>
            </view>
          </picker>
          </view>
          <view class="search-field">
            <input v-model="keyword" placeholder="姓名或账号" confirm-type="search" class="search-input" @confirm="searchUsers" />
          </view>
          <button class="btn-primary-sm" @click="searchUsers">搜索</button>
        </view>
        <view v-if="supervisorStage" class="supervisor-form">
          <text class="user-meta">从在用任课老师中选择，保留原任课职责，每位老师可担任一个学段主管。</text>
          <input v-model="candidateKeyword" class="search-input" placeholder="搜索任课老师姓名 / 账号" confirm-type="search" @confirm="loadCandidates" />
          <button size="mini" :disabled="loadingCandidates" @click="loadCandidates">搜索老师</button>
          <picker :range="candidates" range-key="label" :disabled="loadingCandidates || savingSupervisor" @change="candidateIndex = Number($event.detail.value)"><view class="picker">{{ candidates[candidateIndex]?.label || '请选择任课老师' }}</view></picker>
          <button size="mini" :loading="savingSupervisor" :disabled="savingSupervisor || !candidates[candidateIndex]" @click="saveSupervisor">添加{{ supervisorStage }}主管</button>
        </view>
        <view v-if="loadingUsers" class="loading-bar">
          <text class="loading-text">加载中...</text>
        </view>
        <template v-else>
          <view v-if="users.length" class="list">
            <view v-for="(u, idx) in users" :key="u.id" class="user-row" :class="{ 'has-border': idx > 0 }">
              <view class="user-avatar">{{ (u.name || '?').slice(0,1) }}</view>
              <view class="user-info">
                <text class="user-name">{{ u.name }}</text>
                <text class="user-meta">{{ u.username }} · {{ roleLabel(u.role) }}{{ u.supervisor_stage ? ' · ' + u.supervisor_stage + '主管' : '' }}</text>
              </view>
              <view class="user-status" :class="u.status === 'active' ? 'active' : 'disabled'">
                {{ u.status === 'active' ? '正常' : '禁用' }}
              </view>
              <text v-if="supervisorStage" class="danger-link" @click="removeSupervisor(u)">移除主管</text>
              <text v-else class="edit-link" @click="editUser(u)">编辑</text>
            </view>
          </view>
          <view v-else-if="userListError" class="empty-text" @click="loadUsers">用户列表加载失败，点击重试</view>
          <view v-else class="empty-text">{{ appliedKeyword ? '未找到匹配的用户' : '该角色暂无用户' }}</view>
          <view v-if="!userListError && (userPage > 1 || hasNextPage)" class="user-pages">
            <button size="mini" :disabled="userPage === 1" @click="changeUserPage(-1)">上一页</button>
            <text>第 {{ userPage }} 页</text>
            <button size="mini" :disabled="!hasNextPage" @click="changeUserPage(1)">下一页</button>
          </view>
          <button v-if="!supervisorStage" class="btn-outline" @click="showCreateUser = true">+ 新建用户</button>
        </template>
      </view>

      <view v-if="tab==='invite'" class="tab-panel">
        <view v-if="loadingInvite" class="loading-bar">
          <text class="loading-text">加载中...</text>
        </view>
        <template v-else>
          <view v-if="inviteCodes.length" class="list">
            <view v-for="(c, idx) in inviteCodes" :key="c.id" class="invite-row" :class="{ 'has-border': idx > 0 }">
              <view class="invite-info">
                <text class="invite-code">{{ c.code }}</text>
                <text class="invite-meta">{{ roleLabel(c.role) }} · {{ (c.created_at||'').slice(0,10) }}</text>
                <text class="invite-meta">已用 {{ c.used_count ?? 0 }}/{{ c.max_uses ?? 1 }} · {{ formatExpire(c.expires_at) }}</text>
              </view>
              <text v-if="c.status==='active'" class="danger-link" @click="disableCode(c)">停用</text>
              <text v-else class="disabled-text">{{ c.status === 'used' ? '已使用' : '已停用' }}</text>
            </view>
          </view>
          <view v-else class="empty-text">暂无邀请码</view>
          <view class="create-row">
            <picker :range="inviteRoleOptions" :value="inviteRoleIndex" range-key="label" @change="e => newInviteRole = inviteRoleOptions[e.detail.value].value">
              <view class="filter-btn">
                <text class="filter-text">{{ inviteRoleLabel }}</text>
                <text class="filter-arrow">›</text>
              </view>
            </picker>
            <button class="btn-primary-sm" :loading="creatingInvite" :disabled="creatingInvite" @click="createCode">生成</button>
          </view>
          <text v-if="newInviteRole === 'dorm_manager'" class="invite-meta">注册后，请在宿舍管理中为宿管老师分配楼栋。</text>
          <view class="invite-opts">
            <view class="opt-row">
              <text class="opt-label">使用次数</text>
              <view class="stepper">
                <text class="step-btn" @click="decMaxUses">−</text>
                <text class="step-num">{{ newInviteMaxUses }}</text>
                <text class="step-btn" @click="incMaxUses">＋</text>
              </view>
            </view>
            <view class="opt-row">
              <text class="opt-label">有效期至</text>
              <picker mode="date" :value="newInviteExpireDate" @change="onExpireDateChange">
                <view class="filter-btn"><text class="filter-text">{{ newInviteExpireDate || '永久有效' }}</text><text class="filter-arrow">›</text></view>
              </picker>
              <text v-if="newInviteExpireDate" class="clear-link" @click="newInviteExpireDate=''">清除</text>
            </view>
          </view>
        </template>
      </view>
    </view>

    <!-- 原生输入控件聚焦时可能发生 tap 穿透；用户表单只允许通过明确按钮关闭。 -->
    <view v-if="showCreateUser" class="modal-mask">
      <view class="modal">
        <view class="modal-header">
          <text class="modal-title">新建用户</text>
          <text class="modal-close" @click="showCreateUser=false">✕</text>
        </view>
        <view class="form">
          <view class="field">
            <text class="label">用户名{{ newUser.role === 'student' ? '（学号）' : '（手机号）' }}</text>
            <input v-model="newUser.username" class="input" :placeholder="newUser.role === 'student' ? '学生学号' : '11位手机号'" />
          </view>
          <view class="field">
            <text class="label">密码</text>
            <input v-model="newUser.password" class="input" password placeholder="密码" />
          </view>
          <view class="field">
            <text class="label">姓名</text>
            <input v-model="newUser.name" class="input" placeholder="姓名" />
          </view>
          <view class="field">
            <text class="label">角色</text>
            <picker :range="createRoleOptions" range-key="label" @change="e => newUser.role = createRoleOptions[e.detail.value].value">
              <view class="picker">{{ createRoleLabel }}</view>
            </picker>
          </view>
          <EnrollmentResidence v-if="newUser.role === 'student'" v-model="newUser.residence" />
        </view>
        <view class="modal-btns">
          <button class="btn-outline" @click="showCreateUser=false">取消</button>
          <button class="btn-primary" :loading="creatingUser" :disabled="creatingUser" @click="doCreateUser">创建</button>
        </view>
      </view>
    </view>

    <view v-if="editingUser" class="modal-mask">
      <view class="modal">
        <view class="modal-header">
          <text class="modal-title">编辑 {{ editingUser.name }}</text>
          <text class="modal-close" @click="editingUser=null">✕</text>
        </view>
        <view class="form">
          <view class="field">
            <text class="label">姓名</text>
            <input v-model="editForm.name" class="input" placeholder="姓名" />
          </view>
          <view class="field">
            <text class="label">新密码（留空不改）</text>
            <input v-model="editForm.password" class="input" password placeholder="新密码" />
          </view>
          <view class="field">
            <text class="label">状态</text>
            <picker :range="statusOptions" range-key="label" @change="e => editForm.status = statusOptions[e.detail.value].value">
              <view class="picker">{{ editStatusLabel }}</view>
            </picker>
          </view>
        </view>
        <view class="modal-btns">
          <button class="btn-outline" @click="editingUser=null">取消</button>
          <button class="btn-primary" :loading="savingUser" :disabled="savingUser" @click="doSaveUser">保存</button>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup>
import EnrollmentResidence from '../../components/EnrollmentResidence.vue'
import { residenceError, residencePayload } from '../../../../frontend/src/utils/enrollmentResidence.js'
import WorkspaceLink from '../../components/WorkspaceLink.vue'
import { ref, reactive, computed, watch } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { useAuthStore } from '../../stores/auth'
import { listUsers, createUser, updateUser, listInviteCodes, createInviteCode, disableInviteCode } from '../../api/studentCases'
import { listSupervisors, assignSupervisor } from '../../api/studentCases'
import { inviteRoleOptions } from '../../../../frontend/src/utils/inviteRoles.js'

const auth = useAuthStore()
const tab = ref('users')

const loadingUsers = ref(false)
const users = ref([])
const keyword = ref('')
const selectedRole = ref('student')
const roleOptions = [
  { value: 'admin', label: '管理员' },
  { value: 'teacher', label: '班主任' },
  { value: 'dorm_manager', label: '宿管老师' },
  { value: 'deyu_director', label: '德育主任' },
  { value: 'consultant', label: '咨询老师' },
  { value: 'subject_teacher', label: '任课老师' },
  { value: 'junior_supervisor', label: '初中主管' },
  { value: 'senior_supervisor', label: '高中主管' },
  { value: 'student', label: '家长（学号登录）' },
  { value: 'parent', label: '历史家长账号' },
]
const roleIndex = computed(() => roleOptions.findIndex(r => r.value === selectedRole.value))
const currentRoleLabel = computed(() => roleOptions.find(r => r.value === selectedRole.value)?.label || '')
function roleLabel(v) { return roleOptions.find(r => r.value === v)?.label || v }
function onRoleChange(e) {
  selectedRole.value = roleOptions[e.detail.value].value
  keyword.value = ''
  searchUsers()
  if (supervisorStage.value) loadCandidates()
}
const supervisorStage = computed(() => ({ junior_supervisor: '初中', senior_supervisor: '高中' }[selectedRole.value] || ''))
const candidateKeyword = ref(''), candidates = ref([]), candidateIndex = ref(-1)
const loadingCandidates = ref(false), savingSupervisor = ref(false)
let candidateRequest = 0
async function loadCandidates() {
  const id = ++candidateRequest
  loadingCandidates.value = true; candidateIndex.value = -1
  try {
    const rows = await listUsers({ role: 'subject_teacher', keyword: candidateKeyword.value, limit: 500 })
    if (id === candidateRequest) candidates.value = rows.filter(t => t.status === 'active' && t.supervisor_stage !== supervisorStage.value).map(t => ({ ...t, label: `${t.name}（${t.username}）${t.supervisor_stage ? ' · ' + t.supervisor_stage + '主管' : ''}` }))
  } catch (e) { uni.showToast({ title: e.message || '老师加载失败', icon: 'none' }) }
  finally { if (id === candidateRequest) loadingCandidates.value = false }
}
async function saveSupervisor() {
  const teacher = candidates.value[candidateIndex.value]
  if (!teacher || savingSupervisor.value) return
  if (teacher.supervisor_stage) {
    const result = await uni.showModal({ title: '调整主管学段', content: `该老师目前为${teacher.supervisor_stage}主管，确认调整为${supervisorStage.value}主管？` })
    if (!result.confirm) return
  }
  savingSupervisor.value = true
  try { await assignSupervisor(teacher.id, supervisorStage.value); uni.showToast({ title: '主管已添加' }); await loadUsers(); await loadCandidates() }
  catch (e) { uni.showToast({ title: e.message || '添加失败', icon: 'none' }) }
  finally { savingSupervisor.value = false }
}
async function removeSupervisor(teacher) {
  const result = await uni.showModal({ title: '移除主管', content: `移除${teacher.name}的${teacher.supervisor_stage}主管身份？任课职责保留。` })
  if (!result.confirm) return
  try { await assignSupervisor(teacher.id, ''); await loadUsers(); await loadCandidates() }
  catch (e) { uni.showToast({ title: e.message || '移除失败', icon: 'none' }) }
}

const showCreateUser = ref(false)
const creatingUser = ref(false)
const newUser = reactive({ username: '', password: '', name: '', role: 'student', residence: null })
const createRoleOptions = roleOptions.filter(r => !['admin', 'parent', 'junior_supervisor', 'senior_supervisor'].includes(r.value))
const createRoleLabel = computed(() => createRoleOptions.find(r => r.value === newUser.role)?.label || '')

const editingUser = ref(null)
const savingUser = ref(false)
const editForm = reactive({ name: '', password: '', status: 'active' })
const statusOptions = [{ value: 'active', label: '正常' }, { value: 'disabled', label: '禁用' }]
const editStatusLabel = computed(() => statusOptions.find(s => s.value === editForm.status)?.label || '')

const pageSize = 50
const userPage = ref(1)
const hasNextPage = ref(false)
const userListError = ref(false)
const appliedKeyword = ref('')
function searchUsers() {
  appliedKeyword.value = keyword.value.trim()
  userPage.value = 1
  return loadUsers()
}
watch(keyword, value => {
  if (!value.trim() && appliedKeyword.value) searchUsers()
})
function changeUserPage(delta) {
  userPage.value += delta
  return loadUsers()
}

let userListRequest = 0
async function loadUsers() {
  const request = ++userListRequest
  loadingUsers.value = true
  userListError.value = false
  const offset = (userPage.value - 1) * pageSize
  const term = appliedKeyword.value
  try {
    let rows
    if (supervisorStage.value) {
      const supervisors = await listSupervisors(supervisorStage.value)
      rows = supervisors.filter(t => t.name.includes(term) || t.username.includes(term))
        .slice(offset, offset + pageSize + 1)
    } else {
      const params = { role: selectedRole.value, offset, limit: pageSize + 1 }
      if (term) params.keyword = term
      rows = await listUsers(params)
    }
    if (request === userListRequest) {
      users.value = rows.slice(0, pageSize)
      hasNextPage.value = rows.length > pageSize
    }
  } catch (e) {
    if (request === userListRequest) {
      users.value = []
      userListError.value = true
    }
  } finally { if (request === userListRequest) loadingUsers.value = false }
}

async function doCreateUser() {
  if (!newUser.username || !newUser.password || !newUser.name) return uni.showToast({ title: '请填写完整', icon: 'none' })
  // 除学生外，其他角色用户名必须为11位手机号（与后端一致）
  if (newUser.role !== 'student' && !/^1[3-9]\d{9}$/.test((newUser.username || '').trim())) {
    return uni.showToast({ title: '除学生外，用户名必须为11位手机号', icon: 'none' })
  }
  const error = newUser.role === 'student' && residenceError(newUser.residence)
  if (error) return uni.showToast({ title: error, icon: 'none' })
  creatingUser.value = true
  try {
    const { residence, ...payload } = newUser
    if (payload.role === 'student') Object.assign(payload, residencePayload(residence))
    await createUser(payload)
    Object.assign(newUser, { username: '', password: '', name: '', residence: null })
    showCreateUser.value = false
    uni.showToast({ title: '创建成功', icon: 'success' })
    loadUsers()
  } catch (e) { uni.showToast({ title: e.message || '创建失败', icon: 'none' }) } finally { creatingUser.value = false }
}

function editUser(u) {
  editingUser.value = u
  editForm.name = u.name
  editForm.password = ''
  editForm.status = u.status || 'active'
}

async function doSaveUser() {
  savingUser.value = true
  try {
    const data = { name: editForm.name, status: editForm.status }
    if (editForm.password) data.password = editForm.password
    await updateUser(editingUser.value.id, data)
    editingUser.value = null
    uni.showToast({ title: '已保存', icon: 'success' })
    loadUsers()
  } catch (e) { uni.showToast({ title: e.message || '保存失败', icon: 'none' }) } finally { savingUser.value = false }
}

const loadingInvite = ref(false)
const inviteCodes = ref([])
const creatingInvite = ref(false)
const newInviteRole = ref('teacher')
const newInviteMaxUses = ref(1)
const newInviteExpireDate = ref('')
const inviteRoleIndex = computed(() => inviteRoleOptions.findIndex(r => r.value === newInviteRole.value))
const inviteRoleLabel = computed(() => inviteRoleOptions[inviteRoleIndex.value].label)
function incMaxUses() { if (newInviteMaxUses.value < 10000) newInviteMaxUses.value += 1 }
function decMaxUses() { if (newInviteMaxUses.value > 1) newInviteMaxUses.value -= 1 }
function onExpireDateChange(e) { newInviteExpireDate.value = e.detail.value || '' }
function formatExpire(val) {
  if (!val) return '永久有效'
  const expired = new Date(val) < new Date()
  return `${String(val).slice(0, 10)}${expired ? '（已过期）' : ''}`
}

async function loadInvite() {
  loadingInvite.value = true
  try { inviteCodes.value = await listInviteCodes() }
  catch (_) { inviteCodes.value = [] } finally { loadingInvite.value = false }
}

async function createCode() {
  creatingInvite.value = true
  try {
    const payload = { role: newInviteRole.value, max_uses: newInviteMaxUses.value || 1 }
    if (newInviteExpireDate.value) {
      payload.expires_at = new Date(`${newInviteExpireDate.value}T23:59:59`).toISOString()
    }
    await createInviteCode(payload)
    uni.showToast({ title: '已生成', icon: 'success' })
    loadInvite()
  } catch (e) { uni.showToast({ title: e.message || '生成失败', icon: 'none' }) } finally { creatingInvite.value = false }
}

async function disableCode(c) {
  uni.showModal({
    title: '停用邀请码',
    content: `确定停用 ${c.code}？`,
    success: async (res) => {
      if (!res.confirm) return
      try { await disableInviteCode(c.id); loadInvite() } catch (_) {}
    }
  })
}

onShow(() => {
  if (auth.role !== 'admin') { uni.reLaunch({ url: '/pages/index/index' }); return }
  const pages = getCurrentPages()
  const cur = pages[pages.length - 1]
  if (cur?.options?.tab === 'invite') tab.value = 'invite'
  loadUsers()
  loadInvite()
})
</script>

<style scoped>
.supervisor-form { display: flex; flex-direction: column; gap: 20rpx; padding-bottom: 24rpx; }
.page { box-sizing: border-box; width: 100%; padding: 24rpx 32rpx calc(40rpx + env(safe-area-inset-bottom)); display: flex; flex-direction: column; gap: 24rpx; }
.tabs {
  background: #fff; border-radius: 16rpx; overflow: hidden;
  box-shadow: none;
}
.tab-bar { display: flex; border-bottom: 2rpx solid var(--mp-soft); }
.tab {
  flex: 1; text-align: center; padding: 22rpx 0;
  font-size: 26rpx; color: var(--mp-muted);
  border-bottom: 4rpx solid transparent;
}
.tab.active { color: var(--mp-primary); border-bottom-color: var(--mp-primary); font-weight: 600; }
.tab-panel { padding: 24rpx; display: flex; flex-direction: column; gap: 24rpx; }

.user-pages { display: flex; align-items: center; justify-content: space-between; font-size: 24rpx; }
.filters { display: flex; align-items: center; gap: 16rpx; min-width: 0; }
/* 隔离全局 picker 的等分规则，固定角色宽度并让搜索框填满剩余空间。 */
.role-filter { flex: 0 0 220rpx; min-width: 0; }
.filter-btn {
  box-sizing: border-box; height: 88rpx; display: flex; align-items: center; justify-content: space-between; gap: 12rpx;
  background: #F7F8FA; border: 2rpx solid var(--mp-line);
  border-radius: 12rpx; padding: 14rpx 18rpx;
}
.filter-text { font-size: 26rpx; color: var(--mp-ink); }
.filter-arrow { font-size: 24rpx; color: var(--mp-muted); }
.search-field { flex: 1; min-width: 0; height: 88rpx; }
.search-input {
  box-sizing: border-box; width: 100%; height: 88rpx; min-height: 88rpx; border: 2rpx solid var(--mp-line); border-radius: 12rpx;
  padding: 0 18rpx; font-size: 26rpx; background: #fff; color: var(--mp-ink);
}

.loading-bar { text-align: center; padding: 32rpx; }
.loading-text { color: var(--mp-muted); font-size: 26rpx; }
.list { display: flex; flex-direction: column; gap: 0; }

.user-row { display: flex; align-items: center; gap: 14rpx; padding: 14rpx 0; }
.user-row.has-border { border-top: 2rpx solid var(--mp-soft); }
.user-avatar {
  width: 56rpx; height: 56rpx;
  background: var(--mp-primary);
  border-radius: 14rpx; display: flex; align-items: center; justify-content: center;
  color: #fff; font-size: 24rpx; font-weight: 700; flex-shrink: 0;
}
.user-info { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.user-name { font-size: 26rpx; font-weight: 600; color: var(--mp-ink); display: block; }
.user-meta { font-size: 24rpx; color: var(--mp-muted); display: block; margin-top: 2rpx; }
.user-status {
  font-size: 24rpx; padding: 4rpx 12rpx; border-radius: 12rpx;
  flex-shrink: 0;
}
.user-status.active { background: #DCFCE7; color: #286349; }
.user-status.disabled { background: #FEE2E2; color: #A33E39; }
.edit-link { font-size: 24rpx; color: var(--mp-primary); flex-shrink: 0; }

.invite-row { display: flex; align-items: center; gap: 14rpx; padding: 14rpx 0; }
.invite-row.has-border { border-top: 2rpx solid var(--mp-soft); }
.invite-info { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.invite-code { font-size: 28rpx; font-weight: 700; color: var(--mp-ink); font-family: monospace; display: block; }
.invite-meta { font-size: 24rpx; color: var(--mp-muted); display: block; margin-top: 2rpx; }
.danger-link { font-size: 24rpx; color: #A33E39; flex-shrink: 0; }
.disabled-text { font-size: 24rpx; color: var(--mp-muted); flex-shrink: 0; }

.empty-text { text-align: center; color: var(--mp-muted); padding: 48rpx 24rpx; font-size: 24rpx; }
.create-row { display: flex; gap: 12rpx; align-items: center; }
.create-row > picker { flex: 1; min-width: 0; }
.invite-opts { display: flex; flex-direction: column; gap: 12rpx; background: #F7F8FA; border-radius: 12rpx; padding: 16rpx; }
.opt-row { display: flex; align-items: center; gap: 12rpx; }
.opt-label { font-size: 24rpx; color: var(--mp-muted); flex-shrink: 0; }
.opt-row > picker { flex: 1; min-width: 0; }
.stepper { display: flex; align-items: center; gap: 16rpx; }
.step-btn { width: 56rpx; height: 56rpx; display: flex; align-items: center; justify-content: center; background: #fff; border: 2rpx solid var(--mp-line); border-radius: 10rpx; font-size: 32rpx; color: var(--mp-ink); }
.step-num { font-size: 28rpx; font-weight: 700; color: var(--mp-ink); min-width: 60rpx; text-align: center; }
.clear-link { font-size: 24rpx; color: var(--mp-muted); flex-shrink: 0; }
.tab-panel > .btn-outline { box-sizing: border-box; width: 100%; margin: 0; }

.btn-primary-sm {
  box-sizing: border-box; min-height: 88rpx; display: flex; align-items: center; justify-content: center; margin: 0; flex-shrink: 0;
  background: var(--mp-primary);
  color: #fff; border-radius: 12rpx; padding: 12rpx 28rpx;
  font-size: 26rpx; font-weight: 600; border: none;
}
.btn-primary-sm::after { border: none; }
.btn-primary {
  background: var(--mp-primary);
  color: #fff; border-radius: 14rpx; padding: 22rpx 0;
  font-size: 28rpx; font-weight: 600; border: none;
}
.btn-primary::after { border: none; }
.btn-outline {
  background: #fff; color: var(--mp-primary);
  border: 2rpx solid #B8C6D8; border-radius: 14rpx;
  padding: 22rpx 0; font-size: 28rpx;
}
.btn-outline::after { border: none; }

.modal-mask {
  position: fixed; top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(26,22,54,0.45);
  display: flex; align-items: flex-end; z-index: 999;
}
.modal {
  background: #fff; border-radius: 24rpx 24rpx 0 0;
  padding: 28rpx; width: 100%; max-height: 80vh;
  overflow-y: auto; display: flex; flex-direction: column; gap: 14rpx;
}
.modal-header { display: flex; justify-content: space-between; align-items: center; }
.modal-title { font-size: 32rpx; font-weight: 700; color: var(--mp-ink); }
.modal-close { font-size: 28rpx; color: var(--mp-muted); padding: 8rpx; }
.form { display: flex; flex-direction: column; gap: 12rpx; }
.field { display: flex; flex-direction: column; gap: 6rpx; }
.label { font-size: 24rpx; font-weight: 600; color: var(--mp-ink); }
.input {
  border: 2rpx solid var(--mp-line); border-radius: 14rpx;
  padding: 18rpx 20rpx; font-size: 26rpx; background: #fff;
}
.picker {
  border: 2rpx solid var(--mp-line); border-radius: 14rpx;
  padding: 18rpx 20rpx; background: #fff; font-size: 26rpx; color: var(--mp-ink);
}
.modal-btns { display: flex; gap: 14rpx; margin-top: 8rpx; }
.modal-btns button { flex: 1; }
</style>
