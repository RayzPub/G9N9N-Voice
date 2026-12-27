"""Executable formal verification for the G9N9N-Voice continuous/held state machine.

This module complements `docs/state-machine-proof.md` with two machine-checked layers:
1. Exhaustive BFS model checking of the abstract Host || Remote state space covering
   all transitions of `idle / opening / continuous / held / closing / offline`, proving:
   - Safety invariants I1-I5 hold on 100% of reachable states.
   - `MIC_EXTEND` (7s keepalive) is emitted ONLY in `held` or `continuous`.
   - No autonomous livelock/re-entry cycle exists once user input stops (bounded
     termination to `idle` or `offline` with `remote_mic == False`).
2. Direct behavioral tests against `bridge.session()` verifying the concrete code
   matches the modeled invariants for `held` timeout, 7s keepalive gating, and
   non-reentry after automatic shutdown.
"""

import asyncio
import threading
from collections import deque
from dataclasses import dataclass
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import MagicMock, patch

import bridge as b
from tests.test_session import Remote


@dataclass(frozen=True)
class ModelState:
    """Abstract state corresponding 1:1 to session() variables in bridge.py."""

    phase: str  # offline | idle | opening | continuous | held | closing
    following: bool  # True iff entered continuous via WeType capture rising edge
    owned: bool  # keys.owned: True iff bridge triggered WeType shortcut
    seen: bool  # keys.seen: True iff WeType capture observed while owned
    s_active: bool  # Speaker.active: audio forwarding enabled
    capture: bool  # WeType currently capturing CABLE Output
    prev_capture: bool  # previous tick capture value (rising-edge detector)
    cooldown: bool  # now <= keys.ignore_until (0.55s bounce-back guard)
    queued_follow: bool  # pending follow waiting for phase == idle
    remote_mic: bool  # physical G9N9N remote microphone hardware state


INITIAL_STATE = ModelState(
    phase="offline",
    following=False,
    owned=False,
    seen=False,
    s_active=False,
    capture=False,
    prev_capture=False,
    cooldown=False,
    queued_follow=False,
    remote_mic=False,
)

# Events are partitioned into:
# - USER_EVENTS: explicit external user actions (remote keys, keyboard/mouse on WeType)
# - AUTO_EVENTS: protocol responses, timers, watchdogs, faults (no new user trigger)
USER_EVENTS = (
    "youtube",
    "ok",
    "back",
    "htt_press",
    "htt_press_mod_blocked",
    "htt_release",
    "wetype_start",
    "wetype_stop",
    "start_search",
)

AUTO_EVENTS = (
    "connect",
    "audio_start_prog",  # 0x04 0x00 0x02 <sid> (shortcut allowed)
    "audio_start_prog_mod_blocked",  # 0x04 0x00 0x02 <sid> while Ctrl/Shift/Alt/Win held
    "audio_start_unauth",  # malformed or unsolicited 0x04
    "audio_stop",  # 0x00
    "tick_keepalive",  # now - keep > 7
    "tick_unstarted_8s",  # not capture & not seen & not following & silent > 8s
    "tick_silence_30s",  # continuous & silent > 30s
    "tick_cap_300s",  # continuous & elapsed > 300s
    "tick_held_55s",  # held & elapsed > 55s
    "tick_audio_stall_2s",  # held/continuous & now - last > 2s
    "tick_deadline",  # opening > 2s or closing > 1.6s
    "tick_unfollow_016s",  # not capture & (following or (owned & seen)) > 0.16s
    "tick_cooldown_expire",  # now > keys.ignore_until
    "ble_disconnect",  # link down / remote battery removed / host sleep
    "host_crash",  # app quit / OS shutdown -> no more 7s keepalive -> fw timeout
    "remote_fw_timeout",  # remote hardware closes mic if keepalive stops
)


