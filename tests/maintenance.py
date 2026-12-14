"""Offline tests for the exact updater shipped in the single-file manager."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
MANAGER = ROOT / 'hy2-manager'
SOURCE = MANAGER.read_text('utf-8')
EMBEDDED = SOURCE.split("<<'HY2_UPDATE_PY'\n", 1)[1].split('\nHY2_UPDATE_PY\n', 1)[0]
UNIT = 'hy2m-direct.service'
LIVE = {UNIT: (443, 8443)}
OLD, NEW = b'v2.12.2', b'v2.14.0'


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Maintenance(unittest.TestCase):
    def setUp(self):
        self.m = m = ModuleType('maintenance_test')
        exec(compile(EMBEDDED, 'hy2-manager/maintenance', 'exec'), vars(m))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.core = self.path / 'hysteria'
        self.manager = self.path / 'hy2-manager'
        self.core.write_bytes(OLD)
        self.manager.write_bytes(b'readonly APP_VERSION="0.2.1"\n')
        m.TARGET = {'core': self.core, 'manager': self.manager}
        m.CONFIG, m.NODES, m.EXPORT = [self.path/n for n in ('config','nodes','export')]
        for directory in (m.CONFIG, m.NODES, m.EXPORT):
            directory.mkdir()
        (m.CONFIG / 'direct.yaml').write_bytes(b'listen: :443,8443\n')
        self.uri = m.EXPORT/'hy2-direct.txt'
        self.env = m.NODES/'direct.env'
        token=b'a'*48
        cfg=m.CONFIG/'direct.yaml'
        cfg.write_bytes(cfg.read_bytes()+b'auth:\n  type: password\n  password: "'+token+b'"\n')
        self.env.write_bytes(b'ID=direct\nNETWORK_MODE=normal\nPUBLIC_PORT=443\nLISTEN_PORT=443\nSERVICE=hy2m-direct.service\n'
                             b'CONFIG='+os.fsencode(cfg)+b'\nURI_FILE='+os.fsencode(self.uri)+b'\n')
        self.uri.write_bytes(b'hysteria2://'+token+b'@example.invalid:443/?sni=example.invalid&insecure=0#demo\n')
        self.out = io.StringIO()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(contextlib.redirect_stdout(self.out))
        stack.enter_context(contextlib.redirect_stderr(self.out))
        self.original_healthy = m.healthy
        self.original_units = m.units
        self.original_source = m.source
        self.original_version = m.version
        self.original_trusted = m.trusted
        m.trusted = Mock(side_effect=lambda f, *args, **kwargs: m.need(f.exists() and not f.is_symlink(), 'bad path'))
        m.units = Mock(return_value=LIVE)
        m.healthy = Mock(return_value=True)
        self.original_restart = m.restart
        m.restart = Mock()
        m.reset_limits = Mock()
        m.source = Mock(return_value=('https://example.invalid/asset', sha(NEW)))
        m.release = Mock(return_value=('v2.14.0', {}))
        m.fetch = Mock(side_effect=lambda url, path: path.write_bytes(NEW))
        m.version = lambda kind, f: f.read_text('ascii') if kind == 'core' else self.original_version(kind, f)
        m.command = Mock(side_effect=AssertionError('offline test tried to run a real command'))

    def test_installer_matches_distribution(self):
        installer = (ROOT/'install.sh').read_text('utf-8')
        self.assertIn('readonly MANAGER_SHA256="'+sha(MANAGER.read_bytes())+'"', installer)
        self.assertEqual(self.m.version('manager', MANAGER), 'v0.5.2')
        self.assertIn('readonly VERSION="v0.5.2"', installer)
        self.assertNotIn('\r', MANAGER.read_bytes().decode())

    def test_stable_numeric_and_components(self):
        records = [{'tag_name':'v0.3.1'}, {'tag_name':'v0.12.0'}, {'tag_name':'v0.4.0-beta'},
                   {'tag_name':'cert-guard-v0.9.0'}, {'tag_name':'v0.99.0','draft':True},
                   {'tag_name':'v1.0.0','prerelease':True}, {'tag_name':'app/v2.15.0'}]
        self.assertEqual(self.m.stable(records, '')['tag_name'], 'v0.12.0')
        self.assertEqual(self.m.stable(records, 'app/')['tag_name'], 'app/v2.15.0')
        with self.assertRaises(self.m.Problem):
            self.m.numbers('v2.14.0/../untrusted')

    def test_release_sources_and_digests(self):
        m = self.m
        with patch.object(m.platform, 'machine', return_value='aarch64'):
            data = {'assets':[{'name':'hysteria-linux-arm64','digest':'sha256:'+sha(NEW)}]}
            url, expected = self.original_source('core','v2.14.0',data)
            self.assertTrue(url.endswith('/app/v2.14.0/hysteria-linux-arm64'))
            self.assertEqual(expected, sha(NEW))
            data['assets'][0]['digest'] = ''
            with self.assertRaises(m.Problem):
                self.original_source('core','v2.14.0',data)
        m.fetch = Mock(return_value=(ROOT/'install.sh').read_text('utf-8'))
        url, expected = self.original_source('manager','v0.5.2',{})
        self.assertTrue(url.endswith('/v0.5.2/hy2-manager'))
        self.assertEqual(expected,sha(MANAGER.read_bytes()))
        with self.assertRaises(m.Problem):
            self.original_source('manager','v0.3.1',{})

    def test_current_and_older_never_replace_or_restart(self):
        for latest in ('v2.12.2', 'v2.9.0'):
            self.m.release.return_value = (latest,{})
            self.m.switch('core','upgrade',True)
        self.m.fetch.assert_not_called()
        self.m.restart.assert_not_called()
        self.assertEqual(self.core.read_bytes(), OLD)

    def test_cancel_and_failure_before_switch(self):
        m = self.m
        with patch('builtins.open',side_effect=OSError('not interactive')):
            with self.assertRaises(m.Problem):
                m.switch('core','upgrade',False)
        m.fetch.assert_not_called()
        m.fetch.side_effect = m.Problem('network failed')
        with self.assertRaises(m.Problem):
            m.switch('core','upgrade',True)
        self.assertEqual(self.core.read_bytes(),OLD)
        m.restart.assert_not_called()

    def test_invalid_checksum_or_version(self):
        m = self.m
        for payload, expected in [(b'bad',sha(NEW)),(b'v2.1.0',sha(b'v2.1.0'))]:
            m.source.return_value=('url',expected)
            m.fetch.side_effect=lambda url, path: path.write_bytes(payload)
            with self.assertRaises(m.Problem):
                m.switch('core','upgrade',True)
            self.assertEqual(self.core.read_bytes(), OLD)
        m.restart.assert_not_called()

    def test_multi_node_upgrade_and_manual_rollback(self):
        m = self.m
        m.units.return_value = {**LIVE,'hy2m-isp2.service':(5443,)}
        files=[self.uri,self.env,m.CONFIG/'direct.yaml']
        original=[f.read_bytes() for f in files]
        m.switch('core','upgrade',True)
        self.assertEqual(self.core.read_bytes(),NEW)
        m.restart.assert_called_once_with(m.units.return_value)
        m.switch('core','rollback',True)
        self.assertEqual(self.core.read_bytes(),OLD)
        self.assertEqual(m.restart.call_count,2)
        self.assertEqual(original,[f.read_bytes() for f in files])
        self.assertEqual(m.fetch.call_count,1)

    def test_changed_units_abort_while_downloading(self):
        self.m.units.side_effect=[LIVE, {**LIVE,'hy2m-isp1.service':(5000,)}]
        with self.assertRaises(self.m.Problem):
            self.m.switch('core','upgrade',True)
        self.m.restart.assert_not_called()
        self.assertEqual(self.core.read_bytes(),OLD)

    def test_broken_health_or_interrupt_rolls_back(self):
        for failure in (self.m.Problem('health'),KeyboardInterrupt()):
            self.m.restart.reset_mock()
            self.m.restart.side_effect=[failure,None]
            with self.assertRaisesRegex(self.m.Problem,'已恢复原程序'):
                self.m.switch('core','upgrade',True)
            self.assertEqual(self.core.read_bytes(),OLD)
            self.assertEqual(self.m.restart.call_count,2)
            self.m.reset_limits.assert_called_with(LIVE)

    def test_stability_requires_three_successive_checks(self):
        m = self.m
        m.command = Mock()
        m.healthy.side_effect = [True, False, True, True, True]
        with patch.object(m.time, 'sleep'):
            self.original_restart(LIVE)
        self.assertEqual(m.healthy.call_count, 5)
        m.command.assert_called_once_with('systemctl', 'restart', UNIT, timeout=90)

    def test_health_only_reads_metadata(self):
        m = self.m
        m.command = Mock(return_value='')
        with patch.object(Path, 'stat', return_value=Mock(st_mode=0o640)):
            m.health_report()
        m.restart.assert_not_called()
        m.fetch.assert_not_called()
        self.assertEqual([c.args[0] for c in m.command.call_args_list], ['openssl','systemctl'])
        self.assertNotIn('privkey.pem', repr(m.command.call_args_list))

    def test_incomplete_recovery_and_corrupt_backup(self):
        m=self.m
        m.restart.side_effect=[m.Problem('failed'),m.Problem('still unhealthy')]
        with self.assertRaisesRegex(m.Problem,'复检'):
            m.switch('core','upgrade',True)
        marker=self.path/'.hysteria-backups'/'pending'
        self.assertTrue(marker.exists())
        m.restart.side_effect=None
        m.units.side_effect=m.Problem('unit failed')
        with self.assertRaisesRegex(m.Problem,'中断'):
            m.switch('core','upgrade',True)
        m.switch('core','rollback',True)
        self.assertFalse(marker.exists())
        m.restart.assert_called_with(LIVE)
        self.assertEqual(self.core.read_bytes(),OLD)
        (marker.parent/sha(OLD)).write_bytes(b'damaged')
        marker.write_text(json.dumps({'sha':sha(OLD),'services':[UNIT]}))
        with self.assertRaisesRegex(m.Problem,'回滚文件'):
            m.switch('core','rollback',True)

    def test_bootstrap_and_manager_rollback_never_touch_core(self):
        m=self.m
        m.command=Mock(return_value='')
        old_manager=self.manager.read_bytes()
        m.switch('manager','install-self',True,MANAGER)
        self.assertEqual(self.manager.read_bytes(),MANAGER.read_bytes())
        m.switch('manager','rollback',True)
        self.assertEqual(self.manager.read_bytes(),old_manager)
        self.assertEqual(self.core.read_bytes(),OLD)
        m.fetch.assert_not_called()
        m.restart.assert_not_called()

    def test_manager_remote_upgrade_and_syntax_failure(self):
        m=self.m
        data=MANAGER.read_bytes()
        m.release.return_value=('v0.5.2',{})
        m.source.return_value=('url',sha(data))
        m.fetch.side_effect=lambda url, path:path.write_bytes(data)
        m.command=Mock(side_effect=m.Problem('bash -n'))
        with self.assertRaises(m.Problem):
            m.switch('manager','upgrade',True)
        self.assertEqual(m.version('manager',self.manager),'v0.2.1')
        m.command=Mock(return_value='')
        m.switch('manager','upgrade',True)
        self.assertEqual(self.manager.read_bytes(),data)
        m.restart.assert_not_called()

    def test_excludes_stopped_services_and_rejects_partial_failure(self):
        self.m.command=Mock(return_value=UNIT+' loaded active running a\nhy2m-isp3.service loaded inactive dead b')
        self.assertEqual(self.original_units(),LIVE)
        self.m.command.return_value=UNIT+' loaded failed failed a'
        with self.assertRaises(self.m.Problem):
            self.original_units()

    def test_active_pid_and_prerouting_required(self):
        m=self.m
        sock='UNCONN 0 0 *:443 *:* users:(("hysteria",pid=123,fd=4))'
        state='ActiveState=active\nSubState=running\nMainPID=123'
        rule='type nat hook prerouting priority dstnat; policy accept;\n udp dport 8443 redirect to :443\n}'
        with patch.object(os.path,'samefile',return_value=True):
            for s,r,result in [(sock,rule,True),(sock,rule.replace('prerouting','output'),False),
                               (sock,rule.replace(':443',':444'),False),(sock.replace('123','456'),rule,False)]:
                m.command=Mock(side_effect=[s,state,r])
                self.assertEqual(self.original_healthy(LIVE),result)
        with patch.object(os.path,'samefile',return_value=False):
            m.command=Mock(side_effect=[sock,state])
            self.assertFalse(self.original_healthy(LIVE))

    def test_port_sync_no_secrets_no_service_change(self):
        original=self.uri.read_bytes()
        self.m.sync_port('direct',8443,True)
        self.m.sync_port('direct',8443,True)
        self.assertEqual(self.uri.read_bytes(),original.replace(b':443/',b':8443/'))
        self.assertIn(b'LISTEN_PORT=443',self.env.read_bytes())
        self.assertIn(b'PUBLIC_PORT=8443',self.env.read_bytes())
        self.assertNotIn('a'*48,self.out.getvalue())
        self.m.node_change('restore','direct',None,True)
        self.assertEqual(self.uri.read_bytes(),original)
        self.assertIn(b'PUBLIC_PORT=443',self.env.read_bytes())
        self.m.restart.assert_not_called()

    def test_port_sync_write_failure_restores_export(self):
        m=self.m
        before=self.uri.read_bytes()
        real=m.write_node_file
        def fail_on_export(path, data):
            if path==self.uri:
                raise OSError('simulated disk error')
            real(path,data)
        m.write_node_file=fail_on_export
        with self.assertRaisesRegex(m.Problem,'已恢复原节点'):
            m.sync_port('direct',8443,True)
        self.assertEqual(before,self.uri.read_bytes())
        self.assertIn(b'PUBLIC_PORT=443',self.env.read_bytes())

    def test_port_sync_refuses_conflicts_nat_and_unknown_port(self):
        m=self.m
        original=self.uri.read_bytes()
        for nid,port in [('direct',0),('direct',1234),('../direct',8443)]:
            with self.assertRaises(m.Problem):
                m.sync_port(nid,port,True)
        other=m.NODES/'isp2.env'
        other.write_bytes(b'PUBLIC_PORT=8443\n')
        with self.assertRaisesRegex(m.Problem,'其他节点'):
            m.sync_port('direct',8443,True)
        other.unlink()
        self.env.write_bytes(self.env.read_bytes().replace(b'normal',b'nat'))
        with self.assertRaisesRegex(m.Problem,'NAT'):
            m.sync_port('direct',8443,True)
        self.assertEqual(original,self.uri.read_bytes())


if __name__ == '__main__':
    unittest.main()
