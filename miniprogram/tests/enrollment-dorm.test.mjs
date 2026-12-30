import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import vm from 'node:vm'
import { computed, reactive, ref, watch } from 'vue'
import { residenceError, residencePayload } from '../../frontend/src/utils/enrollmentResidence.js'
import { workspace } from '../../frontend/src/dormitory/workspace.js'

function mount(path, fields) {
  const source = fs.readFileSync(new URL(path, import.meta.url), 'utf8')
  const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/mg, '')
  const messages = [], requests = []
  const submit = async (...args) => { requests.push(args.at(-1)); return [] }
  const sandbox = {
    residenceError, residencePayload,
    ref, reactive, computed, watch, onLoad() {}, onMounted() {}, onShow() {}, setTimeout() {},
    useAuthStore: () => ({ role: 'consultant', isLoggedIn: true }),
    useRouter: () => ({}), useRoute: () => ({ params: { id: 1 } }),
    uni: { showToast: ({ title }) => messages.push(title) },
    ElMessage: { warning: text => messages.push(text), success() {}, error: assert.fail },
    createQuickStudent: submit, createAndEnrollStudent: submit, createStudentAndAdd: submit,
    createUser: submit, addStudentsToClass: submit, addStudents: submit,
    listUsers: async () => [], listStudents: async () => [], getClass: async () => ({}),
  }
  vm.runInNewContext(script + '\n;globalThis.page = {' + fields + '}', sandbox)
  return { ...sandbox.page, messages, requests }
}

for (const [path, fields] of [
  ['../src/subTeacher/classManager/addStudent.vue', 'form, submit: handleSubmit'],
  ['../src/subConsultant/quickStudent/index.vue', 'form, submit: handleSubmit'],
  ['../src/subTeacher/adminUsers/index.vue', 'form: newUser, submit: doCreateUser'],
  ['../../frontend/src/views/teacher/ClassStudents.vue', 'form: newForm, submit: onCreateAndAdd'],
  ['../../frontend/src/views/consultant/ConsultantCases.vue', 'form: studentForm, submit: submitStudent'],
  ['../../frontend/src/views/admin/Users.vue', 'form, submit: onSubmit'],
]) {
  test(path + ' 必选住宿方式，住校时拒绝空白宿舍号', async () => {
    const { form, submit, messages, requests } = mount(path, fields)
    Object.assign(form, { name: '测试学生', username: 'test123', password: 'test123456' })
    await submit()
    assert.equal(messages[0], '请选择走读或住校')
    form.residence = { residence_type: 'boarding', dorm_number: ' 　' }
    await submit()
    assert.equal(requests.length, 0)
    assert.equal(messages[1], '请填写宿舍号')
    form.residence.dorm_number = '  3号楼205  '
    await submit()
    assert.equal(requests[0].residence_type, 'boarding')
    assert.equal(requests[0].dorm_number, '3号楼205')
  })
  test(path + ' 走读不提交宿舍号', async () => {
    const { form, submit, requests } = mount(path, fields)
    Object.assign(form, { name: '测试学生', username: 'test123', password: 'test123456',
      residence: { residence_type: 'day', dorm_number: '旧值' } })
    await submit()
    assert.equal(requests[0].residence_type, 'day')
    assert.equal(requests[0].dorm_number, undefined)
  })
}

for (const [path, fields] of [
  ['../src/subTeacher/adminUsers/index.vue', 'form: newUser, submit: doCreateUser'],
  ['../../frontend/src/views/admin/Users.vue', 'form, submit: onSubmit'],
]) {
  test(path + ' 新建教职工无需宿舍号，也不提交学生表单的残留值', async () => {
    const { form, submit, requests } = mount(path, fields)
    Object.assign(form, { role: 'teacher', name: '测试老师', username: '13900001111', password: 'test123456',
      residence: { residence_type: 'boarding', dorm_number: '206' } })
    await submit()
    assert.equal(requests[0].residence_type, undefined)
    assert.equal(requests[0].dorm_number, undefined)
  })
}

for (const [path, fields] of [
  ['../src/subTeacher/classManager/addExisting.vue', 'selected, choices, submit: handleSubmit'],
  ['../../frontend/src/views/teacher/ClassStudents.vue', 'selected, choices, submit: onAdd'],
]) {
  test(path + ' 只补录缺少宿舍号的新生', async () => {
    const page = mount(path, fields)
    page.selected.value = [{ id: 1, name: '甲', needs_enrollment_dorm: true }, { id: 2, name: '乙' }]
    page.selected.value.push({ id: 3, name: '丙', needs_enrollment_dorm: true })
    page.choices.value = { 1: { residence_type: 'boarding', dorm_number: ' ' }, 3: { residence_type: 'day' } }
    await page.submit()
    assert.equal(page.requests.length, 0)
    assert.match(page.messages[0], /甲.*宿舍号/)
    page.choices.value[1].dorm_number = ' 209 '
    await page.submit()
    assert.deepEqual({ ...page.requests[0].residences }, {
      1: { residence_type: 'boarding', dorm_number: '209' }, 3: { residence_type: 'day' },
    })
  })
}

for (const path of ['../src/components/EnrollmentResidence.vue', '../../frontend/src/components/EnrollmentResidence.vue']) {
  test(path + ' 切换走读清空床位，班主任入班时选择实际空床', async () => {
    const source = fs.readFileSync(new URL(path, import.meta.url), 'utf8')
    const props = { modelValue: { residence_type: 'boarding', dorm_number: '206' } }
    const sandbox = {
      ref, computed, watch, useAuthStore: () => ({ role: 'teacher' }),
      http: { get: async () => [{ id: 7, name: '东楼 205', free: [2, 4] }] },
      defineProps: () => props,
      defineEmits: () => (event, value) => { assert.equal(event, 'update:modelValue'); props.modelValue = value },
    }
    const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/mg, '')
    vm.runInNewContext(script, sandbox)
    sandbox.selectType('day')
    assert.equal(props.modelValue.residence_type, 'day')
    assert.equal(props.modelValue.dorm_number, '')
    sandbox.selectType('boarding')
    assert.equal(residenceError(props.modelValue), '请填写宿舍号')
    props.classEnrollment = true
    const teacher = { ...sandbox }
    vm.runInNewContext(script, teacher)
    await new Promise(resolve => setTimeout(resolve, 0))
    teacher.selectRoom(7)
    assert.equal(residenceError(props.modelValue), '请选择宿舍和床位')
    teacher.selectBed(4)
    assert.deepEqual(residencePayload(props.modelValue), {
      residence_type: 'boarding', dorm_number: '东楼 205', room_id: 7, bed: 4,
    })
    teacher.selectType('day')
    assert.deepEqual(residencePayload(props.modelValue), { residence_type: 'day' })
  })
}

test('待分床不列走读生，转住校可用完整学号定位', () => {
  const vm = workspace()
  vm.data = { setup: true, operate: true, students: [
    { id: 1, name: '甲', number: '001', residence_type: 'day' },
    { id: 2, name: '乙', number: '002', residence_type: 'boarding' },
  ] }
  vm.tab = 'directory'
  assert.deepEqual(vm.rows.map(r => r.id), [2])
  vm.search = '001'
  assert.deepEqual(vm.rows.map(r => r.id), [1])
  assert.match(vm.visible[0].subtitle, /走读/)
})
