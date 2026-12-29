<template>
  <view class="residence">
    <text class="field-label">住宿方式 <text class="required">*</text></text>
    <view class="choices">
      <view v-for="item in options" :key="item.value" class="choice"
        :class="{ active: modelValue && modelValue.residence_type === item.value }"
        @click="selectType(item.value)">{{ item.label }}</view>
    </view>
    <template v-if="modelValue && modelValue.residence_type === 'boarding'">
      <text class="field-label">宿舍号 <text class="required">*</text></text>
      <input class="room" :value="modelValue.dorm_number" maxlength="32" placeholder="例如：3号楼205" @input="enterRoom" />
    </template>
  </view>
</template>

<script setup>
const props = defineProps({ modelValue: Object })
const emit = defineEmits(['update:modelValue'])
const options = [{ value: 'day', label: '走读' }, { value: 'boarding', label: '住校' }]
function selectType(type) {
  if (props.modelValue?.residence_type !== type) emit('update:modelValue', { residence_type: type, dorm_number: '' })
}
function enterRoom(e) {
  emit('update:modelValue', { residence_type: 'boarding', dorm_number: e.detail.value })
}
</script>

<style scoped>
.residence { display: flex; flex-direction: column; gap: 8rpx; }
.field-label { color: var(--mp-body); font-size: 24rpx; font-weight: 500; }
.required { color: #a33e39; }
.choices { display: flex; gap: 16rpx; }
.choice, .room { background: #fff; border: 1rpx solid #c6d0de; border-radius: 8rpx; font-size: 28rpx; padding: 18rpx 22rpx; }
.choice { flex: 1; text-align: center; color: var(--mp-body); }
.choice.active { color: var(--mp-primary); background: var(--mp-soft); border-color: var(--mp-primary); font-weight: 600; }
</style>
