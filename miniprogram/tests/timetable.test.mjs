import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { computed, reactive, ref } from 'vue'

function mount(name, bindings, mocks) {
  const source = readFileSync(new URL(`../src/subTeacher/timetable/${name}.vue`, import.meta.url), 'utf8')
  const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/mg, '')
  const ctx = {
    ref, computed, reactive,
    onLoad: fn => { ctx.load = fn },
    onShow: fn => { ctx.show = fn },
    uni: { pageScrollTo() {}, showToast() {} },
    ...mocks,
  }
  vm.runInNewContext(script + '\nglobalThis.page = { ' + bindings + ' }', ctx)
  return ctx
}

test('全校课表先组合筛选再分页，保留同节课程，刷新和重置不影响排课表单', async () => {
  const rows = Array.from({ length: 60 }, (_, id) => ({ id, class_id: 1, class_name: '一班', weekday: 1 }))
  rows.push(
    { id: 60, class_id: 2, class_name: '二班', weekday: 1 },
    { id: 61, class_id: 2, class_name: '二班', weekday: 7, period: 13 },
    { id: 62, class_id: 2, class_name: '二班', weekday: 7, period: 13 },
    { id: 63, class_id: null, class_name: '二班', weekday: 7 },
  )
  const ctx = mount('index', 'form, filterClasses, pickFilterClass, pickFilterDay, resetFilters, pageRows, filteredRows, page, changePage, loadData', {
    useAuthStore: () => ({ role: 'admin', isLoggedIn: true }),
    listPeriodTimes: async () => [],
    timetableOptions: async () => ({ classes: [{ id: 1, name: '一班' }, { id: 2, name: '二班' }], teachers: [] }),
    listTimetable: async () => rows.slice(),
  })
  await ctx.show()
  const view = ctx.page
  const ids = () => Array.from(view.pageRows.value, row => row.id)
  assert.equal(view.pageRows.value.length, 30)
  assert.equal(view.filteredRows.value.length, 64)
  view.pickFilterDay({ detail: { value: '7' } })
  assert.deepEqual(ids(), [61, 62, 63])
  view.pickFilterClass({ detail: { value: '2' } })
  assert.deepEqual(ids(), [61, 62])
  await view.loadData()
  assert.deepEqual(ids(), [61, 62])
  assert.equal(view.form.class_id, null)
  assert.equal(view.form.weekday, 1)
  assert.equal(view.filterClasses.value[3].name, '二班（导入）')
  view.pickFilterClass({ detail: { value: 3 } })
  assert.deepEqual(ids(), [63])
  view.pickFilterDay({ detail: { value: 2 } })
  assert.deepEqual(ids(), [])
  view.resetFilters()
  view.changePage(1)
  view.changePage(1)
  assert.deepEqual(ids(), [60, 61, 62, 63])
  view.pickFilterClass({ detail: { value: 2 } })
  assert.equal(view.page.value, 1)
  assert.deepEqual(ids(), [60, 61, 62])
})

test('主管排课按所选班级筛选老师，切回个人课表和撤权后只读', async () => {
  const auth = reactive({ role: 'subject_teacher', isLoggedIn: true, user: {}, refreshMe() { this.user.supervisor_stage = stage } })
  let stage = '初中'
  const ctx = mount('index', 'form, rows, teacherOptions, isScheduler, onClassChange, onTeacherChange, togglePersonal, filterClasses, pickFilterClass, pageRows', {
    useAuthStore: () => auth,
    listPeriodTimes: async () => [],
    timetableOptions: async () => ({
      classes: [{ id: 1, teacher_ids: [2] }, { id: 2, teacher_ids: [3] }],
      teachers: [{ id: 2, name: '老师甲' }, { id: 3, name: '老师乙' }],
    }),
    listTimetable: async () => [{ id: 6, class_id: 1, class_name: '一班' }],
    myTimetable: async () => [{ id: 9, class_id: null, class_name: '艺考班' }],
  })
  const view = ctx.page
  await ctx.show()
  assert.equal(view.isScheduler.value, true)
  assert.equal(view.rows.value[0].id, 6)
  view.onClassChange({ detail: { value: 1 } })
  view.onTeacherChange({ detail: { value: 1 } })
  assert.equal(view.form.teacher_id, 2)
  view.onClassChange({ detail: { value: 2 } })
  assert.equal(view.form.teacher_id, null)
  assert.equal(view.teacherOptions.value.length, 2)
  assert.equal(view.teacherOptions.value[1].id, 3)
  view.pickFilterClass({ detail: { value: 1 } })
  view.togglePersonal()
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(view.rows.value[0].id, 9)
  assert.deepEqual(Array.from(view.filterClasses.value, item => item.name), ['全部班级', '艺考班'])
  assert.equal(view.pageRows.value[0].id, 9)
  assert.equal(view.isScheduler.value, false)
  stage = ''
  await ctx.show()
  assert.equal(view.isScheduler.value, false)
  assert.equal(view.teacherOptions.value.length, 1)
})

