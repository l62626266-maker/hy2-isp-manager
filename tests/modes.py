"""Offline coverage of the exact transport and batch export implementation."""
import contextlib
import io
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from operations import OperationsFixture


class Modes(OperationsFixture):
    def setUp(self):
        super().setUp()
        self.export.write_bytes(self.before[2].replace(b'?insecure',b'?sni=example.invalid&insecure'))
        self.before=self.files()
        self.m.command.side_effect=None
        self.m.command.return_value=''
        self.m.export_consent=Mock()

    def mode(self, name, span=None, seconds=None, node='direct', **kw):
        args=SimpleNamespace(span=span,interval=seconds,custom_key=False,new_key=False)
        vars(args).update(kw)
        self.m.node_change('mode',node,name,True,args)

    def query(self, uri=None):
        return parse_qs(urlsplit(uri or self.export.read_text('ascii').strip()).query,strict_parsing=True)

    def add_isp(self,index=1,port=1443):
        m=self.m
        name=f'isp{index}'
        cfg,state,uri=m.CONFIG/(name+'.yaml'),m.NODES/(name+'.env'),m.EXPORT/('hy2-'+name+'.txt')
        cfg.write_bytes(self.before[0].replace(b':443',b':'+str(port).encode())+b'outbounds:\n  - type: socks5\n')
        state.write_bytes(b'ID='+name.encode()+b'\nSERVICE=hy2m-'+name.encode()+b'.service\nLISTEN_PORT='+str(port).encode()+
                          b'\nPUBLIC_PORT='+str(port).encode()+b'\nNETWORK_MODE=normal\nCONFIG='+os.fsencode(cfg)+
                          b'\nURI_FILE='+os.fsencode(uri)+b'\n')
        uri.write_bytes(self.before[2].replace(b':443',b':'+str(port).encode()).replace(b'#test',b'#'+name.encode()))
        return cfg,state,uri

    def test_default_off_and_all_transitions(self):
        m=self.m
        self.mode('normal')
        m.restart.assert_not_called()
        self.mode('obfs')
        first=self.query()['obfs-password'][0]
        self.assertNotIn('mport',self.query())
        self.assertEqual(self.query()['obfs'],['salamander'])
        self.mode('both','20000-20009',12)
        self.assertEqual(self.query()['obfs-password'][0],first)
        self.assertEqual(self.query()['mport'],['20000-20009'])
        self.assertEqual(m.listeners(self.cfg),(443,*range(20000,20010)))
        self.mode('hop')
        self.assertNotIn('obfs-password',self.query())
        self.assertNotIn(b'obfs:',self.cfg.read_bytes())
        self.mode('normal')
        self.assertEqual(self.files(),self.before)
        self.assertNotIn(first,self.output.getvalue())
        self.assertNotIn(self.token.decode(),self.output.getvalue())

    def test_interval_change_no_restart_and_recovery(self):
        self.mode('hop','20000-20010')
        after=self.files()
        self.mode('hop',seconds=5)
        self.assertIn(b'HOP_INTERVAL=5\n',self.state.read_bytes())
        self.change('restore')
        self.assertEqual(self.files(),after)
        self.assertIn(b'HOP_INTERVAL=30\n',after[1])
        self.m.restart.assert_called_once()

    def test_custom_escaped_key_and_rekey(self):
        key='Demo!@#$^*_-.123'
        with patch.object(self.m.getpass,'getpass',side_effect=[key,key]):
            self.mode('obfs',custom_key=True)
        self.assertEqual(self.query()['obfs-password'],[key])
        self.assertNotIn(key,self.export.read_text('ascii'))
        self.assertNotIn(key,self.output.getvalue())
        self.mode('obfs',new_key=True)
        self.assertNotEqual(self.query()['obfs-password'],[key])
        self.assertNotIn(key,self.cfg.read_text('ascii'))

    def test_custom_key_failures_do_not_write(self):
        for pair in [('abc','abc'),('twelve_chars_1','twelve_chars_2'),('invalid\ninput','invalid\ninput')]:
            with patch.object(self.m.getpass,'getpass',side_effect=pair), self.assertRaises(self.m.Problem):
                self.mode('obfs',custom_key=True)
        self.assertEqual(self.files(),self.before)
        self.m.restart.assert_not_called()

    def test_bad_ranges_intervals_and_options(self):
        for span in (None,'','0-1','443-9999','1024-1024','10000-9000','3000-8000','65535-65536',
                     '2000 -3000','2000-2002,3000','2000-3000\n','001234-4000'):
            with self.assertRaises(self.m.Problem):
                self.mode('hop',span)
        for seconds in (4,3601,0,-30):
            with self.assertRaises(self.m.Problem):
                self.mode('both','3000-3009',seconds)
        with self.assertRaises(self.m.Problem):
            self.mode('normal','3000-3009')
        with self.assertRaises(self.m.Problem):
            self.mode('hop','3000-3009',new_key=True)
        self.assertEqual(self.files(),self.before)

    def test_nat_and_missing_nft(self):
        m=self.m
        with patch.object(m.shutil,'which',return_value=None), self.assertRaisesRegex(m.Problem,'nft'):
            self.mode('hop','20000-20100')
        self.state.write_bytes(self.before[1].replace(b'normal',b'nat'))
        with self.assertRaisesRegex(m.Problem,'NAT'):
            self.mode('hop','20000-20100')
        self.mode('obfs')
        self.assertIn('obfs',self.query())

    def test_conflicts_other_node_socket_and_forward(self):
        m=self.m
        self.add_isp(port=20001)
        with self.assertRaisesRegex(m.Problem,'其他节点'):
            self.mode('hop','20000-20009')
        m.command.return_value='UNCONN 0 0 [::]:21000 [::]:*'
        with self.assertRaisesRegex(m.Problem,'UDP'):
            self.mode('hop','21000-21009')
        m.command.side_effect=['','type nat hook prerouting priority dstnat;\nudp dport 21500-21599 redirect to :1443\n}']
        with self.assertRaisesRegex(m.Problem,'转发'):
            self.mode('hop','21599-21601')
        self.assertEqual(self.files(),self.before)
        m.restart.assert_not_called()

    def test_redirect_match_requires_complete_prerouting_coverage(self):
        m=self.m
        rules='type nat hook prerouting priority dstnat;\nudp dport { 8443, 10000-10100 } counter packets 2 bytes 99 redirect to :443\n}'
        ports=m.expand_ports('443,8443,10000-10100')
        self.assertTrue(m.redirects_cover(m.redirect_ranges(rules),ports,443))
        for broken in (rules.replace('10100','10099'),rules.replace('prerouting','output'),rules.replace(':443',':444')):
            self.assertFalse(m.redirects_cover(m.redirect_ranges(broken),ports,443))
        for invalid in ('443,443','443,20000-20100,20100','0,99','443,1-65535'):
            with self.assertRaises(m.Problem):
                m.expand_ports(invalid)

    def test_dual_listen_and_isp_isolation(self):
        m=self.m
        cfg,_,uri=self.add_isp()
        self.mode('both','28000-28005',node='isp1')
        self.assertEqual(self.files(),self.before)
        self.assertIn(b'outbounds:\n  - type: socks5',cfg.read_bytes())
        self.assertIn('obfs',self.query(uri.read_text('ascii')))
        self.cfg.write_bytes(self.before[0].replace(b':443',b':443,8443'))
        previous=self.files()
        self.mode('hop','28100-28106')
        with self.assertRaises(m.Problem):
            self.change('port','28102')
        with self.assertRaises(m.Problem):
            m.sync_port('direct',28103,True)
        self.mode('normal')
        self.assertEqual(self.files(),previous)

    def test_failed_restart_recovers_all_three_files(self):
        m=self.m
        m.restart.side_effect=[m.Problem('failed'),None]
        with self.assertRaisesRegex(m.Problem,'已恢复'):
            self.mode('both','20000-20100')
        self.assertEqual(self.files(),self.before)
        self.assertFalse((self.root/'recovery/direct.pending').exists())

    def test_password_rotation_retains_both_features(self):
        self.mode('both','20000-20100')
        query=self.query()
        self.change('passwd')
        self.assertEqual(self.query(),query)
        self.assertNotIn(self.token,self.export.read_bytes())
        self.m.managed_link(*self.files())

    def test_batch_one_prompt_unique_line_order_and_snapshot(self):
        m=self.m
        self.add_isp(10,9010)
        self.add_isp(2,9002)
        self.mode('both','20000-20100',node='isp2')
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            m.export_nodes()
        lines=out.getvalue().splitlines()
        m.export_consent.assert_called_once()
        self.assertEqual([urlsplit(l).fragment for l in lines],['test','isp2','isp10'])
        self.assertEqual(self.query(lines[1])['mport'],['20000-20100'])
        self.assertNotIn('obfs',self.query(lines[2]))
        m.export_nodes('all',txt=True)
        snapshot=m.EXPORT/'hy2-all-v2rayn.txt'
        self.assertEqual(snapshot.read_text('ascii').splitlines(),lines)
        if os.name=='posix':
            self.assertEqual(snapshot.stat().st_mode&0o777,0o600)
        self.assertNotIn(self.token.decode(),self.output.getvalue())

    def test_cancelled_or_invalid_export_never_leaks_partial_links(self):
        m=self.m
        _,_,uri=self.add_isp()
        m.export_consent.side_effect=m.Problem('cancel')
        with self.assertRaises(m.Problem):
            m.export_nodes(txt=True)
        m.export_consent.side_effect=None
        uri.write_bytes(uri.read_bytes()+b'\nextra data')
        with self.assertRaises(m.Problem):
            m.export_nodes()
        self.assertNotIn(self.token.decode(),self.output.getvalue())
        self.assertFalse((m.EXPORT/'hy2-all-v2rayn.txt').exists())

    def test_native_link_and_complete_client_yaml(self):
        m=self.m
        self.mode('both','20000-20100',45)
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            m.export_nodes('direct','native')
        self.assertIn(':20000-20100/?',out.getvalue())
        self.assertNotIn('mport=',out.getvalue())
        m.export_nodes('direct','yaml')
        yaml=(m.EXPORT/'client-direct.yaml').read_text('ascii')
        for expected in ('hopInterval: 45s','type: salamander','example.invalid:20000-20100','insecure: false','127.0.0.1:10808'):
            self.assertIn(expected,yaml)
        self.assertIn(self.query()['obfs-password'][0],yaml)
        self.assertNotIn(self.query()['obfs-password'][0],self.output.getvalue())

    def test_clipboard_explicit_confirmation_and_terminal_only(self):
        m=self.m
        self.add_isp()
        with self.assertRaises(m.Problem):
            m.export_nodes(copy=True)
        m.export_consent.assert_not_called()
        out=io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(out,'isatty',return_value=True), patch.dict(os.environ,TERM='xterm'):
            m.export_nodes(copy=True)
        m.export_consent.assert_called_once()
        message=out.getvalue()
        self.assertTrue(message.startswith('\033]52;c;') and message.endswith('\007'))
        lines=m.base64.b64decode(message[len('\033]52;c;'):-1],validate=True).splitlines()
        self.assertEqual(len(lines),2)
        self.assertEqual(lines[0],self.export.read_bytes().strip())
        self.assertNotIn(self.token.decode(),message)

    def test_qr_uses_same_uri_via_stdin_only(self):
        m=self.m
        self.mode('both','21000-21080')
        with patch.object(m.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as qr:
            m.export_nodes('direct',qr=True)
        self.assertEqual(qr.call_args.args[0],['qrencode','-t','ANSIUTF8'])
        self.assertEqual(qr.call_args.kwargs['input'],self.export.read_bytes().strip())
        with self.assertRaises(m.Problem):
            m.export_nodes('all',qr=True)

    def legacy(self,value=b'Example_key.42',extra=b''):
        config=self.before[0].replace(b':443\n',b':443,8443\n')
        self.cfg.write_bytes(config+b'obfs:\n  type: salamander\n  salamander:\n    password: '+value+b'\n'+extra)

    def offers(self):
        stream=io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.m.export_nodes('direct',candidates=True)
        header,*links=stream.getvalue().splitlines()
        version,token,count=header.split()
        self.assertEqual(version,'HY2CHECK/1')
        self.assertEqual(int(count),len(links))
        self.assertEqual(token,self.m.probe_state('direct',self.files()))
        return token,links

    def test_candidates_old_obfs_uses_all_fixed_ports_default_first(self):
        self.legacy()
        before=self.files()
        _,links=self.offers()
        self.assertEqual([urlsplit(x).port for x in links],[443,8443])
        self.assertTrue(all(self.query(x)['obfs-password']==['Example_key.42'] for x in links))
        self.assertTrue(all(self.query(x)['insecure']==['0'] for x in links))
        self.assertEqual(before,self.files())
        self.m.export_consent.assert_called_once()
        self.m.restart.assert_not_called()

    def test_candidates_public_nat_only(self):
        self.state.write_bytes(self.before[1].replace(b'normal',b'nat').replace(b'PUBLIC_PORT=443',b'PUBLIC_PORT=18181'))
        self.export.write_bytes(self.before[2].replace(b':443/',b':18181/'))
        _,links=self.offers()
        self.assertEqual([urlsplit(x).port for x in links],[18181])

    def test_candidates_reject_port_hopping_and_large_sets(self):
        self.mode('both','25000-25010')
        with self.assertRaisesRegex(self.m.Problem,'跳跃'):
            self.offers()
        self.change('restore')
        self.cfg.write_bytes(self.before[0].replace(b':443\n',b':443,1443,2443,3443,4443,5443,6443,7443,8443\n'))
        with self.assertRaises(self.m.Problem):
            self.offers()

    def test_candidate_options_consent_and_pending(self):
        m=self.m
        for opts in [dict(target='all'),dict(target=None),dict(fmt='yaml'),dict(txt=True),dict(qr=True),dict(copy=True),dict(port=443)]:
            with self.assertRaises(m.Problem):
                m.export_nodes(**{'target':'direct','candidates':True,**opts})
        m.export_consent.assert_not_called()
        m.export_consent.side_effect=m.Problem('cancel')
        with self.assertRaisesRegex(m.Problem,'cancel'):
            self.offers()
        m.export_consent.side_effect=None
        pending=m.NODES.parent/'recovery'/'direct.pending'
        pending.parent.mkdir()
        pending.write_bytes(b'pending')
        with self.assertRaisesRegex(m.Problem,'中断'):
            self.offers()
        self.assertNotIn('hysteria2://',self.output.getvalue())

    def test_probe_sync_valid_confirmation_preserves_service_and_can_restore(self):
        self.legacy()
        m=self.m
        before=self.files()
        token,links=self.offers()
        with patch.object(m,'approve') as approve:
            m.sync_port('direct',8443,False,token)
            approve.assert_called_once()
            self.assertFalse(approve.call_args.args[1])
        self.assertEqual(self.export.read_text('ascii').strip(),links[1])
        next_token,next_offers=self.offers()
        self.assertNotEqual(token,next_token)
        self.assertEqual([urlsplit(x).port for x in next_offers],[8443,443])
        self.change('restore')
        self.assertEqual(before,self.files())
        m.restart.assert_not_called()

    def test_probe_sync_stale_or_unattended_never_writes(self):
        self.legacy()
        m=self.m
        original=self.files()
        token,_=self.offers()
        with self.assertRaises(m.Problem):
            m.sync_port('direct',8443,True,token)
        for path,data in zip(self.paths,original):
            path.write_bytes(data+b'\n')
            changed=self.files()
            with patch.object(m,'approve') as prompt, self.assertRaisesRegex(m.Problem,'重新检测'):
                m.sync_port('direct',8443,False,token)
            prompt.assert_not_called()
            self.assertEqual(changed,self.files())
            path.write_bytes(data)
        self.assertFalse((m.NODES.parent/'recovery').exists())
        m.restart.assert_not_called()

    def test_unmarked_status_and_export(self):
        m=self.m
        m.describe_node('direct')
        self.assertIn('混淆 关闭',self.output.getvalue())
        self.legacy()
        old=self.files()
        m.describe_node('direct')
        self.assertIn('混淆 开启（Salamander）',self.output.getvalue())
        self.assertIn('端口跳跃 关闭',self.output.getvalue())
        self.assertNotIn('Example_key.42',self.output.getvalue())
        self.assertNotIn(self.token.decode(),self.output.getvalue())
        m.export_nodes(txt=True)
        uri=(m.EXPORT/'hy2-all-v2rayn.txt').read_text('ascii').strip()
        self.assertEqual(self.query(uri)['obfs-password'],['Example_key.42'])
        self.assertEqual(self.query(uri)['obfs'],['salamander'])
        self.assertEqual(urlsplit(uri).port,443)
        self.assertEqual(old,self.files())
        m.restart.assert_not_called()

    def test_one_time_port_all_formats(self):
        m=self.m
        self.legacy(b"'Example_key.42'")
        before=self.files()
        for fmt in ('native','v2rayn'):
            with patch.object(m.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as qr:
                m.export_nodes('direct',fmt,qr=True,port=8443)
                uri=qr.call_args.kwargs['input'].decode('ascii')
                self.assertEqual(urlsplit(uri).port,8443)
                self.assertEqual(self.query(uri)['obfs-password'],['Example_key.42'])
                self.assertEqual(self.query(uri)['insecure'],['0'])
        m.export_nodes('direct','yaml',port=8443)
        yaml=(m.EXPORT/'client-direct.yaml').read_text('utf-8')
        self.assertIn('"example.invalid:8443"',yaml)
        self.assertIn('password: "Example_key.42"',yaml)
        self.assertEqual(before,self.files())
        m.restart.assert_not_called()

    def test_temporary_port_requires_one_known_fixed_public_endpoint(self):
        m=self.m
        self.legacy()
        for target,port in [('direct',0),('direct',65536),('direct',8444),(None,8443),('all',8443)]:
            with self.assertRaises(m.Problem):
                m.export_nodes(target,port=port)
        self.state.write_bytes(self.before[1].replace(b'normal',b'nat'))
        with self.assertRaises(m.Problem):
            m.export_nodes('direct',port=8443)
        self.state.write_bytes(self.before[1])
        self.mode('both','20000-20010')
        with self.assertRaises(m.Problem):
            m.export_nodes('direct',port=8443)

    def test_sync_backfills_legacy_and_restores_without_restart(self):
        m=self.m
        self.legacy()
        original=self.files()
        m.sync_port('direct',8443,True)
        self.assertEqual(self.files()[0],original[0])
        self.assertEqual(self.query()['obfs-password'],['Example_key.42'])
        self.assertEqual(urlsplit(self.export.read_text('ascii')).port,8443)
        self.change('restore')
        self.assertEqual(original,self.files())
        m.restart.assert_not_called()

    def test_refuse_incomplete_ambiguous_or_custom_obfs(self):
        m=self.m
        for value in (b'alias',b'!Example_key.42',b'*Example_key.42',b'123456789012',b'0xabc123abcdef'):
            self.legacy(value)
            with self.assertRaises(m.Problem):
                m.export_nodes()
        for tail in (b'  another: field\n', b' # comment\n    password: x\n', b'obfs: {}\n',
                     b'"obfs": {}\n',b'# hy2m obfs end\n',b'---\n'):
            self.legacy(extra=tail)
            before=self.files()
            with self.assertRaises(m.Problem):
                m.sync_port('direct',8443,True)
            with self.assertRaises(m.Problem):
                self.mode('normal')
            self.assertEqual(before,self.files())
        m.describe_node('direct')
        self.assertIn('混淆 无法识别',self.output.getvalue())
        self.assertNotIn('Example_key.42',self.output.getvalue())
        m.restart.assert_not_called()

    def test_unmarked_mode_requires_real_approval_for_replacement(self):
        m=self.m
        self.legacy(extra=b'# keep\nother: value\n')
        original=self.files()
        with self.assertRaisesRegex(m.Problem,'交互确认'):
            self.mode('normal')
        with self.assertRaisesRegex(m.Problem,'交互确认'):
            self.mode('obfs',new_key=True)
        self.assertEqual(original,self.files())
        opts=SimpleNamespace(span=None,interval=None,custom_key=False,new_key=False)
        with patch.object(m,'approve') as approve:
            m.node_change('mode','direct','normal',False,opts)
            self.assertIn('非本工具标记',approve.call_args.args[0])
        self.assertNotIn(b'obfs:',self.cfg.read_bytes())
        self.assertTrue(self.cfg.read_bytes().endswith(b'# keep\nother: value\n'))
        self.change('restore')
        self.assertEqual(original,self.files())

    def test_unmarked_conflicting_link_never_reused(self):
        m=self.m
        self.legacy()
        for extra in (b'&obfs=salamander',b'&obfs-password=wrong',b'&obfs=salamander&obfs-password=wrong',
                      b'&insecure=1',b'&sni=example.invalid'):
            self.export.write_bytes(self.before[2].replace(b'#test',extra+b'#test'))
            with self.assertRaises(m.Problem):
                m.export_nodes()
        self.assertNotIn('hysteria2://',self.output.getvalue())

    def test_unmarked_credentials_preserved_on_auth_rotation(self):
        self.legacy(b'"Example_key.42"')
        self.change('passwd')
        self.assertEqual(self.query()['obfs-password'],['Example_key.42'])
        self.assertNotIn(self.token,self.cfg.read_bytes())
        self.assertNotIn('Example_key.42',self.output.getvalue())

    def test_refuse_unmanaged_or_inconsistent_settings(self):
        m=self.m
        self.cfg.write_bytes(self.before[0]+b'obfs:\n  type: custom\n')
        with self.assertRaises(m.Problem):
            self.mode('normal')
        self.cfg.write_bytes(self.before[0])
        self.mode('both','26000-26010')
        self.state.write_bytes(self.state.read_bytes().replace(b'26010',b'26011'))
        with self.assertRaises(m.Problem):
            m.export_nodes()
        with self.assertRaises(m.Problem):
            self.mode('normal')


if __name__=='__main__':
    unittest.main()
