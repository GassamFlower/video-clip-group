# VideoClipGroup 开发日志

## 阶段一（2026-05-20）

### 目标
VideoClipGroup 视频批量混剪 Web 平台 — 用户系统 + 错误处理
- US-1 用户注册与登录
- US-2 用户友好的错误提示

### 交付物

#### 新建文件
| 文件 | 说明 |
|------|------|
| `backend/app/services/user_auth.py` | 用户认证模块：注册/登录/Token 验证（SQLite + SHA-256 密码哈希） |
| `backend/app/api/auth.py` | 认证 API 路由：`POST /api/auth/register`、`POST /api/auth/login`、`POST /api/auth/logout`、`GET /api/auth/me`，以及 `require_auth` 依赖注入 |
| `frontend/src/stores/auth.ts` | Vue 响应式认证状态管理（localStorage 持久化） |
| `frontend/src/views/Login.vue` | 登录/注册页面（Element Plus 表单，支持模式切换） |

#### 修改文件
| 文件 | 改动 |
|------|------|
| `backend/main.py` | 添加 auth 路由、404/500 标准化错误响应（中文） |
| `frontend/src/router/index.ts` | 添加 `/login` 路由、`beforeEach` 导航守卫（未登录跳转登录页） |
| `frontend/src/api/index.ts` | 请求拦截器添加 Bearer Token、响应拦截器统一中文错误处理 + 401 自动登出 |
| `frontend/src/App.vue` | 添加用户信息下拉菜单 + 退出登录功能 |

### 功能验证

后端自测（execute_code）：
```
✅ 注册: 新用户创建成功
✅ 登录: token 返回正确
✅ Token 验证: 通过
✅ 错误密码拦截: 返回"邮箱或密码错误"
✅ 重复注册拦截: 返回"该邮箱已被注册"
✅ 登出后 Token 失效
```

前端构建（npm run build）：
```
✅ Login 页面编译: Login-D4WtAzQQ.js (3.52 kB)
✅ 全部 1801 个模块转换成功
✅ Auth store 已打包至主 chunk
```

### 如何使用
- 首次使用：访问首页 → 自动跳转 `/login` → 点击"注册新账号"
- 已注册用户：直接登录 → 跳转回之前访问的页面
- 登录后：顶栏右侧显示用户昵称 + 下拉菜单（退出登录）
- 所有 API 请求自动带 Token，401 自动跳转登录页
- 所有错误统一返回中文消息

### 下一阶段目标
见 `docs/产品规划书_三项目.md`：
```
第 4 周：VideoClipGroup Phase 2 预设字幕模板库（US-3）+ 任务进度展示（US-4）
第 5 周：门神景区 票务集成 + 对话分析（US-4, US-5）
第 6 周：三项目打磨 + 部署文档 + 录演示
```
