<template>
  <view>
    <button class="btn-preview" :loading="previewing" :disabled="previewing" @click="previewWeek">整周预览</button>
    <!-- #ifdef MP-WEIXIN -->
    <canvas id="week-canvas" class="week-canvas" type="2d" />
    <!-- #endif -->
  </view>
</template>

<script setup>
import { getCurrentInstance, onBeforeUnmount, ref } from 'vue'

const props = defineProps({ week: { type: Object, required: true } })
const owner = getCurrentInstance().proxy
const previewing = ref(false)
let active = true
onBeforeUnmount(() => { active = false })

async function previewWeek() {
  if (previewing.value) return
  const week = props.week
  if (!week.entries.length) return uni.showToast({ title: '本周暂无课程安排', icon: 'none' })
  previewing.value = true
  try {
    const image = await createWeekImage(week)
    // 导图期间可能切换班级、刷新列表或离开页面，不再打开旧班的图片。
    if (active && week === props.week) await uni.previewImage({ current: image, urls: [image] })
  } catch (_) {
    if (active && week === props.week) uni.showToast({ title: '课表预览失败，请重试', icon: 'none' })
  } finally {
    previewing.value = false
  }
}

const headers = ['节次', '周一', '周二', '周三', '周四', '周五', '周六', '周日']
const cellWidth = 192
const margin = 24
const width = cellWidth * headers.length + 2 * margin
const navy = '#253D61'
const ink = '#182337'
const muted = '#50637C'
const line = '#C7D2E0'

function weekSlots(entries, periodTimes) {
  const byPeriod = new Map()
  for (const row of entries) {
    const period = row.period
    if (!byPeriod.has(period)) {
      const time = row.start_time ? row : periodTimes.find(item => item.period === period)
      byPeriod.set(period, {
        period, start: time?.start_time, end: time?.end_time,
        days: Array.from({ length: 7 }, () => []),
      })
    }
    byPeriod.get(period).days[row.weekday - 1].push(row)
  }
  // 早读等导入时段的编号可能大于 12，应按实际时间插入常规节次。
  return [...byPeriod.values()].sort((a, b) =>
    (a.start || '99:99').localeCompare(b.start || '99:99') || a.period - b.period)
}

