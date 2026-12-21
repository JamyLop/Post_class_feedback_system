import http from './index'

export const listTimetable = (params = {}) => http.get('/timetables', { params })
export const timetableOptions = () => http.get('/timetables/options')
export const listObservations = () => http.get('/lesson-observations')
export const planObservation = (data) => http.post('/lesson-observations', data)
export const evaluateLesson = (id, data) => http.put(`/lesson-observations/${id}`, data)
export const cancelObservation = (id) => http.delete(`/lesson-observations/${id}`)
export const myTimetable = () => http.get('/timetables/mine')
export const createTimetableEntry = (data) => http.post('/timetables', data)
export const updateTimetableEntry = (id, data) => http.put(`/timetables/${id}`, data)
export const deleteTimetableEntry = (id) => http.delete(`/timetables/${id}`)
