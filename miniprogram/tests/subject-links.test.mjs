import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import vm from 'node:vm'
import { computed, ref } from 'vue'

const source = fs.readFileSync(new URL('../src/subTeacher/subjectLinks/index.vue', import.meta.url), 'utf8')
const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/mg, '')

function mountPage(rows) {
  const sandbox = {
    ref, computed, onShow() {}, useAuthStore: () => ({ role: 'admin', isLoggedIn: true }),
    listClassTeacherLinks: async () => rows.slice(),
    listClasses: async () => [{ id: 12, name: '新班级' }],
    listUsers: async () => [],
  }
  vm.runInNewContext(`${script}
    globalThis.page = { load, filterClasses, filterIndex, filteredLinks, onFilterChange, openCreate, onClassPick, form }
  `, sandbox)
  return sandbox.page
}

test('任课关联按班级 ID 去重并筛选，重名班级互不混入，新增表单独立选班', async () => {
  const page = mountPage([
    { id: 1, class_id: 10, class_name: '高三10班' },
    { id: 2, class_id: 2, class_name: '高三2班' },
    { id: 3, class_id: 2, class_name: '高三2班' },
    { id: 4, class_id: 9, class_name: '高三2班' },
  ])
  await page.load()
  assert.deepEqual(Array.from(page.filterClasses.value, c => c.id), [null, 2, 9, 10])
  assert.equal(page.filteredLinks.value.length, 4)
  page.onFilterChange({ detail: { value: '1' } })
  await page.openCreate()
  page.onClassPick({ detail: { value: 0 } })
  assert.equal(page.form.value.class_id, 12)
  assert.deepEqual(Array.from(page.filteredLinks.value, row => row.id), [2, 3])
  page.onFilterChange({ detail: { value: 0 } })
  assert.equal(page.filteredLinks.value.length, 4)
})

test('刷新后跟随班级 ID，解除最后一条关联后恢复全部班级', async () => {
  const rows = [{ id: 1, class_id: 2, class_name: '高三2班' }]
  const page = mountPage(rows)
  await page.load()
  page.onFilterChange({ detail: { value: 1 } })
  rows.push({ id: 2, class_id: 1, class_name: '高三1班' })
  await page.load()
  assert.equal(page.filterIndex.value, 2)
  assert.equal(page.filteredLinks.value.length, 1)
  assert.equal(page.filteredLinks.value[0].id, 1)
  rows.shift()
  await page.load()
  assert.equal(page.filterIndex.value, 0)
  assert.equal(page.filteredLinks.value[0].id, 2)
  rows.length = 0
  await page.load()
  assert.equal(page.filteredLinks.value.length, 0)
})
