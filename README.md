# G9N9N Mic

Windows 11 上的 Chromecast 遥控器语音桥接程序。它通过 BLE 接收 ATVV 音频，解码后写入 VB-CABLE，并用 HID 读取遥控器按键。微信输入法的按住说话用左 Ctrl + 左 Win，持续听写用左 Ctrl + 左 Win + 左 Shift。按键表见[使用说明](使用说明.txt)。

## 从源码运行

需要 Windows x64、Python 3.11、VB-CABLE 和已配对的 G9N9N。使用 Python 3.11 是因为当前解码依赖标准库 audioop。微信输入法的录音设备应选 CABLE Output。启动前退出已经运行的托盘版。

在项目目录的 PowerShell 中运行以下命令。

~~~powershell
uv venv --python 3.11
uv pip sync requirements.txt
.\.venv\Scripts\python.exe bridge.py
~~~

只有一只匹配的遥控器时自动识别。若有多只，或登录时 HID 设备尚不可见，在程序旁放置名为 remote.local 的纯文本文件。文件只写一行蓝牙地址，格式为 AA:BB:CC:DD:EE:FF。该文件不纳入 Git。打包脚本会将其复制到输出目录，分享程序前请移除它。

## 验证与打包

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -v
uvx ruff check .
uvx ruff format --check .
.\build.ps1
~~~

测试模拟蓝牙、按键和收音状态，无需启动真实听写。构建脚本先运行测试，再按 G9N9N-Mic.spec 生成 dist/G9N9N-Mic。分发时保留整个目录。构建不会覆盖已安装版本或写入自启项。

## 代码与本地数据

- bridge.py 管理托盘、蓝牙会话、音频和状态切换。
- remote.py 识别设备并解析遥控器 HID 报告。
- wetype.py 检测微信输入法使用 VB-CABLE 的状态，发送并释放快捷键。
- tests 负责按键映射、设备识别和语音状态回归测试。

运行日志及音量偏好保存在当前用户的 %LOCALAPPDATA% 目录下，文件名分别为 G9N9N-Mic.log 和 G9N9N-Mic.ini。程序不保存录音。

协议和按键对照参考 [ATVVoice](https://github.com/b0o/ATVVoice) 与 [vibe-mote](https://github.com/Tilkmilk/vibe-mote)。