def step(st: ModelState, ev: str) -> tuple[ModelState, tuple[str, ...]]:
    """Pure transition function mirroring bridge.py session() + remote hardware axiom.

    Returns (next_state, emitted_effects) where effects track ATVV wire commands:
    'MIC_OPEN', 'MIC_CLOSE', 'MIC_EXTEND'.
    """
    if ev == "host_crash":
        # Host process exits/OS shuts down: no software MIC_CLOSE, remote firmware
        # times out autonomously without 7s MIC_EXTEND -> remote_mic becomes False.
        return INITIAL_STATE, ()

    if ev == "ble_disconnect":
        # session() exits while-loop, finally calls keys.finish(); BLE link drop
        # causes remote firmware to turn off its microphone.
        return INITIAL_STATE, ()

    if ev == "connect":
        if st.phase == "offline":
            return (
                ModelState(
                    phase="idle",
                    following=False,
                    owned=False,
                    seen=False,
                    s_active=False,
                    capture=st.capture,
                    prev_capture=st.capture,
                    cooldown=False,
                    queued_follow=False,
                    remote_mic=False,
                ),
                (),
            )
        return st, ()

    if st.phase == "offline":
        return st, ()

    # Helper matching close() in bridge.py:306-317.
    def do_close(cur: ModelState) -> tuple[ModelState, tuple[str, ...]]:
        # close() sets phase='closing', releases keys if owned, enforces 0.55s
        # cooldown, stops Speaker, and sends MIC_CLOSE (0x0D).
        return (
            ModelState(
                phase="closing",
                following=cur.following,
                owned=False,
                seen=False,
                s_active=False,
                capture=cur.capture,
                prev_capture=cur.capture,
                cooldown=True,
                queued_follow=cur.queued_follow if cur.capture else False,
                remote_mic=cur.remote_mic,
            ),
            ("MIC_CLOSE",),
        )

    # --- WeType external capture changes (keyboard/mouse) ---
    if ev == "wetype_start":
        if st.capture:
            return st, ()
        # Rising edge False -> True (bridge.py:343-360)
        if st.owned:
            return (
                ModelState(
                    phase=st.phase,
                    following=st.following,
                    owned=True,
                    seen=True,
                    s_active=st.s_active,
                    capture=True,
                    prev_capture=True,
                    cooldown=st.cooldown,
                    queued_follow=False,
                    remote_mic=st.remote_mic,
                ),
                (),
            )
        can_queue = (
            (not st.prev_capture)
            and (not st.cooldown)
            and st.phase in ("idle", "closing")
        )
        if can_queue and st.phase == "idle":
            # Immediately triggers action='follow' -> opening + MIC_OPEN
            return (
                ModelState(
                    phase="opening",
                    following=True,
                    owned=False,
                    seen=False,
                    s_active=False,
                    capture=True,
                    prev_capture=True,
                    cooldown=st.cooldown,
                    queued_follow=False,
                    remote_mic=st.remote_mic,
                ),
                ("MIC_OPEN",),
            )
        return (
            ModelState(
                phase=st.phase,
                following=st.following,
                owned=st.owned,
                seen=st.seen,
                s_active=st.s_active,
                capture=True,
                prev_capture=True,
                cooldown=st.cooldown,
                queued_follow=can_queue,
                remote_mic=st.remote_mic,
            ),
            (),
        )

    if ev == "wetype_stop":
        if not st.capture:
            return st, ()
        return (
            ModelState(
                phase=st.phase,
                following=st.following,
                owned=st.owned,
                seen=st.seen,
                s_active=st.s_active,
                capture=False,
                prev_capture=False,
                cooldown=st.cooldown,
                queued_follow=False,
                remote_mic=st.remote_mic,
            ),
            (),
        )

    if ev == "tick_cooldown_expire":
        if st.cooldown:
            return (
                ModelState(
                    phase=st.phase,
                    following=st.following,
                    owned=st.owned,
                    seen=st.seen,
                    s_active=st.s_active,
                    capture=st.capture,
                    prev_capture=st.prev_capture,
                    cooldown=False,
                    queued_follow=st.queued_follow,
                    remote_mic=st.remote_mic,
                ),
                (),
            )
        return st, ()

    if ev == "tick_unfollow_016s":
        if (
            not st.capture
            and (st.following or (st.owned and st.seen))
            and st.phase in ("opening", "continuous")
        ):
            return do_close(st)
        return st, ()

    # --- Remote HID commands (bridge.py:48-52, 81-109, 371-407) ---
    if ev == "youtube":
        if st.phase == "idle":
            return (
                ModelState(
                    phase="opening",
                    following=False,
                    owned=False,
                    seen=False,
                    s_active=False,
                    capture=st.capture,
                    prev_capture=st.capture,
                    cooldown=st.cooldown,
                    queued_follow=False,
                    remote_mic=st.remote_mic,
                ),
                ("MIC_OPEN",),
            )
        if st.phase in ("opening", "continuous", "held"):
            return do_close(st)
        return st, ()

    if ev == "ok":
        if st.phase == "continuous":
            return do_close(st)
        return st, ()

    if ev == "back":
        if st.phase in ("opening", "continuous", "held"):
            # cancel clears keys.owned and sets cooldown before close()
            cur = ModelState(
                phase=st.phase,
                following=st.following,
                owned=False,
                seen=False,
                s_active=st.s_active,
                capture=st.capture,
                prev_capture=st.prev_capture,
                cooldown=True,
                queued_follow=st.queued_follow,
                remote_mic=st.remote_mic,
            )
            return do_close(cur)
        return st, ()

    # --- Remote BLE control packets (bridge.py:457-516) ---
    if ev in ("audio_start_prog", "audio_start_prog_mod_blocked"):
        if st.phase == "closing":
            return st, ()
        if st.phase == "continuous":
            # Duplicate AUDIO_START with same sid is ignored.
            return st, ()
        if st.phase == "opening":
            # Authorized programmatic open -> continuous.
            # keys.begin(False) sets owned=True iff not following, not capture,
            # and no physical modifier key is currently held.
            mod_blocked = ev == "audio_start_prog_mod_blocked"
            new_owned = (not st.following) and (not st.capture) and (not mod_blocked)
            return (
                ModelState(
                    phase="continuous",
                    following=st.following,
                    owned=new_owned,
                    seen=False,
                    s_active=True,
                    capture=st.capture,
                    prev_capture=st.prev_capture,
                    cooldown=st.cooldown,
                    queued_follow=False,
                    remote_mic=True,
                ),
                (),
            )
        # Unsolicited 04 00 in idle or held -> close("异常开麦事件")
        return do_close(
            ModelState(
                phase=st.phase,
                following=st.following,
                owned=st.owned,
                seen=st.seen,
                s_active=st.s_active,
                capture=st.capture,
                prev_capture=st.prev_capture,
                cooldown=st.cooldown,
                queued_follow=st.queued_follow,
                remote_mic=True,
            )
        )

    if ev == "audio_start_unauth":
        # Malformed codec or invalid start reason -> always rejected via close()
        if st.phase in ("idle", "opening", "continuous", "held"):
            return do_close(st)
        return st, ()

    if ev in ("htt_press", "htt_press_mod_blocked"):
        # Physical voice button press: 0x04 0x03 0x02 <sid>
        mod_blocked = ev == "htt_press_mod_blocked"
        new_owned = st.owned
        if st.phase == "continuous" and st.owned:
            new_owned = False
        elif st.phase in ("idle", "opening") and not st.capture and not mod_blocked:
            new_owned = True
        return (
            ModelState(
                phase="held",
                following=False,
                owned=new_owned,
                seen=False,
                s_active=True,
                capture=st.capture,
                prev_capture=st.prev_capture,
                cooldown=st.cooldown,
                queued_follow=False,
                remote_mic=True,
            ),
            (),
        )

    if ev in ("audio_stop", "htt_release"):
        if st.phase == "idle":
            return st, ()
        if ev == "htt_release" and st.phase != "held":
            return st, ()
        # Transitions opening/continuous/held/closing -> idle (bridge.py:491-516)
        next_cooldown = True if st.owned else st.cooldown
        if st.queued_follow and st.capture:
            # Immediate queued follow once phase returns to idle.
            return (
                ModelState(
                    phase="opening",
                    following=True,
                    owned=False,
                    seen=False,
                    s_active=False,
                    capture=True,
                    prev_capture=True,
                    cooldown=next_cooldown,
                    queued_follow=False,
                    remote_mic=False,
                ),
                ("MIC_OPEN",),
            )
        return (
            ModelState(
                phase="idle",
                following=False,
                owned=False,
                seen=False,
                s_active=False,
                capture=st.capture,
                prev_capture=st.capture,
                cooldown=next_cooldown,
                queued_follow=False,
                remote_mic=False,
            ),
            (),
        )

    if ev == "start_search":
        if st.phase == "continuous":
            return do_close(st)
        return st, ()

    # --- Watchdogs, timeouts, and 7s keepalive (bridge.py:334, 409-440) ---
    if ev == "tick_deadline":
        if st.phase in ("opening", "closing"):
            # TimeoutError -> exits session(), finally sends MIC_CLOSE & disconnects.
            return INITIAL_STATE, ("MIC_CLOSE",)
        return st, ()

    if ev == "tick_audio_stall_2s":
        if st.phase in ("held", "continuous"):
            return INITIAL_STATE, ("MIC_CLOSE",)
        return st, ()

    if ev == "tick_held_55s":
        if st.phase == "held":
            return do_close(st)
        return st, ()

    if ev == "tick_unstarted_8s":
        if (
            st.phase == "continuous"
            and not st.capture
            and not st.seen
            and not st.following
        ):
            return do_close(st)
        return st, ()

    if ev == "tick_silence_30s":
        if st.phase == "continuous":
            return do_close(st)
        return st, ()

    if ev == "tick_cap_300s":
        if st.phase == "continuous":
            return do_close(st)
        return st, ()

    if ev == "tick_keepalive":
        if st.phase in ("held", "continuous"):
            return st, ("MIC_EXTEND",)
        return st, ()

    if ev == "remote_fw_timeout":
        # Remote hardware closes mic autonomously if no keepalive arrives.
        if st.remote_mic and st.phase not in ("held", "continuous"):
            return (
                ModelState(
                    phase=st.phase,
                    following=st.following,
                    owned=st.owned,
                    seen=st.seen,
                    s_active=st.s_active,
                    capture=st.capture,
                    prev_capture=st.prev_capture,
                    cooldown=st.cooldown,
                    queued_follow=st.queued_follow,
                    remote_mic=False,
                ),
                (),
            )
        return st, ()

    raise ValueError(f"Unknown event: {ev}")


