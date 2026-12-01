import { http, getApiBase } from '../utils/request'

// ---- 班级 ----
export const listClasses = () => http.get('/classes')
export const listClassStudents = (classId) => http.get(`/classes/${classId}/students`)

// ---- 一生一案：查询 ----
export const listStudentCases = (params = {}) => http.get('/student-cases', params)
export const getSubjectPlanReminders = (params = {}) => http.get('/student-cases/subject-plan-reminders', params)
export const listCaseCycles = () => http.get('/student-cases/cycles')
export const createCaseCycle = (data) => http.post('/student-cases/cycles', data)
export const addStudentsToClass = (classId, studentIds, extra = {}) => {
  const ids = Array.isArray(studentIds) ? studentIds : studentIds.student_ids
  const rest = Array.isArray(studentIds) ? {} : studentIds
  return http.post(`/classes/${classId}/students`, { student_ids: ids, ...rest, ...extra })
}
export const getStudentCase = (id) => http.get(`/student-cases/${id}`)
export const getTaskReminders = (params = {}) => http.get('/case-tasks/reminders', params)
export const getFamilyCases = () => http.get('/student-cases/children')
export const getCaseProgress = (params = {}) => http.get('/student-cases/progress', params)
export const getCaseVersions = (caseId) => http.get(`/student-cases/${caseId}/versions`)
export const getWeeklyPoints = (caseId) => http.get(`/student-cases/${caseId}/weekly-points`)
export const getMyChildren = () => http.get('/auth/me/children')
export const getMyCase = () => http.get('/student-cases/my-case')

// ---- 一生一案：写操作（班主任） ----
export const createStudentCase = (data) => http.post('/student-cases', data)
export const updateStudentCase = (caseId, data) => http.patch(`/student-cases/${caseId}`, data)
export const transitionCase = (caseId, data) => http.post(`/student-cases/${caseId}/transition`, data)
export const upsertSubjectPlan = (caseId, subject, data) => http.put(`/student-cases/${caseId}/subject-plans/${encodeURIComponent(subject)}`, data)
export const assignSubjectPlan = (caseId, subject, teacherId) => http.put(`/student-cases/${caseId}/subject-plans/${encodeURIComponent(subject)}/assignment`, { teacher_id: teacherId })
export const createGoal = (caseId, data) => http.post(`/student-cases/${caseId}/goals`, data)
export const createTask = (caseId, data) => http.post(`/student-cases/${caseId}/tasks`, data)
export const updateTask = (caseId, taskId, data) => http.put(`/student-cases/${caseId}/tasks/${taskId}`, data)
export const requestTaskChange = (caseId, taskId, data) => http.post(`/student-cases/${caseId}/tasks/${taskId}/change-request`, data)
export const listTaskChangeRequests = (params = {}) => http.get('/student-cases/tasks/change-requests', params)
export const decideTaskChange = (reviewId, data) => http.post(`/student-cases/reviews/${reviewId}/decide`, data)
export const checkinCaseTask = (taskId, data) => http.post(`/student-cases/tasks/${taskId}/checkins`, data)

// 打卡照片上传：multipart field `file`，仅班主任；后端限制 10MB 内 PNG/JPEG/GIF/WebP
// uni.request 不能发 multipart，此处用 uni.uploadFile 直调，语义与 Web 端 uploadCheckinAttachment 一致
export function uploadCheckinAttachment(checkinId, filePath, opts = {}) {
  const token = uni.getStorageSync('token') || ''
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: `${getApiBase()}/student-cases/task-checkins/${checkinId}/attachments`,
      filePath,
      name: 'file',
      header: token ? { Authorization: `Bearer ${token}` } : {},
      success(res) {
        if (res.statusCode === 401) {
          const currentToken = uni.getStorageSync('token') || ''
          // 旧上传请求可能在重新登录后才返回；仅允许携带当前 token 的请求清理会话。
          if (token && token === currentToken) {
            try {
              uni.removeStorageSync('token')
              uni.removeStorageSync('user')
            } catch (_) {}
            const pages = getCurrentPages()
            const cur = pages[pages.length - 1]?.route || ''
            uni.showToast({ title: '登录已过期', icon: 'none' })
            if (!cur.includes('pages/login/index')) {
              uni.reLaunch({ url: '/pages/login/index' })
            }
          }
          reject({ status: 401, message: '未登录' })
          return
        }
        let payload = null
        try {
          payload = typeof res.data === 'string' ? JSON.parse(res.data) : res.data
        } catch (_) {}
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(payload)
        } else {
          const detail = payload?.detail
          const msg = typeof detail === 'string' ? detail : `上传失败(${res.statusCode})`
          if (opts.showError !== false) uni.showToast({ title: msg.slice(0, 40), icon: 'none' })
          reject({ status: res.statusCode, message: msg, data: payload })
        }
      },
      fail(err) {
        const msg = err.errMsg || '网络异常'
        if (opts.showError !== false) uni.showToast({ title: msg.slice(0, 40), icon: 'none' })
        reject({ status: 0, message: msg })
      },
    })
  })
}
export const createCaseReview = (caseId, data) => http.post(`/student-cases/${caseId}/reviews`, data)

