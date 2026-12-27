# G9N9N-Voice

**把 9.9 元入手的 Chromecast 电视遥控器，变成 Windows 上的无线语音输入按钮。**

在聊天框里回一句话，按住遥控器的彩色语音键，说完松手。给 AI 编程助手描述一整段需求，按一下 **YouTube** 开始持续听写，再按一下结束。文字由微信输入法写入当前输入框。

G9N9N-Voice turns a Google Chromecast G9N9N remote into a Bluetooth microphone and push-to-talk controller for Windows 11, with WeType integration.

[准备设备](#准备设备) · [第一次使用](#第一次使用) · [遥控器按键](#遥控器按键) · [常见问题](#常见问题) · [开发与打包](#开发与打包)

## 准备设备

| 项目 | 需要什么 |
| --- | --- |
| 遥控器 | 搜索 **G9N9N** 或 **Chromecast 语音遥控器**。购买前确认有麦克风、支持蓝牙语音（ATVV）。仅支持红外或方向键的替代款无法收音。 |
| 电脑 | 实测 Windows 11 x64，需要支持低功耗蓝牙（BLE）。 |
| 虚拟声卡 | [VB-CABLE](https://vb-audio.com/Cable/)，把遥控器的声音送给输入法。 |
| 语音转文字 | [微信输入法 Windows 版](https://z.weixin.qq.com/)，实测版本 3.0.4.16。 |

9.9 元是这只遥控器的参考入手价，实际价格和兼容性因卖家、批次而异。当前按键映射针对 Google 设备标识 `18D1:9450`。**豆包输入法尚未适配**，其他应用可尝试将 VB-CABLE 作为普通录音设备。

## 第一次使用

### 1. 配对遥控器

打开 Windows **设置 → 蓝牙和设备 → 添加设备 → 蓝牙**。同时按住遥控器的**返回键和主页键**，直到指示灯闪烁，选择 **Chromecast Remote**。已经配对过可以跳过此步。[Google 配对说明](https://support.google.com/chromecast/answer/10109990?hl=en)

### 2. 配置声音和微信输入法

安装 VB-CABLE，按安装程序提示重启。打开微信输入法的语音设置，录音设备选择 **CABLE Output (VB-Audio Virtual Cable)**。如果没有单独选择设备的选项，在 Windows **设置 → 系统 → 声音 → 输入** 中选择它。

```text
G9N9N 麦克风 → 蓝牙 → G9N9N-Voice → CABLE Input
                                          ↓
当前输入框   ← 语音转文字 ← 微信输入法 ← CABLE Output
```

**声音输出仍选耳机或扬声器。** 如果把系统播放设备也设成 CABLE Input，网页、视频和通知声都可能被送进输入法。

在微信输入法里把两种操作分别设成下表的快捷键。程序模拟的是键盘左侧按键。

| 输入法操作 | 快捷键 | 遥控器操作 |
| --- | --- | --- |
| 按住说话 | <kbd>左 Ctrl</kbd> + <kbd>左 Win</kbd> | 按住彩色语音键，松开结束 |
| 持续听写 | <kbd>左 Ctrl</kbd> + <kbd>左 Win</kbd> + <kbd>左 Shift</kbd> | 点一次 YouTube 开始，再点一次停止 |

### 3. 启动程序

**已有打包文件**：解压整个目录，保留同级的 `_internal` 文件夹，运行 `G9N9N-Voice.exe`。无需另外安装 Python。

**从源码运行**：安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)，在项目根目录打开 PowerShell。使用 Python 3.11，音频解码依赖该版本提供的 `audioop`。

```powershell
uv venv --python 3.11
uv pip sync requirements.txt
.\.venv\Scripts\python.exe bridge.py
```

程序常驻通知区域，没有主窗口。**青绿色**表示就绪，**红色**表示收音，**灰色**表示连接或切换中。右键菜单只有“退出”，单击图标不会开麦。

### 4. 用记事本试一句

打开记事本，切到微信输入法，把光标放在空白处。按住语音键，看到红色图标后说“今天的测试通过了”，松开检查文字。再用 YouTube 键试一段长句，结束后确认图标恢复青绿色。

使用微信输入法自身的快捷键也可以启动收音。程序检测到微信输入法开始使用 CABLE Output 时，会尝试自动打开遥控器麦克风。测试输入法麦克风时也可能触发此行为。

## 遥控器按键

| 按键 | 功能 |
| --- | --- |
| 彩色语音键 | 按住说话，松开结束。单次最长 55 秒，长段落请用 YouTube。 |
| YouTube | 开启或停止持续听写，不需要一直按住。 |
| Netflix | 切换语音增强，默认开启，最高约 4 倍。 |
| 侧面音量 ± | 调节麦克风增益，每次 3 dB，范围 −18 到 +18 dB。增强和增益会自动保存。 |
| 方向键 | 移动文本光标。 |
| OK | 持续听写时结束收音。待机时相当于回车，在聊天软件中可能直接发送消息。 |
| 返回 | 收音期间发送 Esc 请求取消听写，无法撤回已提交的文字。 |

按住语音键期间会忽略方向键和 OK，避免与按住的修饰键组合。主页、静音、电源和输入源键没有额外映射。

## 常见问题

**图标变红了，为什么没有文字？**

红色表示遥控器已经收音。先在 Windows 的声音输入设置里观察 CABLE Output 电平。没有波动时，检查音量混合器里 G9N9N-Voice 有没有被单独静音。有波动时，检查输入框焦点、当前输入法和两组快捷键。微信输入法录音状态检测按默认安装目录 `%ProgramFiles%\Tencent\WeType` 识别进程。

**按语音键弹出开始菜单，或者按住说话变成持续听写？**

先用键盘分别试两组快捷键。检查 PowerToys 键盘管理器是否互换了 Win 和 Alt，并确认只有持续听写那一组带 Shift。

**一直灰色，或电脑上配对了多只遥控器？**

先按方向键唤醒遥控器。程序会自动识别唯一匹配的设备。若有多只，或登录时设备尚未枚举完成，在程序旁新建纯文本文件 `remote.local`，只写一行目标蓝牙地址，例如 `AA:BB:CC:DD:EE:FF`。源码运行时放在 `bridge.py` 旁，打包版放在 EXE 旁。修改后重启程序。

**如何登录后自动启动？**

把打包目录放到固定位置，按 <kbd>Win</kbd> + <kbd>R</kbd>，输入 `shell:startup`，将 EXE 的**快捷方式**放进去即可。删除该快捷方式可取消自启。旧版 G9N9N-Mic 用户请先退出旧程序，并检查是否已有自启项，避免两个版本同时启动。

## 隐私与本地文件

程序在本机解码并转发音频，不保存录音。语音识别由输入法完成，具体数据处理方式取决于输入法设置。右键退出程序可停止桥接。

| 文件 | 内容 |
| --- | --- |
| `%LOCALAPPDATA%\G9N9N-Voice.ini` | 音量和增强偏好。首次启动可沿用旧版 G9N9N-Mic.ini。 |
| `%LOCALAPPDATA%\G9N9N-Voice.log` | 连接状态、遥控器按键、时间和音频电平。分享日志前请检查内容。 |
| `remote.local` | 可选的本机蓝牙地址，已被 Git 忽略。 |

## 开发与打包

按上面的源码步骤准备环境后，在项目根目录执行以下命令。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
uvx ruff check .
uvx ruff format --check .
.\build.ps1
```

测试使用模拟设备，不会开启真实听写。构建脚本会先跑测试，再通过 [PyInstaller 配置](G9N9N-Voice.spec) 生成 `dist\G9N9N-Voice\`。分发时保留整个文件夹。构建不会覆盖已安装程序或更改自启设置。

默认构建不包含蓝牙地址。仅供自己使用时，可运行 `.\build.ps1 -IncludeDeviceConfig` 复制已有的 `remote.local`。**请勿公开分发含该文件的构建。**

| 模块 | 职责 |
| --- | --- |
| [bridge.py](bridge.py) | ATVV 蓝牙会话、16 kHz 音频解码、缓冲、VB-CABLE 输出和托盘状态 |
| [remote.py](remote.py) | 设备识别及 HID 按键解析 |
| [wetype.py](wetype.py) | 微信输入法录音状态检测、快捷键按下和释放 |
| [tests](tests) | 设备发现、按键映射、听写切换和异常事件回放 |

感谢 [ATVVoice](https://github.com/b0o/ATVVoice) 的 ATVV 协议研究和 [vibe-mote](https://github.com/Tilkmilk/vibe-mote) 的遥控器按键资料。
