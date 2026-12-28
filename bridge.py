import asyncio
import audioop
import ctypes
import logging
import os
import struct
import sys
import threading
import time
from array import array
from collections import deque
from contextlib import ExitStack
from logging.handlers import RotatingFileHandler
from pathlib import Path
from queue import Empty, SimpleQueue

import pystray as tray
import sounddevice as sd
from bleak import BleakClient
from bleak.backends.device import BLEDevice
from PIL import Image, ImageDraw

import remote
import vbcable
import wetype as wx

dev = None
svc, tx, rx, ctl = ["ab5e000%d-5a21-4f05-bc7d-af01f617b664" % i for i in range(1, 5)]
clock = time.monotonic
stop = threading.Event()
commands = SimpleQueue()
mode = "offline"
HELD_TIMEOUT = 55
CONTINUOUS_TIMEOUT = 300
CONTINUOUS_SILENCE = 30
UNSTARTED_SILENCE = 8
SILENCE_RMS = 180
SPEECH_FRAMES = 4


def request(action):
    commands.put((action, clock()))


def mode_status(value, label, color="#87929f"):
    global mode
    mode = value
    status(label, color)


icon = None
boost = threading.Event()


def toggle_dictation():
    if mode == "idle":
        request("start")
    elif mode in ("opening", "continuous", "held"):
        request("stop")


settings = Path(os.environ["LOCALAPPDATA"]) / "G9N9N-Voice.ini"
gain_db = 0


def restore_audio():
    boost.set()
    try:
        global gain_db
        source = settings if settings.exists() else settings.with_name("G9N9N-Mic.ini")
        level, enhance = source.read_text().strip().split(",")
        gain_db = max(-18, min(18, int(level)))
        if enhance == "0":
            boost.clear()
    except (OSError, ValueError):
        pass


def save_audio():
    try:
        settings.write_text(f"{gain_db},{int(boost.is_set())}")
    except OSError:
        logging.exception("settings")


def dispatch(name):
    global gain_db
    logging.info("遥控器 %s", name)
    if name == "youtube":
        toggle_dictation()
    elif name == "netflix":
        if boost.is_set():
            boost.clear()
        else:
            boost.set()
        save_audio()
        if icon:
            icon.title = "G9N9N-Voice · 语音增强" + (
                "已开" if boost.is_set() else "已关"
            )
    elif name in ("volup", "voldown"):
        gain_db = max(-18, min(18, gain_db + (3 if name == "volup" else -3)))
        save_audio()
        if icon:
            icon.title = f"G9N9N-Voice · 麦克风 {gain_db:+d} dB"
    elif name == "back":
        if mode in ("held", "continuous", "opening"):
            request("cancel")
    elif name in remote.VK:
        if mode == "held":
            return
        if name == "ok" and mode == "continuous":
            request("stop")
        else:
            remote.tap(name)


quick = "--switch-test" in sys.argv
test = "--test" in sys.argv or quick
log = Path(os.environ["LOCALAPPDATA"]) / "G9N9N-Voice.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(message)s",
    handlers=[RotatingFileHandler(log, maxBytes=150000, backupCount=1, encoding="utf8")]
    + ([logging.StreamHandler()] if test and sys.stderr else []),
)


def status(label, color="#87929f"):
    logging.info(label)
    if icon:
        im = Image.new("RGBA", (64, 64))
        d = ImageDraw.Draw(im)
        d.ellipse((1, 1, 63, 63), fill=color)
        d.rounded_rectangle((25, 10, 39, 37), 7, fill="white")
        d.arc((18, 14, 46, 44), 0, 180, fill="white", width=4)
        d.line((32, 44, 32, 52), fill="white", width=4)
        d.line((23, 52, 41, 52), fill="white", width=4)
        icon.title = "G9N9N-Voice · " + label
        icon.icon = im


def cable(name):
    direction = "capture" if name == "CABLE Output" else "render"
    return vbcable.wasapi_device(sd, direction)


