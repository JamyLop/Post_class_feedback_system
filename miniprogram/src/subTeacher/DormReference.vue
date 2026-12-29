<template>
  <view v-if="summary" class="dorm-reference">{{ summary }}</view>
</template>
<script setup>
import { ref, watch } from 'vue'
import http from '../utils/request'
import { watchReference } from '../../../frontend/src/dormitory/workspace.js'
const props = defineProps({ student: Number, month: String })
const summary = ref('')
watchReference(props, watch, summary, params => http.get('/dormitory/overview', params))
</script>
<style scoped>
.dorm-reference { color: #375978; background: #f2f7ff; font-size: 25rpx; padding: 18rpx; margin: 18rpx 0; line-height: 1.7; border-radius: 12rpx; }
</style>
