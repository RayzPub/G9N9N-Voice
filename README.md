# G9N9N-Voice

**把 Google Chromecast 语音遥控器（G9N9N）变成 Windows 11 的蓝牙无线语音输入按钮，配合微信输入法即按即说。**

*Turn a Google Chromecast G9N9N remote into a Bluetooth microphone & push-to-talk controller for Windows 11 with WeType integration.*

![G9N9N 遥控器按键与语音链路示意图](assets/remote-guide.png)

## 准备环境

- **遥控器**：Google Chromecast 语音遥控器 **G9N9N**（设备 ID `18D1:9450`，需带麦克风并支持蓝牙语音 ATVV；纯红外款不支持）。
- **系统**：Windows 11 x64（支持低功耗蓝牙 BLE）。
- **依赖软件**：[VB-CABLE](https://vb-audio.com/Cable/) 虚拟声卡 + [微信输入法 Windows 版](https://z.weixin.qq.com/)（实测 `3.0.4.16`；暂未适配豆包输入法）。

## 快速开始

1. **配对遥控器**  
   打开 Windows **设置 → 蓝牙和设备 → 添加设备 → 蓝牙**，同时长按遥控器 **返回 + 主页** 至指示灯闪烁，选择 **Chromecast Remote**（[Google 配对说明](https://support.google.com/chromecast/answer/10109990?hl=en)）。

2. **配置虚拟声卡与快捷键**  
   安装 VB-CABLE 并重启，在微信输入法语音设置（或 Windows 声音输入）中选择 **CABLE Output (VB-Audio Virtual Cable)** 作为录音设备（**系统播放输出仍保持耳机或扬声器**）。在微信输入法中绑定左侧快捷键：
   - **按住说话**：<kbd>左 Ctrl</kbd> + <kbd>左 Win</kbd> → 对应遥控器 **彩色语音键**
   - **持续听写**：<kbd>左 Ctrl</kbd> + <kbd>左 Win</kbd> + <kbd>左 Shift</kbd> → 对应遥控器 **YouTube** 键

3. **启动程序**  
   - **打包版**：解压完整目录（保留同级 `_internal`），运行 `G9N9N-Voice.exe`。
   - **源码运行**（需 Python 3.11 + [uv](https://docs.astral.sh/uv/getting-started/installation/)）：
     ```powershell
     uv venv --python 3.11
     uv pip sync requirements.txt
     .\.venv\Scripts\python.exe bridge.py
     ```
   程序常驻系统托盘（右键退出），图标颜色含义：**青绿**就绪 / **红**收音中 / **灰**连接或切换中。微信输入法主动调用 `CABLE Output` 时也会自动唤醒遥控器麦克风。

## 按键速查

| 按键 | 功能 |
| --- | --- |
| **彩色语音键** | 按住说话，松开结束并上屏（单次最长 55 秒） |
| **YouTube** | 单击开启 / 停止持续听写（未触发听写静默 8 秒、持续静音 30 秒或满 5 分钟自动关麦） |
| **Netflix** | 切换语音增强（默认开，最高约 4 倍，自动保存） |
| **侧面音量 ±** | 调节麦克风增益，每次 ±3 dB（−18 ~ +18 dB，自动保存） |
| **方向键 / OK** | 移动光标 / 回车（持续听写中按 OK 结束收音；按住语音键时忽略） |
| **返回** | 收音中发送 `Esc` 取消听写（不撤回已上屏文字） |

> 主页、静音、电源和输入源键无额外映射。

## 常见问题

- **图标变红但没有文字**：先在 Windows 声音输入查看 `CABLE Output` 是否有电平波动；无波动检查音量混合器是否静音了本程序，有波动检查焦点、输入法快捷键及微信输入法安装目录（默认 `%ProgramFiles%\Tencent\WeType`）。
- **按语音键弹出开始菜单 / 模式错乱**：先用键盘验证两组快捷键；检查 PowerToys 等工具是否互换了 Win/Alt，并确认仅持续听写包含 Shift。
- **一直灰色 / 配对了多只遥控器**：先按方向键唤醒。多设备时可在程序旁新建 `remote.local`，仅写一行蓝牙地址（如 `AA:BB:CC:DD:EE:FF`）后重启。
- **开机自启**：按 <kbd>Win</kbd> + <kbd>R</kbd> 输入 `shell:startup`，将 `G9N9N-Voice.exe` 的快捷方式放入其中即可。
- **隐私与本地文件**：本机实时解码转发，**不保存录音**；偏好保存于 `%LOCALAPPDATA%\G9N9N-Voice.ini`，日志位于 `%LOCALAPPDATA%\G9N9N-Voice.log`（分享前请检查）。

## 开发与打包

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
uvx ruff check .
uvx ruff format --check .
.\build.ps1
```

`build.ps1` 会先运行单元测试，再通过 [G9N9N-Voice.spec](G9N9N-Voice.spec) 打包至 `dist\G9N9N-Voice\`。默认不包含 `remote.local`；仅供个人自用可附加 `-IncludeDeviceConfig`，**请勿公开分发含设备地址的构建**。

- 核心模块：[bridge.py](bridge.py)（ATVV 蓝牙 / 16 kHz 解码 / VB-CABLE / 托盘）· [remote.py](remote.py)（HID 按键）· [wetype.py](wetype.py)（微信输入法联动）· [tests](tests)
- 致谢：[ATVVoice](https://github.com/b0o/ATVVoice) · [vibe-mote](https://github.com/Tilkmilk/vibe-mote)
