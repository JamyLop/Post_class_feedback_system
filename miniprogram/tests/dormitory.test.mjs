import test from 'node:test'
import assert from 'node:assert/strict'
import { entriesForRole } from '../src/utils/navigation.js'
import { workspace, watchReference } from '../../frontend/src/dormitory/workspace.js'

test('宿管仅有宿舍入口，任课和咨询端无入口', () => {
  assert.deepEqual(entriesForRole('dorm_manager').map(e => e.route), ['/subDorm/index'])
  for (const role of ['consultant', 'subject_teacher']) {
    assert.ok(!entriesForRole(role).some(e => e.route === '/subDorm/index'))
  }
})

test('校长和德育主任共用宿舍管理入口，可从空名单建楼建房、分配宿管并分床', async () => {
  const day = '2026-12-29'
  const data = { today: day, day, setup: true, operate: true, request: true,
    rooms: [], buildings: [], students: [], records: [], managers: [{ id: 9, name: '宿管老师' }] }
  const requests = []
  const send = async (url, body) => { requests.push([url, body]); return { id: 2 } }
  const vm = workspace({ get: async () => data, post: send, put: send }, () => {})
  await vm.load()
  assert.deepEqual(vm.tabs.map(t => t.id), ['residents', 'manage', 'todo', 'records', 'rooms', 'directory', 'history'])
  assert.equal(vm.emptyRosterAction.id, 'rooms')
  vm.select('rooms')
  vm.open('building')
  vm.set('name', '南楼')
  await vm.save()
  data.buildings.push({ id: 2, name: '南楼', manager_id: null })
  vm.open('room')
  vm.set('building_id', 2)
  vm.set('number', '201')
  assert.deepEqual(vm.fields.map(f => f.key), ['building_id', 'number'])
  assert.match(vm.dialog.context, /每间 4 个床位/)
  await vm.save()
  vm.open('manager', vm.buildings[0])
  assert.equal(vm.fields[0].options[1].id, 9)
  vm.set('manager_id', 9)
  await vm.save()
  assert.deepEqual(requests, [
    ['/dormitory/buildings', { name: '南楼' }],
    ['/dormitory/rooms', { building_id: 2, number: '201', capacity: 4 }],
    ['/dormitory/buildings/2', { name: '南楼', manager_id: 9 }],
  ])
  data.rooms.push({ id: 3, name: '南楼 201', capacity: 4, free: [1, 2, 3, 4] })
  assert.deepEqual(vm.visible[0].actions.map(a => a.id), ['hygiene'])
  assert.equal(vm.visible[0].subtitle, '共 4 床 · 空余 4 床')
  Object.assign(data.rooms[0], { free: [2], reserved: [3, 4] })
  assert.equal(vm.visible[0].subtitle, '共 4 床 · 空余 1 床')
  assert.match(vm.visible[0].detail, /可用床号 +2 · 预留床号 +3、4/)
  data.rooms[0].free = []
  assert.match(vm.visible[0].detail, /暂无可分配床位/)
  vm.select('residents')
  assert.equal(vm.emptyRosterAction.id, 'directory')
  data.students.push({id: 1, name: '演示', number: '001'})
  vm.select('directory')
  assert.deepEqual(vm.visible[0].actions.map(a => a.id), ['move'])
  vm.select('residents')
  data.setup = false
  vm.open('building')
  assert.equal(vm.dialog, null)
  assert.equal(vm.emptyRosterAction, null)
})

