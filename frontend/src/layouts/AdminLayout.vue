<template>
  <el-container class="app-shell">
    <el-aside width="228px" class="aside">
      <div class="brand">
        <div class="brand-mark">校</div>
        <div class="brand-copy">
          <strong>一生一案</strong>
          <span>校级管理</span>
        </div>
      </div>

      <el-scrollbar class="nav-scroll">
        <div class="nav-label">校级督导</div>
        <el-menu :default-active="$route.path" router>
          <el-menu-item index="/admin/case-supervision">
            <el-icon><Compass /></el-icon>
            <span>督查驾驶舱</span>
          </el-menu-item>
          <el-menu-item index="/admin/dashboard">
            <el-icon><DataBoard /></el-icon>
            <span>系统概览</span>
          </el-menu-item>
          <el-menu-item index="/admin/points-reports">
            <el-icon><TrendCharts /></el-icon>
            <span>积分周月报</span>
          </el-menu-item>
          <el-menu-item index="/admin/monthly-reports">
            <el-icon><Calendar /></el-icon>
            <span>月度评定</span>
          </el-menu-item>
          <el-menu-item index="/admin/monthly-exam-scores">
            <el-icon><TrendCharts /></el-icon>
            <span>月考成绩</span>
          </el-menu-item>
          <el-menu-item index="/admin/dormitory">
            <el-icon><OfficeBuilding /></el-icon>
            <span>宿舍管理</span>
          </el-menu-item>
          <el-menu-item index="/admin/timetable">
            <el-icon><Calendar /></el-icon>
            <span>课表编排与听课</span>
          </el-menu-item>
          <el-menu-item index="/admin/users">
            <el-icon><User /></el-icon>
            <span>用户管理</span>
          </el-menu-item>
          <el-menu-item index="/admin/family-access-logs">
            <el-icon><Document /></el-icon>
            <span>家长登录日志</span>
          </el-menu-item>
          <el-menu-item index="/admin/invite-codes">
            <el-icon><Key /></el-icon>
            <span>邀请码</span>
          </el-menu-item>
          <el-menu-item index="/admin/guardian-links">
            <el-icon><Link /></el-icon>
            <span>咨询老师关联</span>
          </el-menu-item>
          <el-menu-item index="/admin/subject-links">
            <el-icon><Files /></el-icon>
            <span>任课老师关联</span>
          </el-menu-item>
          <el-menu-item index="/admin/period-times">
            <el-icon><Clock /></el-icon>
            <span>节次时间配置</span>
          </el-menu-item>
        </el-menu>
      </el-scrollbar>

    </el-aside>

    <el-container class="main-container">
      <el-header class="header">
        <div class="header-left">
          <span class="role-title">校级工作台</span>
          <span class="context-tag">全局督导</span>
        </div>
        <div class="header-right">
          <div class="user-profile">
            <span class="avatar-badge">校</span>
            <div class="user-meta">
              <strong class="user-name">{{ auth.user?.name || '校长' }}</strong>
              <small class="user-role-text">管理员</small>
            </div>
          </div>
          <div class="divider"></div>
          <el-button link class="logout-btn" @click="onLogout">退出</el-button>
        </div>
      </el-header>

      <el-main class="workspace">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { provide, reactive } from 'vue'
import { OfficeBuilding, Calendar, Compass, DataBoard, Document, Files, Key, Link, TrendCharts, User, Clock } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()

// 列表与档案共用工作台，退出后随布局销毁，搜索姓名不写入网址或浏览器存储。
provide('caseSupervisionState', reactive({
  filterStage: '',
  filterGrade: '',
  filterClassId: null,
  filterStatus: '',
  keyword: '',
  scrollTop: 0,
}))

function onLogout() {
  auth.logout()
  router.push('/login')
}
</script>

<style scoped>
.app-shell { height: 100vh; min-width: 0; overflow: hidden; background: var(--app-bg); }
.aside {
  display: flex;
  flex-direction: column;
  width: 228px !important;
  background: var(--side-bg);
  border-right: 1px solid var(--side-line);
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 56px;
  padding: 0 16px;
  border-bottom: 1px solid var(--side-line);
}
.brand-mark {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 7px;
  color: #fff;
  background: #2f5bff;
  font-weight: var(--font-weight-heading);
  font-size: 14px;
}
.brand-copy { display: grid; gap: 1px; }
.brand-copy strong { color: #e8ecf3; font-size: 13.5px; font-weight: 600; }
.brand-copy span { color: #6b778d; font-size: 11px; }
.nav-scroll { flex: 1; padding: 14px 0 8px; }
.nav-label { padding: 6px 18px 8px; color: #5a6782; font-size: 11px; }
:deep(.el-menu) { border-right: 0; background: transparent; }
:deep(.el-menu-item) {
  height: 38px;
  margin: 1px 8px;
  padding: 0 12px !important;
  border-radius: 8px;
  color: #8a97ad;
  font-size: 13.5px;
}
:deep(.el-menu-item:hover) { color: #d6deeb; background: rgba(255,255,255,0.05); }
:deep(.el-menu-item.is-active) {
  color: #fff;
  background: rgba(255,255,255,0.08);
  font-weight: 600;
  position: relative;
}
:deep(.el-menu-item.is-active)::before {
  content: '';
  position: absolute;
  left: 0; top: 8px; bottom: 8px;
  width: 2.5px; border-radius: 999px;
  background: #5b7cff;
}
:deep(.el-menu-item .el-icon) { font-size: 15px; margin-right: 9px; }
.main-container { min-width: 0; display: flex; flex-direction: column; }
.header {
  position: sticky; top: 0; z-index: 10;
  display: flex; justify-content: space-between; align-items: center;
  height: 56px; padding: 0 20px 0 22px;
  background: #fff; border-bottom: 1px solid var(--line);
}
.header-left { display: flex; align-items: center; gap: 10px; }
.role-title { font-weight: var(--font-weight-heading); font-size: 14px; color: var(--ink); }
.context-tag { font-size: 11.5px; color: #5b667a; background: #f2f3f5; border: 1px solid #e6e8eb; padding: 2px 7px; border-radius: 6px; }
.header-right { display: flex; align-items: center; gap: 12px; }
.user-profile { display: flex; align-items: center; gap: 9px; }
.avatar-badge {
  width: 30px; height: 30px; border-radius: 999px;
  background: #eef2ff; color: #2f5bff; border: 1px solid #dfe6ff;
  display: grid; place-items: center; font-weight: 600; font-size: 12.5px;
}
.user-meta { display: flex; flex-direction: column; }
.user-name { font-size: 12.5px; color: var(--ink); font-weight: 600; line-height: 1.2; }
.user-role-text { font-size: 11px; color: var(--ink-muted); }
.divider { width: 1px; height: 16px; background: var(--line); }
.logout-btn { color: #6b778d; font-size: 13px; }
.workspace { flex: 1; min-width: 0; padding: 0; overflow-x: hidden; overflow-y: auto; background: var(--app-bg); }
@media (max-width: 900px) {
  .aside { width: 60px !important; }
  .brand-copy, .nav-label, .user-meta { display: none; }
  .brand { justify-content: center; padding: 0; }
  :deep(.el-menu-item) { justify-content: center; padding: 0 !important; margin: 1px 6px; }
  :deep(.el-menu-item span) { display: none; }
  :deep(.el-menu-item .el-icon) { margin-right: 0; }
}
</style>
