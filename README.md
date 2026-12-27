# AutoStudy-Windows（超星学习通 Windows 多账号本地 AI 自动刷课）

基于学习通官网真实播放器与本地 AI 模型（Ollama + `qwen3.5:4b`）的 Windows 自动化学习辅助工具。**无需配置数据库、无需购买云端 API Key、不懂编程也能按步骤双击运行。**

> [!NOTE]
> 本项目仅供学习交流与自动化技术研究使用，请尊重平台规则与版权，勿用于商业用途。AI 答题存在答错的可能，实际学习进度与成绩请以学习通官方显示为准。

---

## 功能特点

- **多账号隔离挂机**：支持同时添加多个学习通账号，每个账号使用独立浏览器窗口，互相不串号；可一键同时开始多个账号任务。
- **官网真实播放**：自动调用本机 Edge / Chrome 播放视频（默认静音），由学习通官网真实记录进度，无需 MongoDB。
- **PPT / 文档自动翻页浏览**：遇到学习通内置 PPT / PDF / 文档任务点时自动模拟翻页与下拉到底，等平台确认完成后自动切下一节；遇到纯文字导读等无视频章节也不会再卡死中断。
- **本机免费 AI 自动答题**：内置便携版 Ollama 安装脚本，自动拉取本地视觉语言模型 `qwen3.5:4b`（约 3.3 GB），视频中途弹窗选择题与章节测验均可本地自动作答，不上传任何隐私数据。
- **防卡死全自动增强**：
  - 禁止 AI 遇到拿不准的题目直接留空；
  - 若 AI 未给出有效答案，会自动附带单题截图重试一次；
  - 重试仍失败时自动填入合法默认答案并继续提交，避免无人值守挂机时卡死在当前章节。
  - 测验提交弹窗支持自动检测与间隔重试（5s / 10s / 20s / 每 30s）。

---

## 零基础使用教程（Windows 10 / 11 64 位）

完全不懂编程的朋友，只需要跟着下面 **4 步** 操作即可：

### 第 1 步：安装两个基础环境（只需装一次）

1. **安装 Python（3.10 及以上，推荐 3.12）**
   - 打开官网下载安装包：https://www.python.org/downloads/
   - 双击安装时，**最底下一定要勾选 `Add python.exe to PATH`**，然后点 `Install Now` 一路完成。
2. **安装 Node.js（LTS 长期支持版）**
   - 打开官网下载 **LTS** 版本安装包：https://nodejs.org/
   - 双击安装包，全部保持默认一路点 `Next` 安装完成即可。

> **进阶快捷方式（可选）**：会用命令行的同学，直接打开 PowerShell 运行下面两行即可装完，装完重开窗口：
> ```powershell
> winget install Python.Python.3.12
> winget install OpenJS.NodeJS.LTS
> ```

---

### 第 2 步：下载并解压本项目

1. 点击本页面右上角的绿色 **`<> Code`** 按钮 → 选择 **`Download ZIP`** 下载压缩包。
2. 将压缩包**完整解压**到一个独立的文件夹（例如 `D:\AutoStudy-Windows`）。
   - **不要**在压缩软件预览窗口里直接双击运行。
   - **不要**把 `.bat` 文件单独拖到桌面上运行（如需桌面快捷方式，请右键 `Start-AutoStudy.bat` → 发送到 → 桌面快捷方式）。

---

### 第 3 步：安装本地 AI 模型（需要自动答题时必做，只需做一次）

1. 打开解压后的文件夹，双击运行 **`Install-AI.bat`**。
2. 程序会自动创建 Python 虚拟环境、安装依赖、下载官方便携版 Ollama，并联网下载约 **3.3 GB** 的 `qwen3.5:4b` 模型。
3. 耐心等待窗口提示 **`安装完成，可以在 AutoStudy 里启用本地 AI。`** 后按任意键关闭即可。
   - 如果中途断网，重新双击 `Install-AI.bat` 会自动断点续传，不会从头下载。
   - 所有账号共用同一份本地模型。

---

### 第 4 步：启动并开始挂机

1. 双击运行 **`Start-AutoStudy.bat`**。
   - 首次运行会自动安装 Node 依赖（`cheerio`）并检测本机 Edge / Chrome（若两者都没有才会自动下载 Chromium）。
   - **请保持弹出的黑色命令窗口一直打开**，关闭黑框程序就会停止。
