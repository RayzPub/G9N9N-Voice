from unittest import TestCase
from unittest.mock import patch

import bridge as b
from remote import Reports


class MappingTests(TestCase):
    def test_remote(self):
        for key, value in dict(
            mode="idle", gain_db=0, boost=b.threading.Event(), commands=b.SimpleQueue()
        ).items():
            self.enterContext(patch.object(b, key, value))
        r = Reports(b.dispatch)

        def press(index):
            r.receive([1, index, 0])
            r.receive([1, index, 0])
            r.receive([1, 0, 0])

        with patch("remote.tap") as tap, patch("bridge.save_audio"):
            b.mode = "idle"
            for k in (3, 4, 5, 6, 7):
                press(k)
            assert [c.args[0] for c in tap.call_args_list] == [
                "up",
                "down",
                "left",
                "right",
                "ok",
            ]
            press(14)
            assert b.commands.get_nowait()[0] == "start"
            b.mode = "continuous"
            press(14)
            assert b.commands.get_nowait()[0] == "stop"
            press(11)
            assert b.commands.get_nowait()[0] == "cancel"
            press(7)
            assert b.commands.get_nowait()[0] == "stop"
            press(15)
            assert b.boost.is_set()
            press(12)
            assert b.gain_db == 3
            press(13)
            assert b.gain_db == 0
            assert b.commands.empty()


class AddressTests(TestCase):
    def test_discovery(self):
        from unittest.mock import Mock

        from remote import address

        config = Mock()
        config.exists.return_value = False
        with patch("remote.hid.enumerate") as devices:
            devices.return_value = []
            with self.assertRaises(ValueError):
                address(config)
            devices.return_value = [dict(serial_number="aa1122334455", usage_page=12)]
            self.assertEqual(address(config), "AA:11:22:33:44:55")
            devices.return_value.append(
                dict(serial_number="bb1122334455", usage_page=12)
            )
            with self.assertRaises(ValueError):
                address(config)
            config.exists.return_value = True
            config.read_text.return_value = "bb:11:22:33:44:55"
            self.assertEqual(address(config), "BB:11:22:33:44:55")
            config.read_text.return_value = "invalid"
            with self.assertRaises(ValueError):
                address(config)
