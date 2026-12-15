import http from './index'

export const getAdminStats = () => http.get('/admin/stats')
export const getMonthlySchedule = month => http.get(`/admin/monthly-sms/${month}`)
export const saveMonthlySchedule = (month, start_date) => http.put(`/admin/monthly-sms/${month}`, { start_date })
export const listFamilyAccessLogs = (params) => http.get('/admin/family-access-logs', { params })

export const listInviteCodes = (role = '') =>
  http.get('/admin/invite-codes', { params: { role } })
export const createInviteCode = (data) => http.post('/admin/invite-codes', data)
export const disableInviteCode = (id) => http.post(`/admin/invite-codes/${id}/disable`)

export const deleteUser = (id) => http.delete(`/admin/users/${id}`)
export const listGuardianLinks = () => http.get('/admin/guardian-links')
export const createGuardianLink = (data) => http.post('/admin/guardian-links', data)
export const deleteGuardianLink = (id) => http.delete(`/admin/guardian-links/${id}`)
export const listConsultantLinks = () => http.get('/admin/consultant-links')
export const createConsultantLink = (data) => http.post('/admin/consultant-links', data)
export const deleteConsultantLink = (id) => http.delete(`/admin/consultant-links/${id}`)
export const listClassTeacherLinks = () => http.get('/admin/class-teacher-links')
export const createClassTeacherLink = (data) => http.post('/admin/class-teacher-links', data)
export const adjustClassTeacherLink = (id, data) => http.put(`/admin/class-teacher-links/${id}`, data)
export const deleteClassTeacherLink = (id) => http.delete(`/admin/class-teacher-links/${id}`)