test('住宿名单按楼栋和房间分组，搜索后仍按床号列出本寝可见成员，保留筛选', () => {
  const vm = workspace()
  const students = [
    [3, '南楼', '210', 2], [1, '南楼', '206', 10], [2, '北楼', '206', 1], [1, '南楼', '206', 3],
  ].map(([room_id, building_name, room_number, bed], i) => ({
    id: i+1, stay_id: i+1, name: '成员' + i, room_id, building_name, room_number, bed,
    location: building_name + ' ' + room_number + ' · ' + bed + '床', marks: i === 1 ? { evening: 'on_leave' } : {},
  }))
  vm.data = { students: [...students, {id: 5, marks: {}}], today: '2026-12-29', day: '2026-12-29',
    rooms: [], records: [], request: true, operate: false }
  vm.limit = 1
  assert.equal(vm.floors.length, 2)
  assert.deepEqual(vm.floors.find(f => f.name === '南楼').rooms.map(r => r.number), ['206', '210'])
  vm.search = '成员1'
  assert.equal(vm.floors.length, 1)
  const room = vm.floors[0].rooms[0]
  assert.deepEqual([room.total, room.unchecked, room.leave], [2, 1, 1])
  vm.openRoomId = room.id
  assert.deepEqual(vm.roomDetail.members.map(m => [m.bed, m.match]), [[3, false], [10, true]])
  assert.ok(vm.roomDetail.members.every(m => !m.quick && m.actions[0].id === 'leave'))
  vm.openRoomId = null
  assert.equal(vm.search, '成员1')
  vm.openRoomId = room.id
  vm.select('records')
  assert.equal(vm.openRoomId, null)
  vm.select('residents')
  vm.data.family = true
  vm.openRoomId = room.id
  assert.deepEqual(vm.floors, [])
  assert.equal(vm.roomDetail, null)
})

test('教职工和预留床在宿舍详情按床号展示，不增加应查人数和批量点到名单', () => {
  const vm = workspace()
  const day = '2026-12-31'
  const rooms = ['201', '208'].map((room_number, i) => ({
    id: i + 1, building_name: '东楼', room_number, name: '东楼 ' + room_number, capacity: 4,
    free: i ? [] : [3], staff_beds: i ? {1: '宿管'} : {2: '示例老师'}, reserved: i ? [2, 3, 4] : [4],
  }))
  vm.data = { rooms, today: day, day, operate: true, records: [], students: [
    { id: 9, stay_id: 7, room_id: 1, room_number: '201', building_name: '东楼', bed: 1, name: '学生', marks: {noon: 'present'} },
  ] }
  assert.deepEqual(vm.floors[0].rooms.map(r => [r.total, r.staffCount, r.unchecked]), [[1,1,1], [0,1,0]])
  vm.openRoomId = 1
  assert.deepEqual(vm.roomDetail.beds.map(b => b.row.name), ['学生', '示例老师', '空床', '预留床位'])
  assert.ok(vm.roomDetail.beds.slice(1).every(b => b.nonStudent && !b.quick && !b.actions.length))
  assert.equal(vm.roomDetail.unchecked, 1)
  vm.shift = 'noon'
  assert.equal(vm.roomDetail.unchecked, 0)
  vm.search = '宿管'
  assert.equal(vm.floors[0].rooms.length, 1)
  vm.openRoomId = 2
  assert.equal(vm.roomDetail.members.length, 0)
  assert.equal(vm.roomDetail.unchecked, 0)
  assert.deepEqual(vm.roomDetail.beds.map(b => b.row.name), ['宿管', '预留床位', '预留床位', '预留床位'])
  vm.select('manage')
  vm.room = 1
  vm.shift = 'evening'
  assert.deepEqual(vm.remaining.map(s => s.stay_id), [7])
  vm.room = 2
  assert.deepEqual(vm.remaining, [])
})

