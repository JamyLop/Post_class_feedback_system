<template>
  <section class="dorm" v-loading="vm.busy">
    <header class="bar">
      <div>
        <h1>{{ d?.family ? '住宿服务' : '宿舍管理' }}</h1>
        <p v-if="d && !d.family">在住学生 {{ count }} 人<span v-if="d.rooms.length">　{{ d.rooms.length }} 间房　空床 {{ free }} 张</span></p>
        <p v-else-if="d?.request">住宿请假仅用于查寝登记，校内课程请假仍按原流程办理。</p>
      </div>
      <div class="tools">
        <el-radio-group v-if="d && !d.family" :model-value="vm.shift" aria-label="查寝时段"
          :disabled="vm.shiftDisabled" @change="kind => vm.selectShift(kind)">
          <el-radio-button v-for="s in vm.shifts" :key="s.id" :value="s.id">{{ s.name }}</el-radio-button>
        </el-radio-group>
        <el-date-picker v-if="d && !d.family" :model-value="d.day" type="date" value-format="YYYY-MM-DD"
          :clearable="false" :disabled="vm.busy" @update:model-value="day => vm.load(day)" />
        <el-button @click="vm.load(d?.day)">刷新</el-button>
        <el-button v-if="d && !d.family" type="primary" :loading="vm.exporting && !vm.report"
          :disabled="vm.exportDisabled" @click="vm.previewReport(renderReport)">导出{{ vm.shiftLabel }}出勤表</el-button>
      </div>
    </header>
    <el-alert v-if="vm.error" title="加载失败，请刷新重试" type="error" :closable="false" />
    <div class="sheet" v-if="d">
      <el-tabs :model-value="vm.tab" @tab-change="tab => vm.select(tab)">
        <el-tab-pane v-for="t in vm.tabs" :key="t.id" :name="t.id" :label="t.name" />
      </el-tabs>
      <div class="bar filters" v-if="vm.tab !== 'rooms' && !d.family">
        <div class="tools">
          <el-input v-model="vm.search" clearable placeholder="搜索姓名、班级或宿舍" />
          <el-select v-if="d.rooms.length && vm.tab !== 'directory'" v-model="vm.room" filterable>
            <el-option v-for="r in vm.roomOptions" :key="r.id" :label="r.name" :value="r.id" />
          </el-select>
        </div>
      </div>
      <div class="bar check-summary" v-if="(vm.tab === 'residents' || vm.tab === 'manage') && !d.family">
        <div class="summary-links">
          <strong>{{ vm.shiftLabel }}</strong>
          <button v-for="group in vm.progressItems" :key="group.id" type="button" aria-haspopup="dialog"
            :title="'查看' + group.name + '名单'" @click="vm.showDetail(group.id)">
            {{ group.name }} <b>{{ group.count }}</b><span aria-hidden="true">›</span>
          </button>
        </div>
        <el-button v-if="vm.remaining.length" type="primary" plain size="small" @click="vm.open('batch')">本寝其余正常（{{ vm.remaining.length }} 人）</el-button>
      </div>
      <template v-if="vm.tab === 'rooms' && d.operate">
        <div class="tools">
          <el-button type="primary" :loading="vm.loadingStaff" @click="vm.openStaff('assign')">教职工分床</el-button>
          <el-button v-if="d.setup" @click="vm.open('building')">新增楼栋</el-button>
          <el-button v-if="d.setup" :disabled="!d.buildings.length" @click="vm.open('room')">新增房间</el-button>
        </div>
        <div class="building" v-for="b in d.setup ? vm.buildings : []" :key="b.id">
          <strong>{{ b.name }}</strong>　{{ b.manager }}　<el-button link type="primary" @click="vm.open('manager', b)">分配宿管</el-button>
        </div>
      </template>
      <p v-if="vm.tab === 'reasons'" class="hint">当日{{ vm.shiftLabel }}请假 {{ vm.rows.length }} 人，待补理由 {{ vm.missingReasons }} 人。导出{{ vm.shiftLabel }}出勤表时自动带入已填理由。</p>
      <p v-if="vm.tab === 'records'" class="hint">{{ d.family ? '本月申请及未结事项' : '当日查寝、本月异常和其他事项，含跨月未结记录' }}</p>
      <p v-if="vm.tab === 'residents' && !d.family && d.day !== d.today" class="hint">按当前名单查阅所选日期。往期入住与退宿请看入住历史。</p>
      <section v-for="floor in floors" :key="floor.name" class="floor">
        <h2>{{ floor.name }}<small>{{ floor.rooms.length }} 间 · 学生 {{ floor.total }} 人</small></h2>
        <div class="room-grid">
          <button v-for="room in floor.rooms" :key="room.id" type="button" class="room-tile"
            aria-haspopup="dialog" @click="vm.openRoomId = room.id">
            <span class="room-number">{{ room.number }} 宿舍<span aria-hidden="true">›</span></span>
            <span class="room-count">学生 {{ room.total }} 人
              <span v-if="!room.total">{{ room.staffCount ? '免查' : '空房' }}</span>
              <span v-else-if="room.unchecked">未查 {{ room.unchecked }}</span>
              <span v-else class="complete">已查完</span>
            </span>
            <span v-if="room.staffCount" class="hint">教职工 {{ room.staffCount }} 人 · 免查</span>
            <span v-if="room.leave || room.abnormal" class="room-flags">
              <span v-if="room.leave">请假 {{ room.leave }}</span>
              <span v-if="room.abnormal">异常 {{ room.abnormal }}</span>
            </span>
          </button>
        </div>
      </section>
      <article v-for="item in vm.roomView ? [] : vm.visible" :key="vm.tab + item.row.id" class="line">
        <div class="person">
          <strong>{{ item.title }}</strong>
          <p>{{ item.subtitle }}</p>
        </div>
        <div v-if="item.detail" class="detail">{{ item.detail }}</div>
        <el-button v-if="item.canViewNight" link type="primary" @click="vm.showNight(item.row)">就寝历史</el-button>
        <el-tag v-if="item.badge && !item.quick" :type="item.warn ? 'warning' : 'info'" effect="light">{{ item.badge }}</el-tag>
        <div v-if="item.actions.length" class="tools">
          <el-button v-if="vm.tab === 'rooms' && d.operate && item.row.free.length" link type="primary"
            @click="vm.openStaff('assign', item.row)">教职工分床</el-button>
          <el-button v-for="a in item.actions" :key="a.id" :type="a.id === 'checkout' ? 'danger' : 'primary'"
            link size="small" @click="vm.open(a.id, item.row)">{{ a.name }}</el-button>
        </div>
        <template v-if="vm.tab === 'rooms' && d.operate">
          <div v-for="slot in item.row.staff_slots" :key="slot.bed" class="staff-slot">
            <span><strong>{{ slot.bed }}床　{{ slot.name }}</strong> · 教职工免查</span>
            <div class="tools">
              <el-button v-if="!slot.staff_id" link type="primary" @click="vm.openStaff('bind', item.row, slot)">关联账号</el-button>
              <el-button link type="primary" @click="vm.openStaff('move', item.row, slot)">调寝</el-button>
              <el-button link type="danger" @click="vm.openStaff('checkout', item.row, slot)">退宿</el-button>
            </div>
          </div>
        </template>
      </article>
      <el-empty v-if="!vm.rows.length && !floors.length" :description="empty">
        <el-button v-if="vm.emptyRosterAction" type="primary" @click="vm.select(vm.emptyRosterAction.id)">
          {{ vm.emptyRosterAction.name }}
        </el-button>
      </el-empty>
      <el-button v-if="!vm.roomView && vm.limit < vm.rows.length" @click="vm.limit += 40">显示更多（共 {{ vm.rows.length }} 条）</el-button>
    </div>
    <el-dialog :model-value="!!vm.report" :title="vm.editingNotes ? '编辑班级与备注' : '出勤表预览'"
      width="min(960px, 95vw)" top="6vh" append-to-body destroy-on-close @close="vm.closeReport()">
      <template v-if="vm.report">
        <p class="report-info">{{ vm.report.day }} · {{ vm.report.footer }}{{ vm.editingNotes ? '。班级、老师和备注仅修改本次图片。' : '。不受搜索和房间筛选影响。' }}</p>
        <div class="report-body">
          <template v-if="vm.editingNotes">
            <div v-for="item in vm.report.rows" :key="item.name" class="report-row">
              <el-input v-model="item.label" :aria-label="item.name + '班级及老师'" :placeholder="item.name" />
              <el-input v-model="item.note" :aria-label="item.name + '备注'" type="textarea" :autosize="{ minRows: 1, maxRows: 4 }" placeholder="可填写返校时间等" />
            </div>
          </template>
          <img v-else :src="vm.image" :alt="vm.report.title" />
        </div>
      </template>
      <template #footer>
        <el-button v-if="vm.editingNotes" type="primary" :loading="vm.exporting" @click="vm.previewReport(renderReport)">更新预览</el-button>
        <template v-else-if="vm.report">
          <el-button v-if="vm.report.editable" @click="vm.editingNotes = true">编辑班级与备注</el-button>
          <el-button type="primary" @click="saveReport">保存图片</el-button>
        </template>
      </template>
    </el-dialog>
    <el-dialog :model-value="!!roomDetail" :title="roomDetail?.title" width="min(720px, 94vw)" top="9vh"
      append-to-body destroy-on-close @update:model-value="vm.openRoomId = null">
      <template v-if="roomDetail">
        <div class="room-summary" aria-live="polite">
          {{ roomDetail.day }} {{ vm.shiftLabel }} · 学生 {{ roomDetail.members.length }} 人 ·
          {{ !roomDetail.members.length ? '无需查寝' : roomDetail.unchecked ? '未查 ' + roomDetail.unchecked + ' 人' : '已查完' }}
        </div>
        <div class="room-members">
          <article v-for="item in roomDetail.beds" :key="item.bed" class="line member" :class="{ match: item.match }">
            <div class="person">
              <strong>{{ item.bed }} 床　{{ item.row.name }}</strong>
              <p v-if="!item.nonStudent">{{ item.row.classes || '未填班级' }}</p>
              <p v-if="item.detail">{{ item.detail }}</p>
            </div>
            <el-button v-if="!item.nonStudent" link type="primary" @click="vm.showNight(item.row)">就寝历史</el-button>
            <div v-if="item.quick" class="tools check-buttons">
              <el-button v-for="a in item.actions" :key="a.id" :type="a.id === 'present' ? 'primary' : 'warning'"
                :plain="item.row.marks[vm.shift] !== a.id" :aria-pressed="item.row.marks[vm.shift] === a.id"
                :loading="vm.checking[item.row.stay_id] === a.id" :disabled="!!vm.checking[item.row.stay_id]"
                @click="vm.check(item.row, a.id)">{{ item.row.marks[vm.shift] === a.id ? '✓ ' : '' }}{{ a.name }}</el-button>
            </div>
            <template v-else>
              <el-tag v-if="item.badge" :type="item.warn ? 'warning' : 'info'">{{ item.badge }}</el-tag>
              <el-button v-for="a in item.actions" :key="a.id" link type="primary" @click="vm.open(a.id, item.row)">
                {{ a.name }}
              </el-button>
            </template>
          </article>
        </div>
      </template>
    </el-dialog>
    <el-dialog :model-value="!!detail" :title="detail?.title" width="min(760px, 94vw)" top="10vh"
      append-to-body destroy-on-close @update:model-value="vm.showDetail()">
      <template v-if="detail">
        <p class="detail-context">{{ detail.context }}</p>
        <div v-if="detail.total" class="detail-filters">
          <el-select v-model="vm.detailClass" filterable clearable aria-label="筛选班级" placeholder="全部班级" no-match-text="未找到班级">
            <el-option v-for="c in detail.classes" :key="c.id" :label="c.name" :value="c.id" />
          </el-select>
          <el-select v-model="vm.detailRoom" filterable clearable aria-label="筛选宿舍号" placeholder="全部宿舍" no-match-text="未找到宿舍">
            <el-option v-for="r in detail.rooms" :key="r.id" :label="r.name" :value="r.id" />
          </el-select>
          <el-button :disabled="!detail.filtered" @click="vm.resetDetailFilters()">重置</el-button>
        </div>
        <div v-if="detail.students.length" :key="detail.filterKey" class="detail-list">
          <table>
            <thead><tr><th>姓名 / 班级</th><th>宿舍 / 床号</th>
              <th class="current">{{ vm.shiftLabel }}</th><th>历史</th>
            </tr></thead>
            <tbody><tr v-for="s in detail.students" :key="s.id">
              <td><strong>{{ s.name }}</strong><small>{{ s.classes }}</small></td>
              <td>{{ s.location }}</td>
              <td class="current">{{ s.statusLabel }}</td>
              <td><el-button type="primary" link @click="vm.showNight(s)">就寝历史</el-button></td>
            </tr></tbody>
          </table>
        </div>
        <el-empty v-else :description="detail.filtered ? '没有符合筛选条件的学生' : '当前范围内暂无符合该状态的学生'" :image-size="72" />
      </template>
    </el-dialog>
    <el-dialog :model-value="!!night" :title="night?.name + ' · ' + vm.shiftLabel + '历史'" width="min(620px, 94vw)" top="8vh"
      append-to-body destroy-on-close @update:model-value="vm.showNight()">
      <template v-if="night">
        <div class="tools">
          <el-button v-for="r in vm.nightRanges" :key="r.id" :type="night.days === r.id ? 'primary' : 'default'"
            :aria-pressed="night.days === r.id" @click="vm.recentNights(r.id)">{{ r.name }}</el-button>
        </div>
        <div class="night-dates">
          <el-date-picker :model-value="night.start" aria-label="开始日期" :clearable="false" value-format="YYYY-MM-DD"
            @update:model-value="v => vm.changeNightDate('start', v)" />
          <span>至</span>
          <el-date-picker :model-value="night.end" aria-label="结束日期" :clearable="false" value-format="YYYY-MM-DD"
            @update:model-value="v => vm.changeNightDate('end', v)" />
        </div>
        <p v-if="night.busy" role="status">正在加载{{ vm.shiftLabel }}记录…</p>
        <p v-else-if="night.error">加载失败 <el-button link type="primary" @click="vm.loadNights(night.start, night.end, night.days)">重试</el-button></p>
        <template v-else-if="night.rows.length">
          <p class="night-totals"><span v-for="total in night.totals" :key="total">{{ total }}</span></p>
          <div class="detail-list nights">
            <table>
              <thead><tr><th>日期</th><th>宿舍 / 床号</th><th>{{ vm.shiftLabel }}</th></tr></thead>
              <tbody><tr v-for="r in night.rows" :key="r.index">
                <td>{{ r.day }}</td><td>{{ r.location }}</td>
                <td :class="{ abnormal: r.warn, muted: r.status === 'unchecked' }">{{ r.label }}</td>
              </tr></tbody>
            </table>
          </div>
        </template>
        <el-empty v-else description="所选日期内暂无住宿记录" :image-size="72" />
      </template>
    </el-dialog>
    <el-dialog :model-value="!!vm.dialog" :title="vm.dialog?.title" width="min(440px, 92vw)" append-to-body
      :close-on-click-modal="false" :before-close="close">
      <template v-if="vm.dialog">
        <p class="context">{{ vm.dialog.context }}</p>
        <el-alert v-if="vm.dialog.action === 'checkout'" type="warning" title="退宿将释放床位，清空档案宿舍号并撤销未到期住宿假条。" :closable="false" />
        <el-form label-position="top" @submit.prevent="vm.save()">
          <el-form-item v-for="f in vm.fields" :key="f.key" :label="f.label" :required="!f.optional">
            <el-select v-if="f.type === 'select'" :model-value="vm.form[f.key]" filterable @change="v => vm.set(f.key, v)">
              <el-option v-for="o in f.options" :key="o.id" :label="o.name" :value="o.id" />
            </el-select>
            <el-date-picker v-else-if="f.type === 'date'" v-model="vm.form[f.key]" type="date" value-format="YYYY-MM-DD" />
            <el-input v-else v-model="vm.form[f.key]" :type="f.type" :rows="3" maxlength="300" />
          </el-form-item>
        </el-form>
      </template>
      <template #footer><el-button @click="close">取消</el-button>
        <el-button :type="vm.form.action === 'checkout' ? 'danger' : 'primary'" :loading="vm.saving" @click="vm.save()">确认{{ vm.dialog?.title }}</el-button>
      </template>
    </el-dialog>
  </section>
