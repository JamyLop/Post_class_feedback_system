<template>
  <el-form-item :label="label" required>
    <el-radio-group :model-value="modelValue?.residence_type" @change="selectType">
      <el-radio value="day" :disabled="boardingOnly && pickBed">走读</el-radio>
      <el-radio value="boarding">住校</el-radio>
    </el-radio-group>
  </el-form-item>
  <el-form-item v-if="modelValue?.residence_type === 'boarding'" label="宿舍号" required>
    <template v-if="pickBed">
      <el-select filterable placeholder="选择有空床的宿舍" :model-value="modelValue.room_id"
        :loading="loading" @change="selectRoom">
        <el-option v-for="room in rooms" :key="room.id" :label="room.name" :value="room.id" />
      </el-select>
      <el-button link type="primary" @click="refresh">刷新空床</el-button>
      <span v-if="!loading && !rooms.length">暂无空床，请联系德育主任</span>
    </template>
    <el-input v-else :model-value="modelValue.dorm_number" placeholder="例如：3号楼205" maxlength="32"
      @update:model-value="number => emit('update:modelValue', { residence_type: 'boarding', dorm_number: number })" />
  </el-form-item>
  <el-form-item v-if="pickBed && selected" label="床位" required>
    <el-radio-group :model-value="modelValue.bed" @change="selectBed">
      <el-radio-button v-for="bed in selected.free" :key="bed" :value="bed">{{ bed }}床</el-radio-button>
    </el-radio-group>
  </el-form-item>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useAuthStore } from '../stores/auth'
import http from '../api/index'

const props = defineProps({ classEnrollment: Boolean, boardingOnly: Boolean, modelValue: Object, label: { type: String, default: '住宿方式' } })
const emit = defineEmits(['update:modelValue'])
const auth = useAuthStore()
const pickBed = computed(() => props.classEnrollment && auth.role === 'teacher')
watch(() => props.boardingOnly && pickBed.value, fixed => {
  if (fixed && props.modelValue?.residence_type !== 'boarding') selectType('boarding')
}, { immediate: true })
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
</script>