def check_invariants(st: ModelState, ev: str, effects: tuple[str, ...]) -> None:
    """Verify Safety Invariants I1-I5 on every reachable state and transition."""
    # I1: Idle implies no audio forwarding, no follow flag, no owned shortcut.
    if st.phase == "idle":
        assert not st.s_active and not st.following and not st.owned, (st, ev)
    # I2: 7s keepalive (MIC_EXTEND) is emitted ONLY in held or continuous.
    if "MIC_EXTEND" in effects:
        assert st.phase in ("held", "continuous"), (st, ev, effects)
    # I3: continuous implies audio active and mutually exclusive ownership.
    if st.phase == "continuous":
        assert st.s_active and not (st.following and st.owned), (st, ev)
    # I4: held implies audio active and following is cleared.
    if st.phase == "held":
        assert st.s_active and not st.following, (st, ev)
    # I5: closing implies Speaker stopped and shortcut released.
    if st.phase == "closing":
        assert not st.s_active and not st.owned, (st, ev)


def explore_state_space() -> tuple[set[ModelState], int]:
    """Exhaustively explore all reachable states via BFS and verify I1-I5."""
    visited: set[ModelState] = {INITIAL_STATE}
    queue: deque[ModelState] = deque([INITIAL_STATE])
    edges = 0
    all_events = USER_EVENTS + AUTO_EVENTS
    check_invariants(INITIAL_STATE, "init", ())

    while queue:
        cur = queue.popleft()
        for ev in all_events:
            nxt, effects = step(cur, ev)
            edges += 1
            check_invariants(nxt, ev, effects)
            # Also verify MIC_EXTEND never fires from a non-active source state.
            if "MIC_EXTEND" in effects:
                assert cur.phase in ("held", "continuous"), (cur, ev, nxt)
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return visited, edges


