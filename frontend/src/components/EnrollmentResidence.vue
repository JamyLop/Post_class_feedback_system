<template>
  <el-form-item :label="label" required>
    <el-radio-group :model-value="modelValue?.residence_type" @change="selectType">
      <el-radio value="day">走读</el-radio>
      <el-radio value="boarding">住校</el-radio>
    </el-radio-group>
  </el-form-item>
  <el-form-item v-if="modelValue?.residence_type === 'boarding'" label="宿舍号" required>
    <el-input :model-value="modelValue.dorm_number" placeholder="例如：3号楼205" maxlength="32"
      @update:model-value="number => emit('update:modelValue', { residence_type: 'boarding', dorm_number: number })" />
  </el-form-item>
</template>

<script setup>
defineProps({ modelValue: Object, label: { type: String, default: '住宿方式' } })
const emit = defineEmits(['update:modelValue'])
function selectType(type) {
  emit('update:modelValue', { residence_type: type, dorm_number: '' })
}
</script>
