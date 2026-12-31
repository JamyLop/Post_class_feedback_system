import test from 'node:test'
import assert from 'node:assert/strict'
import { attendanceReport, drawAttendance } from '../../frontend/src/dormitory/attendance.js'
import { workspace } from '../../frontend/src/dormitory/workspace.js'

const day = '2026-12-28'
const sample = {
  scope: '全校', day, include_day: true,
  rows: [[6, 0, 1], [18, 0, 3], [14, 1, 0], [19, 2, 0], [17, 0, 0], [8, 1, 0],
    [12, 0, 0], [10, 1, 1], [5, 0, 0]].map(([expected, day, leave], index) => ({
    name: '示范' + (index + 1) + '班', expected, day, leave, actual: expected - day - leave,
    late: Number(index === 2), unchecked: 0, absent: 0, absent_names: [],
    leave_names: Array(leave).fill('同学甲'), late_names: index === 2 ? ['同学乙'] : [],
  })),
}

test('按样表汇总，晚到不重复增减实到，图片保留多位老师及长备注', () => {
  const report = attendanceReport(sample, '2026-12-29')
  assert.equal(report.title, '易飞特菁英全日制12月28日出勤表')
  assert.equal(report.filename, '易飞特菁英全日制晚查出勤表-2026-12-28.png')
  assert.match(report.footer, /走读按现有登记/)
  assert.deepEqual(report.total, {
    label: '总计', expected: 109, actual: 99, day: 5, late: 1, leave: 5, absent: 0, unchecked: 0, note: '',
  })
  assert.equal(report.rows[2].note, '同学乙晚到')
  const output = []
  const ctx = {
    measureText: text => ({ width: text.length * 31 }), scale() {}, fillRect() {},
    fillText: (text, x, y) => output.push({ text, x, y }),
  }
  const canvas = { getContext: () => ctx }
  report.rows[0].label = '易二（1）班（赵老师）（林老师）'
  report.rows[0].note += '，周六下午到校'.repeat(12) + '\n核对完成'
  drawAttendance(canvas, report)
  assert.equal(output[0].text, report.title)
  assert.deepEqual(output.slice(1, 8).map(o => o.text), ['班级', '应到', '实到', '走读', '晚到', '请假', '备注'])
  assert.ok(output.some(o => o.text === '（林老师）'))
  assert.ok(output.some(o => o.text === '核对完成'))
  assert.ok(output.every(o => o.y > 0 && o.y < canvas.height))
})

test('整日导出不受筛选影响，修改仅用于本次预览，家庭端和未来日期不可导出', async () => {
  const requests = []
  const vm = workspace({ get: async (...args) => { requests.push(args); return sample } }, assert.fail)
  vm.data = { day, today: day }
  vm.search = '某同学'
  vm.room = 3
  await vm.previewReport(() => 'first')
  vm.report.rows[0].note = '下午到校'
  await vm.previewReport(r => r.rows[0].note)
  assert.equal(vm.image, '下午到校')
  vm.closeReport()
  assert.equal(vm.image, '')
  vm.data.family = true
  await vm.previewReport(assert.fail)
  vm.data = { day: '2026-12-29', today: day }
  await vm.previewReport(assert.fail)
  assert.deepEqual(requests, [['/dormitory/attendance', { day, kind: 'evening' }]])
})

test('按时段导出，午查有独立标题、页脚和文件名，切换后清空旧预览', async () => {
  const vm = workspace({ get: async (_, { kind }) => ({ ...sample, kind }) }, assert.fail)
  vm.data = { day, today: day }
  vm.selectShift('noon')
  await vm.previewReport(report => report.title)
  assert.match(vm.image, /午查/)
  assert.match(vm.report.footer, /午查/)
  assert.match(vm.report.filename, /午查/)
  vm.selectShift('evening')
  assert.equal(vm.report, null)
  assert.equal(vm.image, '')
  await vm.previewReport(report => report.footer)
  assert.match(vm.image, /晚查/)
})

test('空名单、切换日期和旧预览响应不能保存错误图片', async () => {
  const messages = []
  const vm = workspace({ get: async () => ({ ...sample, rows: [] }) }, msg => messages.push(msg))
  vm.data = { day, today: day }
  await vm.previewReport(assert.fail)
  assert.match(messages[0], /暂无/)
  assert.equal(vm.report, null)
  vm.report = attendanceReport(sample, day)
  let finish
  const pending = vm.previewReport(() => new Promise(resolve => { finish = resolve }))
  vm.closeReport()
  finish('old')
  await pending
  assert.equal(vm.image, '')
  assert.equal(vm.report, null)
})

test('宿管按班绘制七列和总计，只显示所管楼栋人数，不带姓名或理由', () => {
  const report = attendanceReport({ day, scope: '所管楼栋', counts_only: true, include_day: false, rows: [
    { name: '优二（2）班（李老师）', expected: 18, actual: 14, day: 0, late: 1, leave: 2, absent: 1, unchecked: 1 },
    { name: '优二（1）班（王老师）', expected: 16, actual: 13, day: 0, late: 0, leave: 0, absent: 0, unchecked: 3 },
  ] }, '2026-12-29')
  assert.equal(report.editable, false)
  assert.equal(report.footer, '所管楼栋晚查 · 实到含晚到')
  const text = []
  const ctx = { measureText: s => ({ width: s.length * 31 }), scale() {}, fillRect() {},
    fillText: s => text.push(s) }
  drawAttendance({ getContext: () => ctx }, report)
  assert.deepEqual(text, [
    report.title, '班级', '应到', '实到', '走读', '晚到', '请假', '备注',
    '优二（1）班（王老师）', '16', '13', '', '', '', '未查 3 人',
    '优二（2）班（李老师）', '18', '14', '', '1', '2', '缺寝 1 人，未查 1 人',
    '总计', '34', '27', '0', '1', '2', '缺寝 1 人，未查 4 人', report.footer, day,
  ])
})

test('兼容旧版宿管合计，校级报表保留班主任填写的理由', () => {
  const report = attendanceReport({ day, scope: '所管楼栋', summary_only: true, expected: 36, actual: 31 }, day)
  const output = []
  const ctx = { measureText: text => ({ width: text.length * 31 }), scale() {}, fillRect() {},
    fillText: text => output.push(text) }
  drawAttendance({ getContext: () => ctx }, report)
  assert.deepEqual(output, [report.title, '应到', '实到', '36', '31', report.footer, day])
  const full = structuredClone(sample)
  full.rows[0].leave_names = ['同学甲（家中有事）']
  assert.equal(attendanceReport(full, day).editable, true)
  assert.match(attendanceReport(full, day).rows[0].note, /同学甲（家中有事）/)
})