// ---- 德育主任审查 ----
export const deyuReview = (caseId, data) => http.post(`/student-cases/${caseId}/deyu-review`, data)

// ---- 学科建议（任课老师） ----
export const listSubjectSuggestions = (caseId) => http.get(`/student-cases/${caseId}/subject-suggestions`)
export const createSubjectSuggestion = (caseId, data) => http.post(`/student-cases/${caseId}/subject-suggestions`, data)

// ---- 管理员 ----
export const getAdminStats = () => http.get('/admin/stats')
export const listFamilyAccessLogs = (params) => http.get('/admin/family-access-logs', params)
export const listInviteCodes = (params = {}) => http.get('/admin/invite-codes', params)
export const createInviteCode = (data) => http.post('/admin/invite-codes', data)
export const disableInviteCode = (id) => http.post(`/admin/invite-codes/${id}/disable`)
export const listGuardianLinks = () => http.get('/admin/guardian-links')
export const createGuardianLink = (data) => http.post('/admin/guardian-links', data)
export const deleteGuardianLink = (id) => http.del(`/admin/guardian-links/${id}`)
// 与网页端 ConsultantLinks / ClassTeacherLinks 同接口：仅校长可读写
export const listConsultantLinks = () => http.get('/admin/consultant-links')
export const createConsultantLink = (data) => http.post('/admin/consultant-links', data)
export const deleteConsultantLink = (id) => http.del(`/admin/consultant-links/${id}`)
export const listClassTeacherLinks = () => http.get('/admin/class-teacher-links')
export const createClassTeacherLink = (data) => http.post('/admin/class-teacher-links', data)
export const deleteClassTeacherLink = (id) => http.del(`/admin/class-teacher-links/${id}`)
export const adminDeleteUser = (id) => http.del(`/admin/users/${id}`)

// ---- 用户管理（admin+teacher） ----
// 兼容两种调用：listUsers({ role, keyword }) 与 listUsers('student', '关键词')（与网页端一致）
export const listUsers = (roleOrParams = {}, keyword = '') => {
  const params = typeof roleOrParams === 'string'
    ? { role: roleOrParams, keyword }
    : (roleOrParams || {})
  return http.get('/users', params)
}
// 免班级快捷新建学生（咨询老师用），与网页端 createQuickStudent 同接口
export const createQuickStudent = (data) => http.post('/users/quick-student', data)
export const getUser = (id) => http.get(`/users/${id}`)
export const createUser = (data) => http.post('/users', data)
export const updateUser = (id, data) => http.put(`/users/${id}`, data)

export const listConsultantStudents = (params = {}) => http.get('/users/consultant-students', params)
export const linkConsultantStudent = (studentId) => http.post('/users/consultant-students', { student_id: studentId })
export const changeAdminCaseStatus = (id, data) => http.put(`/student-cases/${id}/admin-status`, data)
export const listSupervisors = (stage) => http.get('/users/supervisors', { stage })
export const assignSupervisor = (id, stage) => http.put(`/users/${id}/supervisor`, { stage })
export const listSupervisionClasses = () => http.get('/users/supervision-classes')
