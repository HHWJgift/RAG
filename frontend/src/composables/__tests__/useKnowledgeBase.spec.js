import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'
import { mount } from '@vue/test-utils'

// 该 jsdom 环境不提供 localStorage，注入一个内存实现供持久化逻辑使用
if (typeof globalThis.localStorage === 'undefined') {
  const memory = new Map()
  globalThis.localStorage = {
    getItem: (key) => (memory.has(key) ? memory.get(key) : null),
    setItem: (key, value) => (memory.set(key, String(value))),
    removeItem: (key) => memory.delete(key),
    clear: () => memory.clear(),
  }
}

// mock API 模块：让 mock 方法立即返回，避免 1.4 秒等待；USE_MOCK 保持 true
vi.mock('../../api/knowledge', () => ({
  USE_MOCK: true,
  MAX_FILE_SIZE: 50 * 1024 * 1024,
  getFileCategory: () => 'document',
  sourceTypeLabel: (type) => ({ upload: '本地上传', web: '网页', ftp: 'FTP', db: '数据库', api: 'API' }[type] || type || '本地上传'),
  formatTimestamp: () => '',
  friendlyQueryError: () => '这次查询没能完成，请稍后重试。',
  api: {
    getDocuments: vi.fn(),
    uploadDocument: vi.fn(),
    deleteDocument: vi.fn(),
    getDocument: vi.fn(),
    askQuestion: vi.fn(),
    checkHealth: vi.fn(),
    getAudits: vi.fn(),
    exportAudits: vi.fn(),
    getAuditDetail: vi.fn(),
  },
  mock: {
    getDocuments: vi.fn(async () => [
      { id: 1, name: '员工手册.pdf', previewText: '手册正文', size: 1024, version: 1, is_current: true, created_at: '2026-01-01T00:00:00Z' },
      { id: 2, name: '项目规范.pdf', previewText: '规范正文', size: 2048, version: 1, is_current: true, created_at: '2026-01-02T00:00:00Z' },
    ]),
    uploadDocument: vi.fn(async (files) =>
      Array.from(files).map((file, index) => ({
        filename: file.name,
        status: 'ok',
        document_id: 100 + index,
        chunks: 1
      }))
    ),
    deleteDocument: vi.fn(async (id) => ({ deleted: id, files: [] })),
    getDocument: vi.fn(async () => new Blob(['模拟文档内容'], { type: 'text/plain;charset=utf-8' })),
    askQuestion: vi.fn(async () => ({
      answer: '这是回答',
      sources: [{ name: '员工手册.pdf', document_id: 1, chunk_index: 0, score: 0.9, text: '手册正文' }],
    })),
    nextId: () => 999,
  },
  default: {},
}))

import { createKnowledgeBase } from '../useKnowledgeBase'

// 在组件 setup 中创建仓库（onMounted 需要组件上下文）
function setupStore() {
  let store
  const Wrapper = defineComponent({
    setup() {
      store = createKnowledgeBase()
      return () => h('div')
    },
  })
  const wrapper = mount(Wrapper)
  return { store, wrapper }
}