function drawWeekImage(canvas, { className, personal, entries, periodTimes }) {
  const ctx = canvas.getContext('2d')
  // 先用绘制时的字体测量。整行高度取七天中内容最多的一格，保留并行课程。
  function wrap(text, size, color, bold = false, maxWidth = cellWidth - 16) {
    const font = (bold ? 'bold ' : '') + size + 'px sans-serif'
    ctx.font = font
    const lines = []
    let part = ''
    for (const char of text || '') {
      if (part && ctx.measureText(part + char).width > maxWidth) {
        lines.push(part)
        part = ''
      }
      part += char
    }
    if (part) lines.push(part)
    return lines.map(value => ({ value, font, color, height: size + 10 }))
  }
  function block(lines) {
    return { lines, height: lines.reduce((sum, item) => sum + item.height, 0) + 24 }
  }
  function lesson(course) {
    // 较长的课名一行可排五个汉字，再长则按实测宽度换行。
    const subjectSize = course.subject.length > 4 ? 35 : 42
    return block([
      ...wrap(course.subject, subjectSize, ink, true),
      ...wrap(course.teacher_name, 34, muted),
      ...wrap(course.classroom, 30, muted),
    ])
  }
  const title = block(wrap(className, 54, ink, true, width - 520))
  const titleHeight = Math.max(124, title.height)
  const headerHeight = 88
  const rows = weekSlots(entries, periodTimes).map(({ period, start, end, days }) => {
    const time = [start, end].filter(Boolean).join('–')
    const label = period <= 12 ? '第' + period + '节' : (time ? '' : '时段' + period)
    const periodCell = block([...wrap(label, 36, navy, true), ...wrap(time, 28, muted)])
    const cells = [[periodCell], ...days.map(day => day.map(lesson))]
    const heights = cells.map(cell => cell.reduce((sum, item) => sum + item.height, 0))
    return { cells, heights, height: Math.max(136, ...heights) }
  })
  const height = titleHeight + headerHeight + rows.reduce((sum, row) => sum + row.height, 0) + margin
  // 特别长的课表等比缩放，控制临时画布内存，避免截去最后几节。
  const scale = Math.min(1, 4096 / height, Math.sqrt(4000000 / (width * height)))
  canvas.width = Math.ceil(width * scale)
  canvas.height = Math.ceil(height * scale)
  ctx.scale(scale, scale)
  ctx.textBaseline = 'middle'
  function fill(x, y, w, h, color) {
    ctx.fillStyle = color
    ctx.fillRect(x, y, w, h)
  }
  function write(item, x, centerY) {
    let y = centerY - (item.height - 24) / 2
    for (const text of item.lines) {
      ctx.font = text.font
      ctx.fillStyle = text.color
      ctx.fillText(text.value, x, y + text.height / 2)
      y += text.height
    }
  }
  fill(0, 0, width, height, '#FFFFFF')
  ctx.textAlign = 'left'
  write(title, margin, titleHeight / 2)
  ctx.textAlign = 'right'
  ctx.font = '36px sans-serif'
  ctx.fillStyle = navy
  ctx.fillText((personal ? '我的周课表' : '班级周课表') + ' · 共 ' + entries.length + ' 节', width - margin, titleHeight / 2)

  ctx.textAlign = 'center'
  fill(margin, titleHeight, width - 2 * margin, headerHeight, navy)
  ctx.font = 'bold 42px sans-serif'
  ctx.fillStyle = '#FFFFFF'
  headers.forEach((name, i) => ctx.fillText(name, margin + (i + 0.5) * cellWidth, titleHeight + headerHeight / 2))
  let y = titleHeight + headerHeight
  for (const row of rows) {
    row.cells.forEach((cell, i) => {
      const x = margin + i * cellWidth
      if (!i) fill(x, y, cellWidth, row.height, '#EDF1F7')
      fill(x, y, 2, row.height, line)
      let top = y + (row.height - row.heights[i]) / 2
      cell.forEach((item, index) => {
        if (index) fill(x + 16, top, cellWidth - 32, 2, line)
        write(item, x + cellWidth / 2, top + item.height / 2)
        top += item.height
      })
    })
    fill(width - margin - 2, y, 2, row.height, line)
    y += row.height
    fill(margin, y - 2, width - margin * 2, 2, line)
  }
}

async function getCanvas() {
  // #ifdef H5
  return document.createElement('canvas')
  // #endif
  // #ifdef MP-WEIXIN
  return new Promise(resolve => {
    uni.createSelectorQuery().in(owner).select('#week-canvas').fields({ node: true }).exec(result => resolve(result[0]?.node))
  })
  // #endif
}

async function createWeekImage(data) {
  const canvas = await getCanvas()
  if (!canvas) throw new Error('课表画布未就绪')
  try {
    drawWeekImage(canvas, data)
    // #ifdef H5
    return canvas.toDataURL('image/png')
    // #endif
    // #ifdef MP-WEIXIN
    return await new Promise((resolve, reject) => {
      wx.canvasToTempFilePath({
        canvas, fileType: 'png',
        width: canvas.width, height: canvas.height,
        destWidth: canvas.width, destHeight: canvas.height,
        success: result => resolve(result.tempFilePath),
        fail: reject,
      })
    })
    // #endif
  } finally {
    canvas.width = canvas.height = 1
  }
}
</script>

<style scoped>
.btn-preview { margin:0; padding:16rpx 24rpx; border-radius:8rpx; background:var(--mp-primary); color:#fff; font-size:26rpx; font-weight:600; line-height:1.45; }
.btn-preview::after { border:0; }
.week-canvas { position:fixed; left:-10px; top:0; width:1px; height:1px; pointer-events:none; }
</style>
