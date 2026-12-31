const columns = ['expected', 'actual', 'day', 'late', 'leave']
const fullWidths = [510, 116, 116, 116, 116, 116, 440]
const fullHeaders = ['班级', '应到', '实到', '走读', '晚到', '请假', '备注']

function countNotes(row) {
  return [row.absent && '缺寝 ' + row.absent + ' 人', row.unchecked && '未查 ' + row.unchecked + ' 人']
    .filter(Boolean).join('，')
}

export function attendanceReport(data, today) {
  const [, month, day] = data.day.split('-').map(Number)
  const shift = data.kind === 'noon' ? '午查' : '晚查'
  const title = '易飞特菁英全日制' + month + '月' + day + '日' + (data.kind === 'noon' ? shift : '') + '出勤表'
  // 兼容仍只提供宿管合计的旧服务端。
  if (data.summary_only) {
    return { title, day: data.day, footer: data.scope + shift, summaryOnly: true,
      total: { expected: data.expected, actual: data.actual }, filename: shift + '人数-' + data.day + '.png' }
  }
  const rows = data.rows.map(row => {
    if (data.counts_only) return { ...row, label: row.name, note: countNotes(row) }
    const notes = []
    for (const [key, label] of [['leave', '请假'], ['late', '晚到'], ['absent', '缺寝']]) {
      const names = row[key + '_names']
      if (names.length) notes.push(names.join('、') + label)
    }
    if (row.unchecked) notes.push('未查 ' + row.unchecked + ' 人')
    return { ...row, label: row.name, note: notes.join('，') }
  }).sort((a, b) => a.name.localeCompare(b.name, 'zh-CN', { numeric: true }))
  const total = { label: '总计', note: '' }
  for (const key of [...columns, 'unchecked', 'absent']) {
    total[key] = rows.reduce((sum, row) => sum + row[key], 0)
  }
  total.note = countNotes(total)
  let footer = data.scope + shift + ' · 实到含晚到'
  if (data.day !== today && data.include_day) footer += ' · 走读按现有登记'
  return { title, day: data.day, footer, rows, total, editable: !data.counts_only,
    filename: '易飞特菁英全日制' + shift + '出勤表-' + data.day + '.png' }
}

// 两端共用同一幅画布的布局。先测量完整班名、教师和备注，再逐行定高。
export function drawAttendance(canvas, report) {
  const ctx = canvas.getContext('2d')
  const widths = report.summaryOnly ? [400, 400] : fullWidths
  const headers = report.summaryOnly ? ['应到', '实到'] : fullHeaders
  const width = widths.reduce((sum, value) => sum + value, 0)
  function row(cells, size, bold, padding) {
    const font = (bold ? 'bold ' : '') + size + 'px sans-serif'
    ctx.font = font
    const lines = cells.map((cell, i) => {
      const result = []
      let line = ''
      // 双班主任换行时尽量保留完整括号，超长内容再逐字拆分。
      const limit = widths[i] - 32
      const parts = String(cell).split(/(（[^（）\n]+）)/)
      for (const part of parts) {
        if (part.startsWith('（') && line && ctx.measureText(line + part).width > limit) {
          result.push(line)
          line = ''
        }
        for (const char of part) {
          if (char === '\n' || (line && ctx.measureText(line + char).width > limit)) {
            result.push(line)
            line = ''
          }
          if (char !== '\n') line += char
        }
      }
      return [...result, line]
    })
    const step = size + 12
    const height = Math.max(...lines.map(list => list.length)) * step + padding
    return { font, lines, step, height }
  }
  const rows = [row(headers, 36, true, 18)]
  if (report.summaryOnly) {
    rows.push(row([report.total.expected, report.total.actual], 46, true, 44))
  } else for (const item of [...report.rows, report.total]) {
    const total = item === report.total
    const numbers = columns.map((key, i) => i < 2 || item[key] || total ? item[key] : '')
    rows.push(row([item.label.trim() || item.name, ...numbers, item.note.trim()], 31, total, 29))
  }
  const titleHeight = 86
  const tableHeight = rows.reduce((sum, r) => sum + r.height, titleHeight)
  const height = tableHeight + 60
  const scale = Math.min(1, 4096 / height, Math.sqrt(5000000 / (width * height)))
  canvas.width = Math.ceil(width * scale)
  canvas.height = Math.ceil(height * scale)
  ctx.scale(scale, scale)
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, canvas.width / scale, canvas.height / scale)
  ctx.fillStyle = '#b8cbee'
  ctx.fillRect(0, 0, width, titleHeight)
  ctx.textBaseline = 'middle'
  ctx.textAlign = 'center'
  ctx.fillStyle = '#102340'
  ctx.font = 'bold 44px sans-serif'
  ctx.fillText(report.title, width / 2, titleHeight / 2)
  const rule = (x, y, w, h) => {
    ctx.fillStyle = '#465770'
    ctx.fillRect(x, y, w, h)
  }
  let y = titleHeight
  rows.forEach(({ font, lines, step, height }, index) => {
    const total = index === rows.length - 1
    if (!index || total) {
      ctx.fillStyle = total ? '#e8effb' : '#f3f6fc'
      ctx.fillRect(0, y, width, height)
    }
    rule(0, y, width, 2)
    ctx.font = font
    let x = 0
    lines.forEach((cell, i) => {
      rule(x, y, 2, height)
      const left = index && ((!i && !total) || i === 6)
      ctx.textAlign = left ? 'left' : 'center'
      ctx.fillStyle = '#132640'
      const start = y + (height - (cell.length - 1) * step) / 2
      cell.forEach((text, j) => ctx.fillText(text, x + (left ? 16 : widths[i] / 2), start + j * step))
      x += widths[i]
    })
    y += height
  })
  rule(width - 2, titleHeight, 2, tableHeight - titleHeight)
  rule(0, tableHeight - 2, width, 2)
  ctx.font = '26px sans-serif'
  ctx.textAlign = 'left'
  ctx.fillStyle = '#445570'
  ctx.fillText(report.footer, 16, tableHeight + 30)
  ctx.textAlign = 'right'
  ctx.fillText(report.day, width - 16, tableHeight + 30)
}
