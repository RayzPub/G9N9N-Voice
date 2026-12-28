# G9N9N-Voice Agent Guide

## 验证与代码规范

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
uvx ruff check .
uvx ruff format --check .
```

## 构建与本机安装（重要）

Windows 开始菜单快捷方式与开机自启均指向用户安装目录 `%LOCALAPPDATA%\Programs\G9N9N-Voice\G9N9N-Voice.exe`，而不是仓库里的 `dist\G9N9N-Voice\`。

修改代码后若要更新本机正在使用的版本，**必须**执行打包并安装，不要只停留在 `dist\`：

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1 -IncludeDeviceConfig -Install
```

- `build.ps1` 会先跑单元测试，再用 PyInstaller 打包到 `dist\G9N9N-Voice\` 并自动清理临时 `build\` 目录。
- `-Install` 会调用 `install.ps1` 停止旧进程、覆盖更新 `%LOCALAPPDATA%\Programs\G9N9N-Voice\`（保留已有 `remote.local`）、刷新开始菜单快捷方式 / 开机自启 / 卸载项，并从安装目录启动新版程序。
- 完成后检查 `%LOCALAPPDATA%\G9N9N-Voice.log`，确认 `WeType monitor ready`、`VB-CABLE 播放设备` 与 `已连接 · 按住说话` 均正常。
- **切勿**将 `remote.local` 或任何个人蓝牙 MAC 地址提交到 Git。
