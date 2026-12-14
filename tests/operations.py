"""Exercise the shipped single-file manager with disposable data and no network access."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

from maintenance import EMBEDDED, UNIT


class OperationsFixture(unittest.TestCase):
    def setUp(self):
        m = self.m = ModuleType('hy2m_operations')
        exec(compile(EMBEDDED, 'hy2-manager/operations', 'exec'), vars(m))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = io.StringIO()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(contextlib.redirect_stdout(self.output))
        stack.enter_context(contextlib.redirect_stderr(self.output))
        m.NODES, m.CONFIG, m.EXPORT = [self.root/name for name in ('nodes','config','export')]
        for parent in (m.NODES, m.CONFIG, m.EXPORT):
            parent.mkdir()
        m.SYS_PROFILE = self.root/'managed.conf'
        m.PROFILE_STATE = self.root/'tuning.json'
        m.trusted = Mock(side_effect=lambda f,*a,**kw: m.need(f.exists() and not f.is_symlink(), 'bad path'))
        m.command = Mock(side_effect=AssertionError('unexpected external command'))
        m.healthy = Mock(return_value=True)
        self.real_restart = m.restart
        m.restart = Mock()
        m.reset_limits = Mock()
        self.paths = self.cfg, self.state, self.export = (m.CONFIG/'direct.yaml', m.NODES/'direct.env', m.EXPORT/'hy2-direct.txt')
        self.token = b'a'*48
        self.cfg.write_bytes(b'listen: :443\nauth:\n  type: password\n  password: "'+self.token+
                             b'"\ncongestion:\n  type: bbr\n  bbrProfile: standard\n')
        self.state.write_bytes(b'ID=direct\nSERVICE=hy2m-direct.service\nLISTEN_PORT=443\nPUBLIC_PORT=443\n'
                               b'NETWORK_MODE=normal\nCONFIG='+os.fsencode(self.cfg)+b'\nURI_FILE='+os.fsencode(self.export)+b'\n')
        self.export.write_bytes(b'hysteria2://'+self.token+b'@example.invalid:443/?insecure=0#test\n')
        self.before = self.files()
        self.net = dict(zip(m.NET_KEYS, ['262144','262144','4096 131072 6291456','4096 16384 4194304','fq_codel','cubic']))
        self.net['net.ipv4.tcp_available_congestion_control'] = 'reno cubic bbr'
        self.original = self.net.copy()
        m.host_memory = Mock(return_value=2048)
        m.is_container = Mock(return_value=False)
        stack.enter_context(patch.object(m.shutil, 'which', return_value='available'))
        m.read_net = Mock(side_effect=self.net.get)
        m.set_net = Mock(side_effect=self.net.__setitem__)

    def files(self):
        return tuple(path.read_bytes() for path in self.paths)

    def change(self, name, param=None):
        self.m.node_change(name, 'direct', param, True)


class Operations(OperationsFixture):
    def test_tune_never_decreases_existing_ceilings(self):
        m = self.m
        old = {k:'50399232' for k in m.NET_KEYS[:2]}
        for profile in m.PROFILES:
            self.assertEqual(m.network_plan(profile,old,1024,'reno cubic'), {})
        old[m.NET_KEYS[0]] = '4096'
        plan = m.network_plan('smart', old, 1024, '')
        self.assertEqual(plan,{m.NET_KEYS[0]:str(16*m.MIB)})
        plan = m.network_plan('bandwidth',self.net,8192,'cubic')
        self.assertEqual(plan['net.ipv4.tcp_rmem'], '4096 131072 67108864')
        self.assertNotIn('net.ipv4.tcp_congestion_control', plan)

    def test_tune_preview_and_containers_do_not_write(self):
        m = self.m
        m.tune('latency', preview=True)
        self.assertFalse(m.PROFILE_STATE.exists())
        self.assertFalse(m.SYS_PROFILE.exists())
        m.is_container.return_value = True
        with self.assertRaisesRegex(m.Problem,'容器'):
            m.tune('smart',True)
        m.set_net.assert_not_called()

    def test_tune_verify_restore_and_duplicate_guard(self):
        m = self.m
        m.tune('bandwidth',True)
        self.assertEqual(self.net[m.NET_KEYS[-1]],'bbr')
        self.assertEqual(self.net[m.NET_KEYS[-2]],'fq')
        self.assertIn('net.ipv4.tcp_wmem',m.SYS_PROFILE.read_text('ascii'))
        with self.assertRaises(m.Problem):
            m.tune('latency',True)
        m.tune('restore',True)
        self.assertEqual(self.net,self.original)
        self.assertFalse(m.PROFILE_STATE.exists() or m.SYS_PROFILE.exists())
        m.restart.assert_not_called()

    def test_tune_fails_and_reverses_partial_write(self):
        m = self.m
        def fail(key,value):
            if key==m.NET_KEYS[1]:
                raise m.Problem('simulated denial')
            self.net[key] = value
        m.set_net.side_effect = fail
        with self.assertRaises(m.Problem):
            m.tune('smart',True)
        self.assertEqual(self.net,self.original)
        self.assertFalse(m.PROFILE_STATE.exists() or m.SYS_PROFILE.exists())

    def test_restore_refuses_manual_changes(self):
        m = self.m
        m.tune('smart',True)
        state = self.net.copy()
        self.net[m.NET_KEYS[0]] = '999999'
        with self.assertRaises(m.Problem):
            m.tune('restore',True)
        self.net.update(state)
        m.SYS_PROFILE.write_bytes(b'# manually edited')
        with self.assertRaises(m.Problem):
            m.tune('restore',True)
        self.assertTrue(m.PROFILE_STATE.exists())
        self.assertEqual(self.net,state)

    def test_tune_retains_recovery_snapshot_after_double_failure(self):
        m = self.m
        def fail(key,value):
            if key!=m.NET_KEYS[0] or value==self.original[key]:
                raise m.Problem('denied')
            self.net[key]=value
        m.set_net.side_effect=fail
        with self.assertRaisesRegex(m.Problem,'快照'):
            m.tune('smart',True)
        self.assertTrue(m.PROFILE_STATE.exists())
        m.set_net.side_effect=self.net.__setitem__
        m.tune('restore',True)
        self.assertEqual(self.net,self.original)

    def test_role_of_port_and_switch_without_second_restart(self):
        m = self.m
        m.command.side_effect = None
        m.command.return_value = ''
        self.change('port','8443')
        self.assertIn(b'listen: :443,8443\n',self.cfg.read_bytes())
        self.assertIn(b'LISTEN_PORT=443\nPUBLIC_PORT=8443',self.state.read_bytes())
        self.assertIn(b':8443/',self.export.read_bytes())
        self.change('port','443')
        m.restart.assert_called_once_with({UNIT:(443,8443)})
        self.assertIn(b':443/',self.export.read_bytes())
        self.assertNotIn(self.token.decode(),self.output.getvalue())

    def test_port_invalid_nat_conflicts_and_busy_socket(self):
        m=self.m
        for invalid in ('0','0008','65536','--yes','1;2'):
            with self.assertRaises(m.Problem):
                self.change('port',invalid)
        self.state.write_bytes(self.before[1].replace(b'normal',b'nat'))
        with self.assertRaisesRegex(m.Problem,'NAT'):
            self.change('port','8443')
        self.state.write_bytes(self.before[1])
        (m.CONFIG/'isp1.yaml').write_bytes(b'listen: :8000,8443\n')
        with self.assertRaisesRegex(m.Problem,'其他节点'):
            self.change('port','8443')
        m.command.side_effect=None
        m.command.return_value='busy'
        with self.assertRaisesRegex(m.Problem,'占用'):
            self.change('port','8444')
        m.restart.assert_not_called()
        self.assertEqual(self.files(),self.before)

    def test_password_rotation_redaction_and_manual_restore(self):
        m = self.m
        self.change('passwd')
        config,state,uri = self.files()
        token = uri.split(b'://')[1].split(b'@')[0]
        self.assertEqual(len(token),48)
        self.assertNotEqual(token,self.token)
        self.assertIn(token,config)
        self.assertEqual(self.before[1],state)
        self.change('restore')
        self.assertEqual(self.before,self.files())
        self.assertNotIn(self.token.decode(),self.output.getvalue())
        self.assertNotIn(token.decode(),self.output.getvalue())
        m.command.assert_not_called()

    def test_reject_password_argument_or_bad_node(self):
        m=self.m
        with self.assertRaises(m.Problem):
            self.change('passwd','placeholder')
        with self.assertRaises(m.Problem):
            m.node_change('passwd','../direct',None,True)
        self.assertEqual(self.files(),self.before)
        self.assertNotIn('placeholder',self.output.getvalue())

    def test_quic_is_independent_and_idempotent(self):
        m=self.m
        self.change('quic','latency')
        self.assertIn(b'bbrProfile: conservative',self.cfg.read_bytes())
        self.change('quic','latency')
        m.restart.assert_called_once_with({UNIT:(443,)})
        self.change('quic','bandwidth')
        self.assertIn(b'bbrProfile: aggressive',self.cfg.read_bytes())
        self.assertEqual(self.files()[1:],self.before[1:])
        m.set_net.assert_not_called()

    def test_report_systemd_start_limit_without_a_retry_loop(self):
        m=self.m
        m.command.side_effect=[m.Problem('restart denied'),'start-limit-hit\n']
        with self.assertRaisesRegex(m.Problem,'systemd'):
            self.real_restart({UNIT:(443,)})
        self.assertEqual(m.command.call_count,2)
        m.reset_limits.assert_not_called()

    def test_bad_health_or_failed_restart(self):
        m=self.m
        m.healthy.return_value=False
        with self.assertRaises(m.Problem):
            self.change('passwd')
        self.assertEqual(self.files(),self.before)
        m.healthy.return_value=True
        m.restart.side_effect=[m.Problem('restart failed'),None]
        with self.assertRaisesRegex(m.Problem,'已恢复'):
            self.change('passwd')
        self.assertEqual(self.files(),self.before)
        self.assertFalse((self.root/'recovery/direct.pending').exists())
        self.assertEqual(m.restart.call_count,2)

    def test_partial_disk_failure_recovers_all_files(self):
        m=self.m
        write = m.write_node_file
        def partial(path,data):
            if path==self.export:
                raise OSError('disk full')
            write(path,data)
        m.write_node_file=partial
        with self.assertRaisesRegex(m.Problem,'已恢复'):
            self.change('passwd')
        self.assertEqual(self.files(),self.before)

    def test_broken_rollback_and_pending_recovery(self):
        m=self.m
        m.restart.side_effect=m.Problem('test failure')
        with self.assertRaisesRegex(m.Problem,'恢复未完成'):
            self.change('passwd')
        with self.assertRaisesRegex(m.Problem,'上次操作中断'):
            self.change('quic','smart')
        m.restart.side_effect=None
        m.healthy.return_value=False
        self.change('restore')
        self.assertEqual(self.files(),self.before)
        self.assertFalse((self.root/'recovery/direct.pending').exists())

    def test_restore_refuses_drift_and_corrupt_backup(self):
        m=self.m
        self.change('passwd')
        after=self.files()
        self.cfg.write_bytes(after[0]+b'\n# different\n')
        with self.assertRaises(m.Problem):
            self.change('restore')
        self.cfg.write_bytes(after[0])
        snap=self.root/'recovery/direct.previous'
        data=json.loads(snap.read_text('ascii'))
        data['before'][0]='dGVzdA=='
        snap.write_text(json.dumps(data),encoding='ascii')
        with self.assertRaises(m.Problem):
            self.change('restore')
        self.assertEqual(self.files(),after)

    def test_local_statistics_do_not_disclose_access_key(self):
        m=self.m
        m.api_owned=Mock(return_value=True)
        fake=Mock()
        fake.__enter__=Mock(return_value=fake)
        fake.getsockname.return_value=('127.0.0.1',21001)
        with patch.object(m.socket,'socket',return_value=fake):
            fake.__exit__=Mock(return_value=False)
            self.change('stats','on')
        port,key=m.local_stats(self.cfg.read_bytes())
        self.assertEqual(port,21001)
        self.assertEqual(len(key),64)
        with patch.object(m.http.client,'HTTPConnection') as conn:
            reply=conn.return_value.getresponse.return_value
            reply.status=200
            reply.read.side_effect=[b'{"example":3}',b'{"example":{"tx":1048576,"rx":2097152}}']
            m.statistics('direct')
            conn.assert_called_with('127.0.0.1',21001,timeout=3)
            self.assertEqual([c.args[1] for c in conn.return_value.request.call_args_list],['/online','/traffic'])
        self.assertNotIn(key,self.output.getvalue())
        self.assertIn('在线 3 | TX 1.00 MiB | RX 2.00 MiB',self.output.getvalue())
        self.change('stats','off')
        self.assertEqual(self.files(),self.before)

    def test_custom_stats_and_bad_api_responses(self):
        m=self.m
        self.cfg.write_bytes(self.before[0]+b'trafficStats:\n  listen: :12345\n')
        with self.assertRaisesRegex(m.Problem,'自定义'):
            self.change('stats','off')
        with self.assertRaises(m.Problem):
            m.totals({'user':-1},{})
        with self.assertRaises(m.Problem):
            m.totals({}, {'user':{'rx':0}})
        self.assertEqual(m.totals({},{}),(0,0,0))

    def test_read_only_inventory_does_not_contact_external_services(self):
        m=self.m
        def probe(*args,**kwargs):
            if args[0]=='curl':
                raise AssertionError('unexpected external request')
            return {'systemd-detect-virt':'lxc','ufw':'Status: active','iptables':'-P INPUT DROP'}.get(args[0],'')
        m.probe=Mock(side_effect=probe)
        with patch.object(m.platform,'freedesktop_os_release',return_value={'PRETTY_NAME':'Fixture OS'}):
            m.environment()
        self.assertIn('LXC/LXD',self.output.getvalue())
        self.assertIn('UFW: 活动',self.output.getvalue())
        m.set_net.assert_not_called()

    def test_net_test_speed_requires_explicit_request(self):
        m=self.m
        m.route_report=Mock()
        m.probe=Mock(side_effect=['204 0.010\n204 0.049','500 0.500','204 0.002','','2000000 1250000'])
        m.net_test()
        self.assertEqual(m.probe.call_count,2)
        m.net_test(True)
        self.assertIn('10 ms / 49 ms',self.output.getvalue())
        self.assertIn('10.00 Mbps',self.output.getvalue())


if __name__=='__main__':
    unittest.main()
