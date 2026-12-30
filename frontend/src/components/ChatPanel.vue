<template>
  <div class="chat-page">
    <header class="chat-header">
      <div class="header-left">
        <span class="header-avatar">AI</span>
        <div class="header-info">
          <h2>知识库助手</h2>
          <p class="header-sub">
            <span class="status-dot" :class="{ offline: !isOnline }"></span>
            {{ isOnline ? '在线' : '离线' }} · 基于企业文档智能问答
          </p>
        </div>
      </div>
      <div class="header-right">
        <div class="mode-switch" role="group" aria-label="问答方式">
          <button
            v-for="item in ANSWER_MODES"
            :key="item.value"
            type="button"
            class="mode-btn"
            :class="{ active: answerMode === item.value }"
            :aria-pressed="answerMode === item.value"
            @click="answerMode = item.value"
          >{{ item.label }}</button>
        </div>
        <div class="mode-switch" role="group" aria-label="检索模式">
          <button
            type="button"
            class="mode-btn"
            :class="{ active: retrievalMode === 'rag' }"
            :aria-pressed="retrievalMode === 'rag'"
            @click="retrievalMode = 'rag'"
          >RAG</button>
          <button
            type="button"
            class="mode-btn"
            :class="{ active: retrievalMode === 'graphrag' }"
            :aria-pressed="retrievalMode === 'graphrag'"
            @click="retrievalMode = 'graphrag'"
          >GraphRAG</button>
        </div>
        <span
          class="icon-btn"
          role="button"
          tabindex="0"
          aria-label="工具集"
          title="工具集"
          @click="openToolPanel"
          @keydown.enter="openToolPanel"
          @keydown.space.prevent="openToolPanel"
        >🛠</span>
        <span
          class="icon-btn"
          role="button"
          tabindex="0"
          aria-label="搜索文档"
          title="搜索文档"
          @click="openSearch"
          @keydown.enter="openSearch"
          @keydown.space.prevent="openSearch"
        >🔎</span>
        <span
          class="icon-btn"
          role="button"
          tabindex="0"
          aria-label="清空聊天记录"
          title="清空聊天记录"
          @click="clearMessages"
          @keydown.enter="clearMessages"
          @keydown.space.prevent="clearMessages"
        >🧹</span>
      </div>
    </header>

    <div class="message-scroll" ref="scrollRef">
      <div class="welcome-card" v-if="messages.length === 0">
        <div class="welcome-icon">👋</div>
        <h3>你好，我是企业知识库助手</h3>
        <p>我可以帮你快速查找文档内容、回答制度规范、整理项目信息。</p>
        <div class="welcome-suggest">
          <span role="button" tabindex="0" @click="quickAsk('报销流程是怎样的？')" @keydown.enter="quickAsk('报销流程是怎样的？')" @keydown.space.prevent="quickAsk('报销流程是怎样的？')">报销流程是怎样的？</span>
          <span role="button" tabindex="0" @click="quickAsk('员工手册有哪些核心规定？')" @keydown.enter="quickAsk('员工手册有哪些核心规定？')" @keydown.space.prevent="quickAsk('员工手册有哪些核心规定？')">员工手册有哪些核心规定？</span>
          <span role="button" tabindex="0" @click="quickAsk('项目规范是什么？')" @keydown.enter="quickAsk('项目规范是什么？')" @keydown.space.prevent="quickAsk('项目规范是什么？')">项目规范是什么？</span>
        </div>
      </div>

      <div v-for="msg in messages" :key="msg.id" class="msg-wrap" :class="msg.role">
        <div class="msg-avatar" v-if="msg.role === 'assistant'">AI</div>
        <div class="bubble">
          <!-- eslint-disable-next-line vue/no-v-html -- 内容已在 renderMarkdown 中做 HTML 转义 -->
          <div class="bubble-text" v-html="renderMarkdown(msg.content)" @click="onBubbleClick($event, msg)"></div>
          <div v-if="msg.resolved_mode" class="mode-tag">
            本次{{ RESOLVED_MODE_LABELS[msg.resolved_mode] || '查文件' }}
            <span v-if="msg.answer_mode === 'auto'">（自动判断）</span>
          </div>
          <div v-if="msg.query_notice" class="query-notice" :class="msg.query_notice.type">
            {{ msg.query_notice.message }}
          </div>
          <div v-if="msg.query_result?.columns?.length" class="query-block">
            <div class="query-table-wrap">
              <table class="query-table">
                <thead>
                  <tr><th v-for="(col, ci) in msg.query_result.columns" :key="ci">{{ col }}</th></tr>
                </thead>
                <tbody>
                  <tr v-for="(row, ri) in msg.query_result.rows || []" :key="ri">
                    <td v-for="(cell, ci) in row" :key="ci">{{ cell }}</td>
                  </tr>
                  <tr v-if="!(msg.query_result.rows || []).length">
                    <td :colspan="msg.query_result.columns.length" class="query-empty">暂无数据</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <details v-if="msg.query_basis" class="query-basis">
              <summary>查询依据（可展开核对）</summary>
              <div class="basis-row"><strong>所用表：</strong>{{ (msg.query_basis.tables || []).join('、') || '—' }}</div>
              <div class="basis-row"><strong>命中行数：</strong>{{ msg.query_basis.row_count ?? 0 }}</div>
              <div class="basis-sql"><strong>生成的查询：</strong><code>{{ msg.query_basis.sql || '—' }}</code></div>
            </details>
          </div>
          <div v-if="msg.sources?.length" class="source-text">
            <span class="source-label">来源</span>
            {{ formatSources(msg.sources) }}
          </div>
          <div v-if="msg.graph_provenance" class="graph-trace">
            <details>
              <summary>📌 图谱溯源（{{ msg.graph_provenance.nodes?.length || 0 }} 个节点 · {{ msg.graph_provenance.relations?.length || 0 }} 条关系）</summary>
              <div class="trace-block">
                <strong>经过节点：</strong>
                <span class="trace-chip" v-for="n in msg.graph_provenance.nodes" :key="n.id">
                  {{ n.name }}（{{ n.entity_type }}）
                </span>
              </div>
              <div class="trace-block" v-if="msg.graph_provenance.relations?.length">
                <strong>关系路径：</strong>
                <span class="trace-chip" v-for="(r, i) in msg.graph_provenance.relations" :key="i">
                  {{ r.from }} —[{{ r.relation_type }}]→ {{ r.to }}
                </span>
              </div>
              <div class="trace-block" v-if="msg.graph_provenance.source_docs?.length">
                <strong>来源文档：</strong>
                <span class="trace-chip" v-for="doc in msg.graph_provenance.source_docs" :key="doc">{{ doc }}</span>
              </div>
            </details>
          </div>
        </div>
      </div>

      <div v-if="isWaiting" class="msg-wrap assistant">
        <div class="msg-avatar">AI</div>
        <div class="bubble thinking">
          <div class="dot-group"><span></span><span></span><span></span></div>
          <span>AI正在思考…</span>
        </div>
      </div>

      <div v-if="requestFailed" class="msg-wrap assistant">
        <div class="msg-avatar">AI</div>
        <div class="bubble error-bubble">
          请求发生错误！
          <button class="retry-btn" @click="retrySend">重试提问</button>
        </div>
      </div>
    </div>

    <div class="input-footer">
      <div class="input-box">
        <span class="input-icon">💬</span>
        <textarea
          v-model="questionText"
          placeholder="请输入你的问题，例如：报销需要哪些材料？"
          :disabled="isWaiting"
          :maxlength="maxQuestionLength"
          aria-label="输入你的问题"
          @keydown.enter.exact.prevent="handleSend"
        ></textarea>
        <button class="send-btn" :disabled="isWaiting || !questionText.trim()" @click="handleSend">
          {{ isWaiting ? '发送中' : '发送' }}
        </button>
      </div>
      <p class="input-tip">
        AI 生成内容仅供参考，请核实重要信息。
        <span class="char-count">{{ questionText.length }} / {{ maxQuestionLength }}</span>
      </p>
    </div>
  </div>
