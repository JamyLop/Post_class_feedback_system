import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { computed, reactive, ref } from 'vue'

function mount(name, bindings, mocks) {
  const source = readFileSync(new URL(`../src/subTeacher/timetable/${name}.vue`, import.meta.url), 'utf8')
  const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1]
    .replace(/^import .*$/mg, '')
    .replace(/\/\/ #ifdef H5[\s\S]*?\/\/ #endif/g, '')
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

function mountWeekPreview(props, mocks = {}) {
  const owner = {}
  const drawn = []
  const canvas = { getContext: () => ({
    measureText: text => ({ width: text.length * 40 }),
    fillRect() {}, scale() {}, fillText: (text, x, y) => drawn.push({ text, x, y }),
  }) }
  return mount('WeekPreview', 'previewWeek, previewing, weekSlots, drawWeekImage', {
    defineProps: () => props,
    getCurrentInstance: () => ({ proxy: owner }),
    onBeforeUnmount: fn => { owner.unmount = fn },
    owner, drawn, canvas,
    uni: {
      createSelectorQuery: () => ({
        in(target) { assert.equal(target, owner); return this },
        select(id) { assert.equal(id, '#week-canvas'); return this },
        fields(opts) { assert.ok(opts.node); return this },
        exec(callback) { callback([{ node: canvas }]) },
      }),
      ...mocks.uni,
    },
    wx: { canvasToTempFilePath: opts => opts.success({ tempFilePath: 'week.png' }), ...mocks.wx },
  })
}

test('选班后只预览一张完整周课表图片，不受星期和分页限制，返回保留列表位置', async () => {
  const rows = Array.from({ length: 31 }, (_, id) => ({ id, class_id: 1, class_name: '一班', weekday: 1, period: 1, subject: '数学' }))
  rows.push(
    { id: 31, class_id: 1, class_name: '一班', weekday: 7, period: 1, subject: '周末课' },
    { id: 32, class_id: null, class_name: '一班', weekday: 7, period: 1, subject: '导入课' },
  )
  const previews = []
  const ctx = mount('index', 'pickFilterClass, pickFilterDay, pageRows, page, changePage, previewData, loadData', {
    useAuthStore: () => ({ role: 'teacher', isLoggedIn: true }),
    listPeriodTimes: async () => [],
    myTimetable: async () => rows.slice(),
  })
  await ctx.show()
  const view = ctx.page
  assert.equal(view.previewData.value, null)
  view.pickFilterClass({ detail: { value: 1 } })
  const component = mountWeekPreview({ get week() { return view.previewData.value } }, {
    uni: { previewImage: data => previews.push(data) },
  })
  view.pickFilterDay({ detail: { value: 1 } })
  view.changePage(1)
  await component.page.previewWeek()
  assert.ok(component.drawn.some(item => item.text === '我的周课表 · 共 32 节'))
  assert.ok(component.drawn.some(item => item.text === '周末课'))
  assert.equal(component.drawn.some(item => item.text === '导入课'), false)
  assert.deepEqual(Array.from(previews[0].urls), ['week.png'])
  assert.equal(previews[0].current, 'week.png')
  assert.equal(view.page.value, 2)
  assert.deepEqual(Array.from(view.pageRows.value, row => row.id), [30])
  view.pickFilterClass({ detail: { value: 2 } })
  assert.equal(view.pageRows.value.length, 0)
  await component.page.previewWeek()
  assert.ok(component.drawn.some(item => item.text === '一班（导入）'))
  assert.ok(component.drawn.some(item => item.text === '导入课'))
  rows.pop()
  await view.loadData()
  assert.equal(view.previewData.value, null)
  assert.equal(previews.length, 2)
})

test('空课表、导图失败、重复点击和生成中切班不会打开空图或旧图', async () => {
  const messages = [], previews = []
  const empty = { entries: [] }
  const week = { entries: [{ id: 1, class_id: 1, class_name: '一班', weekday: 2, subject: '物理', period: 1 }], periodTimes: [] }
  const props = { week: empty }
  const ctx = mountWeekPreview(props, {
    wx: { canvasToTempFilePath: opts => opts.fail(new Error('导图失败')) },
    uni: { showToast: ({ title }) => messages.push(title), previewImage: data => previews.push(data) },
  })
  const view = ctx.page
  await view.previewWeek()
  props.week = week
  await view.previewWeek()
  assert.deepEqual(messages, ['本周暂无课程安排', '课表预览失败，请重试'])
  assert.equal(view.previewing.value, false)
  let calls = 0
  ctx.wx.canvasToTempFilePath = opts => { calls++; opts.success({ tempFilePath: 'week.png' }) }
  const pending = view.previewWeek()
  view.previewWeek()
  props.week = empty
  await pending
  assert.equal(calls, 1)
  props.week = week
  const leaving = view.previewWeek()
  ctx.owner.unmount()
  await leaving
  assert.equal(previews.length, 0)
  assert.equal(view.previewing.value, false)
})

test('周课表按时间排列特殊时段，七天独立分格，同节多科、无教师自习和缺时间的课程都保留', () => {
  const entries = [
    { id: 1, weekday: 1, period: 1, subject: '数学', teacher_name: '甲老师', classroom: '201' },
    { id: 2, weekday: 7, period: 14, subject: '自习', teacher_name: '', start_time: '07:10', end_time: '07:40' },
    { id: 3, weekday: 1, period: 1, subject: '物理' },
    { id: 4, weekday: 3, period: 2, subject: 'AI+抗遗忘' },
  ]
  const periodTimes = [{ period: 1, start_time: '08:00', end_time: '08:45' }]
  const { page: { weekSlots, drawWeekImage }, drawn, canvas } = mountWeekPreview({})
  const slots = weekSlots(entries, periodTimes)
  assert.deepEqual(Array.from(slots, slot => slot.period), [14, 1, 2])
  assert.ok(slots.every(slot => slot.days.length === 7))
  assert.equal(slots[0].days[6][0].subject, '自习')
  assert.equal(slots[0].days[0].length, 0)
  assert.deepEqual(Array.from(slots[1].days[0], row => row.subject), ['数学', '物理'])
  assert.equal(slots[2].days[2][0].subject, 'AI+抗遗忘')

  drawWeekImage(canvas, { className: '一班', entries, periodTimes })
  const find = text => drawn.find(item => item.text === text)
  assert.equal(find('数学').x, find('周一').x)
  assert.equal(find('自习').x, find('周日').x)
  assert.ok(find('数学').y < find('物理').y)
  assert.ok(find('甲老师') && find('201'))
  assert.ok(drawn.map(item => item.text).join('').includes('AI+抗遗忘'))
  assert.ok(drawn.every(item => item.y < canvas.height))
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
