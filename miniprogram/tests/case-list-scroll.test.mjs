import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { ref, computed } from 'vue'
import { CASE_STATUS_LABELS } from '../src/subTeacher/utils/constants.js'

const source = readFileSync(new URL('../src/subTeacher/caseList/index.vue', import.meta.url), 'utf8')
const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/mg, '')
const settle = () => new Promise(resolve => setImmediate(resolve))

async function mountList() {
  const hooks = {}
  const scrolls = [], requests = []
  const api = { list: async () => [{ id: 1, student_id: 8, student_name: '测试甲' }] }
  const context = {
    ref, computed, CASE_STATUS_LABELS,
    onLoad: fn => { hooks.load = fn },
    onShow: fn => { hooks.show = fn },
    onHide: fn => { hooks.hide = fn },
    onPageScroll: fn => { hooks.scroll = fn },
    useAuthStore: () => ({ isLoggedIn: true, role: 'admin' }),
    listClasses: async () => [{ id: 5, name: '初二一班' }],
    listClassStudents: async () => [{ id: 8, name: '测试甲' }],
    listStudentCases: params => { requests.push({ ...params }); return api.list() },
    uni: {
      navigateTo: options => { hooks.navigation = options },
      pageScrollTo: options => scrolls.push({ ...options }),
    },
  }
  vm.runInNewContext(`${script}
    globalThis.page = { loading, visibleRows, keyword, openDetail, openStudentCases, onClassChange, resetFilters }
  `, context)
  hooks.load({})
  hooks.show()
  await settle()
  return { ...context.page, hooks, scrolls, requests, api }
}

test('档案和班级名册连续进入详情，返回时保留筛选并恢复各自的滚动位置', async () => {
  const view = await mountList()
  view.onClassChange({ detail: { value: 1 } })
  view.keyword.value = '甲'
  await settle()
  assert.deepEqual(view.scrolls, [])
  for (const top of [940, 1870]) {
    view.hooks.scroll({ scrollTop: top })
    if (top === 940) view.openDetail(1)
    else view.openStudentCases({ id: 8 })
    assert.equal(view.hooks.navigation.url, '/subTeacher/caseDetail/index?id=1')
    view.hooks.hide()
    view.hooks.scroll({ scrollTop: 0 })
    view.hooks.show()
    assert.equal(view.loading.value, false)
    await settle()
    assert.deepEqual(view.requests.at(-1), { class_id: 5 })
    assert.equal(view.keyword.value, '甲')
    assert.deepEqual(view.scrolls.at(-1), { scrollTop: top, duration: 0 })
  }
  view.resetFilters()
  await settle()
  view.hooks.hide()
  view.hooks.show()
  await settle()
  assert.deepEqual(view.requests.at(-1), {})
  assert.equal(view.scrolls.length, 2)
})

test('返回后慢请求更新档案，不能中断用户继续滚动', async () => {
  const view = await mountList()
  let finish
  view.api.list = () => new Promise(resolve => { finish = resolve })
  view.hooks.scroll({ scrollTop: 820 })
  view.openDetail(1)
  view.hooks.hide()
  view.hooks.show()
  assert.equal(view.loading.value, false)
  assert.equal(view.visibleRows.value.length, 1)
  assert.deepEqual(view.scrolls, [{ scrollTop: 820, duration: 0 }])
  view.hooks.scroll({ scrollTop: 1100 })
  finish([{ id: 1, version: 2 }])
  await settle()
  assert.equal(view.visibleRows.value[0].version, 2)
  assert.equal(view.scrolls.length, 1)
})

test('详情打开失败后再次显示列表，不使用上次点击的位置', async () => {
  const view = await mountList()
  view.hooks.scroll({ scrollTop: 500 })
  view.openDetail(1)
  view.hooks.navigation.fail()
  view.hooks.hide()
  view.hooks.show()
  await settle()
  assert.deepEqual(view.scrolls, [])
})
