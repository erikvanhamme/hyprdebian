# Tests for the estate domain in the settings of hd-network: the check of hd_network.py, which
# refuses an invalid or upper-case domain, that the commands keep the domain when they rewrite the
# key, hd-network-domain itself, and the postinst of hd-base, which fills the domain once from
# hostname -d on an upgrade. hd-config-update, hd-config-remove, hostname and hd-network-domain do
# not run: the commands are recorded and answered.

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest

from unittest import mock

sys.dont_write_bytecode = True

HERE = os.path.dirname(__file__)
LIB = os.path.join(HERE, '..', 'lib')

# The commands import hd_network from /usr/lib/hd-network, which may hold an installed copy, so the
# one of the checkout is imported first and the commands find it in sys.modules.
sys.path.insert(0, LIB)
import hd_network as hn  # noqa: E402
sys.path.remove(LIB)


def load(name, path):
    # The commands and the postinst have no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


iface = load('hd_network_iface', os.path.join(HERE, '..', 'hd-network-iface'))
bridge = load('hd_network_bridge', os.path.join(HERE, '..', 'hd-network-bridge'))
domain = load('hd_network_domain', os.path.join(HERE, '..', 'hd-network-domain'))
postinst = load('hd_base_postinst', os.path.join(HERE, '..', 'deb', 'postinst'))


class Result:
    def __init__(self, returncode=0, stdout=''):
        self.returncode = returncode
        self.stdout = stdout


class TestValidDomain(unittest.TestCase):
    def test_accepts(self):
        for name in ['rsq-online.ddns.net', 'hdtest.internal', 'example.org', 'lan',
                     'a.b-c.d0', '0.example', 'x' * 63 + '.org',
                     '.'.join(['a' * 61] * 4)]:
            with self.subTest(name=name):
                self.assertTrue(hn.valid_domain(name))

    def test_refuses(self):
        for name in ['', 'Example.org', 'EXAMPLE.ORG', 'example.org.', '.example.org',
                     'example..org', '-example.org', 'example-.org', 'exa_mple.org',
                     'example.org\n', ' example.org', 'exa mple.org', 'x' * 64 + '.org',
                     '.'.join(['a' * 63] * 4) + '.ab', 'ëxample.org', None, 42, ['example.org']]:
            with self.subTest(name=name):
                self.assertFalse(hn.valid_domain(name))


class TestCheckSettings(unittest.TestCase):
    def check(self, settings):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            try:
                return hn.check_settings(settings), ''
            except SystemExit as e:
                self.assertEqual(e.code, 1)
                return None, stderr.getvalue()

    def test_domain(self):
        checked, _ = self.check({'domain': 'example.org'})
        self.assertEqual(checked['domain'], 'example.org')

    def test_no_domain(self):
        checked, _ = self.check({'interfaces': {'en*': {}}})
        self.assertIsNone(checked['domain'])

    def test_upper_case_refused(self):
        checked, error = self.check({'domain': 'Example.org'})
        self.assertIsNone(checked)
        self.assertIn('hd-network.domain', error)

    def test_invalid_refused(self):
        for value in ['example.org.', '', 'exa_mple.org', 1, None, ['example.org']]:
            with self.subTest(value=value):
                checked, error = self.check({'domain': value})
                # null is refused too: the field is missing or holds a domain.
                self.assertIsNone(checked)
                self.assertIn('hd-network.domain', error)


