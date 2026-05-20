# VideoClipGroup

面向短视频批量生产的 **Web 混剪工具**：浏览器管理任务表与素材，自动语音识别字幕、FFmpeg 压制字幕与贴片，导出成片。

## 🔒 用户系统（v2.1+）

支持多用户注册与登录，任务数据按用户隔离。

| 功能 | 说明 |
|------|------|
| 注册 | 邮箱 + 密码（6 位以上） |
| 登录 | 邮箱 + 密码，Token 有效期 30 天 |
| 登出 | 清除 Token |
| 路由守卫 | 未自动跳转登录页 |
| 错误处理 | 所有 API 返回中文错误提示 |
| 401 自动处理 | Token 过期自动登出并跳转登录 |

**首次使用：** 访问页面 → 自动跳转登录 → 点击「注册新账号」→ 注册后自动跳转登录 → 进入主界面。

---

## 功能

| 能力 | 说明 |
| --- | --- |
| 任务表 | `config/tasks.csv` 批量管理；支持导入视频、组合生成（视频×贴片）、批量 ASR / 渲染 |
| 素材 | 网页上传或放入 `inputs/`；支持多工作区（顶栏切换） |
| 字幕 | faster-whisper 识别；可在设置页维护 ASR 术语纠错词典 |
| 成片 | FFmpeg 烧录字幕 + 叠加 PNG/GIF 贴片；可选 GPU 编码 |
| 设置 | FFmpeg/模型/默认样式/预设；系统状态与磁盘路径展示 |

详细操作见 Web 内 **设置 → 使用说明**。

---

## 技术栈

| 层 | 技术 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Element Plus、Vite |
| 后端 | FastAPI、uvicorn、WebSocket |
| 引擎 | `src/task_core.py`、`asr_engine.py`（faster-whisper）、`video_engine.py`（FFmpeg） |
| 运行 | Python 3.10+（推荐 3.11）、Node.js LTS（仅构建前端时需要） |

---

## 目录结构

```
VideoClipGroup/
├── frontend/src/     → 构建为 frontend/dist/
├── backend/          → API + 静态页挂载
├── src/              → 任务 / ASR / 合成引擎
├── config/           → settings.ini、tasks.csv、词典等
├── inputs/           → videos、stickers、subtitles
├── outputs/          → 成片
├── scripts/          → pack.bat（打包用）
├── 启动.bat          → 本机启动 Web
├── 打包.bat          → 构建前端 + PyInstaller 整包
└── requirements-web.txt
```

---

## 部署

### 环境

- **Python**：`pip install -r requirements-web.txt`（项目 conda 环境见 `.cursorrules`）
- **FFmpeg**：推荐随 `imageio-ffmpeg` 安装；须支持 `subtitles` 滤镜（libass）
- **前端**：`cd frontend && npm ci && npm run build`（生成 `frontend/dist/index.html`）

可选：在项目根建 **`python_exe_path.txt`**（一行，写 `python.exe` 完整路径），供双击 bat 时使用 Anaconda 环境。

### 方式一：源码 + 浏览器（开发 / 内网服务器）

```bat
pip install -r requirements-web.txt
cd frontend && npm ci && npm run build
```

内网多人访问时，启动前设置（系统环境变量或当前 cmd 窗口）：

```bat
set VIDEOCLIPGROUP_ALLOW_LAN=1
set VIDEOCLIPGROUP_WORKSPACE_DELETE_PASSWORD=你的强口令
```

启动：

```bat
启动.bat
```

或：`python backend/web_entry.py`（须在项目根执行）。

浏览器打开 `http://127.0.0.1:3000`（端口由 `VIDEOCLIPGROUP_PORT` 控制，默认 3000）。其它电脑用 `http://<服务器IP>:3000`。

**注意**：生产构建前端时勿在 `.env.production` 里写 `VITE_API_BASE` / `VITE_WS_URL` 为 `127.0.0.1`；留空走同源 `/api`。经 Nginx 反代时设置 `client_max_body_size 800m`（单文件上传上限 800MB）。