test('校长按课程日期登记听课、提交评价并回看', async () => {
  const now = new Date(Date.now() + 8 * 3600000)
  let record
  const ctx = mount('observations', 'date, plan, comment, rating, save, filtered, filter, edit, pickDate', {
    useAuthStore: () => ({ role: 'admin' }),
    listTimetable: async params => [{ id: params.entry_id, weekday: now.getUTCDay() || 7 }],
    planObservation: async data => (record = { id: 5, ...data, comment: '', can_edit: true }),
    evaluateLesson: async (id, data) => { if (record.id === id) Object.assign(record, data) },
    listObservations: async () => [record],
  })
  await ctx.load({ entry: '23' })
  const view = ctx.page
  view.pickDate({ detail: { value: new Date(+now + 86400000).toISOString().slice(0, 10) } })
  assert.equal(view.date.value, now.toISOString().slice(0, 10))
  await view.plan()
  assert.equal(record.entry_id, 23)
  assert.equal(record.lesson_date, view.date.value)
  view.comment.value = '  课堂反馈及时  '
  view.rating.value = 4
  await view.save()
  view.filter.value = 1
  assert.equal(view.filtered.value.length, 0)
  view.filter.value = 2
  view.edit(view.filtered.value[0])
  assert.equal(view.comment.value, '课堂反馈及时')
  assert.equal(view.rating.value, 4)
})

test('其他校长、学段主管和授课老师只读共享评价', async () => {
  for (const role of ['admin', 'subject_teacher', 'teacher']) {
    const writes = []
    const ctx = mount('observations', 'current, filtered, edit, save, cancel, comment', {
      useAuthStore: () => ({ role }),
      listObservations: async () => [{ id: 3, comment: '评价内容', can_edit: false }],
      evaluateLesson: async () => writes.push('save'),
      cancelObservation: async () => writes.push('cancel'),
    })
    await ctx.load(role === 'admin' ? {} : { entry: '12' })
    const view = ctx.page
    assert.equal(view.filtered.value[0].comment, '评价内容')
    view.edit(view.filtered.value[0])
    assert.equal(view.current.value, null)
    view.comment.value = '尝试修改'
    await view.save()
    await view.cancel()
    assert.deepEqual(writes, [])
  }
})

test('无关角色直接打开评价页不会请求记录', async () => {
  let redirected = false, queried = false
  const ctx = mount('observations', 'records', {
    useAuthStore: () => ({ role: 'deyu_director' }),
    uni: { reLaunch: () => { redirected = true } },
    listObservations: async () => { queried = true; return [] },
  })
  await ctx.load({})
  assert.ok(redirected)
  assert.equal(queried, false)
})

test('自习无需授课教师，编辑可清空教师并保留导入班级', async () => {
  const saves = []
  const ctx = mount('index', 'form, save, startEdit, onTeacherChange, canEdit', {
    useAuthStore: () => ({ role: 'admin', isLoggedIn: true }),
    listTimetable: async () => [],
    createTimetableEntry: async body => saves.push(body),
    updateTimetableEntry: async (id, body) => saves.push(body),
  })
  const view = ctx.page
  Object.assign(view.form, { class_id: 1, subject: '自主练习' })
  await view.save()
  assert.equal(saves[0].teacher_id, null)
  view.startEdit({ id: 3, class_id: 1, teacher_id: 2, weekday: 1, period: 2, subject: '自习' })
  view.onTeacherChange({detail: {value: 0}})
  await view.save()
  assert.equal(saves[1].teacher_id, null)
  view.startEdit({ id: 4, class_id: null, class_name: '艺考班', teacher_id: null, weekday: 2, period: 13, subject: '英语早读' })
  await view.save()
  assert.equal(saves[2].subject, '英语早读')
  assert.ok(!('period' in saves[2]) && !('class_id' in saves[2]))
})
