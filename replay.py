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
    r.emit('04030201')
    await asyncio.sleep(.05)
    assert s.active
    r.emit('0002')
    await asyncio.sleep(.05)
    assert not s.active
    r.emit('04030202')
    await asyncio.sleep(.05)
    r.emit('0002')
    await asyncio.sleep(.08)
    assert not s.active and '0c00' not in r.sent
    for h in ('08','08','04010203','04000200'):
        r.emit(h)
        await asyncio.sleep(.18)
        assert not s.active and '0c00' not in r.sent
    b.request('start')
    b.request('start')
    await asyncio.sleep(.09)
    assert b.mode=='continuous' and r.sent.count('0c00')==1
    r.emit('08')
    await asyncio.sleep(.04)
    assert not s.active and r.sent[-1]=='0d00'
    b.tray_click()
    b.request('stop')
    await asyncio.sleep(.20)
    assert b.mode=='idle' and r.sent.count('0c00')==1
    b.tray_click()
    await asyncio.sleep(.08)
    b.request('stop')
    await asyncio.sleep(.04)
    r.emit('04030209')
    await asyncio.sleep(.18)
    assert b.mode=='held' and s.active
    r.emit('0002')
    await asyncio.sleep(.05)
    assert b.mode=='idle' and not s.active
    b.request('start')
    await asyncio.sleep(.08)
    r.early=True
    b.request('stop')
    await asyncio.sleep(.22)
    assert b.mode=='held' and s.active
    r.emit('0002')
    await asyncio.sleep(.05)
    assert b.mode=='idle' and not s.active
    b.stop.set()
    await task
    print("PASS duplicate commands, remote stop, press during close, late ACK, press during handshake, release")
asyncio.run(replay())
