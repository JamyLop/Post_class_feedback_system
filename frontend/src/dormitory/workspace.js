import { attendanceReport } from './attendance.js'

// 两端共享工作台状态与表单。传入各端已有的请求封装，避免共用运行时或复制鉴权。
export const labels = {
  explain: '补充请假理由', transfer: '调宿申请', reasons: '请假汇总',
  noon: '午查', evening: '晚查', unchecked: '未查', present: '在寝', on_leave: '请假', absent: '缺寝', late: '迟归', excused: '已准假',
  pending: '待处理', approved: '已批准', rejected: '已驳回', cancelled: '已撤销',
  done: '已处理', leave: '住宿请假', discipline: '纪律记录', hygiene: '卫生检查',
  passed: '合格', failed: '待整改', building: '新增楼栋', manager: '分配宿管', room: '新增房间',
  move: '分配床位', checkout: '退宿', residents: '住宿名单', manage: '住宿管理', records: '事项记录', history: '入住历史',
  correct: '更正查寝', batch: '其余正常', rooms: '楼栋房间', directory: '待分床', todo: '待处理',
}
const checkKinds = ['noon', 'evening']
const verbs = { explain: '补充请假理由', approved: '批准', rejected: '驳回', done: '完成跟进', cancelled: '撤销申请' }
export function reference(s) {
  const stats = s?.stats || {}
  return ['absent', 'late', 'discipline'].map(k => labels[k] + ' ' + (stats[k] || 0)).join('  ·  ')
}
const option = (id, name) => ({ id, name })
const choices = keys => keys.map(k => option(k, labels[k]))
// 兼容尚未返回独立楼栋、房间和床号字段的服务端。分组始终用房间 ID。
function roomAddress(student) {
  if (student.room_number) return { building: student.building_name, number: student.room_number, bed: student.bed }
  const parts = student.location?.match(/^(.*)\s+(\S+)\s*·\s*(\d+)床$/)
  return { building: parts?.[1] || '宿舍', number: parts?.[2] || student.location || '未标房号', bed: Number(parts?.[3]) || 0 }
}

