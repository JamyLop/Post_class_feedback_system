<template>
  <div class="page class-students-page">
    <div class="back-bar">
      <el-button link @click="$router.push('/teacher/classes')">
        <el-icon><ArrowLeft /></el-icon>返回班级列表
      </el-button>
    </div>

    <div class="page-header">
      <div>
        <h1 class="page-title">班级学生名册</h1>
        <p class="header-desc">查看与配置当前班级已加入的学生成员名单。</p>
      </div>
      <el-button type="primary" @click="openAddDialog">
        <el-icon><Plus /></el-icon>添加学生
      </el-button>
    </div>

    <div class="table-card">
      <el-table :data="students" v-loading="loading" empty-text="当前班级暂无学生">
        <el-table-column prop="id" label="序号" width="80" />
        <el-table-column label="学生姓名" min-width="180">
          <template #default="{ row }">
            <div class="student-user-cell">
              <span class="user-avatar">{{ row.name?.slice(0, 1) || '学' }}</span>
              <div>
                <strong>{{ row.name }}</strong>
                <small>{{ row.username }}</small>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="username" label="登录账号 / 学号" min-width="160" />
      </el-table>
    </div>

    <el-dialog v-model="dialogVisible" title="添加学生到本班级" width="560px" @close="onDialogClose">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="新建学生" name="create">
          <el-alert type="info" :closable="false" show-icon title="仅需录入学生信息，学号规则：Y/U(初中Y/高中U)+年级(1/2/3)+年份后两位+入学月份(2位)+班号(2位)+位号(2位)，如 Y326090101" style="margin-bottom: 14px" />
          <el-form :model="newForm" label-width="92px" @submit.prevent>
            <el-form-item label="姓名" required>
              <el-input v-model="newForm.name" placeholder="请输入学生姓名" maxlength="64" />
            </el-form-item>
            <el-form-item label="性别">
              <el-select v-model="newForm.gender" clearable placeholder="请选择" style="width: 100%">
                <el-option label="男" value="男" />
                <el-option label="女" value="女" />
              </el-select>
            </el-form-item>
            <el-form-item label="民族">
              <el-input v-model="newForm.ethnicity" placeholder="例如：汉族" maxlength="32" />
            </el-form-item>
            <el-form-item label="年级">
              <el-input v-model="newForm.grade" placeholder="例如：高三" maxlength="32" />
            </el-form-item>
            <el-form-item label="生源地学校">
              <el-input v-model="newForm.source_school" placeholder="填写学生原就读学校" maxlength="128" />
            </el-form-item>
            <EnrollmentResidence class-enrollment v-model="newForm.residence" />
            <el-form-item label="了解渠道">
              <el-input v-model="newForm.channel" placeholder="选填，例如：转介绍 / 线上咨询" maxlength="64" clearable />
            </el-form-item>
            <el-form-item label="咨询老师">
              <el-select v-model="newForm.consultant_id" clearable filterable placeholder="选填，请选择咨询老师" style="width: 100%">
                <el-option v-for="item in consultantOptions" :key="item.id" :label="`${item.name}（${item.username}）`" :value="item.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="入学月份" required><el-input-number v-model="newForm.enrollment_month" :min="1" :max="12" /></el-form-item>
            <el-form-item label="班级位号" required><el-input-number v-model="newForm.seat_number" :min="1" :max="99" /></el-form-item>
          </el-form>
        </el-tab-pane>
        <el-tab-pane label="选择已有学生" name="existing">
          <el-alert type="info" :closable="false" show-icon title="可搜索咨询老师新建的未分班学生，选中后加入本班级" style="margin-bottom: 14px" />
          <el-input v-model="keyword" placeholder="搜索学生用户名 / 姓名" clearable style="margin-bottom: 14px" @input="onSearch" />
          <div class="enroll-options">
            <span class="enroll-label">入学月份</span>
            <el-input-number v-model="enrollMonth" :min="1" :max="12" />
            <span class="enroll-hint">咨询建的临时账号（ZX开头）入班时按此月份重编正式学号，位号自动取空位；清空则保持原账号</span>
          </div>
          <el-table
            :data="candidates"
            height="320"
            empty-text="输入关键词搜索学生"
            @selection-change="(rows) => (selected = rows)"
          >
            <el-table-column type="selection" width="50" />
            <el-table-column prop="name" label="姓名" width="120" />
            <el-table-column prop="username" label="登录用户名" />
          </el-table>
          <el-form v-if="needsDorm.length" label-position="top" class="enrollment-dorms">
            <EnrollmentResidence class-enrollment v-for="stu in needsDorm" :key="stu.id" v-model="choices[stu.id]" :boarding-only="stu.residence_type === 'boarding'"
              :label="stu.name + '（' + stu.username + '）住宿方式'" />
          </el-form>
        </el-tab-pane>
      </el-tabs>
      <template #footer>
        <template v-if="activeTab === 'create'">
          <el-button @click="dialogVisible = false">取消</el-button>
          <el-button type="primary" :loading="creating" class="no-wrap-btn" @click="onCreateAndAdd">新建并加入班级</el-button>
        </template>
        <template v-else>
          <el-button @click="dialogVisible = false">取消</el-button>
          <el-button type="primary" :disabled="!selected.length" class="no-wrap-btn" @click="onAdd">添加选中学生 ({{ selected.length }})</el-button>
        </template>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import EnrollmentResidence from '../../components/EnrollmentResidence.vue'
import { residenceError, residencePayload } from '../../utils/enrollmentResidence.js'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowLeft, Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { addStudents, listStudents, listUsers, createStudentAndAdd, getClass } from '../../api/classes'

