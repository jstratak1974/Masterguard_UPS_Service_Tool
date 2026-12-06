import sys, csv, json, time
from collections import deque
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QPointF
from PySide6.QtGui import QPainter, QPen, QColor, QPolygonF
from PySide6.QtWidgets import *
from protocol import READ, CONTROL, parse, command
from transport import Link, ports

APP='Masterguard UPS Service Tool'
KEYS={'input_v':'Input voltage (V)','output_v':'Output voltage (V)','frequency_hz':'Frequency (Hz)','load_pct':'Load (%)','cell_v':'Live cell voltage (V)','pack_v':'Estimated pack voltage (V)','charge_pct':'Charge (%)','runtime_s':'Runtime (s)','temperature_c':'UPS temperature (°C)'}

def stamp(): return datetime.now().astimezone().isoformat(timespec='seconds')

class Job(QThread):
    result=Signal(object)
    def __init__(self, link, action, args):
        super().__init__(); self.link=link; self.action=action; self.args=args
    def run(self):
        out=[]
        try:
            if self.action=='open': self.link.open(*self.args)
            elif self.action=='close': self.link.close()
            else:
                names,addr=self.args
                for name in names:
                    raw=''; cmd=command(name,addr)
                    try:
                        raw=self.link.exchange(name,addr)
                        data=None if name in CONTROL else parse(name,raw,addr)
                        out.append((name,cmd,raw,data,''))
                        if name=='WH': addr=data['address']
                    except Exception as e: out.append((name,cmd,raw,None,str(e)))
            self.result.emit((self.action,out,''))
        except Exception as e: self.result.emit((self.action,out,str(e)))

