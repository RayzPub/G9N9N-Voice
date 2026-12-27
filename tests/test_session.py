"""Replay G9N9N control events without using Bluetooth or opening an audio device."""

import asyncio
import threading
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import MagicMock, patch

import bridge as b


class Remote:
    is_connected = True

    def __init__(self):
        self.sent = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def start_notify(self, key, cb):
        if key == b.ctl:
            self.notify = cb

    def emit(self, h):
        self.notify(None, bytes.fromhex(h))

    async def write_gatt_char(self, key, data, response):
        self.sent.append(data.hex())
        if data[0] == 10:
            if getattr(self, "early", False):
                self.early = False
                self.emit("0403020a")
            self.emit("0b0100020300800000")
        if data[0] == 12:
            self.emit("04000200")
        if data[0] == 13:
            asyncio.get_running_loop().call_later(0.12, self.emit, "0000")


class SessionTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.r = Remote()
        self.s = MagicMock()
        self.s.tick = b.clock()
        self.s.frames = 0
        for name, value in dict(
            BleakClient=lambda *a, **kw: self.r,
            Speaker=lambda: self.s,
            status=lambda *args: None,
            stop=threading.Event(),
            mode="offline",
            commands=b.SimpleQueue(),
        ).items():
            self.enterContext(patch.object(b, name, value))
        for name in ("ready", "active"):
            self.enterContext(patch.object(b.wx, name, threading.Event()))
        self.u = self.enterContext(patch.object(b.ctypes.windll, "user32"))
        self.u.GetAsyncKeyState.return_value = 0

        async def pulse():
            while True:
                self.s.tick = b.clock()
                await asyncio.sleep(0.1)

        self.pulse = asyncio.create_task(pulse())
        self.task = asyncio.create_task(b.session())
        await asyncio.sleep(0.04)

    async def asyncTearDown(self):
        b.stop.set()
        self.pulse.cancel()
        await asyncio.wait_for(self.task, 2)

    async def test_transitions(self):
        r, s = self.r, self.s
        r.emit("04030201")
        await asyncio.sleep(0.05)
        assert s.active
        r.emit("0002")
        await asyncio.sleep(0.05)
        assert not s.active
        r.emit("04030202")
        await asyncio.sleep(0.05)
        r.emit("0002")
        await asyncio.sleep(0.08)
        assert not s.active and "0c00" not in r.sent
        for h in ("08", "08", "04010203", "04000200"):
            r.emit(h)
            await asyncio.sleep(0.18)
            assert not s.active and "0c00" not in r.sent
        b.request("start")
        b.request("start")
        await asyncio.sleep(0.09)
        assert b.mode == "continuous" and r.sent.count("0c00") == 1
        r.emit("08")
        await asyncio.sleep(0.04)
        assert not s.active and r.sent[-1] == "0d00"
        b.dispatch("youtube")
        b.request("stop")
        await asyncio.sleep(0.20)
        assert b.mode == "idle" and r.sent.count("0c00") == 1
        b.dispatch("youtube")
        await asyncio.sleep(0.08)
        b.request("stop")
        await asyncio.sleep(0.04)
        r.emit("04030209")
        await asyncio.sleep(0.18)
        assert b.mode == "held" and s.active
        r.emit("0002")
        await asyncio.sleep(0.05)
        assert b.mode == "idle" and not s.active
        b.request("start")
        await asyncio.sleep(0.08)
        r.early = True
        b.request("stop")
        await asyncio.sleep(0.22)
        assert b.mode == "held" and s.active
        r.emit("0002")
        await asyncio.sleep(0.05)
        assert b.mode == "idle" and not s.active

    async def test_wetype(self):
        r, u = self.r, self.u
        b.wx.ready.set()
        await asyncio.sleep(0.08)
        r.emit("04030201")
        await asyncio.sleep(0.08)
        b.wx.active.set()
        await asyncio.sleep(0.1)
        r.emit("0002")
        await asyncio.sleep(0.20)
        b.wx.active.clear()

        def events():
            return [(v.args[0], v.args[2]) for v in u.keybd_event.call_args_list]

        assert events() == [(162, 0), (91, 1), (91, 3), (162, 2)], events()
        assert b.mode == "idle"
        await asyncio.sleep(0.6)
        b.wx.active.set()
        await asyncio.sleep(0.12)
        assert b.mode == "continuous"
        b.wx.active.clear()
        await asyncio.sleep(0.43)
        assert b.mode == "idle" and len(events()) == 4
        b.request("start")
        await asyncio.sleep(0.14)
        b.wx.active.set()
        await asyncio.sleep(0.15)
        b.request("stop")
        await asyncio.sleep(0.43)
        assert (
            events()[4:]
            == [(162, 0), (91, 1), (160, 0), (160, 2), (91, 3), (162, 2)] * 2
            and b.mode == "idle"
        ), events()

    async def test_continuous_fallbacks(self):
        r, s = self.r, self.s
        b.wx.ready.set()
        await asyncio.sleep(0.08)

        # 1. Accidental YouTube press: WeType never captures and room is silent.
        with (
            patch.object(b, "UNSTARTED_SILENCE", 0.12),
            patch.object(b, "CONTINUOUS_SILENCE", 10),
            patch.object(b, "CONTINUOUS_TIMEOUT", 10),
        ):
            b.request("start")
            await asyncio.sleep(0.08)
            assert b.mode == "continuous" and s.active
            await asyncio.sleep(0.55)
            assert b.mode == "idle" and not s.active and r.sent.count("0d00") == 1, (
                b.mode,
                s.active,
                r.sent,
            )

        # 2. Dictation started, then user goes silent past CONTINUOUS_SILENCE.
        with (
            patch.object(b, "UNSTARTED_SILENCE", 10),
            patch.object(b, "CONTINUOUS_SILENCE", 0.15),
            patch.object(b, "CONTINUOUS_TIMEOUT", 10),
        ):
            b.request("start")
            await asyncio.sleep(0.08)
            b.wx.active.set()
            await asyncio.sleep(0.65)
            assert b.mode == "idle" and not s.active and r.sent.count("0d00") == 2, (
                b.mode,
                s.active,
                r.sent,
            )
            b.wx.active.clear()

        # 3. Continuous noise/speech hits hard CONTINUOUS_TIMEOUT cap.
        with (
            patch.object(b, "UNSTARTED_SILENCE", 10),
            patch.object(b, "CONTINUOUS_SILENCE", 10),
            patch.object(b, "CONTINUOUS_TIMEOUT", 0.18),
        ):
            await asyncio.sleep(0.60)
            b.request("start")
            await asyncio.sleep(0.08)
            b.wx.active.set()
            for _ in range(8):
                s.speech_at = b.clock()
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.50)
            assert b.mode == "idle" and not s.active and r.sent.count("0d00") == 3, (
                b.mode,
                s.active,
                r.sent,
            )
            b.wx.active.clear()

        # 4. Physical modifier blocks keys.begin(False): 8s unstarted silence still closes.
        with (
            patch.object(b, "UNSTARTED_SILENCE", 0.12),
            patch.object(b, "CONTINUOUS_SILENCE", 10),
            patch.object(b, "CONTINUOUS_TIMEOUT", 10),
        ):
            self.u.GetAsyncKeyState.return_value = 0x8000
            b.request("start")
            await asyncio.sleep(0.08)
            assert b.mode == "continuous" and s.active
            await asyncio.sleep(0.45)
            assert b.mode == "idle" and not s.active and r.sent.count("0d00") == 4, (
                b.mode,
                s.active,
                r.sent,
            )
            self.u.GetAsyncKeyState.return_value = 0

        # 5. Follow-mode timeout sets bounce-back cooldown even though keys.owned is False.
        with (
            patch.object(b, "UNSTARTED_SILENCE", 10),
            patch.object(b, "CONTINUOUS_SILENCE", 0.12),
            patch.object(b, "CONTINUOUS_TIMEOUT", 10),
        ):
            await asyncio.sleep(0.60)
            b.wx.active.set()
            await asyncio.sleep(0.08)
            assert b.mode == "continuous" and s.active
            await asyncio.sleep(0.45)
            assert b.mode == "idle" and not s.active and r.sent.count("0d00") == 5, (
                b.mode,
                s.active,
                r.sent,
            )
            # Immediate capture flicker within cooldown must not re-open the mic.
            b.wx.active.clear()
            await asyncio.sleep(0.04)
            b.wx.active.set()
            await asyncio.sleep(0.10)
            assert b.mode == "idle" and not s.active, (b.mode, s.active, r.sent)
            b.wx.active.clear()


