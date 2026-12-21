import http from './index'

export const createMonthlyReport = (data) => http.post('/monthly-reports', data)
export const listMonthlyReports = (params = {}) => http.get('/monthly-reports', { params })
export const listMonthlyWritingStatus = (params) => http.get('/monthly-reports/writing-status', { params })
export const getMonthlyReport = (id) => http.get(`/monthly-reports/${id}`)
export const updateMonthlyReport = (id, data) => http.put(`/monthly-reports/${id}`, data)
export const publishMonthlyReport = (id) => http.post(`/monthly-reports/${id}/publish`)
export const deleteMonthlyReport = (id) => http.delete(`/monthly-reports/${id}`)
export const saveMonthlyEvaluation = (id, data) => http.put(`/monthly-reports/${id}/evaluation`, data)

export const changeMonthlyReportMonth = (id, data) => http.put(`/monthly-reports/${id}/month`, data)

export const getWritingPeriod = () => http.get('/monthly-reports/writing-period')
export const getManagedPeriod = () => http.get('/monthly-reports/writing-period?manage=true')
export const startWritingPeriod = ({ report_month, scope }, class_ids) =>
  http.post('/monthly-reports/writing-period/start', { report_month, scope, class_ids })

export const getCreationPeriod = getWritingPeriod

export function classPeriodHint(period, classId) {
  const info = period?.classes?.[classId]
  if (!info) return '各班分别启动，选择班级可查看开放情况。'
  return info.opened.length ? `${info.name}已开放 · ${info.opened.join('、')}` : '本班尚未启动，请等待对应主管开放填写。'
}

export function creationBlock(period, classId, role = '') {
  if (!period || !classId) return '请选择班级'
  const cls = period.classes?.[classId]
  if (!cls) return '只能为本人任教的班级填写评定'
  const head = role === 'head_teacher' || (!role && cls.head)
  const scope = head ? '德育' : cls.subject_scope
  if (!scope) return '班级未设置学段，请联系管理员'
  return cls.opened.includes(scope) ? '' : `${scope}主管尚未为本班启动本期评定`
}
