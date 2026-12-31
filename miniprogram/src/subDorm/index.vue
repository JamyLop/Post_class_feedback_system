<template>
  <view class="page">
    <WorkspaceLink />
    <LoadState :loading="vm.busy && !d" :error="vm.error ? '请检查网络后重试' : ''" @retry="vm.load()" />
    <template v-if="d">
      <view class="heading">
        <text class="title">{{ d.family ? '住宿服务' : '宿舍管理' }}</text>
        <picker v-if="!d.family" mode="date" :value="d.day" @change="vm.load($event.detail.value)">
          <text class="blue">{{ d.day }} ▾</text>
        </picker>
      </view>
      <view v-if="!d.family" class="shift-tools">
        <view class="shift-options">
          <button v-for="s in vm.shifts" :key="s.id" :class="{primary:vm.shift===s.id}"
            :disabled="vm.shiftDisabled" @click="vm.selectShift(s.id)">{{ s.name }}</button>
        </view>
        <button class="export" :disabled="vm.exportDisabled" :loading="vm.exporting && !vm.report"
          @click="vm.previewReport(renderReport)">导出{{ vm.shiftLabel }}出勤表</button>
      </view>
      <text v-if="d.family && d.request" class="note">住宿请假仅用于查寝登记，课程请假仍按原流程办理。</text>
      <scroll-view scroll-x class="tabs" :show-scrollbar="false">
        <text v-for="t in vm.tabs" :key="t.id" class="tab" :class="{active:vm.tab===t.id}" @click="vm.select(t.id)">{{ t.name }}</text>
      </scroll-view>
      <view v-if="vm.tab !== 'rooms' && !d.family" class="filters">
        <input v-model="vm.search" placeholder="姓名、班级或宿舍" class="search" />
        <picker v-if="d.rooms.length && vm.tab !== 'directory'" class="room-picker" :range="vm.roomOptions" range-key="name" @change="vm.room = vm.roomOptions[$event.detail.value].id">
          <text class="blue">{{ vm.roomTitle }} ▾</text>
        </picker>
      </view>
      <view v-if="(vm.tab==='residents' || vm.tab==='manage') && !d.family">
        <view class="summary-links">
          <text class="name">{{ vm.shiftLabel }}</text>
          <button v-for="group in vm.progressItems" :key="group.id" @click="vm.showDetail(group.id)">
            {{ group.name }} {{ group.count }} ›
          </button>
        </view>
        <button v-if="vm.remaining.length" @click="vm.open('batch')">本寝其余正常（{{ vm.remaining.length }} 人）</button>
      </view>
      <text v-if="vm.tab==='reasons'" class="note">当日{{ vm.shiftLabel }}请假 {{ vm.rows.length }} 人，待补理由 {{ vm.missingReasons }} 人。理由随出勤表导出。</text>
      <text v-if="vm.tab==='records'" class="note">{{ d.family ? '本月申请及未结事项' : '当日查寝、本月异常和其他事项，含跨月未结记录' }}</text>
      <text v-if="vm.tab==='residents' && !d.family && d.day!==d.today" class="note">当前名单仅显示所选日期的查寝结果，往期入住请看入住历史。</text>
      <view v-if="vm.tab === 'rooms' && d.operate" class="card">
        <button class="primary" :loading="vm.loadingStaff" @click="vm.openStaff('assign')">教职工分床</button>
        <template v-if="d.setup">
        <view class="actions">
          <button @click="vm.open('building')">新增楼栋</button>
          <button :disabled="!d.buildings.length" @click="vm.open('room')">新增房间</button>
        </view>
        <view class="heading" v-for="b in vm.buildings" :key="b.id">
          <text>{{ b.name }} · {{ b.manager }}</text><text class="blue" @click="vm.open('manager',b)">分配宿管</text>
        </view>
        </template>
      </view>
      <view v-for="floor in floors" :key="floor.name" class="floor">
        <view class="row">
          <text class="name">{{ floor.name }}</text>
          <text class="badge">{{ floor.rooms.length }} 间 · 学生 {{ floor.total }} 人</text>
        </view>
        <view class="room-grid">
          <button v-for="room in floor.rooms" :key="room.id" class="room-tile" @click="vm.openRoomId = room.id">
            <view class="row name"><text>{{ room.number }} 宿舍</text><text class="badge">›</text></view>
            <view class="row badge">
              <text>学生 {{ room.total }} 人</text>
              <text v-if="!room.total">{{ room.staffCount ? '免查' : '空房' }}</text>
              <text v-else-if="room.unchecked" class="blue">未查 {{ room.unchecked }}</text>
              <text v-else class="complete">已查完</text>
            </view>
            <view v-if="room.staffCount" class="badge">教职工 {{ room.staffCount }} 人 · 免查</view>
            <view v-if="room.leave || room.abnormal" class="row badge warn">
              <text v-if="room.leave">请假 {{ room.leave }}</text>
              <text v-if="room.abnormal">异常 {{ room.abnormal }}</text>
            </view>
          </button>
        </view>
      </view>
      <view v-for="item in listItems" :key="item.row.id" class="card">
        <view class="row">
          <text class="name">{{ item.title }}</text>
          <text class="badge" v-if="item.badge && !item.quick" :class="{warn:item.warn}">{{ item.badge }}</text>
        </view>
        <view class="row">
          <text class="note">{{ item.subtitle }}</text>
          <button v-if="item.canViewNight" class="night-link" @click="vm.showNight(item.row)">就寝历史 ›</button>
        </view>
        <text v-if="item.detail" class="detail">{{ item.detail }}</text>
        <view v-if="item.actions.length" class="actions">
          <button v-if="vm.tab === 'rooms' && d.operate && item.row.free.length" @click="vm.openStaff('assign',item.row)">教职工分床</button>
          <button v-for="a in item.actions" :key="a.id" :class="{danger:a.id==='checkout'}"
            @click="vm.open(a.id, item.row)">{{ a.name }}</button>
        </view>
        <template v-if="vm.tab === 'rooms' && d.operate">
          <view v-for="slot in item.row.staff_slots" :key="slot.bed" class="staff-slot">
            <view class="row"><text class="name">{{ slot.bed }}床　{{ slot.name }}</text><text class="badge">教职工免查</text></view>
            <view class="actions">
              <button v-if="!slot.staff_id" @click="vm.openStaff('bind',item.row,slot)">关联账号</button>
              <button @click="vm.openStaff('move',item.row,slot)">调寝</button>
              <button class="danger" @click="vm.openStaff('checkout',item.row,slot)">退宿</button>
            </view>
          </view>
        </template>
      </view>
      <view v-if="!vm.rows.length && !floors.length" class="empty">
        <text>{{ vm.tab === 'residents' ? '暂无符合条件的住宿学生' : '暂无记录' }}</text>
        <button v-if="vm.emptyRosterAction" @click="vm.select(vm.emptyRosterAction.id)">{{ vm.emptyRosterAction.name }}</button>
      </view>
      <button v-if="!vm.roomView && vm.rows.length > vm.limit" @click="vm.limit+=40">显示更多</button>
    </template>
    <!-- #ifdef MP-WEIXIN -->
    <canvas id="attendance-canvas" type="2d" class="attendance-canvas" />
    <!-- #endif -->
    <view v-if="vm.report" class="mask" @click="vm.closeReport()">
      <view class="panel roster" @click.stop>
        <view class="row">
          <text class="title">{{ vm.editingNotes ? '编辑班级与备注' : '出勤表预览' }}</text>
          <button @click="vm.closeReport()">关闭</button>
        </view>
        <text class="note">{{ vm.report.day }} · {{ vm.report.footer }}</text>
        <text class="note">{{ vm.editingNotes ? '班级、老师和备注仅修改本次图片。' : '不受搜索和房间筛选影响，点图可放大。' }}</text>
        <scroll-view scroll-y class="report-view" :key="vm.editingNotes">
          <template v-if="vm.editingNotes">
            <view v-for="(item, i) in vm.report.rows" :key="item.name" class="field">
              <input v-model="vm.report.rows[i].label" class="control" :maxlength="-1" :placeholder="item.name" />
              <textarea v-model="vm.report.rows[i].note" class="control" auto-height :maxlength="-1" placeholder="可填写返校时间等" />
            </view>
          </template>
          <image v-else :src="vm.image" mode="widthFix" class="report-image" @click="zoomReport" />
        </scroll-view>
        <view class="actions">
          <button v-if="vm.editingNotes" class="primary" :loading="vm.exporting" @click="vm.previewReport(renderReport)">更新预览</button>
          <template v-else>
            <button v-if="vm.report.editable" @click="vm.editingNotes = true">编辑班级与备注</button>
            <button class="primary" :loading="savingImage" :disabled="savingImage" @click="saveReport">保存图片</button>
          </template>
        </view>
      </view>
    </view>
    <view v-if="roomDetail" class="mask" @click="vm.openRoomId = null">
      <view class="panel roster" @click.stop>
        <view class="row">
          <text class="title">{{ roomDetail.title }}</text>
          <button @click="vm.openRoomId = null">关闭</button>
        </view>
        <text class="note">{{ roomDetail.day }} {{ vm.shiftLabel }} · 学生 {{ roomDetail.members.length }} 人 · {{ !roomDetail.members.length ? '无需查寝' : roomDetail.unchecked ? '未查 ' + roomDetail.unchecked + ' 人' : '已查完' }}</text>
        <scroll-view scroll-y class="room-members" :key="vm.openRoomId">
          <view v-for="item in roomDetail.beds" :key="item.bed" class="roster-row" :class="{match:item.match}">
            <view class="row">
              <text class="name">{{ item.bed }} 床　{{ item.row.name }}</text>
              <button v-if="!item.nonStudent" class="night-link" @click="vm.showNight(item.row)">就寝历史 ›</button>
            </view>
            <view class="row">
              <text v-if="!item.nonStudent" class="badge">{{ item.row.classes || '未填班级' }}</text>
              <text v-if="!item.quick && item.badge" class="badge" :class="{warn:item.warn}">{{ item.badge }}</text>
            </view>
            <text v-if="item.detail" class="detail">{{ item.detail }}</text>
            <view v-if="item.quick" class="actions check-buttons">
              <button v-for="a in item.actions" :key="a.id" :class="{leave:a.id==='on_leave',marked:item.row.marks[vm.shift]===a.id, saving:vm.checking[item.row.stay_id]===a.id}"
                :loading="vm.checking[item.row.stay_id]===a.id" :disabled="!!vm.checking[item.row.stay_id]"
                @click="vm.check(item.row,a.id)">{{ item.row.marks[vm.shift]===a.id ? '✓ ' : '' }}{{ a.name }}</button>
            </view>
            <view v-else-if="item.actions.length" class="actions">
              <button v-for="a in item.actions" :key="a.id" @click="vm.open(a.id,item.row)">{{ a.name }}</button>
            </view>
          </view>
        </scroll-view>
      </view>
    </view>
    <view v-if="detail" class="mask" @click="vm.showDetail()">
      <view class="panel roster" @click.stop>
        <view class="row">
          <text class="title">{{ detail.title }}</text>
          <button @click="vm.showDetail()">关闭</button>
        </view>
        <text class="note">{{ detail.context }}</text>
        <view v-if="detail.total" class="roster-filters">
          <picker v-for="f in rosterFilters" :key="f.key" :range="f.options" range-key="name" :value="f.index"
            @change="vm[f.key]=f.options[$event.detail.value].id">
            <view class="roster-choice"><text>{{ f.options[f.index].name }}</text> ▾</view>
          </picker>
          <button :disabled="!detail.filtered" @click="vm.resetDetailFilters()">重置</button>
        </view>
        <scroll-view v-if="detail.students.length" :key="detail.filterKey" scroll-y class="roster-list">
          <view v-for="s in detail.students" :key="s.id" class="roster-row">
            <view class="row">
              <text class="name">{{ s.name }}</text>
              <text>{{ s.classes }}</text>
            </view>
            <text class="note">{{ s.location }}</text>
            <view class="row">
              <text class="blue">{{ vm.shiftLabel }} · {{ s.statusLabel }}</text>
              <button class="night-link" @click="vm.showNight(s)">就寝历史 ›</button>
            </view>
          </view>
        </scroll-view>
        <view v-else class="empty">{{ detail.filtered ? '没有符合筛选条件的学生' : '当前范围内暂无符合该状态的学生' }}</view>
      </view>
    </view>
    <view v-if="night" class="mask night-mask" @click="vm.showNight()">
      <view class="panel roster" @click.stop>
        <view class="row">
          <text class="title">{{ night.name }} · {{ vm.shiftLabel }}历史</text>
          <button @click="vm.showNight()">关闭</button>
        </view>
        <view class="summary-links">
          <button v-for="r in vm.nightRanges" :key="r.id" :class="{primary:night.days===r.id}"
            @click="vm.recentNights(r.id)">{{ r.name }}</button>
        </view>
        <view class="row night-dates">
          <picker mode="date" :value="night.start" :end="d.today" @change="vm.changeNightDate('start',$event.detail.value)">
            <view class="roster-choice">{{ night.start }} ▾</view>
          </picker>
          <text>至</text>
          <picker mode="date" :value="night.end" :end="d.today" @change="vm.changeNightDate('end',$event.detail.value)">
            <view class="roster-choice">{{ night.end }} ▾</view>
          </picker>
        </view>
        <view v-if="night.busy" class="empty">正在加载{{ vm.shiftLabel }}记录…</view>
        <button v-else-if="night.error" @click="vm.loadNights(night.start,night.end,night.days)">加载失败，点击重试</button>
        <template v-else-if="night.rows.length">
          <view class="note night-totals"><text v-for="total in night.totals" :key="total">{{ total }}</text></view>
          <view class="night-line note"><text>日期</text><text>宿舍 / 床号</text><text>{{ vm.shiftLabel }}</text></view>
          <scroll-view scroll-y class="night-list">
            <view v-for="r in night.rows" :key="r.index" class="night-line roster-row">
              <text>{{ r.day }}</text><text>{{ r.location }}</text>
              <text :class="{warn:r.warn, muted:r.status==='unchecked'}">{{ r.label }}</text>
            </view>
          </scroll-view>
        </template>
        <view v-else class="empty">所选日期内暂无住宿记录</view>
      </view>
    </view>
    <view v-if="vm.dialog" class="mask" @click="cancel">
      <view class="panel" @click.stop>
        <text class="title">{{ vm.dialog.title }}</text>
        <text class="note">{{ vm.dialog.context }}</text>
        <text class="note" v-if="vm.dialog.action==='checkout'">退宿将释放床位，清空档案宿舍号并撤销未到期住宿假条。</text>
        <view v-for="f in fields" :key="f.key" class="field">
          <text>{{ f.label }}{{ f.optional ? '（选填）' : '' }}</text>
          <picker v-if="f.type==='select'" :range="f.options" range-key="name" :value="f.index" @change="vm.set(f.key, f.options[$event.detail.value].id)">
            <view class="control">{{ f.text }} ▾</view>
          </picker>
          <picker v-else-if="f.type==='date'" mode="date" :value="vm.form[f.key]" @change="vm.set(f.key,$event.detail.value)">
            <view class="control">{{ vm.form[f.key] }} ▾</view>
          </picker>
          <textarea v-else-if="f.type==='textarea'" class="control" :maxlength="300" :value="vm.form[f.key]" @input="vm.set(f.key,$event.detail.value)" />
          <input v-else :type="f.type" class="control" :value="vm.form[f.key]" @input="vm.set(f.key,$event.detail.value)" />
        </view>
        <view class="actions">
          <button @click="cancel">取消</button>
          <button :class="vm.form.action === 'checkout' ? 'danger' : 'primary'" :loading="vm.saving" @click="vm.save()">确认{{ vm.dialog.title }}</button>
        </view>
      </view>
    </view>
  </view>