</template>
<script setup>
import { computed, onMounted, reactive } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'
import { workspace } from './workspace'
import { drawAttendance } from './attendance'
const vm = reactive(workspace({ get: (url, params) => http.get(url, { params }), post: http.post, put: http.put },
  message => ElMessage.info(message)))
const d = computed(() => vm.data)
const floors = computed(() => vm.floors)
const roomDetail = computed(() => vm.roomDetail)
const night = computed(() => vm.night)
const detail = computed(() => vm.checkDetail)
const count = computed(() => d.value.students.filter(s => s.stay_id).length)
const free = computed(() => d.value.rooms.reduce((n, r) => n + r.free.length, 0))
const empty = computed(() => vm.tab === 'residents' && !count.value ? '暂无已分配床位' : '暂无符合条件的记录')
function close() { if (!vm.saving) vm.dialog = null }
function renderReport(report) {
  const canvas = document.createElement('canvas')
  drawAttendance(canvas, report)
  return canvas.toDataURL('image/png')
}
function saveReport() {
  const link = document.createElement('a')
  link.href = vm.image
  link.download = vm.report.filename
  link.click()
}
onMounted(() => vm.load())
</script>
<style scoped>
.report-info { margin: 0 0 12px; }
.report-body { max-height: 60vh; overflow: auto; }
.report-body img { display: block; width: 100%; }
.report-row { display: grid; grid-template-columns: 2fr 3fr; gap: 8px; align-items: start; margin: 0 0 16px; }
@media(max-width: 600px) { .report-row { grid-template-columns: 1fr; } }
.check-summary { background: #f4f7fb; padding: 4px 8px; border-radius: 8px; }
.floor + .floor { margin-top: 26px; }
.floor h2 { display: flex; flex-wrap: wrap; align-items: baseline; gap: 12px; font-size: 16px; margin: 0 0 12px; }
.floor small { font-size: 13px; color: #61718a; font-weight: 400; }
.room-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(164px, 1fr)); gap: 12px; }
.room-tile { display: flex; flex-direction: column; gap: 9px; padding: 15px 16px; color: inherit; background: #fff; font: inherit; border: 1px solid #dce5f0; border-radius: 8px; cursor: pointer; text-align: left; transition: background .15s, border-color .15s; }
.room-tile:hover, .room-tile:focus-visible { border-color: #2878f5; background: #f5f9ff; }
.room-number, .room-count { display: flex; width: 100%; justify-content: space-between; align-items: center; gap: 6px; overflow-wrap: anywhere; }
.room-number { font-size: 17px; font-weight: 600; }
.room-number span { color: #6283ae; font-size: 20px; line-height: 1; }
.room-count { font-size: 13px; color: #536b88; }
.room-count span { color: #195bb9; }
.room-count .complete { color: #087a52; }
.room-flags { display: flex; gap: 8px; font-size: 12px; color: #924907; }
.room-summary { color: #445269; margin: 0 0 12px; }
.room-members { max-height: 63vh; overflow-y: auto; overscroll-behavior: contain; }
.member { color: #172033; }
.member.match { background: #f0f6ff; }
.night-dates { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); align-items: center; gap: 6px; margin: 14px 0; }
.night-dates :deep(.el-date-editor) { width: 100%; }
.night-totals { display: flex; gap: 4px 16px; flex-wrap: wrap; margin: 0 0 12px; }
.night-totals span { white-space: nowrap; }
.nights { max-height: 48vh; }
.nights td:first-child, .nights td:last-child { white-space: nowrap; }
.abnormal { color: #a54c06; font-weight: 600; }
.muted { color: #6e7c91; }
.summary-links strong { padding: 0 8px; font-size: 14px; }
.summary-links { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; }
.summary-links button { display: inline-flex; align-items: center; gap: 6px; min-height: 36px; padding: 0 10px; color: #29568c; font: inherit; font-size: 14px; cursor: pointer; border-radius: 6px; background: transparent; border: 0; }
.summary-links button:hover, .summary-links button:focus-visible { background: #e1edff; color: #145bc3; }
.summary-links span { font-size: 18px; color: #6381a7; }
.detail-context { margin: 0 0 12px; overflow-wrap: anywhere; }
.detail-filters { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.3fr) auto; gap: 10px; margin-bottom: 14px; }
.detail-list { max-height: max(160px, calc(75vh - 150px)); overflow: auto; }
.detail-list table { width: 100%; border-spacing: 0; text-align: left; font-size: 14px; color: #24364c; }
.detail-list th, .detail-list td { padding: 12px; border-bottom: 1px solid #e4ebf4; }
.detail-list th { position: sticky; top: 0; background: #f4f7fb; white-space: nowrap; }
.detail-list small { display: block; margin-top: 3px; color: #61718a; font-size: 12px; }
.detail-list .current { color: #145bc3; font-weight: 600; background: #eef5ff; white-space: nowrap; }
.dorm { box-sizing: border-box; padding: clamp(12px, 2vw, 28px); max-width: 1320px; margin: auto; color: #172033; }
.bar, .tools, .line { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.bar { justify-content: space-between; margin-bottom: 20px; }
h1 { font-size: 24px; line-height: 1.4; margin: 0; }
p, .detail { font-size: 13px; line-height: 1.65; margin: 5px 0 0; color: #61718a; }
.tools { gap: 9px; }
.tools .el-button { margin: 0; }
.staff-slot { flex: 1 0 100%; box-sizing: border-box; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; padding: 10px 14px; border-radius: 8px; background: #f4f7fb; color: #536b88; font-size: 13px; }
.staff-slot strong { color: #24364c; font-size: 14px; }
.sheet { background: white; padding: 6px 24px 22px; border-radius: 12px; border: 1px solid #e2e9f3; }
.filters { margin: 5px 0 16px; }
.filters .el-input { width: 220px; }
.filters .el-select { width: 170px; }
.line { border-top: 1px solid #edf1f6; padding: 18px 0; gap: 18px; }
.person { min-width: 160px; font-size: 15px; flex: 1; }
.check-buttons { flex-wrap: nowrap; }
.check-buttons .el-button { min-width: 84px; height: 36px; padding: 0 10px; font-weight: 600; }
.check-buttons .el-button--primary.is-plain { color: #195bb9; background: #eff5ff; border-color: #bed6fa; }
.check-buttons .el-button--warning.is-plain { color: #904805; background: #fff7eb; border-color: #f1ce9d; }
.check-buttons .el-button.is-plain:hover { border-color: currentColor; }
.check-buttons .el-button.is-plain:active, .check-buttons .el-button.is-loading { background: #d2e6ff; }
.check-buttons .el-button--warning.is-plain:active, .check-buttons .el-button--warning.is-loading { background: #ffe2b4; }
.check-buttons .el-button[aria-pressed="true"] { color: white; background: #087a52; border-color: #087a52; }
.check-buttons .el-button--warning[aria-pressed="true"] { background: #aa5706; border-color: #aa5706; }
.detail { flex: 1 1 160px; margin: 0; }
.line, .context { overflow-wrap: anywhere; }
.building, .hint { padding: 12px 0; font-size: 14px; }
.context { margin: 0 0 18px; }
@media(max-width: 700px) {
  .room-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .room-tile { padding: 12px 10px; }
  .room-number { font-size: 15px; }
  .member .person { min-width: 120px; }
  .night-totals { display: grid; grid-template-columns: repeat(3, auto); gap: 4px; }
  .night-dates :deep(.el-input__wrapper) { padding: 0 5px; font-size: 12px; }
  .summary-links button { padding: 0 5px; gap: 3px; min-height: 40px; }
  .detail-filters { gap: 6px; }
  .detail-filters .el-button { padding: 0 9px; }
  .detail-list th, .detail-list td { padding: 10px 5px; font-size: 13px; }
  .sheet { padding: 6px 14px 16px; } .line { gap: 10px; }
  .check-buttons { width: 100%; }
  .check-buttons .el-button { flex: 1; height: 42px; }
}
</style>
