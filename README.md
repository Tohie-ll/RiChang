# 今日用量控制器（DeepSeek 折算消耗 · 余额）

主界面左下角的常驻控制器：按 DeepSeek 官方价格把今日 Claude Code 用量折算成 API 消耗，并实时连接 DeepSeek 余额接口显示账户剩余余额。另带一个贴屏幕右下角、浮在 Claude 等窗口之上的桌面悬浮挂件。

纯 Python 3 标准库实现，无需安装任何依赖。

## 安装包（Windows，免 Python）

从 GitHub Releases 下载 **`RiChang-Setup.exe`**（https://github.com/Tohie-ll/RiChang/releases/latest ），双击即可安装：

- 单文件安装程序：内置 Python 运行时与 tkinter 的 `RiChang.exe` + Inno Setup 安装器，**无需预装 Python、无需管理员权限**
- 默认按当前用户安装到 `%LOCALAPPDATA%\RiChang`；升级安装会先结束正在运行的旧进程（包括旧版 zip / 源码运行时由 `pythonw.exe` 运行的守护与挂件）并清理旧版程序文件，同时保留已有的 `config.json`（API Key 不丢失）
- 自动写入登录自启动项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\RichangTokenWidget`（值为 `"<安装目录>\RiChang.exe" --watchdog`）并启动守护进程；开始菜单有“打开主界面”快捷方式
- 卸载：Windows 设置 → 应用 → RiChang 今日用量控制器，或安装目录下的 `unins000.exe`（结束进程、移除自启动项并删除安装目录，包括其中的 `config.json`）

`RiChang.exe` 单文件也可单独使用：不带参数打开主界面；`--watchdog` 守护进程；`--widget [--no-watch-claude]` 只显示挂件；`--server [--port 8765] [--no-open]` 启动本地服务。

### 旧版安装包（需要本机 Python 3）

`RiChang-Setup-1.1.0.zip` 解压后双击 `install.bat`，需要本机已安装 Python 3（含 tkinter）；构建：`python installer/build_installer.py`。

### 构建免 Python 安装包

```powershell
python -m pip install pyinstaller==6.22.3
python installer/build_exe.py        # 生成 build/exe-dist/RiChang.exe（PyInstaller 单文件）
python installer/build_setup_exe.py  # 用 Inno Setup 6 编译生成 dist/RiChang-Setup.exe
```

需要本机安装 Inno Setup 6（`ISCC.exe` 在 PATH 或默认安装目录即可）。GitHub Actions 工作流 `.github/workflows/build-release.yml` 会在发布 Release 时自动构建，并把 `RiChang-Setup.exe` 上传到该 Release 附件；也可在 Actions 页手动触发（`workflow_dispatch`）下载构建产物。打包工具仅在构建阶段使用，程序运行时仍只依赖 Python 标准库与 tkinter（已打进 exe）。

## 桌面悬浮挂件（贴屏幕右下角）

```powershell
cd "D:\Claude xx\Richang"
pythonw watchdog.py
```

或直接双击 `启动悬浮挂件.bat`（它启动的是守护进程 `watchdog.py`）。只跑挂件本身可用 `pythonw widget.py --no-watch-claude`（不监测 Claude 桌面应用，Claude 未打开时挂件也会一直显示）；不加 `--no-watch-claude` 时，Claude 桌面应用未运行约 1~2 秒后挂件会自动关闭。

**联动规则**
- `watchdog.py` 常驻守护，每 2 秒检查一次：**Claude 桌面应用一打开且挂件未运行，就自动拉起挂件**；Claude 退出后约 1~2 秒挂件自动关闭，守护继续等待 Claude 再次打开
- 从挂件右键菜单点“退出”会同时结束守护，之后不再自动拉起（重新运行 `pythonw watchdog.py` / 双击 bat 即恢复）
- 单实例：重复启动只会保留一个守护和一个挂件；守护运行记录写入 `watchdog.log`

**挂件本身**始终置顶，浮在 Claude 桌面应用等所有窗口之上：

- 平时是屏幕右下角的紧凑胶囊：`● 今日 <折算消耗> · <空闲时段 60时23分后转高峰> · 余额 <剩余>`（「今日」左侧圆点按当前时段着色，与展开卡片一致：空闲为绿色、高峰为黄色；未配置 Key 时末尾显示 `未配置 Key`）
- 鼠标悬浮：展开卡片，显示折算消耗（小字拆分命中 / 未命中 / 输出金额；右侧带色点显示当前时段与倒计时，如 `● 空闲时段 · 60 小时 23 分钟后转高峰`（绿）或 `● 高峰时段 · 1 小时 23 分钟后转空闲`（黄）；倒计时只按小时与分钟显示，不折算天数）、DeepSeek 剩余余额（赠送 / 充值 / 更新时间）
- 未配置 Key 时：点击卡片底部蓝色提示或胶囊即可弹出输入框
- 全局热键 `Alt+Q`（默认）：在任意窗口中切换隐藏 / 显示挂件（默认启动时显示；隐藏后挂件进程继续在后台运行，按快捷键再次唤出）
- 修改快捷键：挂件右键菜单 →「设置快捷键…」，在弹窗中直接按下新的组合键（需包含 Ctrl / Alt / Shift / Win 之一，主键支持字母 A-Z、数字 0-9、F1-F12；Esc 取消，Backspace 恢复默认 `Alt+Q`），也可在 `config.json` 中修改 `widget_hotkey` 字段（如 `"Ctrl+Alt+Q"`）；新快捷键被其他程序占用时会提示并保留原快捷键，设置成功后自动保存并立即生效
- 右键菜单：配置 DeepSeek API Key… / 立即刷新 / 隐藏挂件（当前快捷键） / 设置快捷键… / 打开主界面（自动启动本地服务并打开浏览器）/ 退出
- 数据与 Web 主界面同源，每 8 秒自动刷新
- 监测 Claude 桌面应用进程（`WindowsApps\Claude_*\app\Claude.exe` 或安装版 `AnthropicClaude\`）；Claude Code CLI 的 `claude.exe` 不算

### 登录后自动生效（开机自启）

上面的“Claude 打开就自动拉起挂件”要在重启电脑后依然生效，需要把守护加入登录启动项。任选其一：

1. PowerShell 写入当前用户 Run 键（无需管理员）：

```powershell
$py = (Get-Command pythonw).Source
Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'RichangTokenWidget' -Value ('"' + $py + '" "D:\Claude xx\Richang\watchdog.py"')
```

取消自启：

```powershell
Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'RichangTokenWidget'
```

2. 按 `Win+R` 输入 `shell:startup`，把 `启动悬浮挂件.bat` 的快捷方式放进打开的启动文件夹。

## Web 主界面启动

```powershell
cd "D:\Claude xx\Richang"
python server.py
```

启动后自动打开 http://127.0.0.1:8765/ （加 `--no-open` 不自动打开，`--port 9000` 换端口）。服务只监听本机 127.0.0.1，按 Ctrl+C 停止；`/api/*` 只接受来自本机地址页面的请求（校验 Host、Sec-Fetch-Site、Origin/Referer 与 JSON Content-Type，拒绝跨站请求）。页面顶部有当前时段徽章（如 `● 空闲时段 · 60 小时 23 分钟后进入高峰时段`），成本卡与左下角控制器也同步显示当前时段与倒计时（高峰时显示多少时间后进入空闲时段，空闲时显示多少时间后进入高峰时段；只显示小时和分钟，不折算天数），每 8 秒自动更新。

## 配置 DeepSeek API Key

任选其一：

1. 在页面（或左下角控制器）的输入框粘贴 API Key 并保存，写入同目录 `config.json`（明文，请勿分享该文件；写入采用临时文件原子替换并加锁，避免多进程互相覆盖）。
2. 设置环境变量 `DEEPSEEK_API_KEY`（优先级高于 `config.json`）。此时页面会提示当前凭据来自环境变量，并禁用“更换 API Key / 清除已保存的 Key”按钮——页面上的修改不会生效，需改环境变量后重启。

未配置 Key 时，用量统计与折算照常显示，余额区显示“未配置 Key”。

## 崩溃日志

程序（挂件、守护进程、本地服务）遇到未捕获异常时，会把时间、运行角色、环境信息与完整堆栈追加写入 `crash.log`，位置与 `config.json` 同目录：安装后为 `%LOCALAPPDATA%\RiChang\crash.log`，源码运行为项目目录。Tk 回调异常、后台线程异常、HTTP 处理异常与守护循环异常都会记录；单个日志超过 256KB 时自动轮换为 `crash.log.1`。排查闪退问题时把该文件附上即可。

## 数据口径

- **今日消耗折算**：读取本机 Claude Code 会话记录 `~/.claude/projects/**/*.jsonl`，按 `message.id` 去重，统计本地时区今日所有项目的 assistant 用量（拆分为“输入 · 缓存命中 / 输入 · 缓存未命中 / 输出”），再按下面的价格换算成折算消耗。解析结果按文件修改时间与大小缓存，只有变化过的会话文件才会被重新读取。
- **折算消耗**：按 DeepSeek 官方定价（抓取日期 2026-12-17，https://api-docs.deepseek.com/zh-cn/quick_start/pricing ，单位元/百万 tokens）换算，可切换 `deepseek-flash` 与 `deepseek-v4-pro` 两种口径。Claude 的 `cache_read_input_tokens` 计为缓存命中输入，`input_tokens + cache_creation_input_tokens` 计为未命中输入，`output_tokens` 计为输出。每条请求按其时间的北京时间区分高峰（周一至周五 9:00-12:00、14:00-18:00）与空闲价，空闲价为高峰价一半；中国法定节假日未单独处理。
- **剩余余额**：DeepSeek `GET https://api.deepseek.com/user/balance`，服务端缓存 20 秒，点“刷新”立即更新。

