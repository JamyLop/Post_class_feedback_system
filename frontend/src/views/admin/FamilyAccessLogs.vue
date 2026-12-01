<template>
  <section class="page logs-page">
    <h1 class="page-title">家长登录日志</h1>
    <div class="table-card">
      <form class="filters" @submit.prevent="search">
        <el-input v-model="keyword" clearable maxlength="64" aria-label="家长或学生姓名"
          placeholder="家长或学生姓名" @clear="search" />
        <el-select v-model="event" aria-label="行为类型" @change="search">
          <el-option label="全部行为" value="" />
          <el-option label="登录" value="login" />
          <el-option label="查阅" value="view" />
        </el-select>
        <el-date-picker v-model="dates" class="date-filter" type="daterange" value-format="YYYY-MM-DD"
          start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至"
          aria-label="日志日期范围（北京时间）" clearable @change="search" />
        <el-button type="primary" native-type="submit">查询</el-button>
      </form>
      <div v-if="failed" class="feedback" role="alert">
        日志加载失败 <el-button link type="primary" @click="load">重试</el-button>
      </div>
      <el-table v-else v-loading="loading" :data="items" row-key="id"
        :empty-text="appliedKeyword || event || dates?.length ? '未找到符合条件的记录' : '暂无家长登录或查阅记录'">
        <el-table-column label="时间（北京时间）" width="182">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="访问账号" min-width="160">
          <template #default="{ row }">
            {{ row.actor_name }}
            <small>{{ row.actor_role === 'student' ? '学生学号' : '家长账号' }} #{{ row.actor_id }}</small>
          </template>
        </el-table-column>
        <el-table-column label="关联学生" min-width="110">
          <template #default="{ row }">{{ row.student_name || '—' }}</template>
        </el-table-column>
        <el-table-column label="行为" width="80">
          <template #default="{ row }">{{ row.event === 'login' ? '登录' : '查阅' }}</template>
        </el-table-column>
        <el-table-column prop="content" label="访问内容" min-width="190" />
      </el-table>
      <el-pagination v-if="!failed && total" class="pagination" background layout="total, prev, pager, next"
        :pager-count="5" :current-page="page" :page-size="size" :total="total" @current-change="changePage" />
    </div>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { listFamilyAccessLogs } from '../../api/admin'

const keyword = ref('')
const appliedKeyword = ref('')
const event = ref('')
const dates = ref(null)
const page = ref(1)
const size = 20
const items = ref([])
const total = ref(0)
const loading = ref(true)
const failed = ref(false)
let latest = 0
const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
})
const formatTime = value => clock.format(new Date(value))

async function load() {
  const request = ++latest
  loading.value = true
  failed.value = false
  try {
    const data = await listFamilyAccessLogs({
      keyword: appliedKeyword.value, event: event.value || undefined,
      start_date: dates.value?.[0], end_date: dates.value?.[1],
      offset: (page.value - 1) * size, limit: size,
    })
    if (request !== latest) return
    items.value = data.items
    total.value = data.total
  } catch {
    if (request === latest) failed.value = true
  } finally {
    if (request === latest) loading.value = false
  }
}
function search() {
  appliedKeyword.value = keyword.value.trim()
  page.value = 1
  load()
}
function changePage(next) {
  if (next === page.value) return
  page.value = next
  load()
}
onMounted(load)
</script>

<style scoped>
.logs-page { display: grid; gap: 16px; min-width: 0; }
.page-title { margin: 0; }
.table-card { min-width: 0; background: var(--surface); border: 1px solid var(--line); border-radius: 8px; }
.filters { display: flex; flex-wrap: wrap; gap: 10px; padding: 16px; }
.filters .el-input { width: min(100%, 240px); }
.filters .el-select { width: 118px; }
.filters :deep(.date-filter) { width: min(100%, 270px); flex: 0 1 270px; min-width: 0; }
small { display: block; color: var(--ink-muted); }
.pagination { padding: 12px 16px; flex-wrap: wrap; }
.feedback { padding: 20px; }
</style>
