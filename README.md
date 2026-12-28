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
   安装 VB-CABLE 并重启，在微信输入法语音设置（或 Windows 声音输入）中选择 **CABLE Output (VB-Audio Virtual Cable)** 作为录音设备（若系统出现 `2- VB-Audio Virtual Cable` 等编号前缀，或播放端显示为 `扬声器 (VB-Audio Virtual Cable)`，均属 Windows 重枚举正常现象，程序会按底层驱动硬件 ID `VBAudioVACWDM` 自动识别，只需在微信输入法里选中当前可用的 `CABLE Output` 即可；**系统播放输出仍保持耳机或扬声器**）。在微信输入法中绑定左侧快捷键：
   - **按住说话**：<kbd>左 Ctrl</kbd> + <kbd>左 Win</kbd> → 对应遥控器 **彩色语音键**
   - **持续听写**：<kbd>左 Ctrl</kbd> + <kbd>左 Win</kbd> + <kbd>左 Shift</kbd> → 对应遥控器 **YouTube** 键

3. **安装或直接运行**  
   - **一键安装（推荐）**：解压完整目录（保留同级 `_internal`），在目录内运行：
     ```powershell
     powershell -ExecutionPolicy Bypass -File .\install.ps1
     ```
     自动安装到 `%LOCALAPPDATA%\Programs\G9N9N-Voice`，创建开始菜单快捷方式、开机自启（可加 `-NoAutoStart` 关闭）及系统“已安装的应用”卸载入口（可通过系统设置或目录内 `uninstall.ps1` 卸载），并立即启动；再次运行即为覆盖升级（保留已有的 `remote.local`）。
   - **免安装绿色运行**：解压完整目录后直接运行 `G9N9N-Voice.exe`。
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

## 微信输入法双向联动与多麦共存

程序通过 **ATVV 控制指令 + Windows WASAPI 会话监测**（无全局键盘钩子）实现遥控器与微信输入法的双向同步：

- **遥控器 → 微信输入法**：按下彩色语音键（`held`）或 YouTube 键（`continuous`）时，先由遥控器硬件开麦，再自动模拟对应快捷键唤起微信输入法；结束收音时同步松开/关闭听写，并加 `0.55s` 冷却防回弹。若此时电脑键盘正按着 `Ctrl / Shift / Alt / Win`，会自动跳过模拟快捷键防止串键。
- **微信输入法 / 键盘 / 鼠标 → 遥控器**：后台每 75 ms 在本机检测微信输入法（`%ProgramFiles%\Tencent\WeType`）是否占用 `CABLE Output`：
  - 检测到开始录音（上升沿，无论是键盘快捷键还是鼠标点击）→ 自动向遥控器发开麦指令进入 `continuous` 跟随收音；
  - 检测到结束录音持续 `0.16s`（下降沿）→ 自动关麦且不再多发切换快捷键。
- **与其他麦克风 / 其他软件共存**：本程序只向虚拟设备 `CABLE Input → CABLE Output` 推流，**不会占用或禁用电脑上的耳机麦、USB 麦或自带麦**。推荐保持 Windows 系统默认麦克风为常用实体麦，仅在微信输入法（或其他需要用遥控器收音的软件）内单独选 `CABLE Output` 即可共存；未装微信输入法时，其他软件选 `CABLE Output` 也可直接按住彩色语音键或按 YouTube 键（8 秒内开说）使用。

## 状态机与防忘关麦论证

程序仅在收音态（`held` 与 `continuous`）每 7 秒向遥控器发送一次 ATVV 保活包（`MIC_EXTEND`，`0x0E`）；一旦程序退出、崩溃或蓝牙断开，遥控器固件会在超时后自动关麦。因此“不会无限持续监听”被归约为证明：**保活仅由 `held` / `continuous` 触发、双阶段单次停留严格有界、且退出后无自动重入活锁**。

我们采用**“形式化模型 BFS 穷举 + 真实代码虚拟时钟验证”**两层方式完成论证，完整证明过程见 [docs/state-machine-proof.md](docs/state-machine-proof.md)，可执行验证位于 [tests/test_state_machine_proof.py](tests/test_state_machine_proof.py)：

