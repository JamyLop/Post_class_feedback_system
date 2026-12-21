import { http } from '../../utils/request'

// 班级列表
export const listClasses = () => http.get('/classes', { limit: 500 })
export const previewTransfers = (data) => http.post('/class-transfers/preview', data, { timeout: 60000 })
export const commitTransfers = (data) => http.post('/class-transfers', data, { timeout: 60000 })
export const listTransfers = (params = {}) => http.get('/class-transfers', params)

// 获取单个班级
export const getClass = (id) => http.get(`/classes/${id}`)

// 创建班级
export const createClass = (data) => http.post('/classes', data)

// 更新班级
export const updateClass = (id, data) => http.put(`/classes/${id}`, data)

// 删除班级
export const deleteClass = (id) => http.del(`/classes/${id}`)

// 班级学生列表
export const listClassStudents = (classId) => http.get(`/classes/${classId}/students`)

// 班级内新建学生并入班（与网页端 createStudentAndAdd 同接口）
export const createAndEnrollStudent = (classId, data) => http.post(`/classes/${classId}/students/create`, data)
export const createStudentAndAdd = createAndEnrollStudent

// 批量添加已有学生到班级（后端期望 { student_ids: [...] }，可选 enrollment_month 触发ZX临时账号重编）
export const addStudentsToClass = (classId, studentIds, extra = {}) => {
  const ids = Array.isArray(studentIds) ? studentIds : studentIds.student_ids
  const rest = Array.isArray(studentIds) ? {} : studentIds
  return http.post(`/classes/${classId}/students`, { student_ids: ids, ...rest, ...extra })
}

// 排课范围由服务端按角色和学段确定，个人课表保留跨学段任课。
export const timetableOptions = () => http.get('/timetables/options')
export const listObservations = () => http.get('/lesson-observations')
export const planObservation = (data) => http.post('/lesson-observations', data)
export const evaluateLesson = (id, data) => http.put(`/lesson-observations/${id}`, data)
export const cancelObservation = (id) => http.del(`/lesson-observations/${id}`)
export const myTimetable = () => http.get('/timetables/mine')
export const listTimetable = (params = {}) => http.get('/timetables', params)
export const createTimetableEntry = (data) => http.post('/timetables', data)
export const updateTimetableEntry = (id, data) => http.put(`/timetables/${id}`, data)
export const deleteTimetableEntry = (id) => http.del(`/timetables/${id}`)

// 用户查询（班主任新建学生时选择咨询老师 / 搜索已有学生）
export const listUsers = (role = 'student', keyword = '') => http.get('/users', { role, keyword })

// 免班级快捷新建学生（咨询老师用：不入班、ZX临时学号、自动关联自己），与网页端 createQuickStudent 同接口
export const createQuickStudent = (data) => http.post('/users/quick-student', data)
