import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { homeForRole } from './roleHome'

const dormitory = () => import('../dormitory/Workspace.vue')
const routes = [
  { path: '/dormitory', component: () => import('../layouts/TeacherLayout.vue'), meta: { roles: ['dorm_manager'] },
    children: [{ path: '', component: dormitory }] },
  { path: '/console-login', component: () => import('../views/ConsoleLogin.vue') },
  { path: '/login', component: () => import('../views/Login.vue') },
  { path: '/register', component: () => import('../views/Register.vue') },
  {
    path: '/admin',
    component: () => import('../layouts/AdminLayout.vue'),
    meta: { roles: ['admin'] },
    children: [
      { path: 'dormitory', component: dormitory },
      { path: '', redirect: '/admin/case-supervision' },
      { path: 'case-supervision', component: () => import('../views/admin/CaseSupervision.vue') },
      { path: 'cases/:id', component: () => import('../views/teacher/StudentCaseDetail.vue') },
      { path: 'timetable', component: () => import('../views/timetable/Timetable.vue') },
      { path: 'monthly-reports', component: () => import('../views/admin/MonthlyReports.vue') },
      { path: 'monthly-exam-scores', component: () => import('../views/teacher/WeeklyScores.vue') },
      { path: 'dashboard', component: () => import('../views/admin/Dashboard.vue') },
      { path: 'users', component: () => import('../views/admin/Users.vue') },
      { path: 'family-access-logs', component: () => import('../views/admin/FamilyAccessLogs.vue') },
      { path: 'invite-codes', component: () => import('../views/admin/InviteCodes.vue') },
      { path: 'guardian-links', redirect: '/admin/consultant-links' },
      { path: 'consultant-links', component: () => import('../views/admin/ConsultantLinks.vue') },
      { path: 'subject-links', component: () => import('../views/admin/ClassTeacherLinks.vue') },
      { path: 'period-times', component: () => import('../views/admin/PeriodTimes.vue') },
      { path: 'points-reports', component: () => import('../views/teacher/PointsReports.vue') },
    ],
  },
  {
    path: '/deyu',
    component: () => import('../layouts/DeyuLayout.vue'),
    meta: { roles: ['deyu_director'] },
    children: [
      { path: 'dormitory', component: dormitory },
      { path: '', redirect: '/deyu/cases' },
      { path: 'cases', component: () => import('../views/deyu/DeyuCases.vue') },
      { path: 'monthly-reports', component: () => import('../views/deyu/MonthlyReports.vue') },
      { path: 'monthly-exam-scores', component: () => import('../views/teacher/WeeklyScores.vue') },
      { path: 'cases/:id', component: () => import('../views/teacher/StudentCaseDetail.vue') },
      { path: 'timetable', component: () => import('../views/timetable/Timetable.vue') },
    ],
  },
  {
    path: '/parent',
    component: () => import('../layouts/ParentLayout.vue'),
    meta: { roles: ['parent', 'student'] },
    children: [
      { path: 'dormitory', component: dormitory },
      { path: '', redirect: '/parent/children' },
      { path: 'children', component: () => import('../views/parent/ChildrenCases.vue') },
      { path: 'children/:id', component: () => import('../views/teacher/StudentCaseDetail.vue') },
    ],
  },
  {
    path: '/',
    component: () => import('../layouts/TeacherLayout.vue'),
    meta: { roles: ['admin', 'teacher', 'deyu_director'] },
    children: [
      { path: 'teacher/dormitory', component: dormitory },
      { path: '', redirect: '/teacher/student-cases' },
      { path: 'teacher/student-cases', component: () => import('../views/teacher/StudentCases.vue') },
      { path: 'teacher/student-cases/:id', component: () => import('../views/teacher/StudentCaseDetail.vue') },
      { path: 'teacher/classes', component: () => import('../views/teacher/Classes.vue'), meta: { roles: ['admin', 'teacher', 'deyu_director'] } },
      { path: 'teacher/class-transfers', component: () => import('../views/teacher/ClassTransfers.vue'), meta: { roles: ['admin', 'deyu_director'] } },
      { path: 'teacher/classes/:id/students', component: () => import('../views/teacher/ClassStudents.vue'), meta: { roles: ['admin', 'teacher', 'deyu_director'] } },
      { path: 'teacher/weekly-scores', component: () => import('../views/teacher/WeeklyScores.vue'), meta: { roles: ['admin', 'teacher', 'deyu_director'] } },
      { path: 'teacher/monthly-reports', component: () => import('../views/teacher/MonthlyReports.vue'), meta: { roles: ['admin', 'teacher'] } },
      { path: 'teacher/task-reminders', component: () => import('../views/teacher/TaskReminders.vue'), meta: { roles: ['teacher'] } },
      { path: 'teacher/points-reports', component: () => import('../views/teacher/PointsReports.vue'), meta: { roles: ['admin', 'teacher', 'deyu_director'] } },
      { path: 'teacher/timetable', component: () => import('../views/timetable/Timetable.vue'), meta: { roles: ['admin', 'teacher', 'deyu_director'] } },
    ],
  },
  {
    path: '/',
    component: () => import('../layouts/SubjectLayout.vue'),
    meta: { roles: ['subject_teacher'] },
    children: [
      { path: '', redirect: '/subject/cases' },
      { path: 'subject/cases', component: () => import('../views/subject/SubjectCases.vue') },
      { path: 'subject/cases/:id', component: () => import('../views/teacher/StudentCaseDetail.vue') },
      { path: 'subject/weekly-scores', component: () => import('../views/teacher/WeeklyScores.vue') },
      { path: 'subject/monthly-reports', component: () => import('../views/subject/SubjectMonthlyReports.vue') },
      { path: 'subject/timetable', component: () => import('../views/timetable/Timetable.vue') },
      { path: 'subject/supervision', component: () => import('../views/subject/StageSupervision.vue') },
    ],
  },
  {
    path: '/',
    component: () => import('../layouts/ConsultantLayout.vue'),
    meta: { roles: ['consultant'] },
    children: [
      { path: '', redirect: '/consultant/cases' },
      { path: 'consultant/cases', component: () => import('../views/consultant/ConsultantCases.vue') },
      { path: 'consultant/cases/:id', component: () => import('../views/teacher/StudentCaseDetail.vue') },
    ],
  },
  // 兼容旧收藏地址，学号登录统一进入家长端。
  { path: '/student/:pathMatch(.*)*', redirect: '/parent/children' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  // 档案列表与详情的内容高度差异很大，切换页面时必须从顶部开始阅读。
  scrollBehavior(to, from, savedPosition) {
    return savedPosition || { top: 0, left: 0 }
  },
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  const publicPaths = ['/login', '/register', '/console-login']
  if (!publicPaths.includes(to.path) && !auth.isLoggedIn) {
    return '/login'
  }
  const role = auth.role
  if (to.meta.roles) {
    // 有 token 但角色数据陈旧/无效：登出并回登录页，避免守卫死循环白屏
    if (!['admin', 'deyu_director', 'teacher', 'subject_teacher', 'student', 'parent', 'consultant', 'dorm_manager'].includes(role)) {
      auth.logout()
      return '/login'
    }
    if (!to.meta.roles.includes(role)) {
      return homeForRole(role)
    }
  }
  return true
})

export default router