test('宿管分床仅选空床，切换房间清除床号，关联、调寝、退宿均校验原床', async () => {
  const slot = { bed: 2, name: '宿管', staff_id: null, ref: 'legacy:宿管' }
  const rooms = [
    { id: 3, name: '东楼 101', free: [1, 4], staff_slots: [slot] },
    { id: 4, name: '东楼 102', free: [3] },
    { id: 5, name: '东楼 103', free: [] },
  ]
  const data = { operate: true, setup: false, day: '2026-12-31', rooms, students: [], records: [] }
  const log = [], messages = []
  const vm = workspace({
    get: async url => url.endsWith('/staff-options') ? [{id: 9, name: '王老师', role: '班主任'}] : data,
    post: async (url, body) => { log.push([url, {...body}]); return {id: 3} },
  }, msg => messages.push(msg))
  await vm.load()
  vm.select('rooms')
  await vm.openStaff('assign', rooms[0])
  assert.equal(vm.form.room_id, 3)
  assert.equal(vm.fields[0].options[0].name, '王老师 · 班主任')
  assert.deepEqual(vm.fields[1].options.map(o => o.id), [3, 4])
  assert.deepEqual(vm.fields[2].options.map(o => o.id), [1, 4])
  vm.set('staff_id', 9)
  vm.set('bed', 4)
  vm.set('room_id', 4)
  assert.equal(vm.form.bed, null)
  await vm.save()
  assert.equal(log.length, 0)
  vm.set('bed', 3)
  await vm.save()
  assert.deepEqual(log[0], ['/dormitory/staff-beds', { action: 'assign', room_id: 4, bed: 3, staff_id: 9 }])
  assert.equal(messages.at(-1), '教职工已分床')
  const source = {source_room_id: 3, source_bed: 2, previous: slot.ref}
  await vm.openStaff('bind', rooms[0], slot)
  vm.set('staff_id', 9)
  await vm.save()
  assert.deepEqual(log[1][1], {action: 'bind', ...source, staff_id: 9})
  await vm.openStaff('move', rooms[0], slot)
  vm.set('room_id', 3)
  vm.set('bed', 1)
  await vm.save()
  assert.deepEqual(log[2][1], {action: 'move', ...source, room_id: 3, bed: 1})
  await vm.openStaff('checkout', rooms[0], slot)
  assert.match(vm.dialog.context, /东楼 101 · 2床 · 宿管/)
  assert.deepEqual(vm.fields, [])
  await vm.save()
  assert.deepEqual(log[3][1], {action: 'checkout', ...source})
  data.operate = false
  await vm.openStaff('assign')
  assert.equal(vm.dialog, null)
})

test('弹窗从旧版床位文本读取房号，登记和更正后刷新进度，历史日期只读', async () => {
  const day = '2026-12-29'
  const s = { id: 1, stay_id: 1, room_id: 7, location: '男生宿舍二楼 206 · 4床', marks: {}, check_ids: {} }
  const data = { today: day, day, operate: true, rooms: [], records: [], students: [s] }
  const write = async (_, body) => {
    s.marks.evening = body.status
    s.check_ids.evening = 42
    return { id: 42 }
  }
  const vm = workspace({ get: async () => structuredClone(data), post: write, put: write })
  await vm.load()
  vm.openRoomId = 7
  assert.equal(vm.roomDetail.title, '男生宿舍二楼 · 206 宿舍')
  assert.equal(vm.roomDetail.members[0].bed, 4)
  assert.equal(vm.roomDetail.unchecked, 1)
  await vm.check(vm.roomDetail.members[0].row, 'on_leave')
  assert.equal(vm.roomDetail.unchecked, 0)
  assert.equal(vm.floors[0].rooms[0].leave, 1)
  await vm.check(vm.roomDetail.members[0].row, 'present')
  assert.equal(vm.floors[0].rooms[0].leave, 0)
  assert.equal(vm.roomDetail.members[0].badge, '在寝')
  vm.data.day = '2026-12-28'
  assert.equal(vm.roomDetail.members[0].quick, false)
  data.students = []
  await vm.load()
  assert.equal(vm.roomDetail, null)
  assert.equal(vm.openRoomId, null)
})