### 方式二：PyInstaller 免 Python 分发

在开发机执行 **`打包.bat`**（内部调用 `scripts\pack.bat`），产物目录：

`dist\VideoClipGroupWeb\` → 整包拷贝到目标机，双击 `VideoClipGroupWeb.exe`。配置与素材在 exe 同级 `config/`、`inputs/`、`outputs/`。

仅构建前端：`打包.bat frontend`。

### 健康检查

| 接口 | 用途 |
| --- | --- |
| `GET /api/system/health` | 存活 |
| `GET /api/system/ready` | 就绪（FFmpeg、前端 dist、磁盘空间） |
| `GET /api/system/metrics` | 运行时长、活跃任务、磁盘等 |
| `GET /api/system/status` | 详细环境（设置页同源） |

---

## 常用环境变量

| 变量 | 说明 |
| --- | --- |
| `VIDEOCLIPGROUP_PORT` | 监听端口，默认 `3000` |
| `VIDEOCLIPGROUP_HOST` | 默认 `0.0.0.0` |
| `VIDEOCLIPGROUP_ALLOW_LAN` | `1` 时允许内网其它主机跨域访问 |
| `VIDEOCLIPGROUP_OPEN_BROWSER` | `0` 启动时不自动开浏览器 |
| `VIDEOCLIPGROUP_WHISPER_MODEL_DIR` | 本地 Whisper 模型目录 |
| `VIDEOCLIPGROUP_WORKSPACE_DELETE_PASSWORD` | 删除工作区口令（生产务必修改） |
| `VIDEOCLIPGROUP_MIN_DISK_FREE_GB` | 就绪探针磁盘下限，默认 `1` |
| `VIDEOCLIPGROUP_SMB_UNC` 等 | 可选，设置页展示 SMB/UNC 说明 |

---

## ASR 模型离线安装（下载易中断时）

程序使用 **faster-whisper**，任务表「ASR模型」列或 `config/settings.ini` 的 `[asr] default_model` 填模型名（如 `base`、`small`、`medium`、`large-v3`）。**有本地目录则不再联网下载**。

### 推荐目录（整包复制用）

把模型文件夹放到项目根下（与 `启动.bat` 同级）：

```
VideoClipGroup/
└── models/
    └── faster-whisper/
        ├── base/          ← 任务里填 base 时用
        │   ├── model.bin
        │   ├── config.json
        │   └── …（其它 json 等同目录即可）
        ├── small/
        ├── medium/
        └── large-v3/
```

**判定是否放对**：该模型目录里必须有 **`model.bin`**。启动时控制台会打印 `[ASR] READY base` 表示识别到。

也可自定义根目录，设置环境变量（启动前）：

```bat
set VIDEOCLIPGROUP_WHISPER_MODEL_DIR=D:\VideoClipGroup\models\faster-whisper
```

### 方式 A（推荐）：浏览器手动下载

命令行不稳定时，用浏览器最省事。以 **base** 模型为例（其它模型只改网址里的模型名）。

**1. 打开模型页（任选一个能打开的）**

| 站点 | 链接 |
| --- | --- |
| 国内镜像 | https://hf-mirror.com/Systran/faster-whisper-base/tree/main |
| 官方 | https://huggingface.co/Systran/faster-whisper-base/tree/main |

**2. 在文件列表里逐个下载**（点文件名右侧 **↓**，或点进文件再点 Download）

只需这 **4 个**（不要下 `README.md`、`.gitattributes` 也行）：

| 文件名 | 大约大小 | 说明 |
| --- | --- | --- |
| `model.bin` | **约 145 MB** | 必须；小于 1MB 说明没下完 |
| `config.json` | 约 2 KB | 必须 |
| `tokenizer.json` | 约 2.1 MB | 必须 |
| `vocabulary.txt` | 约 450 KB | 必须（注意是 **.txt** 不是 .json） |

**没有** `vocabulary.json`、`preprocessor_config.json`，下了也是 15 字节的错误页。

**3. 放到项目目录**

在资源管理器中新建并打开：

`E:\PycharmProjects\VideoClipGroup\models\faster-whisper\base\`

把下载的 4 个文件**直接放进这一层**（不要再套子文件夹）：

```
models\faster-whisper\base\
├── model.bin
├── config.json
├── tokenizer.json
└── vocabulary.txt
```

**4. 核对大小（PowerShell）**

```powershell
Get-ChildItem E:\PycharmProjects\VideoClipGroup\models\faster-whisper\base |
  Select-Object Name, @{N='MB';E={[math]::Round($_.Length/1MB,2)}}
