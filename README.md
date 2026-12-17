# Token 用量控制器

主界面左下角的常驻控制器：显示今日 token 使用量，按 DeepSeek 官方价格折算成 API 消耗，并实时连接 DeepSeek 余额接口显示账户剩余余额。另带一个贴屏幕右下角、浮在 Claude 等窗口之上的桌面悬浮挂件。

纯 Python 3 标准库实现，无需安装任何依赖。

## 安装包（Windows）

从 GitHub Releases 下载 `RiChang-Setup-1.0.0.zip`（https://github.com/Tohie-ll/RiChang/releases/latest ），解压后双击 `install.bat`：

- 需要本机已安装 Python 3（含 tkinter）；程序本身零第三方依赖
- 默认安装到 `%LOCALAPPDATA%\RiChang`，也可用 `python installer.py install --dir <目录>` 指定位置
- 安装器会复制程序、写入登录自启动项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\RichangTokenWidget` 并启动守护进程；升级安装会保留已有的 `config.json`（API Key 不丢失）
- 卸载：运行安装目录下的 `uninstall.bat`（结束进程、移除自启动项并删除安装目录，包括其中的 `config.json`）

重新构建安装包：`python installer/build_installer.py`，输出 `dist/RiChang-Setup-<版本>.zip`。

## 桌面悬浮挂件（贴屏幕右下角）

```powershell
cd "D:\Claude xx\Richang"
pythonw watchdog.py
```

或直接双击 `启动悬浮挂件.bat`（它启动的是守护进程 `watchdog.py`）。只跑挂件本身可用 `pythonw widget.py`。

**联动规则**
- `watchdog.py` 常驻守护，每 2 秒检查一次：**Claude 桌面应用一打开且挂件未运行，就自动拉起挂件**；Claude 退出后约 3~6 秒挂件自动关闭，守护继续等待 Claude 再次打开
- 从挂件右键菜单点“退出”会同时结束守护，之后不再自动拉起（重新运行 `pythonw watchdog.py` / 双击 bat 即恢复）
- 单实例：重复启动只会保留一个守护和一个挂件；守护运行记录写入 `watchdog.log`

**挂件本身**始终置顶，浮在 Claude 桌面应用等所有窗口之上：

- 平时是屏幕右下角的紧凑胶囊：`今日 <token> · <折算消耗> · <空闲时段/高峰时段> · 余额 <剩余>`（未配置 Key 时显示 `未配置 Key`）
- 鼠标悬浮：展开卡片，显示今日 Token 细分（缓存命中 / 未命中 / 输出）、折算消耗（右侧带色点显示当前是 ● 空闲时段（绿）还是 ● 高峰时段（黄））、DeepSeek 剩余余额（赠送 / 充值 / 更新时间）
- 未配置 Key 时：点击卡片底部蓝色提示或胶囊即可弹出输入框
- 右键菜单：配置 DeepSeek API Key… / 立即刷新 / 打开主界面（需运行 `server.py`）/ 退出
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

启动后自动打开 http://127.0.0.1:8765/ （加 `--no-open` 不自动打开，`--port 9000` 换端口）。服务只监听本机 127.0.0.1，按 Ctrl+C 停止。页面顶部有当前时段徽章（如 `● 空闲时段 · 明日 09:00 转高峰`），成本卡与左下角控制器也同步显示当前是高峰/空闲时段，每 8 秒自动更新。

## 配置 DeepSeek API Key

任选其一：

1. 在页面（或左下角控制器）的输入框粘贴 API Key 并保存，写入同目录 `config.json`（明文，请勿分享该文件）。
2. 设置环境变量 `DEEPSEEK_API_KEY`（优先级高于 `config.json`）。

未配置 Key 时，用量统计与折算照常显示，余额区显示“未配置 Key”。

## 数据口径

- **今日 Token 用量**：读取本机 Claude Code 会话记录 `~/.claude/projects/**/*.jsonl`，按 `message.id` 去重，统计本地时区今日所有项目的 assistant 用量，拆分为“输入 · 缓存命中 / 输入 · 缓存未命中 / 输出”。
- **折算消耗**：按 DeepSeek 官方定价（抓取日期 2026-12-17，https://api-docs.deepseek.com/zh-cn/quick_start/pricing ，单位元/百万 tokens）换算，可切换 `deepseek-flash` 与 `deepseek-v4-pro` 两种口径。Claude 的 `cache_read_input_tokens` 计为缓存命中输入，`input_tokens + cache_creation_input_tokens` 计为未命中输入，`output_tokens` 计为输出。每条请求按其时间的北京时间区分高峰（周一至周五 9:00-12:00、14:00-18:00）与空闲价，空闲价为高峰价一半；中国法定节假日未单独处理。
- **剩余余额**：DeepSeek `GET https://api.deepseek.com/user/balance`，服务端缓存 20 秒，点“刷新”立即更新。

## 文件结构

| 文件 | 作用 |
|---|---|
| `widget.py` | 贴屏幕右下角的桌面悬浮挂件（tkinter，零依赖） |
| `watchdog.py` | 守护进程：Claude 桌面应用打开时自动拉起挂件 |
| `installer/` | Windows 安装包源码：`installer.py`、`install.bat`、`uninstall.bat`、构建脚本 `build_installer.py` |
| `启动悬浮挂件.bat` | 双击后台启动守护（进而拉起挂件） |
| `server.py` | 本地 HTTP 服务与 `/api/*` 路由 |
| `usage_tracker.py` | 聚合 Claude Code 今日用量 |
| `pricing.py` | DeepSeek 价格表、高峰时段判断与费用计算 |
| `deepseek.py` | DeepSeek 余额接口适配层与 API Key 配置 |
| `static/index.html` `style.css` `app.js` | 主界面与左下角控制器 |
| `config.example.json` | 配置文件示例 |
