from unittest.mock import patch
import bridge as b
from remote import Reports
r=Reports(b.dispatch)
def press(index):
    r.receive([1,index,0])
    r.receive([1,index,0])
    r.receive([1,0,0])
with patch('remote.tap') as tap, patch('bridge.save_audio'):
    b.mode='idle'
    for k in (3,4,5,6,7):press(k)
    assert [c.args[0] for c in tap.call_args_list]==['up','down','left','right','ok']
    press(14)
    assert b.commands.get_nowait()[0]=='start'
    b.mode='continuous'
    press(14)
    assert b.commands.get_nowait()[0]=='stop'
    press(11)
    assert b.commands.get_nowait()[0]=='cancel'
    press(7)
    assert b.commands.get_nowait()[0]=='stop'
    press(15)
    assert b.boost.is_set()
    press(12)
    assert b.gain_db==3
    press(13)
    assert b.gain_db==0
    assert b.commands.empty()
    print("PASS remote mappings, no duplicate press")