test('宿舍成员只有在寝和请假，直接写入并可无原因切换，不重复提交', async () => {
  const day = '2026-12-26', requests = []
  const data = { today: day, day, shift: 'morning', operate: true, request: true, rooms: [], records: [],
    students: [{ id: 1, stay_id: 7, marks: {}, check_ids: {} }] }
  const send = async (url, body) => { requests.push([url, body]); return { id: 23 } }
  const vm = workspace({ get: async () => data, post: send, put: send }, () => {})
  await vm.load()
  const student = data.students[0]
  assert.deepEqual(vm.visible[0].actions.map(a => a.name), ['在寝', '请假'])
  assert.equal(vm.visible[0].quick, true)
  await Promise.all([vm.check(student, 'on_leave'), vm.check(student, 'on_leave')])
  assert.equal(vm.dialog, null)
  assert.equal(vm.progressItems.find(g => g.name === '请假').count, 1)
  await vm.check(student, 'on_leave')
  await vm.check(student, 'present')
  assert.deepEqual(requests, [
    ['/dormitory/records', { stay_id: 7, day, kind: 'evening', status: 'on_leave' }],
    ['/dormitory/checks/23', { previous: 'on_leave', status: 'present' }],
  ])
  assert.equal(vm.progressItems.find(g => g.name === '在寝').count, 1)
  student.marks.evening = 'excused'
  assert.deepEqual(vm.visible[0].actions, [])
  await vm.check(student, 'present')
  data.day = '2026-12-25'
  assert.deepEqual(vm.visible[0].actions, [])
  await vm.check(student, 'present')
  assert.equal(requests.length, 2)
  vm.select('manage')
  assert.deepEqual(vm.visible[0].actions.map(a => a.name), ['纪律记录', '调寝', '退宿'])
})

test('点击查寝统计查看完整名单，按筛选范围展示晚查且不改变查寝记录', () => {
  const vm = workspace()
  const students = Array.from({length: 95}, (_, i) => ({
    id: i+1, name: '演示' + (i+1), stay_id: i+1, room_id: i < 90 ? 1 : 2,
    classes: '演示班', location: '演示楼 101 · 1床', marks: {morning: 'present'},
  }))
  vm.data = { day: '2026-12-28', today: '2026-12-28', rooms: [{id: 2, name: '演示楼 101'}],
    students: [...students, { id: 96, name: '待分床', marks: {} }], records: [] }
  assert.equal(vm.visible.length, 40)
  assert.deepEqual(vm.progressItems.map(g => g.count), [95, 0, 0])
  vm.detailStatus = 'unchecked'
  assert.equal(vm.checkDetail.students.length, 95)
  assert.deepEqual(vm.checkDetail.students[94], { id: 95, name: '演示95', classes: '演示班',
    location: '演示楼 101 · 1床', evening: '未查', statusLabel: '未查' })
  vm.detailStatus = 'on_leave'
  assert.equal(vm.checkDetail.students.length, 0)
  students[94].marks.evening = 'on_leave'
  students[93].marks.evening = 'excused'
  vm.room = 2
  assert.deepEqual(vm.progressItems.map(g => g.count), [3, 0, 1, 1])
  assert.deepEqual(vm.checkDetail.students.map(s => s.id), [95])
  vm.search = '演示94'
  assert.equal(vm.checkDetail.students.length, 0)
  vm.detailStatus = 'excused'
  assert.equal(vm.checkDetail.students[0].statusLabel, '已准假')
  students[93].marks.evening = 'present'
  vm.detailStatus = 'present'
  assert.equal(vm.checkDetail.students.length, 1)
  vm.detailStatus = ''
  assert.equal(vm.checkDetail, null)
  assert.equal(vm.search, '演示94')
  assert.equal(vm.room, 2)
  vm.data.family = true
  vm.detailStatus = 'present'
  assert.equal(vm.checkDetail, null)
  assert.deepEqual(vm.progressItems, [])
})