describe('useKnowledgeBase 业务逻辑', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('初始无消息，欢迎卡片可显示', () => {
    const { store } = setupStore()
    expect(store.messages.value).toEqual([])
  })

  it('handleSend 追加一条用户消息和一条 AI 回答', async () => {
    const { store } = setupStore()
    store.questionText.value = '报销流程？'
    await store.handleSend()
    expect(store.messages.value).toHaveLength(2)
    expect(store.messages.value[0].role).toBe('user')
    expect(store.messages.value[1].role).toBe('assistant')
    expect(store.messages.value[1].sources[0].name).toBe('员工手册.pdf')
  })

  it('retrySend 只重发回答，不重复插入用户消息', async () => {
    const { store } = setupStore()
    store.questionText.value = '报销流程？'
    await store.handleSend()
    expect(store.messages.value.filter((m) => m.role === 'user')).toHaveLength(1)

    await store.retrySend()
    // 重试后仍只有一条用户消息，但多了一条 AI 回答
    expect(store.messages.value.filter((m) => m.role === 'user')).toHaveLength(1)
    expect(store.messages.value.filter((m) => m.role === 'assistant')).toHaveLength(2)
  })

  it('聊天记录写入 localStorage 并可恢复', async () => {
    const { store, wrapper } = setupStore()
    store.questionText.value = '持久化测试'
    await store.handleSend()
    await nextTick()
    const saved = JSON.parse(localStorage.getItem('rag-ui-messages:anonymous'))
    expect(saved.some((m) => m.content === '持久化测试')).toBe(true)
    wrapper.unmount()

    // 重新创建仓库应恢复上次的消息
    const { store: store2 } = setupStore()
    expect(store2.messages.value.some((m) => m.content === '持久化测试')).toBe(true)
  })

  it('formatSources 同时兼容字符串和对象数组', () => {
    const { store } = setupStore()
    expect(store.formatSources(['a.pdf', 'b.pdf'])).toBe('a.pdf、b.pdf')
    expect(store.formatSources([{ name: 'a.pdf' }, { title: 'b.pdf' }])).toBe('a.pdf、b.pdf')
    expect(store.formatSources('not-array')).toBe('')
  })

  it('renderMarkdown 转义 HTML 并渲染加粗/列表/可点击引用', () => {
    const { store } = setupStore()
    const html = store.renderMarkdown('<script>alert(1)</script>\n**重点**\n- 列表项 [1]')
    expect(html).not.toContain('<script>')
    expect(html).toContain('&lt;script&gt;')
    expect(html).toContain('<strong>重点</strong>')
    expect(html).toContain(
      '<li>列表项 <button type="button" class="cite" data-cite="1" aria-label="查看引用 1">[1]</button></li>'
    )
  })

  it('onBubbleClick 按 data-cite 打开对应来源，closeCitation 关闭', () => {
    const { store } = setupStore()
    const msg = {
      sources: [
        { name: 'a.pdf', text: 'A 片段' },
        { name: 'b.pdf', text: 'B 片段' }
      ]
    }
    const btn = { getAttribute: () => '2', closest: () => btn }
    store.onBubbleClick({ target: btn }, msg)
    expect(store.activeCitation.value.index).toBe(2)
    expect(store.activeCitation.value.source.name).toBe('b.pdf')

    store.closeCitation()
    expect(store.activeCitation.value).toBeNull()
  })

  it('locateCitation 切换到预览并带上来源锚点', () => {
    const { store } = setupStore()
    store.openCitation(1, {
      sources: [
        {
          document_id: 1,
          filename: '员工手册.pdf',
          chapter: '第 2 章',
          page: 5,
          chunk_index: 0,
          text: '原文片段'
        }
      ]
    })
    store.locateCitation()
    expect(store.rightView.value).toBe('preview')
    expect(store.previewAnchor.value.page).toBe(5)
    expect(store.previewAnchor.value.text).toBe('原文片段')
    expect(store.activeCitation.value).toBeNull()
  })

  it('搜索只有点“搜索”才应用，关闭会重置', async () => {
    const { store } = setupStore()
    await nextTick() // 等 loadDocuments 完成
    expect(store.docList.value).toHaveLength(2)

    store.openSearch()
    store.searchKey.value = '员工'
    // 未点搜索前，列表未被过滤
    expect(store.filterDocList.value).toHaveLength(2)

    store.doSearch()
    expect(store.filterDocList.value).toHaveLength(1)

    store.closeSearch()
    expect(store.searchKey.value).toBe('')
    expect(store.filterDocList.value).toHaveLength(2)
  })

  it('超过长度限制的问题不会被发送', async () => {
    const { store } = setupStore()
    store.questionText.value = 'a'.repeat(store.maxQuestionLength + 1)
    await store.handleSend()
    expect(store.messages.value).toHaveLength(0)
  })

  it('上传会校验文件大小，超限文件被跳过', async () => {
    const { store } = setupStore()
    await nextTick() // 等初始 loadDocuments 完成，避免其异步结果覆盖上传新增项
    const bigFile = { name: 'big.pdf', size: 51 * 1024 * 1024 }
    const smallFile = { name: 'small.pdf', size: 1024 }
    await store.handleFileSelect({ target: { files: [bigFile, smallFile], value: 'x' } })
    expect(store.docList.value.some((d) => d.name === 'big.pdf')).toBe(false)
    expect(store.docList.value.some((d) => d.name === 'small.pdf')).toBe(true)
  })
})