class SpeakerTests(TestCase):
    def test_speech_filter_ignores_transient_clicks(self):
        import audioop
        import math
        import struct

        sp = b.Speaker.__new__(b.Speaker)
        sp.rate = 48000
        sp.buf = bytearray()
        sp.play = False
        sp.frames = sp.peak = sp.underruns = sp.drops = 0
        sp.active = True
        sp.guard = threading.Lock()
        sp.reset()
        sp.pos = 2000  # skip initial 80ms fade-in

        loud_pcm = struct.pack(
            "<256h",
            *[int(2000 * math.sin(2 * math.pi * 500 * i / 16000)) for i in range(256)],
        )
        quiet_pcm = struct.pack("<256h", *([0] * 256))
        enc = None
        frames = []
        for pcm in (
            loud_pcm,
            loud_pcm,
            quiet_pcm,
            quiet_pcm,
            *[loud_pcm] * b.SPEECH_FRAMES,
        ):
            pkt, enc = audioop.lin2adpcm(pcm, 2, enc)
            frames.append(pkt)

        sp.speech_at = 0.0
        # 2 loud frames (< SPEECH_FRAMES=4) followed by silence must NOT refresh speech_at.
        for pkt in frames[:4]:
            sp.feed(pkt)
        assert sp.speech_at == 0.0 and sp.voice_frames == 0, (
            sp.speech_at,
            sp.voice_frames,
        )

        # 4 consecutive loud frames MUST refresh speech_at.
        for pkt in frames[4:]:
            sp.feed(pkt)
        assert sp.speech_at > 0.0 and sp.voice_frames == b.SPEECH_FRAMES, (
            sp.speech_at,
            sp.voice_frames,
        )
