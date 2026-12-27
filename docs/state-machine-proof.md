# `continuous` 与 `held` 状态机完备性与防无限监听论证

本文对 `G9N9N-Voice` 的蓝牙语音控制状态机（[bridge.py](../bridge.py)、[remote.py](../remote.py)、[wetype.py](../wetype.py)）进行结构化与可复现的形式化论证，核心回答一个工程问题：

> **遥控器是否可能在任何正常操作或异常场景下陷入“无限持续开麦监听”？**

---

## 1. 核心归约定理（为什么聚焦 `continuous` 与 `held` 即可）

ATVV 1.0 蓝牙语音协议在遥控器固件侧自带超时看门狗（主机停止续期约 10 秒后，硬件自动关麦休眠）。程序为了支持长句输入，每隔 **7 秒** 向遥控器发送一次 `MIC_EXTEND`（`0x0E <sid>`，见 [bridge.py:438-440](../bridge.py#L438-L440)）。

由此得到全局安全归约：

- **情况 A（程序未运行 / 崩溃 / 电脑关机 / BLE 断开）**：主机不再发送 `MIC_EXTEND`，遥控器固件在看门狗到期或链路断开后自动关麦。
- **情况 B（程序正在运行）**：只有在主机不断发送 `MIC_EXTEND` 时，遥控器麦克风才会持续保持开启。

因此，“系统绝不会无限持续监听”严格等价于以下 **三个子命题同时成立**：

1. **保活门控唯一性（Safety）**：只有 `phase ∈ {"held", "continuous"}` 时才可能发出 `MIC_EXTEND`，其他所有状态绝不发保活。
2. **双阶段单次停留有界性（Bounded Liveness）**：从任意时刻进入 `held` 或 `continuous` 起，即使外部输入全部消失或环境持续嘈杂，也必在严格有限时间内退出该状态并停止发保活。
3. **无自动重入活锁（Livelock Freedom）**：退出 `held` / `continuous` 后，在没有新的用户主动触发的前提下，状态机不会出现 `continuous → closing → idle → opening → continuous` 的自激死循环。

> **结论先行**：上述三条命题对当前代码全部成立，且已通过 **BFS 全可达状态穷举（55 个可达状态、1,430 条转移边）** 与 **`bridge.session()` 虚拟时钟实测** 双重机器验证（见 [tests/test_state_machine_proof.py](../tests/test_state_machine_proof.py)）。

---

## 2. 系统边界与信任基（Environment Assumptions / TCB）

形式化论证严格区分“软件可证明部分”与“底层硬件/OS 假设”，后者作为显式公理列出：

- **公理 A1（固件看门狗）**：遥控器固件在 BLE 链路断开，或在超时窗口 $T_{\text{fw}}$ 内未收到 `MIC_EXTEND` 时，必然关闭物理麦克风。
- **公理 A2（单调时钟）**：`bridge.clock = time.monotonic` 单调非递减；Windows 睡眠唤醒后时钟向前跳变不会倒退。
- **公理 A3（单协程串行转移）**：`session()` 运行在单一 `asyncio` 协程内，所有状态变量仅在事件循环内串行读写，不存在多线程竞态（外部线程仅通过线程安全队列 `commands` 和事件 `wx.active` / `stop` 传递信号）。

---

## 3. 三大触发入口与形式化状态空间

### 3.1 全部触发入口

| 触发入口 | 接入机制 | 产生的状态机事件 |
| --- | --- | --- |
| **遥控器按键** | ① BLE ATVV 控制通道（彩色语音键）<br>② HID 通道（[remote.py](../remote.py)，2s 重复抑制） | `htt_press (04 03)`、`htt_release (00)`、`start_search (08)`<br>`youtube`（`start`/`stop`）、`ok`（`continuous` 下 `stop`）、`back`（`cancel`） |
| **微信输入法** | 后台每 75ms 轮询 WASAPI `CABLE Output` 会话（[wetype.py:45-68](../wetype.py#L45-L68)） | `capture` 上升沿（`False → True`）→ `follow`<br>`capture` 下降沿（`False` 满 `0.16s`）→ `unfollow` |
| **电脑键盘** | **无全局键盘钩子**，仅两条间接路径 | ① 键盘快捷键/`Esc` 启停微信输入法 → 转化为 `capture` 边沿<br>② 发模拟快捷键前检测 `GetAsyncKeyState`（[wetype.py:86-89](../wetype.py#L86-L89)），若正按着 `Ctrl/Shift/Alt/Win` 则跳过模拟快捷键（`keys.owned=False`） |
| **系统与定时器** | 单调时钟看门狗与 BLE 生命周期 | `7s` 保活、`2s` 音频断流、`2s` WASAPI 卡死、`2s/1.6s` 握手超时、`8s/30s/300s` 持续听写兜底、`55s` 按住超时、BLE 断连、托盘退出 |

### 3.2 扩展状态向量

`session()` 的完整状态不是孤立的 `phase`，而是扩展元组：

$$S = (\text{phase},\ \text{following},\ \text{owned},\ \text{seen},\ \text{s\_active},\ \text{capture},\ \text{prev\_capture},\ \text{cooldown},\ \text{queued\_follow},\ \text{remote\_mic})$$

其中 $\text{phase} \in \{\text{offline},\ \text{idle},\ \text{opening},\ \text{continuous},\ \text{held},\ \text{closing}\}$。

### 3.3 状态转移全景图

```mermaid
stateDiagram-v2
    [*] --> offline
    offline --> idle: BLE连接 + negotiate成功

    idle --> opening: YouTube(start) [following=F]\n或 微信输入法/键盘启听写(follow) [following=T]
    idle --> held: 遥控器按住语音键(04 03)
    idle --> closing: 非授权AUDIO_START(异常开麦)

    opening --> continuous: 遥控器回04 00 [进入持续收音]
    opening --> held: 遥控器按住语音键(04 03)
    opening --> closing: YouTube(stop) / 返回(cancel) / 输入法停0.16s(unfollow)
    opening --> idle: 残余AUDIO_STOP(00)
    opening --> offline: 2s超时 / MIC_OPEN报错(0C)

    continuous --> continuous: 每16ms收音 / 每7s发MIC_EXTEND(0E)
    continuous --> closing: YouTube或OK(stop) / 返回(cancel) / 08键\n输入法停0.16s(unfollow)\n8s未启静默 / 30s静音 / 300s硬上限
    continuous --> held: 遥控器按住语音键(04 03) [先finish旧快捷键]
    continuous --> idle: 遥控器主动AUDIO_STOP(00) + negotiate
    continuous --> offline: 音频断流2s / WASAPI卡死2s / BLE断连

    held --> held: 每16ms收音 / 每7s发MIC_EXTEND(0E)
    held --> idle: 松开语音键(00)
    held --> closing: YouTube(stop) / 返回(cancel) / 按住55s超时
    held --> offline: 音频断流2s / WASAPI卡死2s / BLE断连

    closing --> idle: 遥控器回AUDIO_STOP(00) + negotiate
    closing --> held: 遥控器按住语音键(04 03) [设late_until]
    closing --> offline: 1.6s超时 / BLE断连
```

---

## 4. 安全不变式证明（Safety Invariants）

对任意可达状态 $s$ 与任意转移 $s \xrightarrow{e / \text{effects}} s'$，以下 5 条不变式恒成立：

| 编号 | 不变式定义 | 代码归纳证明依据 |
| --- | --- | --- |
| **$I_1$** | $\text{phase}=\text{idle} \implies \neg\text{s\_active} \land \neg\text{following} \land \neg\text{owned}$ | 全文件仅初始态（[bridge.py:291-297](../bridge.py#L291-L297)）与 `b[0]==0`（[bridge.py:499-504](../bridge.py#L499-L504)）将 `phase` 置为 `"idle"`；两处均同步清零 `keys.owned`、`following` 与 `s.active`。 |
| **$I_2$** | $\text{MIC\_EXTEND} \in \text{effects} \implies \text{phase} \in \{\text{held}, \text{continuous}\}$ | `send(14, sid)` 仅出现在 `if phase in ("held", "continuous"):` 块的最末尾（[bridge.py:438-440](../bridge.py#L438-L440)）；且 `close()` 在 `await asyncio.sleep(0.14)` 之前已先置 `phase = "closing"`（[bridge.py:309](../bridge.py#L309)）。 |
| **$I_3$** | $\text{phase}=\text{continuous} \implies \text{s\_active} \land \neg(\text{following} \land \text{owned})$ | 仅 [bridge.py:475-481](../bridge.py#L475-L481) 进入 `continuous`：必设 `s.active = True`，且 `keys.begin(False)` 仅在 `not following` 时调用，确保“本程序拉起”与“跟随微信输入法”严格互斥。 |
| **$I_4$** | $\text{phase}=\text{held} \implies \text{s\_active} \land \neg\text{following}$ | 进入 `held` 时先执行 `following = False`（[bridge.py:471-472](../bridge.py#L471-L472)），随即设 `s.active = True`。 |
| **$I_5$** | $\text{phase}=\text{closing} \implies \neg\text{s\_active} \land \neg\text{owned}$ | 唯一进入 `closing` 的入口是 `close()`（[bridge.py:306-317](../bridge.py#L306-L317)），同步执行 `keys.finish()`（置 `owned=False`）与 `s.active = False`；非授权 `AUDIO_START(04 00)` 会直接被 [bridge.py:467-470](../bridge.py#L467-L470) 拦截转入 `close()`。 |

---

## 5. `held` 与 `continuous` 双阶段有界终止证明

### 5.1 7 秒保活与退出条件的严格优先级

在主循环 [bridge.py:409-440](../bridge.py#L409-L440) 中，检查顺序严格固定为：

```text
① 音频断流检查 (now - last > 2s)         ──命中──▶ TimeoutError → finally 发 MIC_CLOSE + 断连
② held 超时检查 (now - pressed_at > 55s) ──命中──▶ close() [phase="closing"] + continue
③ continuous 三层兜底 (300s / 8s / 30s)  ──命中──▶ close() [phase="closing"] + continue
④ 7 秒保活检查 (now - keep > 7s)         ──仅前①②③全未命中时才执行──▶ send(14, sid)
```

**推论**：一旦命中任何断流或超时退出条件，**当次循环直接中断或 `continue`，绝不会再发出多余的 `MIC_EXTEND`**。

### 5.2 `held` 阶段论证（按住说话）

- **唯一进入方式**：收到遥控器物理按住包 `AUDIO_START (0x04 0x03 0x02 <sid>)`，初始化 `pressed_at = last = keep = now`。
- **停留上界（Ranking Function）**：定义 $R_{\text{held}}(t) = \max(0,\ 55 - (t - \text{pressed\_at}))$。
  - 正常情况：松手收到 `AUDIO_STOP (0x00)` → 立即回到 `idle` 并松开 `Ctrl+Win`。
  - 异常 1（松手事件丢包但音频已停）：最多 **2 秒**命中 `now - last > 2` → 断连清理。
  - 异常 2（松手事件丢包且音频流仍在继续）：`pressed_at` 在 `held` 期间永不被音频帧或保活包刷新，随时间严格递减，满 **`HELD_TIMEOUT = 55s`** 必触发 `close("按住超时")` → `closing`（上限 `1.6s`）→ `idle` / `offline`。
  - 异常 3（主动打断）：按 `YouTube`（`stop`）或 `返回`（`cancel`）立即转入 `closing`。
- **结论**：$T_{\text{held}} \le 55\text{s} + 1.6\text{s} = 56.6\text{s}$，且退出后 `MIC_EXTEND` 立即停止。

### 5.3 `continuous` 阶段论证（持续听写）

- **唯一进入方式**：必须先从 `idle` 经 `start`（YouTube）或 `follow`（微信输入法上升沿）进入 `opening`，并收到遥控器授权响应 `AUDIO_START (0x04 0x00 0x02 <sid>)`；初始化 `pressed_at = last = keep = now` 与 `s.speech_at = now`。重复的同 `sid` `AUDIO_START` 包在 [bridge.py:460](../bridge.py#L460) 直接跳过，**不会重置 `pressed_at` 或 `keep`**。
- **人声检测抗杂音过滤**：在 [bridge.py:209-215](../bridge.py#L209-L215) 中，只有增益前的原始帧**连续 ≥ `SPEECH_FRAMES = 4` 帧（约 64ms）** 满足 `RMS ≥ SILENCE_RMS (180)` 才刷新 `s.speech_at`，防止单帧键盘敲击/鼠标点击重置静音计时器。
- **分层退出上界（Ranking Functions）**：
  1. **主动停止**：再按 `YouTube` / `OK`（`stop`）、按 `返回`（`cancel`）、收到 `START_SEARCH (0x08)`、或在微信输入法/键盘结束听写后静默 `0.16s`（`unfollow`）→ 立即进入 `closing`。
  2. **误触未启听写兜底**：若 `not capture and not keys.seen and not following`（包含按着 `Ctrl/Shift/Alt/Win` 导致跳过模拟快捷键的场景），且静默 `silent_for > UNSTARTED_SILENCE (8s)` → 触发 `close("未触发听写且静默")`。
  3. **持续静音兜底**：正常听写中若 `silent_for > CONTINUOUS_SILENCE (30s)` → 触发 `close("持续静音自动停止")`。
  4. **绝对硬上限（与人声/噪音/微信输入法状态完全无关）**：定义 $R_{\text{cont}}(t) = \max(0,\ 300 - (t - \text{pressed\_at}))$。`pressed_at` 一旦进入 `continuous` 永不刷新，因此无论环境是否持续嘈杂、微信输入法是否因断网卡死，满 **`CONTINUOUS_TIMEOUT = 300s`** 必然触发 `close("持续收音超时")`。
  5. **链路/声卡硬兜底**：音频断流 `2s`（`now - last > 2`）或 WASAPI 卡死 `2s`（`now - s.tick > 2`）立即抛 `TimeoutError`，在 `finally` 中释放快捷键并发送 `MIC_CLOSE`。
- **结论**：$T_{\text{continuous}} \le 300\text{s} + 1.6\text{s} = 301.6\text{s}$，且实际日常误触在 `8s`（未启听写）或 `30s`（静音）内即终止。

### 5.4 中间态（`opening` 与 `closing`）有界性

- `opening`：设有 `deadline = now + 2s`（[bridge.py:383](../bridge.py#L383)），超时抛 `TimeoutError("opening")` → `finally` 关麦断连。
- `closing`：设有 `deadline = now + 1.6s`（[bridge.py:316](../bridge.py#L316)），超时抛 `TimeoutError("closing")` → 断连触发固件关麦；正常收到 `AUDIO_STOP (0x00)` 则经 `negotiate()`（`3s` 超时）回到 `idle`。

---

## 6. 防自动重入活锁证明（Livelock Freedom）

仅证明单次停留有界还不够，必须证明退出 `continuous`/`held` 后不会自动重新拉起形成无限循环：

1. **防自激回环（`keys.owned` + `0.55s` 冷却）**：
   - YouTube 启动时 `keys.owned=True`，微信输入法随之产生 `capture=True` 只标记 `keys.seen=True`，绝不进入 `follow`（[bridge.py:345-351](../bridge.py#L345-L351)）。
   - 无论因何种原因调用 `close()`（含 `following=True` 超时关麦），统一执行 `keys.ignore_until = max(keys.ignore_until, clock() + 0.55)`（[bridge.py:313](../bridge.py#L313)），彻底屏蔽关麦瞬间的音频会话抖动回弹。
2. **边沿触发而非电平触发（`prev_capture is False`）**：
   - 即使微信输入法因断网一直保持 `capture=True`，`continuous` 满 300 秒超时关麦回到 `idle` 后，因为 `prev_capture` 仍为 `True`，`prev_capture is False` 为假，**绝不会立刻重新触发 `follow`**（[bridge.py:348](../bridge.py#L348)）。
3. **过时指令与迟到控制包隔离（`valid_after` + `late_until`）**：
   - `closing → idle` 握手完成后刷新 `valid_after = clock()`（[bridge.py:515](../bridge.py#L515)），丢弃关麦期间积压的旧队列命令；
   - `closing` 中若立即物理按住语音键，通过 `late_until` 忽略上一轮迟到的 `00 00`，不误杀新会话。

---

## 7. 异常场景覆盖矩阵

| 异常类型 | 触发路径 | 结果与上界 |
| --- | --- | --- |
| **BLE 音频丢包 / 断流** | `now - last > 2s` | 2s 内中断 `session()`（优先于 7s 保活），`finally` 释放快捷键 + `MIC_CLOSE` + 重连 |
| **BLE 写指令卡死** | `write_gatt_char` 2s 超时 | 2s 内抛 `TimeoutError`，退出并断连（固件自行关麦） |
| **BLE 控制包丢失 / 乱序** | `opening 2s` / `closing 1.6s` / `deferred` / `late_until` | 有限时间恢复或重连；非授权开麦包直接被 `close()` 拒绝 |
| **设备静默离线（扣电池 / 出距离）** | `c.is_connected == False` 或 `audio stalled` | 收音态最多 2s 感知退出并释放快捷键，硬件侧无电/断连关麦 |
| **电脑睡眠后唤醒** | `time.monotonic()` 向前大跳变 | 唤醒瞬间命中 `WASAPI stalled` / `audio stalled` / 硬上限，立即清理重建 |
| **电脑关机 / 进程崩溃** | 主机停止运行，无 `7s` 保活 | 依赖公理 A1：蓝牙断连或固件超时自动关麦，不可再被主机续期 |

---

## 8. 机器可复现验证与已知边缘行为

### 8.1 双层自动化验证（[tests/test_state_machine_proof.py](../tests/test_state_machine_proof.py)）

本论证配套提供可随单元测试直接运行的验证代码，包含两层校验：

1. **抽象模型全状态空间 BFS 穷举（`FormalModelProofTests`）**
   - 建模 `Host || Remote` 联合状态机，涵盖全部 **26 类离散事件**（9 类用户输入 + 17 类协议包/定时看门狗/物理修饰键冲突/断连与崩溃故障）；
   - 穷举全部 **55 个可达状态**（`offline: 1`、`idle: 4`、`opening: 6`、`continuous: 12`、`held: 12`、`closing: 20`）与 **1,430 条状态转移边**；
   - 校验结果：100% 满足安全不变式 $I_1 \sim I_5$；从任意非空闲状态出发，无论 `closing` 走正常 `AUDIO_STOP` 还是超时 `1.6s`，均在有限步内终止于 `idle` 或 `offline` 且 `remote_mic == False`，**无任何自动重入环**。
2. **真实 `bridge.session()` 虚拟时钟行为验证（`ConcreteBridgeProofTests`）**
   - 直接驱动生产代码 `bridge.session()`，通过可控单调时钟与带音频回调的 `AudioRemote` 验证：
     - `idle` 停留 20 秒发送 `0` 次 `0x0E`；
     - `continuous` 与 `held` 在有实时音频流时每 `> 7s` 准确发出匹配 `sid` 的 `0e<sid>`，命中硬上限后发送 `0d<sid>` 回到 `idle`；
     - 音频断流 `> 2s` 严格优先于 `7s` 保活（直接抛 `TimeoutError` 并在 `finally` 发 `0d<sid>`，不发 `0e<sid>`）。

复现命令：

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_state_machine_proof -v
```

### 8.2 审查发现的 2 处非致命 UX 边缘行为（不导致卡麦/漏关麦）

为保持论证诚实完整，记录两处不影响关麦安全、但属于交互细节的边缘行为：

1. **`continuous` 下直接按住彩色语音键抢占切入 `held`**（[bridge.py:471-477](../bridge.py#L471-L477)）：`keys.finish()` 会先关闭微信输入法，因此时 `phase` 尚未切换，紧随其后的 `keys.begin(True)` 被跳过；麦克风在松手或 55s 超时后仍会正常关闭，但该次抢占期间未自动重新唤起按住说话快捷键。
2. **同一 20ms 节拍内同时发生 `back`（返回）与 `unfollow`**：[bridge.py:369](../bridge.py#L369) 的 `unfollow` 会覆盖 `cancel`，跳过补发 `Esc`，但仍会正常执行 `close()` 关麦。