test('查寝弹窗独立按班级和宿舍筛选，区分同号房间并保留首页范围', () => {
  const vm = workspace()
  const students = [
    ['甲班、乙班', 5, '南楼 101'], ['乙班', 6, '北楼 101'], ['', 5, '南楼 101'],
    ['甲班', 5, '南楼 101'], ['丙班', 7, '北楼 102'],
  ].map(([classes, room_id, room], i) => ({
    id: i+1, name: '学生' + i, stay_id: i+1, classes, room_id,
    location: room + ' · ' + (i+1) + '床', marks: i === 3 ? { evening: 'present' } : {},
  }))
  // 班主任没有楼栋目录，筛选项只取当前可见的住宿学生。
  vm.data = { day: '2026-12-28', rooms: [], records: [], students }
  vm.search = '101'
  vm.showDetail('unchecked')
  const ids = () => vm.checkDetail.students.map(s => s.id)
  assert.deepEqual(ids(), [1, 2, 3])
  assert.deepEqual(vm.checkDetail.rooms.map(r => r.name).sort(), ['北楼 101', '南楼 101'])
  assert.deepEqual(vm.checkDetail.classes.map(c => c.name).sort(), ['乙班', '未填班级', '甲班'])
  vm.detailClass = '乙班'
  assert.deepEqual(ids(), [1, 2])
  vm.detailRoom = 5
  assert.deepEqual(ids(), [1])
  assert.equal(vm.checkDetail.title, '未查名单（1 / 3 人）')
  vm.detailClass = '未填班级'
  assert.deepEqual(ids(), [3])
  vm.detailRoom = 6
  assert.deepEqual(ids(), [])
  assert.equal(vm.checkDetail.rooms.length, 2)
  assert.equal(vm.progressItems[0].count, 3)
  vm.resetDetailFilters()
  assert.deepEqual(ids(), [1, 2, 3])
  vm.detailRoom = 5
  assert.deepEqual(ids(), [1, 3])
  vm.showDetail()
  assert.equal(vm.search, '101')
  vm.showDetail('present')
  assert.equal(vm.checkDetail.filtered, false)
  assert.deepEqual(ids(), [4])
})

test('两端共用的其余正常只提交本寝室晚查未查且未请假的入住编号', async () => {
  const day = '2026-12-26'
  const data = { operate: true, request: true, rooms: [{ id: 2, name: 'A 101' }], day, today: day, records: [],
    students: [{ room_id: 2, stay_id: 1, marks: { evening: 'excused' } },
      { room_id: 2, stay_id: 2, marks: { evening: 'late' } },
      { room_id: 2, stay_id: 3, marks: { morning: 'absent' } },
      { room_id: 3, stay_id: 4, marks: {} }] }
  let sent
  const vm = workspace({ get: async () => data, post: async (path, body) => { sent = { path, body }; return { count: 1 } } }, () => {})
  await vm.load()
  vm.select('manage')
  assert.equal(vm.remaining.length, 0)
  vm.room = 2
  assert.equal(vm.remaining.length, 1)
  vm.open('batch')
  await vm.save()
  assert.deepEqual(sent, { path: '/dormitory/room-checks', body: { room_id: 2, kind: 'evening', day, stay_ids: [3] } })
  vm.search = '张'
  assert.equal(vm.remaining.length, 0)
})

