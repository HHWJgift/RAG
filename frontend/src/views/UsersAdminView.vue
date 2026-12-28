<template>
  <div class="admin-page">
    <header class="admin-header">
      <div>
        <h1>权限设置</h1>
        <p>修改用户角色与所属部门（不含密级）</p>
      </div>
    </header>

    <AdminNav />

    <div v-if="error" class="admin-error">{{ error }}</div>
    <div v-if="success" class="success-tip">{{ success }}</div>
    <div v-else-if="loading" class="admin-state">加载中…</div>
    <template v-else>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>用户名</th>
              <th>角色</th>
              <th>所属部门</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in users" :key="item.id">
              <td>{{ item.id }}</td>
              <td>{{ item.username }}</td>
              <td>
                <select v-model="drafts[item.id].role" :disabled="isSelf(item)" aria-label="角色">
                  <option value="admin">admin</option>
                  <option value="user">user</option>
                </select>
              </td>
              <td>
                <select
                  v-model.number="drafts[item.id].department_id"
                  :disabled="isSelf(item)"
                  aria-label="所属部门"
                >
                  <option v-for="dept in departments" :key="dept.id" :value="dept.id">
                    {{ dept.name }}
                  </option>
                </select>
                <span v-if="!departments.length" class="dept-name">{{ item.department_name || '—' }}</span>
              </td>
              <td>
                <template v-if="isSelf(item)">
                  <span class="self-tip">当前账号，不可修改</span>
                </template>
                <button
                  v-else
                  class="link-btn"
                  :disabled="savingId === item.id"
                  @click="save(item)"
                >
                  {{ savingId === item.id ? '保存中…' : '保存' }}
                </button>
              </td>
            </tr>
            <tr v-if="users.length === 0">
              <td colspan="5" class="empty">暂无用户</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="hint">说明：只能修改角色和部门，不能修改自己的账号（后端会返回 403）。</p>
    </template>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import AdminNav from '../components/AdminNav.vue'
import { api, getErrorMessage, mock, USE_MOCK } from '../api/knowledge'
import { useAuth } from '../composables/useAuth'

const { user } = useAuth()
const users = ref([])
const departments = ref([])
const drafts = reactive({})
const error = ref('')
const success = ref('')
const loading = ref(false)
const savingId = ref(null)

function isSelf(item) {
  return user.value && String(user.value.id) === String(item.id)
}

function syncDrafts() {
  for (const item of users.value) {
    drafts[item.id] = {
      role: item.role,
      department_id: item.department_id
    }
  }
}

async function loadDepartments() {
  try {
    const res = USE_MOCK ? await mock.getDepartments() : await api.getDepartments()
    departments.value = res.items ?? []
  } catch (err) {
    console.error(err)
  }
}

async function loadUsers() {
  loading.value = true
  error.value = ''
  try {
    const res = USE_MOCK ? await mock.getAdminUsers() : await api.getAdminUsers()
    users.value = res.items ?? []
    syncDrafts()
  } catch (err) {
    error.value = getErrorMessage(err, '用户列表加载失败')
  } finally {
    loading.value = false
  }
}

async function save(item) {
  const draft = drafts[item.id]
  const payload = {}
  if (draft.role !== item.role) payload.role = draft.role
  if (draft.department_id !== item.department_id) payload.department_id = draft.department_id
  if (Object.keys(payload).length === 0) {
    success.value = ''
    error.value = '没有需要保存的改动'
    return
  }
  savingId.value = item.id
  error.value = ''
  success.value = ''
  try {
    const res = USE_MOCK
      ? await mock.updateUser(item.id, payload)
      : await api.updateUser(item.id, payload)
    const updated = res.user
    const index = users.value.findIndex((u) => String(u.id) === String(item.id))
    if (index !== -1 && updated) users.value[index] = updated
    syncDrafts()
    success.value = `已更新 ${item.username}`
  } catch (err) {
    error.value = getErrorMessage(err, '保存失败')
    syncDrafts()
  } finally {
    savingId.value = null
  }
}

onMounted(() => {
  loadDepartments()
  loadUsers()
})
</script>

<style src="./admin-shared.css"></style>

<style scoped>
select,
input[type='number'] {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 6px 8px;
  font-size: 13px;
  background: #fff;
}
select:disabled,
input:disabled {
  background: #f1f5f9;
  color: #94a3b8;
}
.dept-name {
  margin-left: 8px;
  color: #64748b;
  font-size: 12px;
}
.self-tip {
  color: #94a3b8;
  font-size: 12px;
}
.hint {
  margin-top: 14px;
  font-size: 12px;
  color: #94a3b8;
}
.success-tip {
  background: #ecfdf5;
  color: #047857;
  border-radius: 10px;
  padding: 10px 14px;
  font-size: 14px;
  margin-bottom: 14px;
}
</style>