export function workspace(api, notify) {
  let revision = 0, nightRevision = 0, exportRevision = 0
  const results = ['present', 'on_leave']
  return {
    data: null, busy: false, saving: false, loadingStaff: false, error: false, tab: 'residents', search: '', room: 0,
    checking: {}, detailStatus: '', dialog: null, fields: [], form: {}, limit: 40,
    detailClass: '', detailRoom: null, openRoomId: null,
    night: null,
    shifts: choices(checkKinds), shift: 'evening',
    get shiftLabel() { return labels[this.shift] },
    get shiftDisabled() {
      return this.busy || this.saving || this.exporting || !!Object.keys(this.checking).length
    },
    selectShift(kind) {
      if (this.shiftDisabled || this.data?.family || !checkKinds.includes(kind) || kind === this.shift) return
      this.closeReport()
      this.showNight()
      this.showDetail()
      this.shift = kind
    },
    report: null, exporting: false, editingNotes: false, image: '',
    get exportDisabled() {
      return this.shiftDisabled ||
        !this.data || this.data.family || this.data.day > this.data.today
    },
    closeReport() {
      exportRevision++
      this.exporting = this.editingNotes = false
      this.report = null
      this.image = ''
    },
    async previewReport(render) {
      if (this.exportDisabled) return
      const current = ++exportRevision
      const { day, today } = this.data
      this.exporting = true
      try {
        // 所选时段出勤按权限汇总，不受工作台房间、搜索或分页影响。
        const report = this.report || attendanceReport(await api.get('/dormitory/attendance', { day, kind: this.shift }), today)
        if (current !== exportRevision) return
        if (!report.summaryOnly && !report.rows.length) return notify('所选日期暂无可导出的出勤名单')
        const image = await render(report)
        if (current !== exportRevision) return
        if (!image || image === 'data:,') throw new Error()
        this.report = report
        this.image = image
        this.editingNotes = false
      } catch {
        if (current === exportRevision) notify('出勤表生成失败，请重试')
      } finally {
        if (current === exportRevision) this.exporting = false
      }
    },
    nightRanges: [option(7, '近一周'), option(30, '近一个月'), option(90, '近三个月')],
    showNight(student) {
      if (!student) {
        nightRevision++
        this.night = null
        return
      }
      if (!this.data || this.data.family) return
      this.night = { id: student.student_id ?? student.id, name: student.name, rows: [] }
      return this.recentNights(7)
    },
    recentNights(days) {
      const end = this.data.today
      const date = new Date(end + 'T00:00:00Z')
      date.setUTCDate(date.getUTCDate() - days + 1)
      return this.loadNights(date.toISOString().slice(0, 10), end, days)
    },
    changeNightDate(field, value) {
      if (!value || !this.night) return
      const { start, end } = this.night
      if (field === 'start') return this.loadNights(value, value > end ? value : end)
      return this.loadNights(value < start ? value : start, value)
    },
    async loadNights(start, end, days = 0) {
      const state = this.night
      if (!state) return
      if (!start || !end || start > end || end > this.data.today) return notify('请检查起止日期，不能晚于今天')
      if (Date.parse(end) - Date.parse(start) >= 366 * 86400000) return notify('一次最多查看 366 天')
      const current = ++nightRevision
      Object.assign(state, { start, end, days, busy: true, error: false, rows: [], totals: [] })
      try {
        const { rows } = await api.get('/dormitory/students/' + state.id + '/night-history', { start, end, kind: this.shift })
        if (current !== nightRevision) return
        const counts = {}
        state.rows = rows.map((r, index) => {
          counts[r.status] = (counts[r.status] || 0) + 1
          return { ...r, index, label: labels[r.status], warn: ['late', 'absent'].includes(r.status) }
        })
        state.totals = ['present', 'on_leave', 'excused', 'late', 'absent', 'unchecked']
          .filter(key => counts[key]).map(key => labels[key] + ' ' + counts[key])
      } catch {
        if (current === nightRevision) state.error = true
      } finally {
        if (current === nightRevision) state.busy = false
      }
    },
    get emptyRosterAction() {
      if (!(this.data?.setup || this.data?.head) || this.tab !== 'residents' || this.data.students.some(s => s.stay_id)) return null
      return this.data.head || this.data.rooms.length ? option('directory', '为学生分床') : option('rooms', '设置楼栋房间')
    },
    get tabs() {
      const d = this.data
      if (!d) return []
      const keys = ['residents']
      if (d.operate) keys.push('manage')
      if (d.request && !d.family) keys.push('todo')
      if (d.leave_summary) keys.push('reasons')
      if (!d.family || d.request) keys.push('records')
      if (d.operate || d.rooms.length) keys.push('rooms')
      if (d.setup || d.head) keys.push('directory')
      if (!d.family) keys.push('history')
      return keys.map(k => option(k, k === 'todo' ? '待处理 ' + this.pending : labels[k]))
    },
    get missingReasons() { return this.rows.filter(r => r.leave_reason === "").length },
    get pending() {
      return this.data.records.filter(r => r.actions.length && !r.actions.includes('cancelled')).length
    },
    get roomOptions() { return [option(0, '全部房间'), ...this.data.rooms] },
    get roomTitle() { return this.roomOptions.find(r => r.id === this.room)?.name || '全部房间' },
    get rows() {
      const d = this.data
      if (!d) return []
      let rows
      if (this.tab === 'rooms') return d.rooms
      if (this.tab === 'history') rows = d.history
      else if (this.tab === 'reasons') rows = d.records.filter(r =>
        r.day === d.day && r.kind === this.shift && r.status === 'on_leave')
      else if (this.tab === 'records') rows = d.records
      else if (this.tab === 'todo') rows = d.records.filter(r => r.actions.length)
      else if (this.tab === 'directory') {
        // 走读生不列入待分床，转住校时仍可按学号精确查找。
        rows = d.students.filter(s => !s.stay_id && (s.residence_type !== 'day' ||
          (this.search.trim() && s.number === this.search.trim())))
      } else rows = d.students.filter(s => !!s.stay_id)
      const q = this.search.trim()
      return rows.filter(r => (!this.room || r.room_id === this.room || this.tab === 'directory') &&
        [r.name, r.classes, r.number, r.location, labels[r.kind], r.legacy].some(t => (t || '').includes(q)))
    },
    get roomView() {
      return this.tab === 'residents' && !!this.data && !this.data.family
    },
    get floors() {
      if (!this.roomView) return []
      // 搜索定位到房间。人数和查寝进度按本账号有权查看的整间宿舍计算，不受分页限制。
      const matches = this.rows
      const rooms = new Map()
      const floors = new Map()
      const addRoom = (id, building, number, staffCount = 0) => {
        if (rooms.has(id)) return
        if (!floors.has(building)) floors.set(building, { name: building, rooms: [], total: 0 })
        const room = { id, building, number, staffCount, total: 0, unchecked: 0, leave: 0, abnormal: 0 }
        rooms.set(id, room)
        floors.get(building).rooms.push(room)
      }
      const q = this.search.trim()
      const matchedRooms = new Set(matches.map(s => s.room_id))
      for (const r of this.data.rooms) {
        if (!r.room_number || (this.room && this.room !== r.id)) continue
        const staff = Object.values(r.staff_beds || {})
        if (q && !matchedRooms.has(r.id) && ![r.name, ...staff].some(v => v.includes(q))) continue
        addRoom(r.id, r.building_name, r.room_number, staff.length)
      }
      for (const s of matches) {
        const { building, number } = roomAddress(s)
        addRoom(s.room_id, building, number)
      }
      for (const s of this.data.students) {
        const room = rooms.get(s.room_id)
        if (!s.stay_id || !room) continue
        floors.get(room.building).total++
        room.total++
        const mark = s.marks[this.shift]
        if (!mark) room.unchecked++
        if (mark === 'on_leave' || mark === 'excused') room.leave++
        if (mark === 'absent' || mark === 'late') room.abnormal++
      }
      const ordered = [...floors.values()].sort((a, b) => a.name.localeCompare(b.name, 'zh-CN', { numeric: true }))
      for (const floor of ordered) {
        floor.rooms.sort((a, b) => a.number.localeCompare(b.number, 'zh-CN', { numeric: true }))
      }
      return ordered
    },
    get roomDetail() {
      if (!this.roomView || this.openRoomId == null) return null
      const students = this.data.students.filter(s => s.stay_id && s.room_id === this.openRoomId)
      const room = this.data.rooms.find(r => r.id === this.openRoomId && r.room_number)
      if (!students.length && !room) return null
      const { building, number } = roomAddress(room || students[0])
      const matches = this.search.trim() ? new Set(this.rows.map(s => s.id)) : null
      const members = this.itemsFor(students).map(item => ({
        ...item, bed: roomAddress(item.row).bed, match: !!matches?.has(item.row.id),
      })).sort((a, b) => a.bed - b.bed)
      const unchecked = members.filter(m => !m.row.marks[this.shift]).length
      // 只有管理范围内的完整房间目录才展示非学生床位，班主任不能据本班名单推算空床。
      const beds = [...members]
      if (room) {
        for (let bed = 1; bed <= room.capacity; bed++) {
          if (members.some(m => m.bed === bed)) continue
          const staff = room.staff_beds?.[bed]
          const name = staff || (room.free.includes(bed) ? '空床' : '预留床位')
          beds.push({ bed, row: { name }, nonStudent: true, actions: [], badge: staff ? '教职工 · 免查' : '',
            match: !!(staff && this.search.trim() && staff.includes(this.search.trim())) })
        }
        beds.sort((a, b) => a.bed - b.bed)
      }
      return { title: building + ' · ' + number + ' 宿舍', members, beds, unchecked, day: this.data.day }
    },
    get remaining() {
      if (!this.data?.operate || this.tab !== 'manage' || this.data.day !== this.data.today ||
          !this.room || this.search.trim()) return []
      return this.rows.filter(s => !s.marks[this.shift])
    },
    get progressItems() {
      if (!this.data || this.data.family || !['residents', 'manage'].includes(this.tab)) return []
      const counts = {}
      for (const s of this.rows) {
        const mark = s.marks[this.shift] || 'unchecked'
        counts[mark] = (counts[mark] || 0) + 1
      }
      return ['unchecked', ...results, 'excused', 'late', 'absent'].filter(k =>
        k === 'unchecked' || results.includes(k) || counts[k]).map(id =>
        ({ id, name: labels[id], count: counts[id] || 0 }))
    },
    resetDetailFilters() {
      this.detailClass = ''
      this.detailRoom = null
    },
    showDetail(status = '') {
      this.resetDetailFilters()
      this.detailStatus = status
    },
    get checkDetail() {
      if (!this.detailStatus || !this.progressItems.length) return null
      // 选项仅来自当前状态下可见的完整名单，不受首页分页和弹窗内二次筛选影响。
      const scope = this.rows.filter(s => (s.marks[this.shift] || 'unchecked') === this.detailStatus)
      const classNames = new Set()
      const roomNames = new Map()
      const knownRooms = new Map(this.data.rooms.map(r => [r.id, r.name]))
      const students = []
      for (const s of scope) {
        const classes = (s.classes || '未填班级').split('、').map(name => name.trim())
        for (const name of classes) classNames.add(name)
        // 班主任没有楼栋管理目录，用学生本人的床位信息显示楼栋和房间。
        const room = knownRooms.get(s.room_id) || s.location?.replace(/\s*·\s*\d+床$/, '')
        if (room && s.room_id) roomNames.set(s.room_id, room)
        if (this.detailClass && !classes.includes(this.detailClass)) continue
        if (this.detailRoom && this.detailRoom !== s.room_id) continue
        students.push({
          id: s.id, name: s.name, classes: s.classes || '未填班级', location: s.location,
          // 已发布的晚查版名单仍按 evening 取值。
          evening: labels[s.marks.evening] || labels.unchecked,
          statusLabel: labels[s.marks[this.shift]] || labels.unchecked,
        })
      }
      const filtered = !!(this.detailClass || this.detailRoom)
      const count = filtered ? students.length + ' / ' + scope.length : scope.length
      return {
        title: labels[this.detailStatus] + '名单（' + count + ' 人）',
        context: [this.data.day, this.shiftLabel, this.room ? this.roomTitle : '', this.search.trim()].filter(Boolean).join(' · '),
        classes: [...classNames].sort().map(name => option(name, name)),
        rooms: [...roomNames].map(([id, name]) => option(id, name)).sort((a, b) => a.name.localeCompare(b.name)),
        filterKey: JSON.stringify([this.detailClass, this.detailRoom]),
        filtered, total: scope.length, students,
      }
    },
    get visible() {
      return this.itemsFor(this.rows.slice(0, this.limit))
    },
    itemsFor(rows) {
      return rows.map(row => {
        const actions = []
        const d = this.data
        let title = row.name, subtitle = row.location, detail = '', badge = '', warn = false
        let quick = false
        if (['residents', 'manage', 'directory'].includes(this.tab)) {
          title += row.classes ? ' · ' + row.classes : ''
          if (!row.stay_id) {
            subtitle = '学号 ' + row.number + (row.legacy ? ' · 原登记 ' + row.legacy : '')
            if (row.residence_type === 'day') subtitle += ' · 走读，分床后转为住校'
          } else if (!d.family) {
            const mark = row.marks[this.shift]
            badge = labels[mark] || '未查'
            warn = ['absent', 'late'].includes(mark)
            if (this.tab === 'residents' && d.operate) {
              quick = d.day === d.today && (!mark || (results.includes(mark) && !!row.check_ids?.[this.shift]))
              if (quick) actions.push(...results)
            } else {
              detail = d.day.slice(0, 7) + '  ' + reference(row)
              if (d.operate) actions.push('discipline')
            }
          }
          if (row.stay_id && d.request && !d.operate) actions.push('leave')
          if (d.operate && this.tab === 'manage') actions.push('move', 'checkout')
          if (row.stay_id && d.head) {
            if (d.records.some(r => r.kind === 'transfer' && r.student_id === row.id && r.status === 'pending')) {
              badge += ' · 调宿待审批'
            } else actions.push('transfer')
          }
          if ((d.setup || d.head) && this.tab === 'directory') actions.push('move')
        } else if (this.tab === 'rooms') {
          subtitle = '共 ' + row.capacity + ' 床 · 空余 ' + row.free.length + ' 床'
          const reserved = row.reserved || []
          const staff = Object.entries(row.staff_beds || {}).map(([bed, name]) => bed + '床 ' + name)
          detail = row.free.length ? '可用床号  ' + row.free.join('、') : (reserved.length || staff.length ? '暂无可分配床位' : '已住满')
          if (staff.length && !row.staff_slots) detail += ' · 教职工（免查）' + staff.join('、')
          if (reserved.length) detail += ' · 预留床号  ' + reserved.join('、')
          if (d.operate) actions.push('hygiene')
        } else if (this.tab === 'history') {
          detail = row.start.slice(0, 10) + ' 至 ' + (row.end?.slice(0, 10) || '今')
        } else {
          title = [row.name, labels[row.kind]].filter(Boolean).join(' · ')
          subtitle = [row.classes, row.location].filter(Boolean).join(' · ') + ' · ' + row.day + (row.through ? ' 至 ' + row.through : '')
          detail = [row.note, row.reply && '处理反馈　' + row.reply].filter(Boolean).join(' / ')
          if (row.kind === 'transfer' && row.applicant) detail = ['申请人 ' + row.applicant, detail].filter(Boolean).join(' · ')
          if (checkKinds.includes(row.kind) && row.status === 'on_leave' && row.leave_reason != null) {
            detail = row.leave_reason ? '请假理由：' + row.leave_reason : '待班主任补充请假理由'
          }
          badge = row.reply && checkKinds.includes(row.kind) ? labels[row.status] + ' · 已跟进' : labels[row.status]
          warn = row.actions.length > 0
          actions.push(...row.actions)
          if (d.operate && row.day === d.today && checkKinds.includes(row.kind) && ['late','absent'].includes(row.status)) actions.push('correct')
        }
        const canViewNight = !d.family && ['residents', 'manage', 'history'].includes(this.tab)
        return { row, title, subtitle, detail, badge, warn, quick, canViewNight, actions: actions.map(k =>
          option(k, k === 'move' && row.stay_id ? '调寝' : verbs[k] || labels[k])) }
      })
    },
    get buildings() {
      return this.data.buildings.map(b => ({ ...b, manager: this.data.managers.find(m => m.id === b.manager_id)?.name || '未分配' }))
    },
    select(tab) { this.tab = tab; this.openRoomId = null; this.showDetail(); this.limit = 40; this.search = ''; this.room = 0 },
    async load(day) {
      if (this.busy) return
      this.closeReport()
      this.showNight()
      const current = ++revision
      this.busy = true
      this.error = false
      try {
        const params = {}
        if (day) params.day = day
        const data = await api.get('/dormitory/overview', params)
        if (current !== revision) return
        this.data = data
        if (!this.roomDetail) this.openRoomId = null
        if (!this.tabs.some(t => t.id === this.tab)) this.select('residents')
        if (!this.roomOptions.some(r => r.id === this.room)) this.room = 0
      } catch { this.error = true; this.data = null; this.openRoomId = null }
      finally { this.busy = false }
    },
    async check(row, status) {
      const d = this.data, kind = this.shift, stay = row.stay_id
      if (!d?.operate || this.tab !== 'residents' || d.day !== d.today || !stay ||
          this.busy || this.checking[stay] || !results.includes(status)) return
      const previous = row.marks[kind], id = row.check_ids?.[kind]
      if (previous === status || (previous && (!results.includes(previous) || !id))) return
      this.checking[stay] = status
      try {
        const result = previous
          ? await api.put('/dormitory/checks/' + id, { previous, status })
          : await api.post('/dormitory/records', { stay_id: stay, day: d.day, kind, status })
        row.marks[kind] = status
        row.check_ids = { ...row.check_ids, [kind]: result.id }
      } catch {
        // 请求封装已提示失败，重新读取可恢复网络中断或其他人已查寝的状态。
      } finally {
        delete this.checking[stay]
        if (!Object.keys(this.checking).length && !this.busy && this.data) {
          // 保持列表、滚动位置和其他行可用，旧响应不能覆盖下一次登记。
          const current = ++revision
          try {
            const data = await api.get('/dormitory/overview', { day: this.data.day })
            if (current === revision && !Object.keys(this.checking).length) this.data = data
          } catch { /* 保留已成功登记的结果 */ }
        }
      }
    },
    async openStaff(action, room, slot) {
      const data = this.data
      if (!data?.operate || this.tab !== 'rooms' || this.loadingStaff || this.saving || this.dialog) return
      const titles = { assign: '教职工分床', bind: '关联教职工账号', move: '教职工调寝', checkout: '教职工退宿' }
      const form = { action }
      const fields = []
      const pick = (key, label, options) => fields.push({ key, label, type: 'select', options })
      const available = data.rooms.filter(r => r.free.length)
      const needsBed = action === 'assign' || action === 'move'
      if (needsBed && !available.length) return notify('暂无可分配的空床')
      if (slot) {
        Object.assign(form, { source_room_id: room.id, source_bed: slot.bed, previous: slot.ref })
      }
      if (action === 'assign' || action === 'bind') {
        this.loadingStaff = true
        try {
          const staff = await api.get('/dormitory/staff-options')
          if (this.data !== data || this.tab !== 'rooms' || this.dialog) return
          if (!staff.length) return notify('暂无未分床的在职教职工')
          const names = staff.map(s => s.name + ' · ' + s.role)
          pick('staff_id', '教职工', staff.map((s, i) => option(s.id, names[i] +
            (names.indexOf(names[i]) === names.lastIndexOf(names[i]) ? '' : ' · 编号 ' + s.id))))
        } catch { return }
        finally { this.loadingStaff = false }
      }
      if (needsBed) {
        pick('room_id', '目标房间', available.map(r => option(r.id, r.name + ' · 空 ' + r.free.length + ' 床')))
        pick('bed', '床位', [])
      }
      const location = slot ? room.name + ' · ' + slot.bed + '床 · ' + slot.name + '。' : ''
      const note = { checkout: '确认退宿后，原床位将立即开放分配。', bind: '请核对本人身份，关联后保留原床位。',
        assign: '教职工不参与午查和晚查。已在名单中的人员请在原床位关联账号。', move: '调寝后原床位将自动释放，教职工仍免查。' }
      this.dialog = { action: 'staff', title: titles[action], context: location + note[action],
        method: 'post', path: '/dormitory/staff-beds' }
      this.fields = fields
      this.form = form
      if (action === 'assign' && room?.free.length) this.set('room_id', room.id)
    },
    open(action, row = {}) {
      const d = this.data
      if (['building', 'manager', 'room'].includes(action) && !d.setup) return
      let path = 'records', method = 'post', form = {}, fields = []
      const add = (key, label, type = 'text', options = [], optional = false) => fields.push({ key, label, type, options, optional })
      const pick = (key, label, options, optional) => add(key, label, 'select', options, optional)
      if (action === 'batch') {
        const students = this.remaining
        if (!students.length) return
        path = 'room-checks'
        form = { room_id: this.room, day: d.today, kind: this.shift, stay_ids: students.map(s => s.stay_id) }
        row.name = this.roomTitle + ' · ' + this.shiftLabel + '，确认以下 ' + students.length + ' 人在寝'
        row.note = students.map(s => s.name).join('、')
      } else if (action === 'correct') {
        path = 'checks/' + row.id
        method = 'put'
        form.previous = row.status
        pick('status', labels[row.kind] + '（原记录为' + labels[row.status] + '）',
          choices(results))
        add('note', '更正原因', 'textarea')
      } else if (action === 'building' || action === 'manager') {
        path = 'buildings'
        if (row.id) {
          path += '/' + row.id
          method = 'put'
          form.name = row.name
          form.manager_id = row.manager_id
        } else add('name', '楼栋名称')
        pick('manager_id', '宿管老师', [option(null, '暂不分配'), ...d.managers], true)
      } else if (action === 'room') {
        path = 'rooms'
        pick('building_id', '楼栋', d.buildings)
        add('number', '房间号')
        form.capacity = 4
      } else if (['move', 'checkout', 'transfer'].includes(action)) {
        path = 'moves'
        form = { student_id: row.id, stay_id: row.stay_id }
        if (action === 'transfer') {
          path = 'transfers'
          form = { stay_id: row.stay_id }
        }
        if (action !== 'checkout') {
          const available = this.bedRooms.filter(r => r.free.length)
          if (!available.length) return notify('暂无空床，请联系德育主任')
          pick('room_id', '目标房间', available)
          pick('bed', '床位', [])
          if (action === 'transfer') add('note', '调宿说明', 'textarea', [], true)
        }
      } else if (verbs[action]) {
        path += '/' + row.id
        method = 'put'
        form.status = action
        if (action !== 'cancelled') add('reply', action === 'explain' ? '请假理由' : '处理反馈', 'textarea', [], action === 'approved')
      } else {
        form = { day: d.today, kind: action }
        if (action === 'hygiene') {
          form.room_id = row.id
          pick('status', '检查结果', choices(['passed', 'failed']))
        } else form.stay_id = row.stay_id
        if (action === 'leave') {
          form.through = d.today
          add('day', '离寝日期', 'date')
          add('through', '请假截至日期（含当天）', 'date')
        }
        add('note', '情况说明', 'textarea', [], action === 'hygiene')
      }
      this.dialog = { action, title: action === 'move' && row.stay_id ? '调寝' : verbs[action] || labels[action],
        context: [row.name, row.location, row.day, checkKinds.includes(row.kind) && labels[row.kind], row.applicant, row.note,
          action === 'room' && '每间 4 个床位，床号为 1 至 4',
          action === 'transfer' && '德育主任批准后自动换床',
          row.kind === 'transfer' && action === 'approved' && '批准后立即换床'].filter(Boolean).join(' · '), path: '/dormitory/' + path, method }
      this.form = form
      this.fields = fields
    },
    get bedRooms() { return this.data.head ? this.data.free_rooms : this.data.rooms },
    set(key, value) {
      this.form[key] = value
      if (key === 'room_id') {
        this.form.bed = null
        this.fields.find(f => f.key === 'bed').options = this.bedRooms.find(r => r.id === value).free.map(n => option(n, n + '床'))
      }
    },
    async save() {
      if (this.saving || !this.dialog) return
      const { path, method, action } = this.dialog
      const missing = this.fields.find(f => !f.optional && !String(this.form[f.key] ?? '').trim())
      if (missing) return notify('请填写' + missing.label)
      this.saving = true
      try {
        const result = await api[method](path, this.form)
        this.dialog = null
        const saved = { transfer: '已提交德育主任审批，原床位保留', explain: '请假理由已汇总' }
        const staffSaved = { assign: '教职工已分床', bind: '已关联教职工账号', move: '调寝成功，原床位已释放', checkout: '退宿成功，床位已释放' }
        if (action === 'staff') notify(staffSaved[this.form.action])
        else notify(action === 'batch' ? '已登记 ' + result.count + ' 人' : saved[action] || '已保存')
        if (['leave', 'discipline', 'hygiene', 'transfer'].includes(action)) this.select('records')
        await this.load(this.data.day)
      } catch { /* 两端已有统一错误提示，保留表单供修正 */ }
      finally { this.saving = false }
    },
  }
}

// 档案和月评都按所选学生及月份读取，快速切换学生时丢弃迟到的响应。
export function watchReference(props, watch, summary, get) {
  watch(() => [props.student, props.month], async ([id, month], _, cleanup) => {
    let active = true
    cleanup(() => { active = false })
    summary.value = ''
    if (!id || month === '') return
    try {
      const data = await get({ student_id: id, ...(month ? { day: month + '-01' } : {}) })
      const student = data.students[0]
      if (active && student && (student.stay_id || Object.keys(student.stats).length)) {
        summary.value = [student.location && '现住 ' + student.location,
          data.day.slice(0, 7) + ' 住宿参考', reference(student)].filter(Boolean).join('　')
      }
    } catch {
      if (active) summary.value = '住宿参考暂不可用'
    }
  }, { immediate: true })
}
