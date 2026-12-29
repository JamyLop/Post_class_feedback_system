<template>
  <p v-if="summary" class="dorm-reference">{{ summary }}</p>
</template>
<script setup>
import { ref, watch } from 'vue'
import http from '../api'
import { watchReference } from './workspace'
const props = defineProps({ student: Number, month: String })
const summary = ref('')
watchReference(props, watch, summary, params => http.get('/dormitory/overview', { params }))
</script>
<style scoped>
.dorm-reference { color: #375978; background: #f2f7ff; font-size: 13px; padding: 10px 14px; line-height: 1.65; border-radius: 8px; }
</style>
