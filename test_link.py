"""Replay G9N9N control events without using Bluetooth or opening an audio device."""
import asyncio
from unittest.mock import MagicMock
import bridge as b

class Remote:
    is_connected=True
    def __init__(self):
        self.sent=[]
    async def __aenter__(self): return self
    async def __aexit__(self,*exc): pass
    async def start_notify(self,key,cb):
        if key==b.ctl:self.notify=cb
    def emit(self,h):
        self.notify(None,bytes.fromhex(h))
    async def write_gatt_char(self,key,data,response):
        self.sent.append(data.hex())
        if data[0]==10:
            if getattr(self,'early',False):
                self.early=False
                self.emit('0403020a')
            self.emit('0b0100020300800000')
        if data[0]==12:self.emit('04000200')
        if data[0]==13:asyncio.get_running_loop().call_later(.12,self.emit,'0000')

async def replay():
    r=Remote()
    b.BleakClient=lambda *args,**kw:r
    s=MagicMock()
    async def pulse():
        while True:
            s.tick=b.clock()
            await asyncio.sleep(.1)
    asyncio.create_task(pulse())
    s.tick=b.clock()
    s.frames=0
    b.Speaker=lambda:s
    b.status=lambda *args:None
    task=asyncio.create_task(b.session())
    await asyncio.sleep(.04)

    from unittest.mock import patch
    with patch.object(b.ctypes.windll,'user32') as u:
        u.GetAsyncKeyState.return_value=0
        b.wx.ready.set()
        await asyncio.sleep(.08)
        r.emit('04030201')
        await asyncio.sleep(.08)
        b.wx.active.set()
        await asyncio.sleep(.1)
        r.emit('0002')
        await asyncio.sleep(.20)
        b.wx.active.clear()
        events=lambda:[(v.args[0],v.args[2]) for v in u.keybd_event.call_args_list]
        assert events()==[(162,0),(91,1),(91,3),(162,2)],events()
        assert b.mode=='idle'
        await asyncio.sleep(.6)
        b.wx.active.set()
        await asyncio.sleep(.12)
        assert b.mode=='continuous'
        b.wx.active.clear()
        await asyncio.sleep(.43)
        assert b.mode=='idle' and len(events())==4
        b.request('start')
        await asyncio.sleep(.14)
        b.wx.active.set()
        await asyncio.sleep(.15)
        b.request('stop')
        await asyncio.sleep(.43)
        assert events()[4:]==[(162,0),(91,1),(160,0),(160,2),(91,3),(162,2)]*2 and b.mode=='idle',events()
        b.stop.set()
        await task
        print('PASS both shortcuts, no feedback, keyboard follow, stop and release')
asyncio.run(replay())

