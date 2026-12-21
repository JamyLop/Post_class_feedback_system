<template>
  <section class="page">
    <h1>德育月度评定填写情况</h1>
    <el-alert v-if="error" title="班级和评定月份加载失败" type="error" :closable="false">
      <el-button @click="load">重新加载</el-button>
    </el-alert>
    <MonthlyWritingStatus v-else-if="period" scope="supervision" :classes="period.classes" :initial-month="period.report_month" />
    <el-skeleton v-else :rows="5" animated />
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { getManagedPeriod } from '../../api/monthlyReports'
import MonthlyWritingStatus from '../../components/MonthlyWritingStatus.vue'

const period = ref(null)
const error = ref(false)

async function load() {
  error.value = false
  try {
    period.value = await getManagedPeriod()
  } catch {
    error.value = true
  }
}
onMounted(load)
</script>

<style scoped>
h1 { margin: 0 0 16px; font-size: var(--font-size-page-title); }
</style>
