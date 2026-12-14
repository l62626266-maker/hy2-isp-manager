"""Real client/server tests. Only run under unshare --net on a disposable hosted runner."""
import contextlib
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import time
from types import ModuleType, SimpleNamespace


def check(condition, label):
    if not condition:
        raise RuntimeError(label)


@contextlib.contextmanager
def core(binary, kind, config):
    proc=subprocess.Popen([str(binary),kind,'-c',str(config)],stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def wait_for(proc,test,label):
    for _ in range(60):
        check(proc.poll() is None,label+' exited during startup')
        if test():
            return
        time.sleep(.15)
    raise RuntimeError(label+' not ready')


def round_trip():
    # No external DNS, routes or proxy targets: exchange random bytes with a local socket.
    with socket.create_server(('127.0.0.1',0)) as server, socket.create_connection(('127.0.0.1',10808),timeout=7) as client:
        server.settimeout(7)
        client.sendall(b'\x05\x01\x00')
        check(client.recv(2,socket.MSG_WAITALL)==b'\x05\x00','SOCKS greeting')
        client.sendall(b'\x05\x01\x00\x01'+socket.inet_aton('127.0.0.1')+struct.pack('!H',server.getsockname()[1]))
        reply=client.recv(4,socket.MSG_WAITALL)
        check(reply[:2]==b'\x05\x00','SOCKS connect')
        client.recv({1:6,4:18}[reply[3]],socket.MSG_WAITALL)
        payload=os.urandom(32)
        client.sendall(payload)
        remote,_=server.accept()
        with remote:
            remote.settimeout(7)
            check(remote.recv(len(payload),socket.MSG_WAITALL)==payload,'outgoing payload')
            remote.sendall(payload[::-1])
            check(client.recv(len(payload),socket.MSG_WAITALL)==payload[::-1],'incoming payload')


def dotnet_import(uri,parts,span,key):
    # Independent System.Uri/query contract, not a claim that the desktop GUI was tested.
    import json
    code = r"""
    $ErrorActionPreference = 'Stop'
    $fixture = ConvertFrom-Json -InputObject ([Console]::In.ReadToEnd())
    $url = [System.Uri]$fixture.uri
    $q = [System.Web.HttpUtility]::ParseQueryString($url.Query)
    if ($url.Scheme -ne 'hysteria2' -or $url.IdnHost -ne 'example.invalid' -or
        $url.Port -ne $fixture.port -or $url.UserInfo -cne $fixture.auth -or
        $q['sni'] -ne 'example.invalid' -or $q['insecure'] -ne '0' -or
        [string]$q['mport'] -cne $fixture.span -or
        [string]$q['obfs'] -cne $fixture.obfs -or
        [string]$q['obfs-password'] -cne $fixture.key) {exit 2}
    """
    data=dict(uri=uri.decode('ascii').strip(),auth=parts.username,span=span,key=key,port=parts.port,obfs='salamander' if key else '')
    proc=subprocess.run(['pwsh','-NoLogo','-NoProfile','-NonInteractive','-Command',code],
                        input=json.dumps(data).encode(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
    check(proc.returncode==0,'v2rayN URI field contract failed in .NET')


def main():
    check(os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_ENVIRONMENT')=='github-hosted'
          and os.getenv('GITHUB_EVENT_NAME')=='push' and os.geteuid()==0,'disposable CI only')
    check([n for _,n in socket.if_nameindex()]==['lo'],'refusing non-isolated networking')
    os.umask(0o077)
    subprocess.run(['ip','link','set','lo','up'],check=True)
    m=ModuleType('isolated_hy2m')
    text=Path('/opt/hy2-isp-manager/hy2-manager').read_text('utf-8')
    source=text.split("<<'HY2_UPDATE_PY'\n",1)[1].split('\nHY2_UPDATE_PY\n',1)[0]
    exec(compile(source,'installed','exec'),vars(m))
    binary=m.APP/'candidate/hysteria'
    check(m.version('core',binary)=='v2.14.0','unexpected candidate')
    # Use the synthetic Direct node from the preceding hosted lifecycle step, never real data.
    paths=m.node_paths('direct')
    before=tuple(p.read_bytes() for p in paths)
    check(b'@example.invalid:38445/' in before[2],'wrong test fixture')
    for arg in ('export --txt','export direct --qr'):
        result=subprocess.run(['script','-qec','/usr/local/bin/hy2m '+arg,'/dev/null'],input=b'1\n',
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=12)
        check(result.returncode==0,'interactive export failed')
    check((m.EXPORT/'hy2-all-v2rayn.txt').read_bytes()==before[2],'batch export mismatch')
    with tempfile.TemporaryDirectory() as tmp:
        server,client=Path(tmp)/'server.yaml',Path(tmp)/'client.yaml'
        for mode in ('normal','obfs','hop','both','legacy'):
            print('Testing transport: '+mode,flush=True)
            hop=mode in ('hop','both')
            opts=SimpleNamespace(custom_key=False,new_key=False,span='40100-40107' if hop else None,interval=5 if hop else None)
            if mode=='legacy':
                # An old unmarked config with two ports and a base URI without obfs fields.
                config=before[0].replace(b'listen: :38445\n',b'listen: :38445,38446\n')
                config+=b'obfs:\n  type: salamander\n  salamander:\n    password: key-'+os.urandom(16).hex().encode()+b'\n'
                state=before[1]
                try:
                    paths[0].write_bytes(config)
                    # Confirm once via a pty, never write the private transcript to logs.
                    checkset=subprocess.run(['script','-qec','/usr/local/bin/hy export direct --candidates',
                                              '/dev/null'],input=b'1\n',stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=12)
                    check(checkset.returncode==0 and b'HY2CHECK/1 ' in checkset.stdout,'client export failed')
                    offers=[v for v in checkset.stdout.splitlines() if v.startswith(b'hysteria2://')]
                    check(len(offers)==2 and b':38445/' in offers[0] and b':38446/' in offers[1],'wrong candidates')
                    result=subprocess.run(['script','-qec','/usr/local/bin/hy export direct --public-port 38446 --txt',
                                           '/dev/null'],input=b'1\n',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=12)
                    check(result.returncode==0,'legacy export failed')
                    uri=(m.EXPORT/'hy2-direct-v2rayn.txt').read_bytes()
                    check(tuple(p.read_bytes() for p in paths)==(config,state,before[2]),'temporary export changed node')
                    check(b'@example.invalid:38446/' in uri and b'&obfs=salamander&obfs-password=' in uri,'missing legacy fields')
                    check(offers[1]==uri.strip(),'candidate must match authenticated port export')
                    state=state.replace(b'PUBLIC_PORT=38445',b'PUBLIC_PORT=38446')
                finally:
                    paths[0].write_bytes(before[0])
            else:
                config,state,uri=m.node_settings('direct','mode',mode,before,opts)
            parts,_,span,seconds,key=m.managed_link(config,state,uri)
            dotnet_import(uri,parts,span,key)
            server.write_bytes(config)
            raw=m.client_yaml(parts,span,seconds,key)
            # Substitute the isolated address and trust just this fixture's self-signed certificate.
            client.write_bytes(raw.replace(b'example.invalid:',b'127.0.0.1:').replace(
                b'tls:\n',b'tls:\n  ca: /etc/hysteria-hy2m/tls/fullchain.pem\n'))
            with core(binary,'server',server) as proc:
                wait_for(proc,lambda: ':38445 ' in m.command('ss','-Hlun'),'HY2 server')
                if hop or mode=='legacy':
                    rules=m.command('nft','list','ruleset')
                    check(m.redirects_cover(m.redirect_ranges(rules),m.read_ports(config),38445),
                          'unverified native UDP forwarding')
                with core(binary,'client',client) as peer:
                    wait_for(peer,lambda: '127.0.0.1:10808 ' in m.command('ss','-Hlnt'),'HY2 client')
                    round_trip()
                    if hop:
                        time.sleep(6)
                        round_trip()
    print('All four modes and the legacy dual-port export passed on isolated loopback.')


if __name__=='__main__':
    main()
