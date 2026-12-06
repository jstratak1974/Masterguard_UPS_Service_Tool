import time
import serial
from serial.tools import list_ports
from protocol import command, parse

class Link:
    def __init__(self): self.ser=None
    def open(self, port, baud, timeout):
        self.close()
        self.ser=serial.Serial(port=None, baudrate=baud, bytesize=8, parity='N', stopbits=1, timeout=.1, write_timeout=1, xonxoff=False,rtscts=False,dsrdtr=False)
        self.ser.dtr=False; self.ser.rts=False; self.ser.port=port; self.ser.open(); self.timeout=timeout
    def close(self):
        if self.ser is not None:
            self.ser.close(); self.ser=None
    def exchange(self,name,address):
        if not self.ser or not self.ser.is_open: raise RuntimeError('Not connected')
        cmd=command(name,address)
        self.ser.reset_input_buffer()
        self.ser.write((cmd+'\r').encode('ascii')); self.ser.flush()
        end=time.monotonic()+self.timeout; buf=bytearray()
        while time.monotonic()<end:
            ch=self.ser.read(1)
            if not ch: continue
            if ch==b'\r':
                if not buf: continue
                if bytes(buf)==cmd.encode(): buf.clear(); continue
                return bytes(buf).decode('ascii',errors='strict').strip('\n')
            if ch==b'\n' and not buf: continue
            buf.extend(ch)
            if len(buf)>1024: raise ValueError('Reply too long')
        raise TimeoutError('No complete CR-terminated reply; command outcome unknown' if buf else 'No reply; command outcome unknown')

def ports(): return [(p.device,p.description) for p in list_ports.comports()]
