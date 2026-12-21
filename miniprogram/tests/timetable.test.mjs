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

test('主管排课按所选班级筛选老师，切回个人课表和撤权后只读', async () => {
  const auth = reactive({ role: 'subject_teacher', isLoggedIn: true, user: {}, refreshMe() { this.user.supervisor_stage = stage } })
  let stage = '初中'
  const ctx = mount('index', 'form, rows, teacherOptions, isScheduler, onClassChange, onTeacherChange, togglePersonal', {
    useAuthStore: () => auth,
    listPeriodTimes: async () => [],
    timetableOptions: async () => ({
      classes: [{ id: 1, teacher_ids: [2] }, { id: 2, teacher_ids: [3] }],
      teachers: [{ id: 2, name: '老师甲' }, { id: 3, name: '老师乙' }],
    }),
    listTimetable: async () => [{ id: 6 }],
    myTimetable: async () => [{ id: 9 }],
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
  view.togglePersonal()
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(view.rows.value[0].id, 9)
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