1. **安全不变式穷举（BFS Model Checking）**：对涵盖遥控器按键、微信输入法 WASAPI 边沿、键盘修饰键冲突、定时器与断连/崩溃的 **26 类事件**进行全状态空间穷举（**55 个可达状态、1,430 条转移边**），证明所有非收音态永不发 `0x0E`，且所有权与音频输出状态始终一致。
2. **有界终止与防活锁证明**：为 `held`（55 秒上限）、`continuous`（未启听写 8 秒 / 持续静音 30 秒 / 硬上限 300 秒 / 4 帧杂音过滤）、`opening`（2 秒）、`closing`（1.6 秒）与音频断流（2 秒）建立严格上界，并验证边沿触发与 `0.55s` 冷却防回弹不构成自动重入环。
3. **生产代码虚拟时钟实测**：直接驱动 `bridge.session()` 验证 `idle` 零保活、`held`/`continuous` 按 `sid` 准时保活并在超时后停止、以及 2 秒音频断流严格优先于 7 秒保活。

## 常见问题

- **图标变红但没有文字**：先在 Windows 声音输入查看 `CABLE Output` 是否有电平波动；无波动检查音量混合器是否静音了本程序，有波动检查焦点、输入法快捷键及微信输入法安装目录（默认 `%ProgramFiles%\Tencent\WeType`）。
- **按语音键弹出 Windows 搜索 / 开始菜单 / 模式错乱**：
  - 若托盘一直为灰色（未连接），遥控器按语音键会退回发送标准 HID 搜索键，导致弹出 Windows 搜索；先检查托盘提示与 `%LOCALAPPDATA%\G9N9N-Voice.log`，确认 VB-CABLE 已启用且遥控器已按方向键唤醒。
  - 若托盘已变青绿/变红仍弹出开始菜单，先用键盘验证两组快捷键；检查 PowerToys 等工具是否互换了 Win/Alt，并确认仅持续听写包含 Shift。
- **一直灰色 / 配对了多只遥控器**：先按方向键唤醒。多设备时可在程序旁新建 `remote.local`，仅写一行蓝牙地址（如 `AA:BB:CC:DD:EE:FF`）后重启。
- **开机自启与卸载**：通过 `install.ps1` 安装会自动配置开机自启并在 Windows **设置 → 应用 → 已安装的应用** 中注册卸载入口；绿色免安装使用时可按 <kbd>Win</kbd> + <kbd>R</kbd> 输入 `shell:startup`，将 `G9N9N-Voice.exe` 的快捷方式放入其中。
- **隐私与本地文件**：本机实时解码转发，**不保存录音**；偏好保存于 `%LOCALAPPDATA%\G9N9N-Voice.ini`，日志位于 `%LOCALAPPDATA%\G9N9N-Voice.log`（分享前请检查）。

## 开发、打包与安装

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
uvx ruff check .
uvx ruff format --check .

# 仅打包至 dist\G9N9N-Voice\
powershell -ExecutionPolicy Bypass -File .\build.ps1

# 打包并一键安装 / 覆盖升级到 %LOCALAPPDATA%\Programs\G9N9N-Voice（本机自用推荐）
powershell -ExecutionPolicy Bypass -File .\build.ps1 -IncludeDeviceConfig -Install
```

`build.ps1` 会先运行单元测试，再通过 [G9N9N-Voice.spec](G9N9N-Voice.spec) 打包至 `dist\G9N9N-Voice\`（附带 `install.ps1`、`uninstall.ps1`、`G9N9N-Voice.ico` 与 `使用说明.txt`，并自动清理临时 `build\` 缓存）。默认不包含 `remote.local`；仅供个人自用可附加 `-IncludeDeviceConfig`，**请勿公开分发含设备地址的构建**。附加 `-Install` 会在打包完成后直接调用 [install.ps1](install.ps1) 覆盖更新本机安装目录、刷新开始菜单与自启项并重启程序。

- 核心模块：[bridge.py](bridge.py)（ATVV 蓝牙 / 16 kHz 解码 / VB-CABLE / 托盘）· [vbcable.py](vbcable.py)（VB-CABLE 驱动硬件识别）· [remote.py](remote.py)（HID 按键）· [wetype.py](wetype.py)（微信输入法联动）· [tests](tests)
- 构建与安装：[build.ps1](build.ps1) · [install.ps1](install.ps1) · [uninstall.ps1](uninstall.ps1) · [G9N9N-Voice.spec](G9N9N-Voice.spec)
- 致谢：[ATVVoice](https://github.com/b0o/ATVVoice) · [vibe-mote](https://github.com/Tilkmilk/vibe-mote)