class TestCommands(unittest.TestCase):
    """The commands read the settings, change them and write all of them back."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.config = os.path.join(self.dir.name, 'config.json')
        self.commands = []
        for target, name, value in [(hn, 'CONFIG_FILE', self.config),
                                    (hn.os, 'geteuid', lambda: 0),
                                    (hn.subprocess, 'run', self.fake_run)]:
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run(self, command, check=False):
        self.commands.append(command)
        return Result()

    def given(self, settings):
        with open(self.config, 'w', encoding='utf-8') as f:
            json.dump({'hd-network': settings}, f)

    def run_command(self, module, *argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        code = 0
        with mock.patch.object(sys, 'argv', [module.__name__, *argv]), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                module.main()
            except SystemExit as e:
                code = e.code
        return code, stdout.getvalue(), stderr.getvalue()

    def written(self):
        """The settings that the last command wrote with hd-config-update, or None after
        hd-config-remove."""
        command = self.commands[-1]
        if command[0] == hn.CONFIG_REMOVE:
            self.assertEqual(command[1:], ['hd-network'])
            return None
        self.assertEqual(command[:2], [hn.CONFIG_UPDATE, 'hd-network'])
        return json.loads(command[2])

    def test_iface_set_keeps_domain(self):
        self.given({'domain': 'example.org'})
        code, _, _ = self.run_command(iface, 'set', 'enp1s0')
        self.assertEqual(code, 0)
        self.assertEqual(self.written(), {'domain': 'example.org', 'interfaces': {'enp1s0': {}}})

    def test_iface_remove_keeps_domain(self):
        self.given({'domain': 'example.org', 'interfaces': {'enp1s0': {}}})
        code, _, _ = self.run_command(iface, 'remove', 'enp1s0')
        self.assertEqual(code, 0)
        # The interfaces are empty and dropped; the domain is left, so the key stays.
        self.assertEqual(self.written(), {'domain': 'example.org'})

    def test_bridge_remove_keeps_domain(self):
        self.given({'domain': 'example.org', 'bridges': {'br0': {'mac': '52:54:00:12:34:56'}}})
        code, _, _ = self.run_command(bridge, 'remove', 'br0')
        self.assertEqual(code, 0)
        self.assertEqual(self.written(), {'domain': 'example.org'})

    def test_iface_refuses_invalid_domain(self):
        self.given({'domain': 'Example.org'})
        code, _, error = self.run_command(iface, 'set', 'enp1s0')
        self.assertEqual(code, 1)
        self.assertIn('hd-network.domain', error)
        self.assertEqual(self.commands, [])

    def test_set(self):
        self.given({'interfaces': {'enp1s0': {}}})
        code, out, _ = self.run_command(domain, 'set', 'example.org')
        self.assertEqual(code, 0)
        self.assertIn('example.org', out)
        self.assertEqual(self.written(), {'interfaces': {'enp1s0': {}}, 'domain': 'example.org'})

    def test_set_without_config(self):
        code, _, _ = self.run_command(domain, 'set', 'example.org')
        self.assertEqual(code, 0)
        self.assertEqual(self.written(), {'domain': 'example.org'})

    def test_set_replaces(self):
        self.given({'domain': 'old.example'})
        code, _, _ = self.run_command(domain, 'set', 'example.org')
        self.assertEqual(code, 0)
        self.assertEqual(self.written(), {'domain': 'example.org'})

    def test_set_unchanged(self):
        self.given({'domain': 'example.org'})
        code, out, _ = self.run_command(domain, 'set', 'example.org')
        self.assertEqual(code, 0)
        self.assertIn('already', out)
        self.assertEqual(self.commands, [])

    def test_set_refuses_upper_case(self):
        self.given({'interfaces': {'enp1s0': {}}})
        code, _, error = self.run_command(domain, 'set', 'Example.org')
        self.assertEqual(code, 1)
        self.assertIn('lower case', error)
        self.assertEqual(self.commands, [])

    def test_set_refuses_invalid(self):
        for name in ['example.org.', 'exa_mple.org', '-example.org', '']:
            with self.subTest(name=name):
                code, _, _ = self.run_command(domain, 'set', '--', name)
                self.assertEqual(code, 1)
                self.assertEqual(self.commands, [])

    def test_set_needs_root(self):
        with mock.patch.object(hn.os, 'geteuid', lambda: 1000):
            code, _, error = self.run_command(domain, 'set', 'example.org')
        self.assertEqual(code, 1)
        self.assertIn('root', error)
        self.assertEqual(self.commands, [])

    def test_show(self):
        self.given({'domain': 'example.org'})
        code, out, _ = self.run_command(domain, 'show')
        self.assertEqual(code, 0)
        self.assertEqual(out, 'example.org\n')

    def test_show_without_domain(self):
        self.given({'interfaces': {'enp1s0': {}}})
        code, out, error = self.run_command(domain, 'show')
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('not set', error)

    def test_clear_keeps_the_rest(self):
        self.given({'domain': 'example.org', 'interfaces': {'enp1s0': {}}})
        code, _, _ = self.run_command(domain, 'clear')
        self.assertEqual(code, 0)
        self.assertEqual(self.written(), {'interfaces': {'enp1s0': {}}})

    def test_clear_removes_empty_key(self):
        self.given({'domain': 'example.org'})
        code, _, _ = self.run_command(domain, 'clear')
        self.assertEqual(code, 0)
        self.assertIsNone(self.written())

    def test_clear_without_domain(self):
        self.given({'interfaces': {'enp1s0': {}}})
        code, out, _ = self.run_command(domain, 'clear')
        self.assertEqual(code, 0)
        self.assertIn('No domain', out)
        self.assertEqual(self.commands, [])


class TestPostinstDomain(unittest.TestCase):
    """The postinst fills the domain from hostname -d, once, on an upgrade."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.config = os.path.join(self.dir.name, 'config.json')
        self.commands = []
        # What the fakes of hostname -d and hd-network-domain answer.
        self.hostname = Result(0, 'example.org\n')
        self.set_code = 0
        for name, value in [('CONFIG_FILE', self.config)]:
            patcher = mock.patch.object(postinst, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(postinst.subprocess, 'run', self.fake_run)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_run(self, command, **kwargs):
        self.commands.append(command)
        if command == ['hostname', '-d']:
            return self.hostname
        if command[0] == postinst.NETWORK_DOMAIN:
            return Result(self.set_code)
        raise AssertionError(f'unexpected command {command}')

    def given(self, config):
        with open(self.config, 'w', encoding='utf-8') as f:
            f.write(config if isinstance(config, str) else json.dumps(config))

    def fill(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            postinst.fill_domain()
        return out.getvalue()

    def test_fills_from_hostname(self):
        self.given({'hd-network': {'interfaces': {'enp1s0': {}}}})
        self.fill()
        self.assertEqual(self.commands, [['hostname', '-d'],
                                         [postinst.NETWORK_DOMAIN, 'set', 'example.org']])

    def test_fills_without_config(self):
        self.fill()
        self.assertEqual(self.commands[-1], [postinst.NETWORK_DOMAIN, 'set', 'example.org'])

    def test_lower_case(self):
        self.hostname = Result(0, 'Example.ORG\n')
        self.fill()
        self.assertEqual(self.commands[-1], [postinst.NETWORK_DOMAIN, 'set', 'example.org'])

    def test_keeps_domain_set_by_hand(self):
        self.given({'hd-network': {'domain': 'by-hand.example'}})
        self.fill()
        self.assertEqual(self.commands, [])

    def test_no_domain_from_hostname(self):
        for result in [Result(0, '\n'), Result(0, ''), Result(1, '')]:
            with self.subTest(code=result.returncode, stdout=result.stdout):
                self.commands = []
                self.hostname = result
                self.fill()
                self.assertEqual(self.commands, [['hostname', '-d']])

    def test_refused_domain_goes_on(self):
        self.set_code = 1
        out = self.fill()
        self.assertIn('not set', out)

    def test_unreadable_config_left_alone(self):
        for config in ['{', '[]', '{"hd-network": []}']:
            with self.subTest(config=config):
                self.commands = []
                self.given(config)
                self.fill()
                self.assertEqual(self.commands, [])


class TestPostinstDomainOnce(unittest.TestCase):
    """main fills the domain on an upgrade from a version before DOMAIN_SINCE only."""

    def configure(self, previous):
        steps = ['mask_units', 'empty_motd', 'unmask_units', 'rename_sources', 'remove_excluded',
                 'fix_modes', 'link_resolv_conf', 'divert', 'enable_units', 'fill_domain',
                 'https_sources', 'remove_old_keys_dir']
        mocks = {}
        with contextlib.ExitStack() as stack:
            for step in steps:
                mocks[step] = stack.enter_context(mock.patch.object(postinst, step))
            stack.enter_context(mock.patch.object(postinst.subprocess, 'run',
                                                  self.fake_run))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            argv = ['postinst', 'configure'] + ([previous] if previous else [])
            stack.enter_context(mock.patch.object(sys, 'argv', argv))
            postinst.main()
        return mocks['fill_domain'].called

    def fake_run(self, command, **kwargs):
        if command[:2] == ['dpkg', '--compare-versions']:
            older = tuple(map(int, command[2].split('.'))) < tuple(map(int, command[4].split('.')))
            return Result(0 if older else 1)
        return Result()

    def test_upgrade_from_before(self):
        self.assertTrue(self.configure('1.144'))

    def test_upgrade_from_since(self):
        self.assertFalse(self.configure(postinst.DOMAIN_SINCE))

    def test_second_run(self):
        self.assertFalse(self.configure('1.146'))

    def test_first_installation(self):
        self.assertFalse(self.configure(''))


if __name__ == '__main__':
    unittest.main()
