<template>
  <nav class="admin-nav" aria-label="管理后台导航">
    <router-link
      v-for="item in items"
      :key="item.path"
      :to="item.path"
      class="admin-nav-item"
      :class="{ active: route.path === item.path }"
    >
      {{ item.label }}
    </router-link>
    <button class="admin-nav-back" @click="router.push('/')">← 返回问答</button>
  </nav>
</template>

<script setup>
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()

const items = [
  { path: '/admin/documents', label: '文档管理' },
  { path: '/admin/sources', label: '数据源' },
  { path: '/admin/retrieval', label: '测试提问看召回' },
  { path: '/admin/users', label: '权限设置' },
  { path: '/admin/graph', label: '知识图谱' },
  { path: '/admin/audits', label: '审计管理' }
]
</script>

<style scoped>
.admin-nav {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 20px;
  padding: 6px;
  background: #fff;
  border: 1px solid #eef1f6;
  border-radius: 14px;
}
.admin-nav-item,
.admin-nav-back {
  border: none;
  background: transparent;
  border-radius: 10px;
  padding: 9px 14px;
  font-size: 14px;
  color: #475569;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
}
.admin-nav-item:hover,
.admin-nav-back:hover {
  background: #f1f5f9;
}
.admin-nav-item.active {
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  color: #fff;
  font-weight: 600;
}
.admin-nav-back {
  margin-left: auto;
  color: #64748b;
}
</style>
