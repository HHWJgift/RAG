# rag-ui

企业知识库前端（Vue 3 + Vite）。默认使用前端假数据（mock）运行，无需后端即可本地开发与联调。

## 开发环境

- Node.js `^20.19.0` 或 `>=22.12.0`
- 包管理器：npm

## 启动方式

```sh
npm install
npm run dev          # 启动开发服务器（默认 http://localhost:5173）
npm run build        # 构建生产包到 dist/
npm run preview      # 本地预览生产包
npm run test:unit    # 运行单元测试（Vitest）
npm run lint         # 代码检查并自动修复（ESLint + oxlint）
```

## 环境变量

复制 `.env.example` 为 `.env.local` 后按需修改：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `VITE_USE_MOCK` | `true` | `true` 用前端假数据（本地测试保持此值）；`false` 请求真实后端 |
| `VITE_API_BASE` | `/api` | 接口前缀，与 `vite.config.js` 代理保持一致 |
| `VITE_API_PROXY_TARGET` | `http://127.0.0.1:8100` | 开发代理的后端地址，接入真实后端时改成实际地址 |
| `VITE_TOP_K` | `5` | 问答默认召回条数，对应后端 `TOP_K` |
| `VITE_SCORE_THRESHOLD` | `0.35` | 检索相似度阈值，对应后端 `SCORE_THRESHOLD` |

`VITE_TOP_K` / `VITE_SCORE_THRESHOLD` 在 `src/api/knowledge.js` 中读取并带兜底默认值，换环境只改配置不改代码。

## 假数据与真实后端

- **假数据模式（默认）**：`VITE_USE_MOCK=true`（或留空），`src/api/knowledge.js` 的 `mock` 对象提供登录、文档、上传、问答、引用、审计、后台等模拟数据，页面所有功能可直接点通。
- **真实后端模式**：将 `VITE_USE_MOCK=false` 并配置 `VITE_API_PROXY_TARGET`，请求会走 `api` 对象发往后端；需后端服务已启动。

## 目录结构

```
src/
  api/knowledge.js      # 接口定义、环境变量配置、假数据 mock
  composables/          # 共享业务逻辑（useChat / useDocuments / usePreview 等）
  components/           # 侧边栏、弹窗、导航等组件
  views/                # 登录页、问答页、后台 4 个子页
  router/               # 路由配置
```
