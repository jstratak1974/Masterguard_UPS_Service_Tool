"""Masterguard A-series ASCII protocol. Independent Python implementation.
Reference: NUT nutdrv_qx_masterguard.c (Edgar Fuss, 2020–2021), see README.
"""
import re, math

FAULTS = dict(zip('0123456789ABCDEF', ['None','DC bus fault','Inverter fault','Overtemperature','Battery overvoltage','Battery-mode overload','Bypass-mode overload','Inverter output short circuit','Fan locked','Battery fault','Charger fault','Emergency power-off','Parallel operation error','MCU communication error','Reserved','Reserved']))
TESTS = ['Not running','Running','Passed','Failed','Not possible','Aborted','Runtime calibration running','Unknown']
READ = ('WH','Q3','Q1','GBS','FLT','GS','GSN','DRC','MSO','PNV')
ADDRESSED = {'GBS','FLT','GS','GSN','DRC','FCLR'}
CONTROL = {'T':'Quick battery test (10 seconds)','CT':'Cancel battery test','FON':'Request online operation','FOFF':'Request bypass operation','FCLR':'Erase stored fault history'}

def command(name, address='00'):
    if name not in READ and name not in CONTROL: raise ValueError('Command not allowed')
    if not re.fullmatch(r'[0-9]{2}',address): raise ValueError('Invalid slave address')
    return name + (','+address if name in ADDRESSED else '')

def number(s):
    v=float(s)
    if not math.isfinite(v): raise ValueError('Non-finite number')
    return v

def duration(s):
    m,sec=s.split('.')
    if not 0<=int(sec)<60: raise ValueError('Invalid seconds')
    return int(m)*60+int(sec)

def flags(b,t=None):
    if not re.fullmatch('[01]{8}',b) or (t is not None and not re.fullmatch('[01]{8}',t)): raise ValueError('Invalid flags')
    out=dict(utility_fail=b[0]=='1',battery_low=b[1]=='1',bypass=b[2]=='1',ups_failed=b[3]=='1',offline_type=b[4]=='1',test_running=b[5]=='1',shutdown_active=b[6]=='1',status_bits=b)
    if t is not None: out.update(replace_battery=t[3]=='1',battery_disconnected=t[4]=='1',parallel_error=t[1]=='1',test_result=TESTS[int(t[5:],2)],test_bits=t)
    return out

def addressed(s, addr):
    if not s.startswith('('+addr+','): raise ValueError('Wrong or missing reply address')
    return s[4:]

def parse(name, raw, address='00'):
    s=raw.strip('\r\n')
    if not s.startswith('('): raise ValueError('Unexpected response (possibly unsupported command)')
    if name=='WH':
        if len(s)!=112 or not re.fullmatch(r'\d{2}',s[1:3]): raise ValueError('Unknown WH format')
        model=re.match(r'([AE])\s*(\d+)',s[16:46])
        if not model: raise ValueError('Unknown model')
        ident=''.join(model.groups())+('-19' if '-19' in s[16:46] else '')
        return dict(address=s[1:3],firmware=s[4:9],firmware_aux=s[10:15],model=ident,model_raw=s[16:46].strip(),cells=int(s[59:62]),configured_cell_v=number(s[63:68]),rated_input_v=number(s[49:52]),rated_hz=number(s[53:58]))
    if name in ('Q3','Q1'):
        f=s[1:].split()
        if name=='Q3':
            if len(f)!=12 or not re.fullmatch(r'\d{2}',f[0]): raise ValueError('Unknown Q3 format')
            a=f.pop(0)
        else:
            if len(f)!=8: raise ValueError('Unknown Q1 format')
            a=None
        keys=['input_v','input_fault_v','output_v','load_pct','frequency_hz','cell_v','temperature_c']
        d=dict(zip(keys,map(number,f[:7])))
        if name=='Q3': d.update(address=a,runtime_s=duration(f[7]),charge_pct=number(f[8]),**flags(f[9],f[10]))
        else: d.update(**flags(f[7]))
        if a is not None and a!=address: raise ValueError('Q3 slave address differs from selected address; identify with WH')
        return d
    if name=='GBS':
        f=addressed(s,address).split()
        if len(f)!=8: raise ValueError('Unknown GBS format')
        return dict(zip(['charge_pct','hold_min','recharge90_min','ageing_permille','time_ageing_permille','cycle_ageing_permille','calibration_pct','cell_v'],map(number,f)))
    if name=='FLT':
        f=addressed(s,address).split()
        if len(f)!=15: raise ValueError('Expected five fault records')
        rows=[]
        for i in range(0,15,3):
            code,val,elapsed=f[i:i+3]
            if not re.fullmatch(r'\d{4}:\d{2}:\d{2}:\d{2}',elapsed): raise ValueError('Invalid fault time')
            number(val)
            rows.append(dict(slot=i//3+1,code=code,description=FAULTS.get(code,'Unknown'),raw_value=val,device_time=elapsed))
        return rows
    if name=='GS':
        f=addressed(s,address).split()
        if len(f)!=3: raise ValueError('Unknown GS format')
        return dict(reported_id=f[0],external_packs=f[1],beeper={'0':'Disabled','1':'Enabled'}.get(f[2],f[2]))
    if name=='DRC': return {'time_since_maintenance':addressed(s,address)}
    if name=='GSN': return {'serial_raw':addressed(s,address)}
    if name=='PNV': return {'nominal_output':s[1:]}
    if name=='MSO': return {'available_output_voltages':s[1:]}
    return {'raw':s}