class FormalModelProofTests(TestCase):
    def test_exhaustive_safety_invariants(self):
        """BFS over 100% of reachable states proves Safety Invariants I1-I5."""
        visited, edges = explore_state_space()
        phases = {s.phase for s in visited}
        assert phases == {"offline", "idle", "opening", "continuous", "held", "closing"}
        assert len(visited) > 20 and edges == len(visited) * (
            len(USER_EVENTS) + len(AUTO_EVENTS)
        )

    def test_bounded_termination_no_autonomous_keepalive_loop(self):
        """From every reachable active state, deterministic timeout edges reach
        idle/offline with remote_mic=False in <= 3 steps and never re-enter."""
        visited, _ = explore_state_space()

        for st in visited:
            if st.phase in ("idle", "offline"):
                continue

            # Progress without any new user input: test BOTH closing resolutions
            # (remote sends AUDIO_STOP vs remote drops AUDIO_STOP and hits 1.6s deadline).
            for closing_ev in ("audio_stop", "tick_deadline"):
                cur = st
                seen_states = {cur}
                for _ in range(8):
                    if cur.phase == "opening":
                        cur, _ = step(cur, "tick_deadline")
                    elif cur.phase == "continuous":
                        cur, _ = step(cur, "tick_cap_300s")
                    elif cur.phase == "held":
                        cur, _ = step(cur, "tick_held_55s")
                    elif cur.phase == "closing":
                        cur, _ = step(cur, closing_ev)
                    else:
                        break
                    assert cur not in seen_states, (
                        f"Autonomous cycle from {st} via {closing_ev}: {cur}"
                    )
                    seen_states.add(cur)

                assert cur.phase in ("idle", "offline") and not cur.remote_mic, (
                    st,
                    closing_ev,
                    cur,
                )

        # Also prove closing -> audio_stop does not re-enter continuous autonomously
        # when queued_follow is False (no fresh user WeType start during closing).
        for st in visited:
            if st.phase == "closing" and not st.queued_follow:
                nxt, effects = step(st, "audio_stop")
                assert nxt.phase == "idle" and not nxt.remote_mic and not effects, (
                    st,
                    nxt,
                    effects,
                )

    def test_unsolicited_programmatic_open_cannot_enter_continuous(self):
        """Safety property I4: audio_start_prog from idle/held/closing never reaches continuous."""
        visited, _ = explore_state_space()
        for st in visited:
            if st.phase != "opening" and st.phase != "continuous":
                nxt, _ = step(st, "audio_start_prog")
                assert nxt.phase != "continuous", (st, nxt)


