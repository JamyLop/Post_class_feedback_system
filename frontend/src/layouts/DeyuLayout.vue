<template>
  <el-container class="app-shell">
    <el-aside width="228px" class="aside">
      <div class="brand">
        <div class="brand-mark">德</div>
        <div class="brand-copy">
          <strong>一生一案</strong>
          <span>德育发展督导</span>
        </div>
      </div>

      <el-scrollbar class="nav-scroll">
        <div class="nav-label">方案督导与审查</div>
        <el-menu :default-active="$route.path" router>
          <el-menu-item index="/deyu/cases">
            <el-icon><Check /></el-icon>
            <span>方案审查</span>
          </el-menu-item>
          <el-menu-item index="/deyu/dormitory">
            <el-icon><OfficeBuilding /></el-icon>
            <span>宿舍管理</span>
          </el-menu-item>
          <el-menu-item index="/deyu/timetable">
            <el-icon><Calendar /></el-icon>
            <span>课表编排</span>
          </el-menu-item>
          <el-menu-item index="/teacher/classes">
            <el-icon><School /></el-icon>
            <span>新建班级·分配班主任</span>
          </el-menu-item>
          <el-menu-item index="/teacher/points-reports">
            <el-icon><TrendCharts /></el-icon>
            <span>积分周月报</span>
          </el-menu-item>
          <el-menu-item index="/deyu/monthly-reports" title="月度评定（查阅）">
            <el-icon><Notebook /></el-icon>
            <span>月度评定（查阅）</span>
          </el-menu-item>
          <el-menu-item index="/deyu/monthly-exam-scores">
            <el-icon><DataAnalysis /></el-icon>
            <span>月考成绩（查阅）</span>
          </el-menu-item>
          <el-menu-item index="/teacher/student-cases">
            <el-icon><Files /></el-icon>
            <span>学生档案（查阅）</span>
          </el-menu-item>
        </el-menu>
      </el-scrollbar>

      <div class="deyu-note">
        <span class="deyu-dot"></span>
        <div class="deyu-text">
          <strong>德育协同评价</strong>
          <small>把关育人质量与成长关怀</small>
        </div>
      </div>
    </el-aside>

    <el-container class="main-container">
      <el-header class="header">
        <div class="header-left">
          <span class="role-title">德育主任督导台</span>
          <span class="context-tag">育人关怀与档案审查</span>
        </div>

        <div class="header-right">
          <div class="user-profile">
            <span class="avatar-badge">德</span>
            <div class="user-meta">
              <strong class="user-name">{{ auth.user?.name || '德育主任' }}</strong>
              <small class="user-role-text">德育主任</small>
            </div>
          </div>
          <div class="divider"></div>
          <el-button link class="logout-btn" @click="onLogout">
            退出
          </el-button>
        </div>
      </el-header>

      <el-main class="workspace">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { OfficeBuilding, Calendar, Check, DataAnalysis, Files, Notebook, School, TrendCharts } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()

function onLogout() {
  auth.logout()
  router.push('/login')
}
</script>

<style scoped>
.app-shell {
  height: 100vh;
  min-width: 0;
  overflow: hidden;
  background: var(--app-bg);
}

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
  color: #ffffff;
  background: #0e9f6e;
  font-weight: var(--font-weight-heading);
  font-size: 14px;
}

.brand-copy {
  display: grid;
  gap: 1px;
}

.brand-copy strong {
  color: #e8ecf3;
  font-size: 13.5px;
  font-weight: 600;
}

.brand-copy span {
  color: #6b778d;
  font-size: 11px;
}

.nav-scroll {
  flex: 1;
  padding: 14px 0 8px;
}

.nav-label {
  padding: 6px 18px 8px;
  color: #5a6782;
  font-size: 11px;
}

:deep(.el-menu) {
  border-right: 0;
  background: transparent;
}

:deep(.el-menu-item) {
  height: 38px;
  margin: 1px 8px;
  padding: 0 12px !important;
  border-radius: 8px;
  color: #8a97ad;
  font-size: 13.5px;
}

:deep(.el-menu-item:hover) {
  color: #d6deeb;
  background: rgba(255, 255, 255, 0.05);
}

:deep(.el-menu-item.is-active) {
  color: #ffffff;
  background: rgba(255, 255, 255, 0.08);
  font-weight: 600;
  position: relative;
}

:deep(.el-menu-item.is-active)::before {
  content: '';
  position: absolute;
  left: 0; top: 8px; bottom: 8px;
  width: 2.5px; border-radius: 999px;
  background: #0e9f6e;
}

:deep(.el-menu-item .el-icon) {
  font-size: 15px;
  margin-right: 9px;
}

.deyu-note {
  padding: 11px 16px;
  border-top: 1px solid var(--side-line);
  font-size: 11px;
  color: #5a6782;
  display: flex;
  align-items: center;
  gap: 8px;
}

.deyu-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #0e9f6e;
}

.deyu-text strong {
  display: block;
  color: #c8d2e3;
  font-size: 11.5px;
  font-weight: 600;
}

.deyu-text small {
  display: block;
  color: #5a6782;
  font-size: 11px;
}

.main-container {
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.header {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  justify-content: space-between;
  align-items: center;
  height: 56px;
  padding: 0 20px 0 22px;
  background: #ffffff;
  border-bottom: 1px solid var(--line);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.role-title {
  font-weight: var(--font-weight-heading);
  font-size: 14px;
  color: var(--ink);
}

.context-tag {
  font-size: 11.5px;
  color: #5b667a;
  background: #f2f3f5;
  border: 1px solid #e6e8eb;
  padding: 2px 7px;
  border-radius: 6px;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.user-profile {
  display: flex;
  align-items: center;
  gap: 9px;
}

.avatar-badge {
  width: 30px;
  height: 30px;
  border-radius: 999px;
  background: #eef2ff;
  color: #0e9f6e;
  border: 1px solid #d1f0e0;
  display: grid;
  place-items: center;
  font-weight: 600;
  font-size: 12.5px;
}

.user-meta {
  display: flex;
  flex-direction: column;
}

.user-name {
  font-size: 12.5px;
  color: var(--ink);
  font-weight: 600;
  line-height: 1.2;
}

.user-role-text {
  font-size: 11px;
  color: var(--ink-muted);
}

.divider {
  width: 1px;
  height: 16px;
  background: var(--line);
}

.logout-btn {
  color: #6b778d;
  font-size: 13px;
}

.workspace {
  flex: 1;
  min-width: 0;
  padding: 0;
  overflow-x: hidden;
  overflow-y: auto;
  background: var(--app-bg);
}

@media (max-width: 900px) {
  .aside {
    width: 64px !important;
  }
  .brand-copy, .nav-label, .deyu-note, .user-meta {
    display: none;
  }
  .brand {
    justify-content: center;
    padding: 0;
  }
  :deep(.el-menu-item) {
    justify-content: center;
    padding: 0 !important;
    margin: 2px 4px;
  }
  :deep(.el-menu-item span) {
    display: none;
  }
  :deep(.el-menu-item .el-icon) {
    margin-right: 0;
  }
  .header {
    padding: 0 16px;
  }
}
</style>
