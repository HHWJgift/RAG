-- 登录与部门权限初始化脚本
-- 仅包含本次新增的三张登录相关表：departments / users / sessions
-- 说明：官方 postgres 镜像仅在数据目录为空（首次初始化）时自动执行本脚本；
--       已有 ./local_data/postgres 数据时不会自动执行。

-- ===== 部门表 =====
CREATE TABLE IF NOT EXISTS departments (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) UNIQUE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ===== 用户表 =====
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    department_id INT REFERENCES departments(id),
    role VARCHAR(50) DEFAULT 'user',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ===== 会话表 =====
CREATE TABLE IF NOT EXISTS sessions (
    session_id VARCHAR(128) PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ===== 测试部门 =====
INSERT INTO departments (name) VALUES ('A部门'), ('B部门')
ON CONFLICT (name) DO NOTHING;

-- ===== 测试账号（密码均为 123456，bcrypt 加密；按部门名称关联 department_id） =====
-- A_user 为管理员（admin，可访问 /api/admin/audits*），B_user 为普通用户（user）
INSERT INTO users (username, password_hash, department_id, role)
SELECT 'A_user', '$2b$12$NMKtMrBgbBmUa6SgS0tQd.wGQJ4Pk8figecpm6Oc5iTzQPTvjUffW', d.id, 'admin'
FROM departments d WHERE d.name = 'A部门'
ON CONFLICT (username) DO NOTHING;

INSERT INTO users (username, password_hash, department_id, role)
SELECT 'B_user', '$2b$12$NMKtMrBgbBmUa6SgS0tQd.wGQJ4Pk8figecpm6Oc5iTzQPTvjUffW', d.id, 'user'
FROM departments d WHERE d.name = 'B部门'
ON CONFLICT (username) DO NOTHING;