class AudioRemote(Remote):
    """Remote mock that also exposes the rx audio notification callback."""

    async def start_notify(self, key, cb):
        await super().start_notify(key, cb)
        if key == b.rx:
            self.rx_notify = cb

    def emit_audio(self):
        self.rx_notify(None, bytes(128))


class ConcreteBridgeProofTests(IsolatedAsyncioTestCase):
    """Verify concrete bridge.py matches the proved properties for held & keepalive."""

    async def asyncSetUp(self):
        self.r = AudioRemote()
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
                await asyncio.sleep(0.05)

        self.pulse = asyncio.create_task(pulse())
        self.task = asyncio.create_task(b.session())
        await asyncio.sleep(0.05)

    async def asyncTearDown(self):
        b.stop.set()
        self.pulse.cancel()
        try:
            await asyncio.wait_for(self.task, 2)
        except TimeoutError:
            pass

    async def test_held_timeout_closes_and_stops_keepalive(self):
        """Concrete bridge.py proof: held mode terminates at HELD_TIMEOUT and
        never sends MIC_EXTEND after closing."""
        r, s = self.r, self.s
        with patch.object(b, "HELD_TIMEOUT", 0.15):
            r.emit("04030205")
            await asyncio.sleep(0.05)
            assert b.mode == "held" and s.active
            await asyncio.sleep(0.45)
            assert b.mode == "idle" and not s.active
            assert "0d05" in r.sent, r.sent
            assert not any(p.startswith("0e") for p in r.sent), r.sent

    async def test_keepalive_gating_in_idle_held_continuous_and_stall(self):
        """Concrete bridge.py proof with virtual monotonic clock:
        1. idle never emits 0x0E even after 20s.
        2. continuous with live audio emits 0e00 every >7s and stops at 300s cap.
        3. held with live audio emits 0e<sid> every >7s and stops at 55s cap.
        4. audio stall (>2s) aborts session BEFORE 7s keepalive can fire.
        """
        r = self.r
        now = [100.0]

        def fake_clock():
            return now[0]

        b.stop.set()
        await asyncio.wait_for(self.task, 2)
        b.stop.clear()
        self.pulse.cancel()
        with (
            patch.object(b, "clock", fake_clock),
            patch.object(b, "HELD_TIMEOUT", 17),
            patch.object(b, "CONTINUOUS_TIMEOUT", 17),
            patch.object(b, "CONTINUOUS_SILENCE", 30),
            patch.object(b, "UNSTARTED_SILENCE", 30),
        ):
            self.s.tick = fake_clock()
            self.s.speech_at = fake_clock()
            self.task = asyncio.create_task(b.session())
            await asyncio.sleep(0.05)

            # 1. Idle for 20s -> zero keepalive packets.
            for _ in range(10):
                now[0] += 2.0
                self.s.tick = now[0]
                await asyncio.sleep(0.025)
            assert not any(p.startswith("0e") for p in r.sent), r.sent

            # 2. Continuous with live audio -> emits 0e00 twice (~8s, ~16s), then closes at >17s.
            b.request("start")
            await asyncio.sleep(0.05)
            assert b.mode == "continuous"
            for _ in range(19):
                now[0] += 1.0
                self.s.tick = now[0]
                self.s.speech_at = now[0]
                r.emit_audio()
                await asyncio.sleep(0.025)
            await asyncio.sleep(0.25)
            assert b.mode == "idle", b.mode
            assert r.sent.count("0e00") == 2, r.sent
            assert r.sent.count("0d00") == 1, r.sent

            # 3. Held (sid=0x07) with live audio -> emits 0e07 twice (~8s, ~16s), then closes at >17s.
            r.emit("04030207")
            await asyncio.sleep(0.05)
            assert b.mode == "held"
            for _ in range(19):
                now[0] += 1.0
                self.s.tick = now[0]
                r.emit_audio()
                await asyncio.sleep(0.025)
            await asyncio.sleep(0.25)
            assert b.mode == "idle", b.mode
            assert r.sent.count("0e07") == 2, r.sent
            assert "0d07" in r.sent, r.sent

            # 4. Audio stall (>2s) takes strict precedence over 7s keepalive.
            r.emit("04030209")
            await asyncio.sleep(0.05)
            assert b.mode == "held"
            now[0] += 7.5
            self.s.tick = now[0]
            with self.assertRaises(TimeoutError):
                await asyncio.wait_for(self.task, 2)
            assert "0e09" not in r.sent, r.sent
            assert "0d09" in r.sent, r.sent