test('切换午晚查保留筛选，单人更正、整寝批量、历史和请假汇总都区分时段', async () => {
  const day = '2026-12-30', requests = []
  const student = { id: 1, name: '演示', stay_id: 5, room_id: 2, location: '东楼 101 · 1床',
    marks: { evening: 'present' }, check_ids: { evening: 9 } }
  const data = { today: day, day, rooms: [{ id: 2, name: '东楼 101' }], students: [student], operate: true,
    records: ['noon', 'evening'].map(kind => ({ kind, day, status: 'on_leave', actions: [], leave_reason: '' })) }
  const send = async (path, body) => { requests.push([path, body]); return { id: 10, rows: [] } }
  const vm = workspace({ post: send, put: send, get: (path, params) =>
    path.endsWith('/overview') ? data : send(path, params) }, assert.fail)
  await vm.load()
  vm.search = '演示'
  vm.room = 2
  vm.selectShift('noon')
  vm.openRoomId = 2
  assert.equal(vm.roomDetail.unchecked, 1)
  assert.equal(vm.floors[0].rooms[0].unchecked, 1)
  const saving = vm.check(student, 'on_leave')
  vm.selectShift('evening')
  assert.equal(vm.shift, 'noon')
  await saving
  assert.equal(vm.roomDetail.unchecked, 0)
  assert.equal(vm.roomDetail.members[0].badge, '请假')
  assert.equal(vm.floors[0].rooms[0].leave, 1)
  vm.showDetail('on_leave')
  assert.match(vm.checkDetail.context, /午查/)
  assert.equal(vm.checkDetail.students[0].statusLabel, '请假')
  await vm.showNight(student)
  assert.equal(requests.at(-1)[1].kind, 'noon')
  vm.selectShift('evening')
  assert.equal(vm.night, null)
  assert.equal(vm.checkDetail, null)
  assert.equal(vm.roomDetail.members[0].badge, '在寝')
  assert.equal(vm.search, '演示')
  assert.equal(vm.room, 2)
  vm.selectShift('noon')
  await vm.check(student, 'present')
  assert.deepEqual(requests[0], ['/dormitory/records', { day, kind: 'noon', status: 'on_leave', stay_id: 5 }])
  assert.deepEqual(requests.at(-1), ['/dormitory/checks/10', { previous: 'on_leave', status: 'present' }])
  assert.deepEqual(student.check_ids, { evening: 9, noon: 10 })
  vm.select('reasons')
  assert.deepEqual(vm.rows.map(r => r.kind), ['noon'])
  vm.select('manage')
  vm.room = 2
  data.students.push({ id: 2, stay_id: 6, room_id: 2, marks: { evening: 'on_leave' } })
  vm.open('batch')
  assert.match(vm.dialog.context, /午查/)
  assert.deepEqual(vm.form, { room_id: 2, kind: 'noon', day, stay_ids: [6] })
})

test('学号端没有宿管操作，历史家长只查看本人孩子床位', () => {
  const vm = workspace()
  vm.data = { family: true, students: [{ id: 1, stay_id: 10 }], rooms: [], records: [] }
  assert.deepEqual(vm.visible[0].actions, [])
  vm.data.request = true
  assert.deepEqual(vm.visible[0].actions.map(a => a.id), ['leave'])
})

test('月评切换学生后不会显示上一个学生的延迟响应', async () => {
  let callback, dispose, resolveFirst
  const summary = {}
  watchReference({}, (_, fn) => { callback = fn }, summary, ({ student_id }) =>
    student_id === 1 ? new Promise(resolve => { resolveFirst = resolve }) :
      { students: [{ stay_id: 3, location: '302', stats: { late: 2 } }], day: '2026-11-01' })
  const first = callback([1, '2026-11'], null, fn => { dispose = fn })
  dispose()
  await callback([2, '2026-11'], null, () => {})
  resolveFirst({ students: [], day: '2026-11-01' })
  await first
  assert.match(summary.value, /302.*2026-11.*迟归 2/)
})

test('就寝历史按学校日期取近7、30、90天和自定义区间，保留筛选并隔离家庭端', async () => {
  const requests = [], messages = []
  const vm = workspace({ get: async (path, params) => {
    requests.push([path, params])
    return { rows: [{ day: params.end, status: 'absent' }, { day: params.start, status: 'unchecked' }] }
  } }, message => messages.push(message))
  const student = { id: 7, name: '演示', stay_id: 42, marks: {}, classes: '一班', room_id: 5 }
  vm.data = { today: '2024-03-01', day: '2024-02-20', rooms: [], records: [], students: [student],
    history: [{ id: 42, student_id: 7, name: '演示', start: '2023-11-01' }] }
  vm.search = '演示'
  vm.showDetail('unchecked')
  vm.detailClass = '一班'
  assert.equal(vm.visible[0].canViewNight, true)
  await vm.showNight(vm.checkDetail.students[0])
  assert.deepEqual(vm.night.totals, ['缺寝 1', '未查 1'])
  assert.equal(vm.night.rows[0].warn, true)
  await vm.recentNights(30)
  await vm.recentNights(90)
  assert.deepEqual(requests.map(([, p]) => p.start), ['2024-02-24', '2024-02-01', '2023-12-03'])
  await vm.changeNightDate('start', '2024-02-01')
  await vm.changeNightDate('end', '2024-02-09')
  assert.deepEqual(requests.at(-1), ['/dormitory/students/7/night-history', { start: '2024-02-01', end: '2024-02-09', kind: 'evening' }])
  await vm.loadNights('2024-02-20', '2024-02-09')
  await vm.loadNights('2022-01-01', '2024-02-09')
  assert.equal(messages.length, 2)
  vm.showNight()
  assert.equal(vm.detailClass, '一班')
  assert.equal(vm.search, '演示')
  vm.select('history')
  await vm.showNight(vm.visible[0].row)
  assert.equal(requests.at(-1)[0], '/dormitory/students/7/night-history')
  vm.showNight()
  vm.select('residents')
  vm.data.family = true
  assert.equal(vm.visible[0].canViewNight, false)
  await vm.showNight(student)
  assert.equal(vm.night, null)
  assert.equal(requests.length, 6)
})