```

`model.bin` 的 MB 应在 **138～145** 之间。然后重启 `启动.bat`，看 `[ASR] READY base`。

**5. 拷到部署机**

把整个 `models\faster-whisper\base` 文件夹复制到服务器项目根下相同路径，或设置 `VIDEOCLIPGROUP_WHISPER_MODEL_DIR` 指向该目录。

**浏览器下载 `model.bin` 中断时**：用 Chrome/Edge 自带续传、或 IDM/Free Download Manager 等，粘贴直链（镜像示例）：

`https://hf-mirror.com/Systran/faster-whisper-base/resolve/main/model.bin`

---

### 下载失败时先清理（命令行方式用）

若曾用 `hf download` / curl 失败，先删半成品再试：

```powershell
cd E:\PycharmProjects\VideoClipGroup
Remove-Item -Recurse -Force models\faster-whisper\base -ErrorAction SilentlyContinue
```

### 方式 B：curl 断点续传

Windows 10+ 自带 `curl.exe`，从 **hf-mirror** 直链拉文件（把 `base` 换成你的模型名）：

```powershell
cd E:\PycharmProjects\VideoClipGroup
$repo = "Systran/faster-whisper-base"
$dir  = "models\faster-whisper\base"
$base = "https://hf-mirror.com/$repo/resolve/main"
New-Item -ItemType Directory -Force -Path $dir | Out-Null

# 文件名须与 HuggingFace 仓库一致（无 preprocessor_config.json；是 vocabulary.txt 不是 .json）
$files = @("config.json", "tokenizer.json", "vocabulary.txt", "model.bin")
foreach ($f in $files) {
  Write-Host ">>> $f"
  curl.exe -L --retry 10 --retry-delay 5 --connect-timeout 60 -C - -o "$dir\$f" "$base/$f"
}
# model.bin 正常约 145MB；若只有 1～2KB 说明下成了 LFS 指针或错误页，删掉重下
(Get-Item "$dir\model.bin").Length / 1MB
```

`model.bin` 约 **145MB**（上面最后一行应接近 `138`～`145`）。中断后**只对 model.bin 再跑一条 curl** 即可续传：

```powershell
curl.exe -L --retry 10 --retry-delay 5 --connect-timeout 60 -C - -o "$dir\model.bin" "$base/model.bin"
```

若 curl 多次 `Connection reset`，用浏览器打开  
`https://hf-mirror.com/Systran/faster-whisper-base/tree/main`  
只下载 **model.bin**（约 145MB）和 **vocabulary.txt**（约 450KB）到同一目录；你已有 `config.json`、`tokenizer.json` 可保留。

| 任务表 ASR模型 | 镜像页 |
| --- | --- |
| `tiny` | https://hf-mirror.com/Systran/faster-whisper-tiny |
| `base` | https://hf-mirror.com/Systran/faster-whisper-base |
| `small` | https://hf-mirror.com/Systran/faster-whisper-small |
| `medium` | https://hf-mirror.com/Systran/faster-whisper-medium |
| `large-v3` | https://hf-mirror.com/Systran/faster-whisper-large-v3 |

### 方式 C：`hf download` 或 Python（镜像有时对 CLI 不生效）

先设镜像并清理目录，再下载到**默认缓存**（不要先用 `--local-dir`，易留锁文件）：

