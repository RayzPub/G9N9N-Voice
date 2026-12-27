"""G9N9N consumer control reports. Only listen to the paired remote."""
import hid,logging,time,ctypes
ACTIONS={0x77:'youtube',0x78:'netflix',0x41:'ok',0x224:'back',
         0x42:'up',0x43:'down',0x44:'left',0x45:'right',0xe9:'volup',0xea:'voldown'}
INDEX=(0,0x19e,0xcd,0x42,0x43,0x44,0x45,0x41,0xe2,0x221,0x223,0x224,0xe9,0xea,0x77,0x78,0x79,0x89)
VK={'ok':13,'up':38,'down':40,'left':37,'right':39,'back':27}
def tap(name):
    u=ctypes.windll.user32
    k=VK[name]
    flags=1 if 37<=k<=40 else 0
    u.keybd_event(k,u.MapVirtualKeyW(k,0),flags,0)
    u.keybd_event(k,u.MapVirtualKeyW(k,0),flags|2,0)

class Reports:
    def __init__(self,dispatch):
        self.dispatch=dispatch
        self.previous=0
        self.last=0
    def receive(self,b):
        if len(b)!=3 or b[0] not in (1,2):return
        usage=b[1]|(b[2]<<8)
        if b[0]==1:
            usage=INDEX[b[1]] if b[1]<len(INDEX) else 0
        now=time.monotonic()
        if usage and self.previous==usage and now-self.last<2:
            self.last=now
            return
        self.previous=usage
        self.last=now
        if usage==0x221:logging.info('HID AC Search 0x221')
        if usage in ACTIONS:
            self.dispatch(ACTIONS[usage])
def listen(stop,dispatch,serial):
    while not stop.is_set():
        d=hid.device()
        try:
            d.open(0x18d1,0x9450,serial)
            logging.info('HID ready')
            reports=Reports(dispatch)
            while not stop.is_set():
                data=d.read(64,400)
                if data:reports.receive(data)
        except OSError:
            logging.warning('HID disconnected')
        finally:
            d.close()
        stop.wait(4)