class Speaker:
    def __init__(self):
        d = cable("CABLE Input")
        logging.info("VB-CABLE 播放设备 %s", d["name"])
        self.rate = int(d["default_samplerate"])
        self.buf = bytearray()
        self.play = False
        self.frames = self.peak = self.underruns = self.drops = 0
        self.active = False
        self.guard = threading.Lock()
        self.tick = clock()
        self.reset()
        self.stream = sd.RawOutputStream(
            device=d["index"],
            channels=2,
            dtype="int16",
            samplerate=self.rate,
            callback=self.render,
            latency=0.04,
        )

    def reset(self):
        self.state = self.resample = None
        self.dc = 0.0
        self.volume = 1.0
        self.pos = 0
        self.voice_frames = 0
        self.window_peak = self.window_rms = self.stream_peak = 0
        self.window_at = self.speech_at = clock()
        with self.guard:
            self.buf.clear()
            self.play = False

    def render(self, out, n, t, flags):
        self.tick = clock()
        size = n * 4
        with self.guard:
            if len(self.buf) >= self.rate * 0.40 or not self.active:
                self.play = True
            count = min(size, len(self.buf)) if self.play else 0
            out[:] = bytes(self.buf[:count]) + bytes(size - count)
            del self.buf[:count]
            if count < size:
                if self.play and self.active:
                    self.underruns += 1
                self.play = False

    def feed(self, b):
        pcm, self.state = audioop.adpcm2lin(b, 2, self.state)
        samples = array("h", pcm)
        for i, x in enumerate(samples):
            self.dc += 0.02 * (x - self.dc)
            # Let the microphone bias settle and fade in over 16 ms.
            gain = (
                min(1.0, max(0.0, (self.pos - 1024) / 256)) if self.pos < 1280 else 1.0
            )
            samples[i] = max(-32768, min(32767, round((x - self.dc) * gain)))
            self.pos += 1
        self.frames += 1
        if audioop.rms(samples, 2) >= SILENCE_RMS:
            self.voice_frames += 1
            if self.voice_frames >= SPEECH_FRAMES:
                self.speech_at = clock()
        else:
            self.voice_frames = 0
        target = (4 if boost.is_set() else 1) * 10 ** (gain_db / 20)
        if target != 1 or abs(self.volume - 1) > 0.001:
            # Instant peak protection, slow recovery.
            limit = 29000 / max(1, audioop.max(samples, 2))
            self.volume = min(limit, self.volume + 0.04 * (target - self.volume))
            samples = audioop.mul(samples, 2, self.volume)
        peak = audioop.max(samples, 2)
        self.peak = max(self.peak, peak)
        self.stream_peak = max(self.stream_peak, peak)
        self.window_peak = max(self.window_peak, peak)
        self.window_rms = max(self.window_rms, audioop.rms(samples, 2))
        if clock() - self.window_at >= 3:
            logging.info(
                "音频 peak=%d rms_max=%d buffer_ms=%d underruns=%d drops=%d",
                self.window_peak,
                self.window_rms,
                len(self.buf) * 250 / self.rate,
                self.underruns,
                self.drops,
            )
            if icon:
                icon.title = "G9N9N-Voice · 收音中 · 最近 3 秒峰值 %d%%" % round(
                    self.window_peak / 327.68
                )
            self.window_at = clock()
            self.window_peak = self.window_rms = 0
        data, self.resample = audioop.ratecv(
            samples, 2, 1, 16000, self.rate, self.resample
        )
        stereo = audioop.tostereo(data, 2, 1, 1)
        with self.guard:
            self.buf.extend(stereo)
            if len(self.buf) > self.rate * 1.2:
                del self.buf[: -self.rate // 2]
                self.drops += 1


async def session():
    mode_status("offline", "连接中，按遥控器方向键唤醒")
    q = asyncio.Queue()
    s = Speaker()
    with s.stream, ExitStack() as stack:
        levels = []
        peaks = []
        if test:
            d = cable("CABLE Output")
            stack.enter_context(
                sd.RawInputStream(
                    device=d["index"],
                    channels=2,
                    dtype="int16",
                    samplerate=d["default_samplerate"],
                    callback=lambda b, *_: (
                        levels.append(audioop.rms(b, 2)),
                        peaks.append(audioop.max(b, 2)),
                    ),
                )
            )
        async with BleakClient(dev, services=[svc], timeout=8) as c:

            async def send(*b):
                await asyncio.wait_for(
                    c.write_gatt_char(tx, bytes(b), response=False), 2
                )

            await c.start_notify(rx, lambda _, b: q.put_nowait((False, b)))
            await c.start_notify(ctl, lambda _, b: q.put_nowait((True, b)))
            deferred = deque()

            async def negotiate():
                mode_status("restoring", "正在恢复按住说话")
                await send(10, 1, 0, 0, 3, 3)
                async with asyncio.timeout(3):
                    while True:
                        control, b = await q.get()
                        if control and b[:1] == bytes([11]):
                            logging.info("CAPS %s", b.hex())
                            if b[:5] != bytes.fromhex("0b01000203"):
                                raise ValueError("Expected ATVV 1.0 HTT 16k")
                            return
                        # Keep ordered button and audio events until the handshake completes.
                        if deferred or (control and b[:1] == bytes([4])):
                            deferred.append((control, b))

            await negotiate()
            ready = ("已连接 · 按住说话", "#097c88")
            mode_status("idle", *ready)
            phase = "idle"
            sid = last = keep = deadline = pressed_at = 0
            count = 0
            started = clock()
            first = 0
            valid_after = started
            late_until = 0
            keys = wx.Keys()
            queued_follow = False
            following = False
            prev_capture = None
            quiet_since = None
            schedule = iter(
                [0, 1.5, 2.6, 4.1, 5.2, 6.7, 7.8, 9.3, 10.4, 13.4 if quick else 78.4]
            )
            due = next(schedule)

            async def close(reason):
                nonlocal phase, deadline
                logging.info("停止来源 %s phase=%s", reason, phase)
                phase = "closing"
                if keys.owned:
                    await asyncio.sleep(0.14)
                    keys.finish()
                keys.ignore_until = max(keys.ignore_until, clock() + 0.55)
                mode_status("closing", "正在停止 · 请稍候")
                s.active = False
                deadline = clock() + 1.6
                await send(13, sid)

            try:
                while c.is_connected and not stop.is_set():
                    now = clock()
                    if now - s.tick > 2 or not s.stream.active:
                        raise TimeoutError("WASAPI stalled")
                    if test and now - started >= due:
                        request("start" if phase == "idle" else "stop")
                        due = next(schedule, float("inf"))
                    if test and now - started > (15 if quick else 80):
                        break
                    if phase in ("opening", "closing") and now > deadline:
                        raise TimeoutError(phase)
                    try:
                        action, when = commands.get_nowait()
                    except Empty:
                        action = None
                    capture = False
                    if not test:
                        capture = wx.ready.is_set() and wx.active.is_set()
                        if capture:
                            quiet_since = None
                            if keys.owned:
                                keys.seen = True
                            elif (
                                prev_capture is False
                                and now > keys.ignore_until
                                and phase in ("idle", "closing")
                            ):
                                queued_follow = True
                            if (
                                queued_follow
                                and phase == "idle"
                                and action is None
                                and not deferred
                            ):
                                queued_follow = False
                                action, when = "follow", now
                        else:
                            queued_follow = False
                        if not capture and (following or (keys.owned and keys.seen)):
                            if quiet_since is None:
                                quiet_since = now
                            if now - quiet_since > 0.16 and phase in (
                                "opening",
                                "continuous",
                            ):
                                action, when = "unfollow", now
                        prev_capture = capture if wx.ready.is_set() else None
                    if action and when >= valid_after:
                        if (
                            action in ("start", "follow")
                            and phase == "idle"
                            and not deferred
                        ):
                            following = action == "follow"
                            logging.info("开始来源 %s", action)
                            phase = "opening"
                            mode_status("opening", "正在开启持续收音")
                            sid = 0
                            deadline = now + 2
                            await send(12, 0)
                        elif action == "cancel" and phase in (
                            "held",
                            "continuous",
                            "opening",
                        ):
                            if wx.active.is_set() or keys.owned:
                                remote.tap("back")
                            keys.release()
                            keys.owned = False
                            keys.ignore_until = clock() + 0.6
                            await close("返回取消")
                        elif action in ("stop", "unfollow") and phase in (
                            "continuous",
                            "opening",
                            "held",
                        ):
                            await close(
                                "自动测试"
                                if test
                                else "微信输入法"
                                if following
                                else "遥控器"
                            )
                    if phase in ("held", "continuous"):
                        if now - last > 2:
                            raise TimeoutError("audio stalled")
                        if phase == "held" and now - pressed_at > HELD_TIMEOUT:
                            await close("按住超时")
                            continue
                        if phase == "continuous" and not test:
                            speech_at = getattr(s, "speech_at", None)
                            if not isinstance(speech_at, (int, float)):
                                speech_at = pressed_at
                            silent_for = now - max(pressed_at, speech_at)
                            if now - pressed_at > CONTINUOUS_TIMEOUT:
                                await close("持续收音超时")
                                continue
                            if (
                                not capture
                                and not keys.seen
                                and not following
                                and silent_for > UNSTARTED_SILENCE
                            ):
                                await close("未触发听写且静默")
                                continue
                            if silent_for > CONTINUOUS_SILENCE:
                                await close("持续静音自动停止")
                                continue
                        if now - keep > 7:
                            await send(14, sid)
                            keep = now
                    try:
                        control, b = (
                            deferred.popleft()
                            if deferred
                            else await asyncio.wait_for(q.get(), 0.02)
                        )
                    except asyncio.TimeoutError:
                        continue
                    now = clock()
                    if not control:
                        if s.active and len(b) == 128:
                            last = now
                            s.feed(b)
                        continue
                    if not b:
                        continue
                    if b[0] != 10:
                        logging.info("CTL %s", b.hex())
                    if b[0] == 4 and len(b) >= 4:
                        if phase == "closing" and b[1] == 0:
                            continue
                        if phase == "continuous" and b[1] == 0 and b[3] == sid:
                            continue
                        if phase == "closing" and b[1] == 3:
                            late_until = deadline
                        sid = b[3]
                        # Only a tray request can authorize an open-ended stream.
                        held = b[1] == 3
                        requested = b[1] == 0 and phase == "opening"
                        if b[2] != 2 or not (held or requested):
                            await close("异常开麦事件")
                            continue
                        if held:
                            following = False
                            if phase == "continuous" and keys.owned:
                                keys.finish()
                        if not test and not following and phase in ("idle", "opening"):
                            keys.begin(held)
                        phase = "held" if b[1] == 3 else "continuous"
                        last = keep = now
                        pressed_at = now
                        first = s.frames
                        s.reset()
                        s.active = True
                        mode_status(
                            phase,
                            "持续收音" if phase == "continuous" else "按住收音",
                            "#dc3636",
                        )
                    elif b[0] == 10 and len(b) >= 7 and b[6] <= 88:
                        s.state = struct.unpack(">hB", b[4:7])
                    elif b[0] == 8:
                        # START_SEARCH lacks a release event. Never silently latch the mic.
                        if phase == "idle":
                            await negotiate()
                            mode_status("idle", *ready)
                        elif phase == "continuous":
                            await close("遥控器按键")
                    elif b[0] == 12:
                        raise RuntimeError("MIC_OPEN error " + b.hex())
                    elif b[0] == 0:
                        if phase == "idle":
                            continue
                        # MIC_CLOSE for the previous programmatic stream can arrive
                        # after a new physical press. Only HTT release ends that press.
                        if phase == "held" and now < late_until and b == bytes([0, 0]):
                            late_until = 0
                            logging.info("忽略上一段持续收音的停止确认")
                            continue

                        if keys.owned:
                            await asyncio.sleep(0.15)
                            keys.finish()
                        following = False
                        manual = phase in ("closing", "continuous")
                        s.active = False
                        phase = "idle"
                        n = s.frames - first
                        logging.info(
                            "stream frames=%d peak=%s underruns=%d drops=%d",
                            n,
                            s.stream_peak,
                            s.underruns,
                            s.drops,
                        )
                        if test:
                            assert n > 55
                            count += 1
                        if manual:
                            await negotiate()
                            valid_after = clock()
                        mode_status("idle", *ready)
            finally:
                keys.finish()
                if c.is_connected and phase != "idle":
                    await send(13, sid)
                    await asyncio.sleep(0.25)
                logging.info(
                    "frames=%s peak=%s cable_rms=%s underruns=%s drops=%s",
                    s.frames,
                    s.peak,
                    max(levels, default=0),
                    s.underruns,
                    s.drops,
                )
            if test:
                logging.info(
                    "loopback callbacks=%d peak=%d", len(peaks), max(peaks, default=0)
                )
                assert (
                    count == 5
                    and s.frames > (400 if quick else 4400)
                    and max(peaks, default=0) > 0
                )
                windows = [
                    max(peaks[i : i + 200])
                    for i in range(
                        1150 if quick else 1400,
                        len(peaks) - (150 if quick else 400),
                        200,
                    )
                ]
                logging.info("2s loopback peaks=%s", windows)
                assert windows and min(windows) > 0
                logging.info("PASS 5 cycles")


async def worker():
    while not stop.is_set():
        try:
            await session()
        except Exception as exc:
            if isinstance(
                exc, (LookupError, StopIteration, sd.PortAudioError)
            ) or isinstance(exc.__cause__, (LookupError, StopIteration)):
                try:
                    sd._terminate()
                    sd._initialize()
                except Exception:
                    logging.exception("音频设备刷新失败")
            logging.exception("连接或音频异常")
            mode_status("offline", "重试中 · 请唤醒遥控器或检查 VB-CABLE")
        if not stop.is_set():
            await asyncio.sleep(0.6)


def run():
    ctypes.windll.ole32.CoInitializeEx(None, 0)
    try:
        asyncio.run(asyncio.wait_for(session(), 95) if test else worker())
    finally:
        ctypes.windll.ole32.CoUninitialize()


def quit_app(i, item):
    stop.set()
    i.stop()


if __name__ == "__main__":
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\G9N9NAudioBridge")
    if ctypes.windll.kernel32.GetLastError() == 183:
        ctypes.windll.user32.MessageBoxW(
            0, "程序已运行，请查看任务栏托盘。", "G9N9N-Voice", 0
        )
        sys.exit()
    base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
    address = remote.address(base / "remote.local")
    dev = BLEDevice(address, "Chromecast Remote", None)
    if test:
        sys.excepthook = lambda *exc: logging.error("Test error", exc_info=exc)
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(1) as executor:
            executor.submit(run).result()
    else:
        icon = tray.Icon(
            "G9N9N-Voice",
            menu=tray.Menu(
                tray.MenuItem("退出", quit_app),
            ),
        )
        restore_audio()
        status("启动中")
        threading.Thread(
            target=remote.listen,
            args=(stop, dispatch, dev.address.replace(":", "").lower()),
            daemon=True,
        ).start()
        threading.Thread(target=wx.monitor, args=(stop,), daemon=True).start()
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        icon.run()
        stop.set()
        thread.join(5)
