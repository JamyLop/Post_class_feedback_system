<template>
  <view class="residence">
    <text class="field-label">住宿方式 <text class="required">*</text></text>
    <view class="choices">
      <view v-for="item in visibleOptions" :key="item.value" class="choice"
        :class="{ active: modelValue && modelValue.residence_type === item.value }"
        @click="chooseType(item.value)">{{ item.label }}</view>
    </view>
    <template v-if="modelValue && modelValue.residence_type === 'boarding'">
      <text class="field-label">宿舍号 <text class="required">*</text></text>
      <template v-if="pickBed">
        <picker :range="rooms" range-key="name" @change="chooseRoom">
          <view class="room">{{ modelValue.dorm_number || (loading ? '正在读取空床' : '选择有空床的宿舍') }} ▾</view>
        </picker>
        <view class="choices">
          <text v-if="!loading && !rooms.length">暂无空床，请联系德育主任</text>
          <text class="refresh" @click="refresh">刷新空床</text>
        </view>
        <template v-if="selected">
          <text class="field-label">床位 <text class="required">*</text></text>
          <view class="beds">
            <text v-for="bed in selected.free" :key="bed" class="choice" :class="{ active: modelValue.bed === bed }"
              @click="selectBed(bed)">{{ bed }}床</text>
          </view>
        </template>
      </template>
      <input v-else class="room" :value="modelValue.dorm_number" maxlength="32" placeholder="例如：3号楼205" @input="enterRoom" />
    </template>
  </view>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useAuthStore } from '../stores/auth'
import http from '../utils/request'
const props = defineProps({ classEnrollment: Boolean, boardingOnly: Boolean, modelValue: Object })
const emit = defineEmits(['update:modelValue'])
const options = [{ value: 'day', label: '走读' }, { value: 'boarding', label: '住校' }]
const auth = useAuthStore()
const pickBed = computed(() => props.classEnrollment && auth.role === 'teacher')
watch(() => props.boardingOnly && pickBed.value, fixed => {
  if (fixed && props.modelValue?.residence_type !== 'boarding') selectType('boarding')
}, { immediate: true })
const visibleOptions = computed(() => props.boardingOnly && pickBed.value ? options.slice(1) : options)
const rooms = ref([])
const loading = ref(false)
const selected = computed(() => rooms.value.find(r => r.id === props.modelValue?.room_id))
async function refresh() {
  if (loading.value) return
  loading.value = true
  try {
    rooms.value = await http.get('/dormitory/free-beds')
    if (props.modelValue?.room_id && !selected.value?.free.includes(props.modelValue.bed)) selectType('boarding')
  } catch { rooms.value = [] }
  finally { loading.value = false }
}
watch(() => pickBed.value && props.modelValue?.residence_type === 'boarding', show => {
  if (show) refresh()
}, { immediate: true })
function selectRoom(id) {
  const room = rooms.value.find(r => r.id === id)
  if (room) emit('update:modelValue', { residence_type: 'boarding', selectBed: true, dorm_number: room.name, room_id: id })
}
function selectBed(bed) {
  emit('update:modelValue', { ...props.modelValue, bed })
}
function selectType(type) {
  emit('update:modelValue', { residence_type: type, dorm_number: '', selectBed: pickBed.value })
}
function chooseType(type) {
  if (type !== props.modelValue?.residence_type) selectType(type)
}
function chooseRoom(e) {
  selectRoom(rooms.value[e.detail.value]?.id)
}
function enterRoom(e) {
  emit('update:modelValue', { residence_type: 'boarding', dorm_number: e.detail.value })
}
</script>

<style scoped>
.residence { display: flex; flex-direction: column; gap: 8rpx; }
.field-label { color: var(--mp-body); font-size: 24rpx; font-weight: 500; }
.required { color: #a33e39; }
.refresh { color: var(--mp-primary); font-size: 26rpx; padding: 8rpx; }
.beds { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12rpx; }
.choices { display: flex; gap: 16rpx; }
.choice, .room { background: #fff; border: 1rpx solid #c6d0de; border-radius: 8rpx; font-size: 28rpx; padding: 18rpx 22rpx; }
.choice { flex: 1; text-align: center; color: var(--mp-body); }
.choice.active { color: var(--mp-primary); background: var(--mp-soft); border-color: var(--mp-primary); font-weight: 600; }
</style>