## 文件结构

| 文件 | 作用 |
|---|---|
| `richang.py` | 统一入口：`--widget` / `--watchdog` / `--server` 分派（打包后的 `RiChang.exe` 入口） |
| `paths.py` | 运行时路径适配：源码运行与 PyInstaller 冻结 exe 下的数据目录 / 资源目录 |
| `widget.py` | 贴屏幕右下角的桌面悬浮挂件（tkinter，零依赖） |
| `watchdog.py` | 守护进程：Claude 桌面应用打开时自动拉起挂件 |
| `installer/` | 安装包源码：`RiChang.iss`（Inno Setup）、`build_exe.py`、`build_setup_exe.py`；旧版 zip：`installer.py`、`install.bat`、`uninstall.bat`、`build_installer.py` |
| `.github/workflows/build-release.yml` | GitHub Actions：发布 Release 时自动构建并上传 `RiChang-Setup.exe` |
| `启动悬浮挂件.bat` | 双击后台启动守护（进而拉起挂件，源码运行用） |
| `server.py` | 本地 HTTP 服务与 `/api/*` 路由 |
| `usage_tracker.py` | 聚合 Claude Code 今日用量 |
| `pricing.py` | DeepSeek 价格表、高峰时段判断与费用计算 |
| `deepseek.py` | DeepSeek 余额接口适配层与 API Key 配置 |
| `crashlog.py` | 崩溃日志：未捕获异常 / Tk 回调 / 后台线程异常写入 `crash.log` |
| `static/index.html` `style.css` `app.js` | 主界面与左下角控制器 |
| `config.example.json` | 配置文件示例 |