</template>

<script setup>
import { useKnowledge } from '../composables/useKnowledgeBase'
import { ANSWER_MODES, RESOLVED_MODE_LABELS } from '../api/knowledge'

const {
  scrollRef,
  questionText,
  isWaiting,
  requestFailed,
  messages,
  isOnline,
  retrievalMode,
  answerMode,
  openToolPanel,
  openSearch,
  formatSources,
  renderMarkdown,
  onBubbleClick,
  handleSend,
  retrySend,
  quickAsk,
  clearMessages,
  maxQuestionLength
} = useKnowledge()
</script>

<style scoped>
.chat-page {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  position: relative;
}
.chat-header {
  flex-shrink: 0;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 28px;
  background: #ffffff;
  border-bottom: 1px solid #eef1f6;
  position: relative;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}
.header-avatar {
  width: 44px;
  height: 44px;
  border-radius: 14px;
  background: linear-gradient(135deg, #2563eb, #7c3aed);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 15px;
  box-shadow: 0 6px 16px rgba(37, 99, 235, 0.25);
}
.header-info h2 {
  font-size: 17px;
  font-weight: 600;
}
.header-sub {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 2px;
  display: flex;
  align-items: center;
  gap: 6px;
}
.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #10b981;
  box-shadow: 0 0 0 2px rgba(16, 185, 129, 0.2);
}
.status-dot.offline {
  background: #94a3b8;
  box-shadow: 0 0 0 2px rgba(148, 163, 184, 0.2);
}
.header-right {
  display: flex;
  align-items: center;
  gap: 14px;
}
.mode-switch {
  display: inline-flex;
  background: #f1f5f9;
  border-radius: 10px;
  padding: 3px;
  gap: 2px;
}
.mode-btn {
  border: none;
  background: transparent;
  color: #64748b;
  border-radius: 8px;
  padding: 6px 12px;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
}
.mode-btn.active {
  background: #fff;
  color: #2563eb;
  font-weight: 600;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
}
.graph-trace {
  margin-top: 10px;
  font-size: 12px;
  color: #475569;
}
.graph-trace summary {
  cursor: pointer;
  color: #2563eb;
  font-weight: 500;
}
.trace-block {
  margin-top: 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.trace-chip {
  display: inline-block;
  background: #eff6ff;
  border: 1px solid #dbeafe;
  color: #1e40af;
  border-radius: 6px;
  padding: 2px 7px;
  font-size: 11px;
}
.icon-btn {
  width: 38px;
  height: 38px;
  border-radius: 12px;
  background: #f1f5f9;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.2s;
  font-size: 16px;
}
.icon-btn:hover {
  background: #e2e8f0;
}
.message-scroll {
  flex: 1;
  width: 100%;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 24px 28px;
}
.welcome-card {
  background: linear-gradient(135deg, #eef4ff, #f3e8ff);
  border-radius: 20px;
  padding: 28px;
  text-align: center;
  margin-bottom: 24px;
  border: 1px solid #e0e7ff;
}
.welcome-icon {
  font-size: 36px;
  margin-bottom: 10px;
}
.welcome-card h3 {
  font-size: 18px;
  margin-bottom: 8px;
  color: #1e293b;
}
.welcome-card p {
  font-size: 13px;
  color: #64748b;
  margin-bottom: 16px;
}
.welcome-suggest {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
}
.welcome-suggest span {
  padding: 8px 14px;
  background: #fff;
  border-radius: 999px;
  font-size: 13px;
  color: #2563eb;
  cursor: pointer;
  border: 1px solid #e0e7ff;
  transition: all 0.2s;
}
.welcome-suggest span:hover {
  background: #2563eb;
  color: #fff;
  border-color: #2563eb;
}
.msg-wrap {
  margin: 20px 0;
  display: flex;
  gap: 10px;
  align-items: flex-start;
}
.msg-wrap.user {
  justify-content: flex-end;
}
.msg-wrap.assistant {
  justify-content: flex-start;
}
.msg-avatar {
  width: 34px;
  height: 34px;
  border-radius: 12px;
  background: linear-gradient(135deg, #2563eb, #7c3aed);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 600;
  font-size: 13px;
  flex-shrink: 0;
}
.bubble {
  max-width: 62%;
  padding: 14px 18px;
  border-radius: 18px;
  line-height: 1.7;
  font-size: 15px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.05);
}
.msg-wrap.user .bubble {
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  color: #fff;
  border-bottom-right-radius: 6px;
}
.msg-wrap.assistant .bubble {
  background: #fff;
  color: #1e293b;
  border: 1px solid #eef1f6;
  border-bottom-left-radius: 6px;
}
.mode-tag {
  display: inline-block;
  margin-top: 8px;
  padding: 2px 8px;
  border-radius: 6px;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 11px;
}
.query-notice {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: 10px;
  font-size: 13px;
  background: #fffbeb;
  color: #92400e;
}
.query-notice.error,
.query-notice.blocked {
  background: #fef2f2;
  color: #b91c1c;
}
.query-block {
  margin-top: 10px;
  font-size: 12px;
}
.query-table-wrap {
  max-width: 100%;
  overflow-x: auto;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
}
.query-table {
  border-collapse: collapse;
  width: 100%;
  background: #fff;
}
.query-table th,
.query-table td {
  padding: 7px 10px;
  border-bottom: 1px solid #eef1f6;
  text-align: left;
  white-space: nowrap;
}
.query-table th {
  background: #f8fafc;
  color: #475569;
  font-weight: 600;
}
.query-table tr:last-child td {
  border-bottom: none;
}
.query-empty {
  text-align: center;
  color: #94a3b8;
}
.query-basis {
  margin-top: 8px;
  padding: 8px 12px;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
  color: #475569;
  font-size: 12px;
}
.query-basis summary {
  cursor: pointer;
  color: #2563eb;
  font-weight: 500;
}
.basis-row,
.basis-sql {
  margin-top: 6px;
  word-break: break-all;
}
.basis-sql code {
  display: block;
  margin-top: 4px;
  padding: 8px;
  background: #f1f5f9;
  border-radius: 6px;
  white-space: pre-wrap;
  word-break: break-all;
  color: #334155;
}
.source-text {
  margin-top: 8px;
  font-size: 12px;
  color: #64748b;
}
.source-label {
  display: inline-block;
  background: #eef4ff;
  border-radius: 6px;
  padding: 2px 8px;
  margin-right: 4px;
  color: #2563eb;
  font-weight: 500;
}
.thinking {
  color: #64748b;
  display: flex;
  align-items: center;
  gap: 10px;
  background: #fff;
}
.dot-group span {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #94a3b8;
  animation: dotAnim 1.2s infinite;
}
.dot-group span:nth-child(2) {
  animation-delay: 0.2s;
}
.dot-group span:nth-child(3) {
  animation-delay: 0.4s;
}
@keyframes dotAnim {
  0%,
  100% {
    opacity: 0.25;
    transform: translateY(0);
  }
  50% {
    opacity: 1;
    transform: translateY(-3px);
  }
}
.error-bubble {
  background: #fef2f2;
  border-color: #fecaca;
  color: #dc2626;
}
.retry-btn {
  margin-left: 10px;
  border: none;
  background: #fff;
  color: #2563eb;
  border-radius: 8px;
  padding: 4px 10px;
  cursor: pointer;
  font-size: 13px;
}
.input-footer {
  flex-shrink: 0;
  width: 100%;
  padding: 16px 28px 20px;
  background: #fff;
  border-top: 1px solid #eef1f6;
}
.input-box {
  display: flex;
  gap: 12px;
  background: #f8fafc;
  border: 1.5px solid #e2e8f0;
  border-radius: 20px;
  padding: 8px 10px 8px 14px;
  transition: all 0.2s;
}
.input-box:focus-within {
  border-color: #2563eb;
  background: #fff;
  box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.1);
}
.input-icon {
  font-size: 18px;
  display: flex;
  align-items: center;
}
textarea {
  flex: 1;
  min-width: 0;
  height: 46px;
  border: none;
  background: transparent;
  padding: 10px 4px;
  resize: none;
  font-size: 15px;
  outline: none;
  font-family: inherit;
}
.send-btn {
  width: 92px;
  height: 46px;
  border: none;
  border-radius: 16px;
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  color: #fff;
  cursor: pointer;
  font-size: 15px;
  transition: all 0.2s;
}
.send-btn:hover:not(:disabled) {
  opacity: 0.9;
  transform: translateY(-1px);
}
.send-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}
.input-tip {
  text-align: center;
  font-size: 12px;
  color: #94a3b8;
  margin-top: 8px;
}
.char-count {
  margin-left: 8px;
  color: #cbd5e1;
}

/* 键盘可访问性：所有可聚焦元素给出清晰的焦点轮廓 */
.nav-item:focus-visible,
.doc-name:focus-visible,
.op-btn:focus-visible,
.icon-btn:focus-visible,
.welcome-suggest span:focus-visible,
.retry-btn:focus-visible,
.send-btn:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

/* ===== 响应式 ===== */
@media (max-width: 1024px) {
  .chat-header,
  .message-scroll,
  .input-footer {
    padding-left: 18px;
    padding-right: 18px;
  }
  .bubble {
    max-width: 78%;
  }
}
@media (max-width: 700px) {
  .chat-header,
  .message-scroll,
  .input-footer {
    padding-left: 12px;
    padding-right: 12px;
  }
  .header-right {
    gap: 8px;
    flex-wrap: wrap;
    justify-content: flex-end;
  }
  .mode-btn {
    padding: 5px 8px;
    font-size: 12px;
  }
  .header-avatar {
    width: 38px;
    height: 38px;
  }
  .header-info h2 {
    font-size: 15px;
  }
  .bubble {
    max-width: 86%;
    font-size: 14px;
  }
  .welcome-card {
    padding: 18px;
  }
  .send-btn {
    width: 72px;
  }
}
</style>
