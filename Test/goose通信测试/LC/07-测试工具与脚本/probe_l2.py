#!/usr/bin/env python3
"""Send three non-business Ethernet probes and capture both ends. Run with sudo."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import tempfile
import threading
import time
import uuid


def packet_count(path, marker):
    data = path.read_bytes()
    if len(data) < 24:
        raise ValueError('Missing pcap header: '+str(path))
    endian = {b'\xd4\xc3\xb2\xa1':'<', b'\xa1\xb2\xc3\xd4':'>',
              b'\x4d\x3c\xb2\xa1':'<', b'\xa1\xb2\x3c\x4d':'>'}.get(data[:4])
    if not endian:
        raise ValueError('Unknown pcap magic')
    offset, count = 24, 0
    while offset < len(data):
        if offset+16 > len(data):
            raise ValueError('Truncated packet header')
        length = struct.unpack_from(endian+'IIII', data, offset)[2]
        offset += 16
        if offset+length > len(data):
            raise ValueError('Truncated packet')
        count += marker in data[offset:offset+length]
        offset += length
    return count


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--interface', default='ens33')
    p.add_argument('--target', default='192.168.2.136')
    p.add_argument('--remote-interface', default='net2')
    a = p.parse_args()
    if a.target != '192.168.2.136':
        p.error('This prepared probe is restricted to the confirmed LC 192.168.2.136')
    for interface in (a.interface, a.remote_interface):
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,15}', interface):
            p.error('Invalid interface')
    if os.geteuid() != 0:
        p.error('Run with sudo; no packet has been sent')
    root = Path(__file__).resolve().parents[4]
    package = Path(__file__).resolve().parents[1]
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out = package/'03-抓包'/('L2-PROBE-'+stamp+'-'+uuid.uuid4().hex[:6])
    out.mkdir()
    marker = ('LC-L2-PROBE-'+uuid.uuid4().hex).encode()
    mac = (Path('/sys/class/net')/a.interface/'address').read_text().strip()
    source = bytes.fromhex(mac.replace(':',''))
    # APPID 0x7ffe is outside the LC business subscription. Empty PDU with a
    # unique trailing marker; no handshake, authentication or control dataset.
    payload = b'\x61\x00'+marker
    frame = bytes.fromhex('010ccd010000')+source+b'\x88\xb8'+struct.pack('!HHHH',0x7ffe,8+len(payload),0,0)+payload
    filter_expr = 'ether src '+mac+' and ether proto 0x88b8'
    processes = []
    files = []
    result = {'target':a.target,'interface':a.interface,'remote_interface':a.remote_interface,
              'marker':marker.decode(),'source_mac':mac,'appid':'0x7ffe','sent':0,
              'status':'BLOCKED','note':'Connectivity probe only; not a valid or authenticated GOOSE business frame.'}
    try:
        with tempfile.TemporaryDirectory(prefix='lc-l2-askpass-') as temp:
            askpass = Path(temp)/'askpass'
            askpass.write_text('#!/usr/bin/python3\nfrom pathlib import Path\nfor line in Path('+repr(str(root/'.ssh/ssh.config'))+').read_text().splitlines():\n if line.startswith("passwd:"):\n  print(line.split(":",1)[1]);break\n')
            askpass.chmod(0o700)
            env = dict(os.environ,SSH_ASKPASS=str(askpass),SSH_ASKPASS_REQUIRE='force',DISPLAY='lc-probe')
            remote = ['ssh','-o','ConnectTimeout=8','-o','StrictHostKeyChecking=yes',
                      '-o','UserKnownHostsFile=/home/wx/.ssh/known_hosts','-o','PubkeyAuthentication=no',
                      '-o','NumberOfPasswordPrompts=1','root@'+a.target,
                      "timeout -s INT 15 tcpdump -p -ni "+a.remote_interface+" -s 0 -U -w - '"+filter_expr+"'"]
            local = ['tcpdump','-p','-ni',a.interface,'-s','0','-U','-w','-',filter_expr]
            ready = []
            threads = []
            for name, command in [('lc-net2',remote),('publisher',local)]:
                cap = (out/(name+'.pcap')).open('wb'); files.append(cap)
                log = (out/(name+'.capture.log')).open('wb'); files.append(log)
                proc = subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=cap,stderr=subprocess.PIPE,env=env)
                processes.append(proc)
                event = threading.Event(); ready.append(event)
                def reader(stream=proc.stderr, logfile=log, ev=event):
                    for line in iter(stream.readline,b''):
                        logfile.write(line); logfile.flush()
                        if b'listening on' in line: ev.set()
                t=threading.Thread(target=reader,daemon=True);t.start();threads.append(t)
            if not all(ev.wait(10) for ev in ready):
                raise RuntimeError('Capture did not become ready; see capture logs. No probe sent.')
            with socket.socket(socket.AF_PACKET,socket.SOCK_RAW,socket.htons(0x88b8)) as sock:
                sock.bind((a.interface,0))
                for _ in range(3):
                    n=sock.send(frame)
                    if n!=len(frame): raise RuntimeError('Short frame send')
                    result['sent']+=1
                    time.sleep(.5)
            code = processes[0].wait(timeout=20)
            result['remote_capture_exit']=code
            if code not in (0,124): raise RuntimeError('Remote capture failed: '+str(code))
            processes[1].send_signal(2);processes[1].wait(timeout=5)
            for t in threads:t.join(timeout=3)
            for f in files:f.flush()
            result['local_captured']=packet_count(out/'publisher.pcap',marker)
            result['lc_captured']=packet_count(out/'lc-net2.pcap',marker)
            if result['local_captured']<3:
                result['status']='INCONCLUSIVE_LOCAL_CAPTURE'
            elif result['lc_captured']==3:
                result['status']='L2_REACHABLE'
            elif result['lc_captured']==0:
                result['status']='NOT_OBSERVED_AT_LC'
            else:
                result['status']='L2_PARTIAL_OBSERVATION'
    except Exception as exc:
        result['error']=str(exc)
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.send_signal(2)
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
        for f in files:f.close()
        (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(result,ensure_ascii=False,indent=2))
        print('Evidence:',out)
    return 0 if result['status']=='L2_REACHABLE' else 2


if __name__=='__main__':
    raise SystemExit(main())
