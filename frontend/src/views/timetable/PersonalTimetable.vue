<template>
  <section class="personal-schedule">
    <div class="controls">
      <el-select v-model="selectedClass" class="class-filter" clearable filterable placeholder="全部班级" aria-label="筛选班级">
        <el-option v-for="[key, name] in classes" :key="key" :value="key" :label="name" />
      </el-select>
      <el-select v-model="selectedDay" class="day-filter" clearable placeholder="全部星期" aria-label="筛选星期">
        <el-option v-for="day in weekdays" :key="day.value" :value="day.value" :label="day.label" />
      </el-select>
      <el-button v-if="selectedClass || selectedDay" link type="primary" @click="reset">重置筛选</el-button>
      <span class="count" aria-live="polite">共 <b>{{ lessons.length }}</b> 节课</span>
    </div>

    <el-empty v-if="!loading && !lessons.length" :description="entries.length ? '所选班级和星期暂无课程' : '暂无课程安排'" />
    <template v-else-if="lessons.length">
      <table v-if="!selectedDay" class="week" aria-label="个人周课表">
        <thead>
          <tr>
            <th scope="col">节次 / 时间</th>
            <th v-for="day in days" :key="day.value" scope="col" :class="{ today: day.value === today }">
              {{ day.label }} <small>{{ day.lessons.length }} 节</small>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="slot in slots" :key="slot.period">
            <th scope="row">
              {{ slot.title }}
              <span class="time">{{ slot.time }}</span>
            </th>
            <td v-for="day in days" :key="day.value" :class="{ today: day.value === today }">
              <div v-for="lesson in slot.byDay[day.value]" :key="lesson.id" class="lesson">
                <strong>{{ lesson.subject }}</strong>
                <span>{{ lesson.class_name }}</span>
              </div>
            </td>
          </tr>
        </tbody>
      </table>

      <div class="agenda" :class="{ single: selectedDay }">
        <section v-for="day in days.filter(item => item.lessons.length)" :key="day.value">
          <h2>{{ day.label }} <small>{{ day.lessons.length }} 节</small></h2>
          <div v-for="lesson in day.lessons" :key="lesson.id" class="agenda-row">
            <div class="period">{{ lesson.title }}<span class="time">{{ lesson.time }}</span></div>
            <div class="lesson">
              <strong>{{ lesson.subject }}</strong>
              <span>{{ lesson.class_name }}</span>
            </div>
          </div>
        </section>
      </div>
    </template>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  entries: { type: Array, required: true },
  weekdays: { type: Array, required: true },
  periodTimes: { type: Object, required: true },
  loading: Boolean,
})
const today = new Date().getDay() || 7
const selectedClass = ref()
const selectedDay = ref()
const classKey = row => row.class_id ?? row.class_name
const classes = computed(() => Array.from(new Map(props.entries.map(row => [classKey(row), row.class_name]))))
function reset() {
  selectedClass.value = undefined
  selectedDay.value = undefined
}

// 早读、周测等导入时段的编号可能大于 12，按实际时间插入常规节次之间。
const lessons = computed(() => props.entries
  .filter(row => (!selectedClass.value || classKey(row) === selectedClass.value)
    && (!selectedDay.value || row.weekday === selectedDay.value))
  .map(row => {
    const time = row.start_time ? row : props.periodTimes[row.period]
    return {
      ...row,
      title: row.period <= 12 ? `第 ${row.period} 节` : '其他时段',
      start: time?.start_time || '99:99',
      time: time?.start_time && time.end_time ? `${time.start_time}–${time.end_time}` : '',
    }
  })
  .sort((a, b) => a.start.localeCompare(b.start) || a.period - b.period))
const days = computed(() => props.weekdays.map(day => ({
  ...day, lessons: lessons.value.filter(row => row.weekday === day.value),
})))
const slots = computed(() => {
  const periods = new Map()
  for (const row of lessons.value) {
    if (!periods.has(row.period)) {
      periods.set(row.period, { period: row.period, title: row.title, time: row.time, byDay: {} })
    }
    const { byDay } = periods.get(row.period)
    // 同节的并行课、隔周课都要保留。
    if (!byDay[row.weekday]) byDay[row.weekday] = []
    byDay[row.weekday].push(row)
  }
  return [...periods.values()]
})
</script>

<style scoped>
.personal-schedule {
  container-type: inline-size;
  min-height: 180px;
  background: var(--surface);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
}
.controls { display:flex; align-items:center; flex-wrap:wrap; gap:10px; padding:14px 16px; }
.class-filter { width:190px; }
.day-filter { width:130px; }
.count { margin-left:auto; font-size:13px; color:var(--ink-2); }
.count b { color:var(--ink); font-size:16px; }
.week { border-spacing:0; table-layout:fixed; width:100%; }
.week th, .week td { border-top:1px solid var(--line); padding:8px; text-align:center; }
.week th { color:var(--ink-2); font-size:13px; background:var(--surface-soft); }
.week thead th { position:sticky; top:0; z-index:1; padding:12px 4px; background:#eff4fa; }
.week thead th:first-child { width:106px; }
.week thead .today { background:var(--brand-soft); color:var(--brand-strong); box-shadow:inset 0 -2px var(--brand); }
.week td { border-left:1px solid var(--line); }
.week td.today { background:#f5f9ff; }
.week tbody tr:hover td { background:var(--brand-soft); }
small { font-weight:400; color:#607087; margin-left:4px; font-size:12px; }
.time { display:block; font-size:12px; font-weight:400; color:#607087; margin-top:3px; font-variant-numeric:tabular-nums; }
.lesson { line-height:1.45; overflow-wrap:anywhere; }
.lesson strong { display:block; color:#173b62; }
.lesson span { display:block; font-size:13px; color:var(--ink-2); }
.lesson + .lesson { border-top:1px dashed var(--line-strong); padding-top:6px; margin-top:6px; }
.agenda { display:none; }
.agenda.single { display:block; }
.agenda h2 { margin:0; padding:10px 16px; font-size:14px; background:var(--brand-soft); color:var(--brand-strong); }
.agenda-row { display:grid; grid-template-columns:130px 1fr; align-items:center; padding:10px 16px; border-top:1px solid var(--line); }
.period { font-size:13px; font-weight:600; color:var(--ink-2); }
.agenda .lesson { display:grid; grid-template-columns:1fr 1fr; gap:12px; align-items:center; }
@container (max-width: 830px) {
  .week thead th:first-child { width:90px; }
  .week th, .week td { padding:7px 3px; }
  .week thead small { display:block; margin:2px 0 0; }
  .week .lesson strong { font-size:13px; }
  .week .lesson span { font-size:12px; }
}
@container (max-width: 675px) {
  .week { display:none; }
  .agenda { display:block; }
}
@container (max-width: 520px) {
  .controls { padding:12px; gap:8px; }
  .class-filter { flex:1; min-width:95px; }
  .day-filter { width:100px; }
  .agenda-row { grid-template-columns:96px 1fr; padding:10px 12px; }
  .agenda .lesson { display:block; }
  .agenda h2 { padding:10px 12px; }
}
@container (max-width: 230px) {
  .class-filter, .day-filter { flex:1 1 100%; }
  .agenda-row { grid-template-columns:1fr; gap:4px; }
  .period .time { display:inline; margin-left:6px; }
}
</style>