</template>
<script setup>
import { computed, getCurrentInstance, reactive, ref } from 'vue'
import { onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import WorkspaceLink from '../components/WorkspaceLink.vue'
import LoadState from '../components/LoadState.vue'
import http from '../utils/request'
import { workspace } from '../../../frontend/src/dormitory/workspace.js'
import { drawAttendance } from '../../../frontend/src/dormitory/attendance.js'

const vm = reactive(workspace(http, title => uni.showToast({ title, icon: 'none' })))
const d = computed(() => vm.data)
const floors = computed(() => vm.floors)
const roomDetail = computed(() => vm.roomDetail)
const listItems = computed(() => vm.roomView ? [] : vm.visible)
const night = computed(() => vm.night)
const detail = computed(() => vm.checkDetail)
const rosterFilters = computed(() => {
  if (!detail.value) return []
  return [
    { key: 'detailClass', options: [{ id: '', name: '全部班级' }, ...detail.value.classes] },
    { key: 'detailRoom', options: [{ id: null, name: '全部宿舍' }, ...detail.value.rooms] },
  ].map(f => ({ ...f, index: Math.max(0, f.options.findIndex(o => o.id === vm[f.key])) }))
})
const fields = computed(() => vm.fields.map(f => {
  const index = f.options.findIndex(o => o.id === vm.form[f.key])
  return { ...f, index: Math.max(index, 0), text: f.options[index]?.name || (f.optional ? '暂不分配' : '请选择') }
}))
function cancel() { if (!vm.saving) vm.dialog = null }
const owner = getCurrentInstance().proxy
const savingImage = ref(false)
async function renderReport(report) {
  // #ifdef H5
  const element = document.createElement('canvas')
  drawAttendance(element, report)
  return element.toDataURL('image/png')
  // #endif
  // #ifdef MP-WEIXIN
  const canvas = await new Promise(resolve => {
    uni.createSelectorQuery().in(owner).select('#attendance-canvas').fields({ node: true })
      .exec(result => resolve(result[0]?.node))
  })
  if (!canvas) throw new Error('画布未就绪')
  try {
    drawAttendance(canvas, report)
    return await new Promise((resolve, reject) => {
      wx.canvasToTempFilePath({
        canvas, fileType: 'png', width: canvas.width, height: canvas.height,
        destWidth: canvas.width, destHeight: canvas.height,
        success: result => resolve(result.tempFilePath), fail: reject,
      })
    })
  } finally {
    canvas.width = canvas.height = 1
  }
  // #endif
}
function zoomReport() {
  uni.previewImage({ current: vm.image, urls: [vm.image] })
}
async function saveReport() {
  // #ifdef H5
  const link = document.createElement('a')
  link.href = vm.image
  link.download = vm.report.filename
  link.click()
  // #endif
  // #ifdef MP-WEIXIN
  if (savingImage.value) return
  savingImage.value = true
  try {
    await uni.saveImageToPhotosAlbum({ filePath: vm.image })
    uni.showToast({ title: '已保存到相册' })
  } catch (error) {
    if (/auth|denied|permission/i.test(error.errMsg || '')) {
      uni.showModal({ title: '需要相册权限', content: '请允许保存到相册后再试。', confirmText: '去设置',
        success: res => { if (res.confirm) uni.openSetting() } })
    } else {
      uni.showToast({ title: '保存失败，可点图后长按保存', icon: 'none' })
    }
  } finally {
    savingImage.value = false
  }
  // #endif
}
onShow(() => { if (!vm.dialog && !vm.report) vm.load(d.value?.day) })
onPullDownRefresh(async () => { await vm.load(d.value?.day); uni.stopPullDownRefresh() })
</script>
<style scoped>
.page { padding: 24rpx 30rpx 80rpx; color: var(--mp-ink); font-size: 27rpx; }
.row,.heading,.filters,.actions { display: flex; align-items: center; gap: 16rpx; }
.row,.heading { justify-content: space-between; }
.heading { margin: 28rpx 0; }
.title { font-size: 40rpx; font-weight: 650; }
.blue,.active { color: var(--mp-primary); }
.tabs { white-space: nowrap; margin-bottom: 24rpx; border-bottom: 1rpx solid var(--mp-line); }
.tab { display: inline-block; padding: 22rpx 0; margin-right: 34rpx; }
.active { font-weight: 600; border-bottom: 5rpx solid var(--mp-primary); }
.filters { margin: 20rpx 0; flex-wrap: wrap; }
.search {
  flex: 1 1 350rpx; min-width: 0; height: 88rpx; min-height: 44px;
  padding: 0 20rpx; font-size: 28rpx; background: white; border-radius: 12rpx;
}
.page .filters > .room-picker { flex: 0 1 auto; max-width: 100%; overflow-wrap: anywhere; }
.card { background: white; border-radius: 18rpx; padding: 26rpx; margin: 18rpx 0; overflow-wrap: anywhere; }
.floor { margin-top: 36rpx; }
.room-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 16rpx; margin-top: 18rpx; }
button.room-tile { display: flex; flex-direction: column; gap: 16rpx; padding: 24rpx; background: white; color: var(--mp-ink); text-align: left; line-height: 1.4; border: 1rpx solid var(--mp-line); border-radius: 14rpx; overflow-wrap: anywhere; }
.room-tile:active { background: #eaf3ff; }
.room-tile .row { width: 100%; }
.complete { color: #087a52; }
.room-members { max-height: 58vh; margin-top: 18rpx; }
.room-members .match { background: #f0f6ff; }
.room-members .check-buttons button { flex: 1; }
.room-members .row > text:first-child { white-space: normal; }
.name { font-weight: 600; font-size: 30rpx; }
.badge { color: #375978; font-size: 24rpx; white-space: nowrap; }
.warn { color: #a54c06; }
.note,.detail { display: block; margin-top: 12rpx; line-height: 1.6; color: var(--mp-muted); font-size: 25rpx; }
.detail { color: var(--mp-body); }
.actions { flex-wrap: wrap; margin-top: 24rpx; }
.staff-slot { margin-top: 22rpx; padding-top: 22rpx; border-top: 1rpx solid var(--mp-line); }
.staff-slot .actions { margin-top: 12rpx; }
button { color: var(--mp-primary); background: #eff5ff; padding: 0 22rpx; font-size: 26rpx; line-height: 72rpx; margin: 0; }
button::after { border: none; }
.check-buttons button { flex: 1; font-weight: 600; line-height: 84rpx; }
.check-buttons .leave { background: #fff3df; color: #904805; }
.check-buttons button:active, .check-buttons .saving { background: #d2e6ff; opacity: 1; }
.check-buttons .leave:active, .check-buttons .leave.saving { background: #ffe2b4; }
.check-buttons button.marked { background: #087a52; color: white; }
.check-buttons .leave.marked { background: #aa5706; }
.primary { background: var(--mp-primary); color: white; }
.shift-tools { display: flex; align-items: center; gap: 16rpx; flex-wrap: wrap; margin-bottom: 12rpx; }
.shift-options { display: flex; flex: 1 1 280rpx; background: #eff5ff; border-radius: 12rpx; }
.shift-options button { flex: 1; }
.shift-tools button { font-weight: 600; line-height: max(80rpx, 44px); white-space: nowrap; }
.export { flex: 1 1 260rpx; }
.attendance-canvas { position: fixed; top: 0; left: -10px; width: 1px; height: 1px; pointer-events: none; }
.report-view { max-height: 48vh; margin-top: 24rpx; }
.report-image { display: block; width: 100%; }
.roster .actions button { flex: 1; }
.danger { color: #b53838; background: #fff4f4; }
.empty { text-align: center; padding: 80rpx 20rpx; color: var(--mp-muted); }
.mask { position: fixed; inset: 0; background: rgba(12,28,56,.4); z-index: 20; display: flex; align-items: flex-end; }
.panel { background: white; width: 100%; padding: 36rpx 32rpx calc(36rpx + env(safe-area-inset-bottom)); border-radius: 30rpx 30rpx 0 0; max-height: 80vh; overflow: auto; }
.field { margin: 28rpx 0; }
.control { display: block; width: 100%; box-sizing: border-box; margin-top: 12rpx; background: #f4f7fb; border-radius: 12rpx; padding: 20rpx; height: auto; min-height: 88rpx; }
textarea.control { height: 160rpx; }
.panel button { flex: 1; }
.summary-links { display: flex; align-items: center; flex-wrap: wrap; gap: 8rpx; margin: 16rpx 0; }
.summary-links button { flex: 1; padding: 0 12rpx; line-height: 80rpx; white-space: nowrap; font-weight: 600; }
.roster { box-sizing: border-box; overflow-wrap: anywhere; }
.roster button { flex: none; }
.roster .title { font-size: 34rpx; }
.roster-filters { display: flex; align-items: center; gap: 12rpx; margin-top: 20rpx; }
.roster-filters picker { flex: 1; min-width: 0; }
.roster-filters picker:nth-child(2) { flex: 1.4; }
.roster-choice { display: flex; justify-content: space-between; background: #f4f7fb; border-radius: 12rpx; padding: 0 16rpx; line-height: 72rpx; }
.roster-choice text { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.roster-list { max-height: 48vh; margin-top: 20rpx; }
.roster-row { padding: 22rpx 0; border-top: 1rpx solid var(--mp-line); }
button.night-link { flex: none; padding: 0 4rpx 0 16rpx; background: transparent; line-height: 68rpx; }
.night-mask { z-index: 21; }
.night-mask .summary-links button, .night-dates picker { flex: 1; }
.night-dates { gap: 8rpx; }
.night-totals { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8rpx; }
.night-list { max-height: 38vh; }
.night-line { display: grid; grid-template-columns: 164rpx 1fr 92rpx; gap: 12rpx; font-size: 25rpx; }
.night-line text:last-child { text-align: right; }
.muted { color: var(--mp-muted); }
</style>
