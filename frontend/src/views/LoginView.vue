<template>
  <div class="login-placeholder">
    <h1>登录页</h1>
    <p>这是④路由提供的占位页，正式登录界面由节点一⑤实现。</p>
  </div>
</template>

<style scoped>
.login-placeholder {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  background: #f7f8fb;
  color: #334155;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Microsoft YaHei", sans-serif;
}

.login-placeholder h1 {
  font-size: 28px;
}

.login-placeholder p {
  font-size: 14px;
  color: #64748b;
}
</style>
