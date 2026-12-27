from ctypes import windll
from unittest import TestCase
from unittest.mock import patch

import wetype as w


class MappingTests(TestCase):
    def test_shortcuts(self):
        with patch.object(windll, "user32") as u:
            u.GetAsyncKeyState.return_value = 0
            for held in (True, False):
                k = w.Keys()
                assert k.chord(held)
                assert bool(k.down) == held
                k.release()
                events = [(v.args[0], v.args[2]) for v in u.keybd_event.call_args_list]
                assert events == [(162, 0), (91, 1)] + (
                    [] if held else [(160, 0), (160, 2)]
                ) + [(91, 3), (162, 2)], events
                u.reset_mock()