test('快速切换时间范围或学生后丢弃旧响应', async () => {
  const pending = []
  const vm = workspace({ get: () => new Promise(resolve => pending.push(resolve)) })
  vm.data = { today: '2026-12-29' }
  const first = vm.showNight({ id: 1 })
  const second = vm.recentNights(90)
  pending[1]({ rows: [{ status: 'present' }] })
  await second
  pending[0]({ rows: [] })
  await first
  assert.equal(vm.night.rows[0].label, '在寝')
  const old = vm.recentNights(7)
  vm.showNight()
  const next = vm.showNight({ id: 2 })
  pending[2]({ rows: [{ status: 'late' }] })
  await old
  assert.deepEqual(vm.night.rows, [])
  pending[3]({ rows: [] })
  await next
  assert.equal(vm.night.id, 2)
  assert.equal(vm.night.busy, false)
})

test('班主任仅能直接分空床，调宿走审批，查寝请假生成补理由待办', async () => {
  const day = '2026-12-30'
  const student = { id: 7, stay_id: 3, name: '学生甲', marks: {}, location: '东楼 201' }
  const data = { today: day, day, request: true, head: true, rooms: [], free_rooms: [{ id: 8, name: '西楼', free: [2] }],
    students: [student, { id: 9, name: '学生乙' }],
    records: [{ id: 13, kind: 'evening', day, status: 'on_leave', leave_reason: '', actions: ['explain'] }] }
  const requests = []
  const send = async (url, body) => { requests.push([url, body]); return { id: 1 } }
  const vm = workspace({ get: async () => data, post: send, put: send }, () => {})
  await vm.load()
  assert.ok(vm.tabs.some(t => t.id === 'directory'))
  assert.deepEqual(vm.visible[0].actions.map(a => a.id), ['leave', 'transfer'])
  vm.open('transfer', student)
  vm.set('room_id', 8)
  vm.set('bed', 2)
  await vm.save()
  vm.select('directory')
  vm.open('move', vm.rows[0])
  vm.set('room_id', 8)
  vm.set('bed', 2)
  await vm.save()
  vm.select('todo')
  assert.equal(vm.visible[0].actions[0].name, '补充请假理由')
  vm.open('explain', vm.rows[0])
  vm.set('reply', '家中有事')
  await vm.save()
  assert.deepEqual(requests, [
    ['/dormitory/transfers', { stay_id: 3, room_id: 8, bed: 2 }],
    ['/dormitory/moves', { student_id: 9, stay_id: undefined, room_id: 8, bed: 2 }],
    ['/dormitory/records/13', { status: 'explain', reply: '家中有事' }],
  ])
  data.leave_summary = true
  assert.ok(vm.tabs.some(t => t.id === 'reasons'))
  vm.select('reasons')
  assert.equal(vm.missingReasons, 1)
  data.records[0].leave_reason = '回家探亲'
  assert.equal(vm.missingReasons, 0)
  assert.match(vm.visible[0].detail, /回家探亲/)
})