```powershell
$env:HF_ENDPOINT = "https://hf-mirror.com"
hf download Systran/faster-whisper-base
```

成功后从缓存拷到项目（路径里 `<哈希>` 为随机目录名）：

```powershell
$src = Get-ChildItem "$env:USERPROFILE\.cache\huggingface\hub\models--systran--faster-whisper-base\snapshots" -Directory | Select-Object -First 1
New-Item -ItemType Directory -Force -Path models\faster-whisper\base | Out-Null
Copy-Item -Path "$($src.FullName)\*" -Destination models\faster-whisper\base -Recurse -Force
```

若仍报 `huggingface.co` / `Local entry not found`，说明 CLI 未走镜像或网络拦了 Hub，请改用上面的 **方式 A（curl）** 或 **方式 C（浏览器）**。

也可用 Python 显式指定 endpoint：

```powershell
$env:HF_ENDPOINT = "https://hf-mirror.com"
python -c "from huggingface_hub import HfApi; HfApi(endpoint='https://hf-mirror.com').snapshot_download('Systran/faster-whisper-base', local_dir=r'models/faster-whisper/base')"
```

### 方式 D：从本机 HuggingFace 缓存里拷贝

若曾在其它项目里下过模型，缓存一般在：

`C:\Users\<用户名>\.cache\huggingface\hub\models--systran--faster-whisper-base\snapshots\<一串哈希>\`

把 **snapshots 下那一层**（内含 `model.bin`）里的所有文件复制到：

`VideoClipGroup\models\faster-whisper\base\`

### 模型体积参考（便于 U 盘拷贝）

| 模型 | 约体积 |
| --- | --- |
| tiny | ~75 MB |
| base | ~145 MB |
| small | ~465 MB |
| medium | ~1.5 GB |
| large-v3 | ~3 GB |

### 部署机校验

重启 `启动.bat`，看开头是否有：

```text
[ASR] 本地模型根目录: ...\models\faster-whisper
[ASR] READY base
```

若显示 `MISS base`，说明路径或 `model.bin` 不对。识别日志里出现 **`已使用本地模型目录:`** 即表示离线加载成功。

---

## 配置摘要

- **`config/settings.ini`**：FFmpeg 路径、`[asr]` 模型、`[output]` GPU 编码等默认值。
- **`config/tasks.csv`**：任务表（UTF-8）；Web 会读写。
- **`config/asr_lexicon.json`**：ASR 术语替换，例如 `{"replacements":{"错词":"正词"}}`，也可在设置页编辑。

---

## 回滚（简要）

1. 停服务（关闭启动窗口）。  
2. 用备份目录或 `git checkout <上一版本>` 恢复代码；保留生产 `config/`、`inputs/`、`outputs/`、`workspaces/`。  
3. 若前端有变：`cd frontend && npm run build`。  
4. 再执行 `启动.bat`，确认 `/api/system/ready` 中 `ready` 为 `true`。

---

## 常见问题

- **其它电脑打不开 / 上传失败**：检查 `VIDEOCLIPGROUP_ALLOW_LAN=1`、防火墙放行端口、前端未写死 127.0.0.1。  
- **FFmpeg not found**：`pip install imageio-ffmpeg` 或在 `settings.ini` 填写 `[ffmpeg] path`。  
- **字幕方块**：任务表或设置里改用已安装中文字体（如 `Microsoft YaHei`）。  
- **numpy 报错**：须 `numpy<2`（见 `requirements-web.txt`）。  
- **打包 exe 闪退**：运行包内 `START_WEB_DEBUG.bat` 或查看 `VideoClipGroupWeb_error.log`。  
- **ASR 模型下载中断**：按上文「ASR 模型离线安装」预下载后复制 `models\faster-whisper\<模型名>\`，勿依赖运行时联网。

---

## 版本

- 代号：VideoClipGroup · Web 2.x  
- 架构：Vue 前端 + FastAPI 后端，无桌面 GUI