const route = useRoute()
const classId = route.params.id
const students = ref([])
const candidates = ref([])
const keyword = ref('')
const selected = ref([])
const needsDorm = computed(() => selected.value.filter(s => s.needs_enrollment_dorm))
const choices = ref({})
const enrollMonth = ref(7)
const loading = ref(false)
const dialogVisible = ref(false)
const activeTab = ref('create')
const creating = ref(false)
const classInfo = ref(null)
const consultantOptions = ref([])
const newForm = reactive({ name: '', gender: '', ethnicity: '', grade: '', source_school: '', residence: null, channel: '', consultant_id: null, enrollment_month: 7, seat_number: 1 })

async function load() {
  loading.value = true
  try {
    const [list, cls] = await Promise.all([listStudents(classId), getClass(classId).catch(() => null)])
    students.value = list
    if (cls) classInfo.value = cls
    // 预填年级默认值
    if (cls?.grade && !newForm.grade) newForm.grade = cls.grade
  } finally {
    loading.value = false
  }
}

async function openAddDialog() {
  activeTab.value = 'create'
  dialogVisible.value = true
  keyword.value = ''
  selected.value = []
  candidates.value = await listUsers('student', '')
  Object.assign(newForm, { name: '', gender: '', ethnicity: '', grade: classInfo.value?.grade || '', source_school: '', residence: null, channel: '', consultant_id: null, enrollment_month: 7, seat_number: 1 })
  // 咨询老师选填：班主任可只读查询 teacher / consultant 名单
  try {
    const [teachers, consultants] = await Promise.all([
      listUsers('teacher', '').catch(() => []),
      listUsers('consultant', '').catch(() => []),
    ])
    consultantOptions.value = [...(teachers || []), ...(consultants || [])]
  } catch {
    consultantOptions.value = []
  }
}

async function onSearch() {
  candidates.value = await listUsers('student', keyword.value)
}

async function onAdd() {
  const residences = {}
  for (const stu of needsDorm.value) {
    const choice = choices.value[stu.id]
    const error = residenceError(choice)
    if (error) return ElMessage.warning(`${stu.name}，${error}`)
    residences[stu.id] = residencePayload(choice)
  }
  try {
    const extra = enrollMonth.value ? { enrollment_month: enrollMonth.value } : {}
    const tmpIds = new Set(
      selected.value.filter((s) => `${s.username || ''}`.startsWith('ZX')).map((s) => s.id),
    )
    const added = await addStudents(classId, selected.value.map((s) => s.id), { ...extra, residences })
    const renamed = (added || []).filter((s) => tmpIds.has(s.id) && !`${s.username || ''}`.startsWith('ZX'))
    ElMessage.success(renamed.length ? `添加成功，其中 ${renamed.length} 个临时账号已重编正式学号` : '添加成功')
    dialogVisible.value = false
    load()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '添加失败')
  }
}

async function onCreateAndAdd() {
  if (!newForm.name.trim()) {
    ElMessage.warning('请填写学生姓名')
    return
  }
  const error = residenceError(newForm.residence)
  if (error) return ElMessage.warning(error)
  if (!newForm.enrollment_month || !newForm.seat_number) return ElMessage.warning('请填写入学月份和班级位号')
  creating.value = true
  try {
    await createStudentAndAdd(classId, {
      name: newForm.name.trim(),
      gender: newForm.gender || '',
      ethnicity: newForm.ethnicity?.trim() || '',
      grade: newForm.grade?.trim() || '',
      source_school: newForm.source_school?.trim() || '',
      ...residencePayload(newForm.residence),
      channel: newForm.channel?.trim() || '',
      consultant_id: newForm.consultant_id || null,
      enrollment_month: newForm.enrollment_month,
      seat_number: newForm.seat_number,
    })
    ElMessage.success('新建学生并加入班级成功，账号已自动生成')
    dialogVisible.value = false
    Object.assign(newForm, { name: '', gender: '', ethnicity: '', grade: classInfo.value?.grade || '', source_school: '', residence: null, channel: '', consultant_id: null, enrollment_month: 7, seat_number: 1 })
    load()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '创建失败')
  } finally {
    creating.value = false
  }
}

function onDialogClose() {
  choices.value = {}
  selected.value = []
  creating.value = false
}

onMounted(load)
</script>

<style scoped>
.enrollment-dorms { margin-top: 12px; max-height: 220px; overflow-y: auto; }
.class-students-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.back-bar {
  margin-bottom: -4px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}

.page-title {
  margin: 0 0 4px;
  font-size: var(--font-size-page-title);
  font-weight: var(--font-weight-heading);
  color: var(--ink);
}

.header-desc {
  margin: 0;
  font-size: 13.5px;
  color: #64748b;
}

.table-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: var(--radius);
  box-shadow: none;
  overflow: hidden;
  padding: 16px 18px;
}

.student-user-cell {
  display: flex;
  align-items: center;
  gap: 10px;
}

.user-avatar {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  color: #2f5bff;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  font-weight: 600;
  font-size: 12px;
}

.student-user-cell strong {
  font-size: 13.5px;
  color: var(--ink);
}

.student-user-cell small {
  display: block;
  font-size: 11px;
  color: #94a3b8;
}

.no-wrap-btn {
  white-space: nowrap;
}

.enroll-options {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
  padding: 10px 12px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.enroll-label {
  font-size: 13px;
  color: #475569;
  white-space: nowrap;
}

.enroll-hint {
  font-size: 12px;
  color: #94a3b8;
  line-height: 1.5;
}

:deep(.el-form-item__label) {
  white-space: nowrap;
}
</style>