2. 浏览器会自动打开控制台页面；若未自动打开，手动访问命令窗口中显示的地址：
   - 默认地址：`http://127.0.0.1:3001/`（端口被占用时自动顺延为 `http://127.0.0.1:3002/`）。
3. 在控制台页面操作：
   - 点击 **「添加账号」** → 在弹出的学习通浏览器窗口中扫码或输入账号密码登录；
   - 回到控制台点击 **「读取课程」** → 在下拉框选择要刷的课程（点击账号名旁边的铅笔图标可加备注）；
   - 如需全自动交章节测验，勾选 **「自动填写并提交章节测验」**；
   - 点击 **「开始连续播放」**（多账号可点 **「开始已选课程」**）。
4. **以后每次使用**：直接双击 **`Start-AutoStudy.bat`** 即可，无需再运行 `Install-AI.bat`。

---

## 常见问题与排障（FAQ）

### 1. 运行 `Install-AI.bat` 报错 `redirect target not allowed ... resolves to non-public 198.18.x.x`
- **原因**：你电脑开启了代理软件（如 Clash Verge / Mihomo 等）的 **Fake-IP** 模式，把 Ollama 的模型下载域名 `*.r2.cloudflarestorage.com` 解析成了 `198.18.0.0/15` 假 IP，被 Ollama 的安全策略拦截。
- **解决方法**（任选其一，下载完成后可恢复原设置）：
  1. 在代理软件中**临时关闭 Fake-IP**（切换为 `Redir-Host` 模式）；
  2. 或在代理软件的 `fake-ip-filter` 列表中加入 `+.r2.cloudflarestorage.com`；
  3. 或临时关闭代理直连下载。
- 调整后重新双击 **`Install-AI.bat`** 即可顺利下载。

### 2. 双击后提示「未检测到 Python」或「未检测到 Node.js」
- 请按上面「第 1 步」安装 Python 3.12（务必勾选 **`Add python.exe to PATH`**）和 Node.js LTS。
- 安装完成后重新双击即可。

### 3. 刷课中途停在某个页面 / 遇到验证码 / 倒计时考试
- 控制台点击对应账号的 **「显示窗口」** 切回学习通浏览器页面手动处理即可；
- 检测到带倒计时的正式考试页面时，程序会自动暂停并提醒你自行作答，不会乱交卷。

### 4. 同时挂多个账号要注意什么？
- 请点击「添加账号」分别登录**不同的**学习通账号，不要在两个窗口重复登录同一个账号；
- 每个账号同时播放一门课，多账号共用本机 AI 模型，答题时会自动排队。

---

## 项目目录说明

```text
AutoStudy-Windows/
├── Install-AI.bat             # 一键安装本地 Ollama 与 Qwen3.5 4B 模型
├── Start-AutoStudy.bat        # 一键启动控制台（日常使用双击这个）
├── Setup-AutoStudy.ps1        # 自动初始化 Python 虚拟环境、依赖与浏览器检测
├── setup_local_ai.py          # 便携版 Ollama 下载校验与模型拉取脚本
├── requirements-autostudy.txt # Python 依赖清单
├── assistant_core/
│   └── local_ai.py            # 本地 Ollama 服务管理
└── AutoStudy/
    ├── server.js              # 本地控制台 Web 服务（127.0.0.1:3001）
    ├── start.bat              # 自动检测 Node 与安装依赖并启动服务
    ├── browser_player.py      # Playwright 浏览器自动播放与章节调度
    ├── video_quiz.py          # 视频中途弹窗选择题 AI 作答
    ├── chapter_quiz.py        # 章节测验 AI 作答（含截图重试与兜底提交）
    ├── modules/               # 学习通课程读取与播放控制模块
    ├── public/                # 控制台前端页面
    └── LICENSE                # ISC 开源许可证
```

---

## 致谢与开源协议

- 本项目课程读取功能基于 [purpleru/AutoStudy](https://github.com/purpleru/AutoStudy) 开发，保留原项目 [AutoStudy/readme.md](AutoStudy/readme.md) 与 [AutoStudy/LICENSE](AutoStudy/LICENSE)。
- 遵循 **ISC License**，详见根目录 [LICENSE](LICENSE)。