class Trend(QWidget):
    def __init__(self): super().__init__(); self.samples=deque(maxlen=240); self.key='cell_v'; self.setMinimumHeight(190)
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.fillRect(self.rect(),QColor('#ffffff'))
        w,h=self.width(),self.height(); x0,y0,x1,y1=62,18,w-15,h-30
        p.setPen(QColor('#607285')); p.drawText(12,14,KEYS.get(self.key,self.key)); p.drawLine(x0,y0,x0,y1); p.drawLine(x0,y1,x1,y1)
        vals=[(i,r.get(self.key)) for i,r in enumerate(self.samples) if isinstance(r.get(self.key),(int,float))]
        if not vals: p.drawText(80,h//2,'No live samples'); return
        lo=min(v for _,v in vals); hi=max(v for _,v in vals); pad=max((hi-lo)*.15,abs(hi)*.005,.01); lo-=pad; hi+=pad
        p.drawText(3,y0+12,f'{hi:.2f}'); p.drawText(3,y1,f'{lo:.2f}'); p.drawText(x0,y1+20,'Oldest'); p.drawText(x1-40,y1+20,'Latest')
        points=[QPointF(x0+(x1-x0)*i/max(len(self.samples)-1,1),y1-(y1-y0)*(v-lo)/(hi-lo)) for i,v in vals]
        p.setPen(QPen(QColor('#087f91'),2)); p.drawPolyline(QPolygonF(points));
        for pt in points[-1:]: p.drawEllipse(pt,3,3)

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle(APP+' 1.0'); self.resize(1180,800)
        self.link=Link(); self.job=None; self.connected=False; self.identity={}; self.last={}; self.faults=[]; self.details={}; self.records=[]; self.traffic=[]; self.last_valid=0; self.fault_addr=None; self.q3=True; self.modal=False
        root=QWidget(); self.setCentralWidget(root); layout=QVBoxLayout(root)
        title=QLabel(APP); title.setObjectName('hero'); layout.addWidget(title)
        warning=QLabel('RS-232 diagnostics • Verify on an isolated UPS before operational use. Service commands can interrupt output.'); warning.setWordWrap(True); warning.setObjectName('warning'); layout.addWidget(warning)
        bar=QHBoxLayout(); layout.addLayout(bar)
        self.port=QComboBox(); self.port.setEditable(True); self.baud=QComboBox(); self.baud.addItems(['2400','4800','9600']); self.addr=QSpinBox(); self.addr.setRange(0,99); self.timeout=QDoubleSpinBox(); self.timeout.setRange(.5,10); self.timeout.setValue(3); self.timeout.setSuffix(' s'); self.period=QSpinBox(); self.period.setRange(2,60); self.period.setValue(5); self.period.setSuffix(' s')
        for name,w in [('COM',self.port),('Baud',self.baud),('Address',self.addr),('Timeout',self.timeout),('Poll',self.period)]: bar.addWidget(QLabel(name)); bar.addWidget(w)
        self.refresh=QPushButton('Refresh ports'); self.refresh.clicked.connect(self.scan); bar.addWidget(self.refresh)
        self.connectbtn=QPushButton('Connect'); self.connectbtn.clicked.connect(self.toggle); bar.addWidget(self.connectbtn)
        self.status=QLabel('Disconnected'); self.status.setObjectName('status'); layout.addWidget(self.status)
        self.tabs=QTabWidget(); layout.addWidget(self.tabs,1)
        dash=QWidget(); self.tabs.addTab(dash,'Dashboard'); d=QVBoxLayout(dash)
        self.model=QLabel('Model: —  |  Firmware: —  |  Cells: —'); d.addWidget(self.model)
        self.state=QLabel('No live status'); self.state.setWordWrap(True); self.state.setObjectName('status'); d.addWidget(self.state)
        grid=QGridLayout(); self.values={}; d.addLayout(grid)
        for i,(k,label) in enumerate(KEYS.items()):
            box=QGroupBox(label); v=QVBoxLayout(box); a=QLabel('—'); a.setObjectName('metric'); v.addWidget(a); self.values[k]=a; grid.addWidget(box,i//3,i%3)
        trendbar=QHBoxLayout(); self.metric=QComboBox(); self.metric.addItems(list(KEYS.values())); self.metric.setCurrentText(KEYS['cell_v']); self.metric.currentTextChanged.connect(self.metric_changed); trendbar.addWidget(QLabel('Trend (last 240 samples)')); trendbar.addWidget(self.metric); trendbar.addStretch(); d.addLayout(trendbar); self.trend=Trend(); d.addWidget(self.trend,1)
        self.auto=QCheckBox('Live polling'); self.auto.setChecked(True); self.now=QPushButton('Read live status'); self.now.clicked.connect(self.poll); d.addWidget(self.auto); d.addWidget(self.now)
        diag=QWidget(); self.tabs.addTab(diag,'Diagnostics'); v=QVBoxLayout(diag); self.full=QPushButton('Read identity, battery, settings and fault history'); self.full.clicked.connect(lambda:self.query(['WH','GBS','GS','GSN','DRC','PNV','MSO','FLT'])); v.addWidget(self.full)
        self.table=QTableWidget(0,2); self.table.setHorizontalHeaderLabels(['Parameter','Reported value']); self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); v.addWidget(self.table)
        fault=QWidget(); self.tabs.addTab(fault,'Fault history'); f=QVBoxLayout(fault); self.readfault=QPushButton('Retrieve five fault records'); self.readfault.clicked.connect(lambda:self.query(['FLT'])); f.addWidget(self.readfault); self.ft=QTableWidget(0,5); self.ft.setHorizontalHeaderLabels(['Slot','Code','Description','Raw value','Device time dddd:hh:mm:ss']); self.ft.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch); self.ft.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); f.addWidget(self.ft); f.addWidget(QLabel('Device elapsed time is not a calendar date. Stored faults are historical, not necessarily active.'))
        console=QWidget(); self.tabs.addTab(console,'Serial console'); c=QVBoxLayout(console); row=QHBoxLayout(); self.cmd=QComboBox(); self.cmd.addItems(READ); row.addWidget(self.cmd); self.send=QPushButton('Send read-only command'); self.send.clicked.connect(lambda:self.query([self.cmd.currentText()])); row.addWidget(self.send); c.addLayout(row); self.log=QPlainTextEdit(); self.log.setReadOnly(True); self.log.document().setMaximumBlockCount(4000); c.addWidget(self.log)
        service=QWidget(); self.tabs.addTab(service,'Service controls'); sv=QVBoxLayout(service); lab=QLabel('CAUTION: Disconnect all loads before service operations. A fault clear only erases history; it does not repair hardware. No voltage, battery calibration, firmware or shutdown writes are exposed.'); lab.setWordWrap(True); sv.addWidget(lab); self.unlock=QCheckBox('I confirm all loads are disconnected and I am authorized to service this UPS'); self.unlock.toggled.connect(self.update_buttons); sv.addWidget(self.unlock); self.controls=[]
        for name,desc in CONTROL.items():
            b=QPushButton(desc+'  ['+name+']'); b.clicked.connect(lambda checked=False,n=name:self.control(n)); self.controls.append(b); sv.addWidget(b)
        sv.addStretch()
        helptext=QTextBrowser(); self.tabs.addTab(helptext,'Help'); helptext.setMarkdown('''# Connection guide\n1. Disconnect native USB, close PPSet/MopUPS and any other serial client.\n2. Use the manufacturer RS-232 cable on COM3 (not an ordinary fully wired null modem cable). UPS pin 7 supplies 8–10 V: do not connect it.\n3. Select Windows COM port; default 2400 baud, 8N1, no handshake, ASCII + CR.\n4. Connect and read WH. Confirm model and number of cells; then monitor Q3 (fallback Q1).\n5. Read FLT and GBS before attempting service.\n\n## Interpretation\nWH reports the configured cell voltage. Q3 and GBS report live cell voltage. Estimated pack voltage is live cell voltage × reported number of cells. Typical A700 = 12 cells, A1000 = 18 cells; confirm with hardware label. Float voltage does not establish battery capacity.\n\n## Service\nKeep loads disconnected. A quick test can interrupt output; do not start a test on a faulty or bypassed UPS. FON requests online operation, FOFF requests bypass; neither repairs faults. FCLR requires a prior fault-history read and a saved diagnostic report. Control acknowledgements do not guarantee successful execution. Always re-read status.\n\n## Limitations\nRS-232 only (USB-to-RS232 adapter supported if correctly wired). No native USB HID, no automated shutdown, no battery ageing reset (unverified command). Firmware varies; unsupported replies are retained in the console. Verify before operational use.\n\nReferences: MASTERGUARD Series A manual 6SU 5493-2AD00, GB-12, GB-23, GB-28–33, GB-38–44; NUT Masterguard A/E subdriver: https://github.com/networkupstools/nut/blob/master/drivers/nutdrv_qx_masterguard.c''')
        bottom=QHBoxLayout(); layout.addLayout(bottom)
        for label,fn in [('Export measurements CSV',self.export_csv),('Save diagnostic JSON',self.export_json),('Export serial log',self.export_log)]:
            b=QPushButton(label); b.clicked.connect(fn); bottom.addWidget(b)
        bottom.addStretch(); self.timer=QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(500); self.next_poll=0; self.scan(); self.update_buttons()
    def metric_changed(self,v): self.trend.key=next(k for k,t in KEYS.items() if t==v); self.trend.update()
    def scan(self):
        old=self.port.currentText(); self.port.clear(); self.port.addItems([p for p,_ in ports()]);
        if old: self.port.setCurrentText(old)
    def address(self): return f'{self.addr.value():02d}'
    def start(self,a,args):
        if self.job is not None: return
        self.job=Job(self.link,a,args); self.job.result.connect(self.done); self.job.finished.connect(self.finished); self.job.start(); self.update_buttons()
    def toggle(self):
        if self.connected: self.start('close',()); return
        if not self.port.currentText().strip(): QMessageBox.warning(self,APP,'Select a COM port.'); return
        self.start('open',(self.port.currentText().strip(),int(self.baud.currentText()),self.timeout.value()))
    def query(self,names):
        if self.connected and self.job is None: self.start('query',(names,self.address()))
    def poll(self): self.query(['Q3' if self.q3 else 'Q1'])
    def tick(self):
        if self.connected and self.last_valid and time.monotonic()-self.last_valid>max(15,self.period.value()*3): self.state.setText('STALE — no recent valid live measurement; displayed values are historical')
        if self.connected and not self.modal and self.auto.isChecked() and self.job is None and time.monotonic()>=self.next_poll: self.poll(); self.next_poll=time.monotonic()+self.period.value()
    def update_buttons(self):
        idle=self.job is None; ready=idle and self.connected
        self.connectbtn.setEnabled(idle); self.connectbtn.setText('Disconnect' if self.connected else 'Connect')
        for w in [self.port,self.baud,self.addr,self.timeout,self.refresh]: w.setEnabled(idle and not self.connected)
        for w in [self.now,self.full,self.readfault,self.send]: w.setEnabled(ready)
        for b in self.controls: b.setEnabled(ready and self.unlock.isChecked() and self.identity.get('model','').startswith('A'))
    def done(self,payload):
        action,out,err=payload
        if err: self.status.setText('Connection error: '+err); return
        if action=='open':
            self.connected=True; self.identity={}; self.last={}; self.details={}; self.faults=[]; self.records=[]; self.traffic=[]; self.log.clear(); self.ft.setRowCount(0); self.table.setRowCount(0); self.trend.samples.clear(); self.trend.update(); self.last_valid=0; self.fault_addr=None; self.q3=True; self.unlock.setChecked(False); self.model.setText('Model: —'); self.state.setText('Waiting for live data');
            for label in self.values.values(): label.setText('—')
            self.status.setText('Port open — identifying UPS'); return
        if action=='close': self.connected=False; self.unlock.setChecked(False); self.status.setText('Disconnected'); self.state.setText('Disconnected — last values are historical'); return
        for name,cmd,raw,data,error in out:
            if name=='FCLR': self.fault_addr=None
            rec=dict(time=stamp(),command=cmd,response=raw,error=error); self.traffic.append(rec); self.log.appendPlainText(f"{rec['time']} TX {cmd} | RX {raw or '—'}"+(f' | {error}' if error else ''))
            if error:
                self.status.setText(f'{cmd}: {error}')
                if name=='Q3' and ('format' in error or 'No reply' in error or 'Unexpected response' in error): self.q3=False
                if name in ('Q1','Q3'): self.state.setText('Live read failed — displayed values are historical')
                if name=='FLT': self.fault_addr=None
                continue
            self.status.setText(f'{cmd}: reply received')
            if name in CONTROL: self.status.setText(f'{cmd}: reply {raw!r}; verify actual UPS status'); continue
            if name=='WH':
                self.identity=data; self.details['WH']=data; self.addr.setValue(int(data['address'])); self.model.setText(f"Model: {data['model']} | Firmware: {data['firmware']} | Cells: {data['cells']} | Address: {data['address']}")
            if name in ('Q1','Q3'):
                self.last=data.copy(); self.last['status_query']=name; self.last_valid=time.monotonic()
                if self.identity: self.last['pack_v']=self.last['cell_v']*self.identity['cells']
                for key,label in self.values.items(): label.setText(f'{self.last[key]:.2f}' if key in self.last else '—')
                flags=[label for k,label in [('utility_fail','MAINS FAILURE'),('bypass','BYPASS ACTIVE'),('ups_failed','UPS FAULT'),('battery_low','LOW BATTERY'),('replace_battery','REPLACE BATTERY'),('battery_disconnected','BATTERY DISCONNECTED'),('shutdown_active','SHUTDOWN ACTIVE'),('parallel_error','PARALLEL ERROR')] if data.get(k)]
                self.state.setText(('Q1 legacy flags — verify interpretation | ' if name=='Q1' else '')+(' | '.join(flags) if flags else 'No listed active alarm flags')+' | Test: '+data.get('test_result','not reported')+' | '+stamp()); self.records.append(dict(time=stamp(),**self.last)); self.trend.samples.append(self.last); self.trend.update()
            elif name=='FLT':
                self.faults=data; self.fault_addr=self.address(); self.ft.setRowCount(len(data))
                for i,r in enumerate(data):
                    for j,k in enumerate(['slot','code','description','raw_value','device_time']): self.ft.setItem(i,j,QTableWidgetItem(str(r[k])))
            else:
                self.details[name]=data; rows=[(f'{group} / {k}',v) for group,values in self.details.items() for k,v in values.items()]; self.table.setRowCount(len(rows))
                for i,(k,v) in enumerate(rows): self.table.setItem(i,0,QTableWidgetItem(k)); self.table.setItem(i,1,QTableWidgetItem(str(v)))
    def finished(self):
        action=self.job.action; self.job.deleteLater(); self.job=None; self.update_buttons()
        if action=='open' and self.connected: self.query(['WH']); self.next_poll=time.monotonic()+1
    def control(self,name):
        if not (self.connected and self.job is None and self.unlock.isChecked() and self.identity.get('model','').startswith('A')): return
        if name=='T' and (self.last.get('status_query')!='Q3' or not self.last_valid or time.monotonic()-self.last_valid>15 or any(self.last.get(k) for k in ['bypass','ups_failed','utility_fail','battery_low','battery_disconnected'])): QMessageBox.warning(self,APP,'Quick test requires fresh status with no listed bypass, fault or battery alarms.'); return
        self.modal=True
        try:
            if name=='FCLR':
                if self.fault_addr!=self.address(): QMessageBox.warning(self,APP,'Read fault history first.'); return
                if not self.export_json(): return
            value,ok=QInputDialog.getText(self,APP,CONTROL[name]+' may affect UPS operation. Confirm loads disconnected. Type '+name+' to send once:')
            if ok and value==name:
                if name=='T' and time.monotonic()-self.last_valid>15: QMessageBox.warning(self,APP,'Status expired. Refresh and try again.'); return
                self.query([name]); self.unlock.setChecked(False); self.next_poll=time.monotonic()+1
        finally: self.modal=False
    def savepath(self,title,ext): return QFileDialog.getSaveFileName(self,title,f'masterguard_{datetime.now():%Y%m%d_%H%M%S}.{ext}',f'{ext.upper()} (*.{ext})')[0]
    def save(self,path,fn):
        if not path:return False
        try: fn(Path(path)); self.status.setText('Saved '+path); return True
        except Exception as e: QMessageBox.critical(self,APP,str(e)); return False
    def export_json(self):
        path=self.savepath('Save diagnostic report','json'); return self.save(path,lambda p:p.write_text(json.dumps(dict(exported=stamp(),identity=self.identity,latest=self.last,details=self.details,faults=self.faults,traffic=self.traffic,measurements=self.records),indent=2),encoding='utf-8'))
    def export_log(self): return self.save(self.savepath('Save complete serial log','txt'),lambda p:p.write_text('\n'.join(json.dumps(r) for r in self.traffic),encoding='utf-8'))
    def export_csv(self):
        def write(p):
            fields=sorted({k for r in self.records for k in r}) or ['time']
            with p.open('w',newline='',encoding='utf-8-sig') as f: writer=csv.DictWriter(f,fieldnames=fields); writer.writeheader(); writer.writerows(self.records)
        return self.save(self.savepath('Save measurements','csv'),write)
    def closeEvent(self,event):
        if self.job is not None: QMessageBox.information(self,APP,'A serial operation is running. Close after it completes.'); event.ignore(); return
        self.link.close(); event.accept()

if __name__=='__main__':
    app=QApplication(sys.argv); app.setStyle('Fusion'); app.setStyleSheet('''QWidget {font-size: 13px;} QMainWindow {background:#f1f5f8;} QLabel#hero {font-size:26px;font-weight:700;color:#15394e;} QLabel#warning {background:#fff1d2;color:#684508;padding:9px;} QLabel#status {background:#e2edf2;color:#163d50;padding:8px;font-weight:600;} QLabel#metric {font-size:24px;color:#087f91;font-weight:700;} QGroupBox {background:white;border:1px solid #c8d6df;border-radius:6px;margin-top:12px;padding:8px;} QGroupBox::title {subcontrol-origin:margin;left:8px;} QPushButton {padding:7px 10px;} QTabWidget::pane {border:1px solid #c8d6df;}'''); win=Window(); win.show(); sys.exit(app.exec())
