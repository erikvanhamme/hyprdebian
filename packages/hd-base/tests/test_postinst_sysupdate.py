# Tests for the postinst of hd-base, which masks the timers of systemd-sysupdate on the first
# installation and on an upgrade from a version before SYSUPDATE_MASKED_SINCE only, and on that
# upgrade, when systemd runs, stops them first and clears the failed state afterwards. No
# command runs: subprocess.run is replaced with one that records the commands.

import contextlib
import importlib.machinery
import importlib.util
import io
import os
import sys
import unittest

from unittest import mock

sys.dont_write_bytecode = True

HERE = os.path.dirname(__file__)


def load(name, path):
    # The postinst has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


postinst = load('hd_base_postinst_sysupdate', os.path.join(HERE, '..', 'deb', 'postinst'))

TIMERS = ['systemd-sysupdate-reboot.timer', 'systemd-sysupdate-update.timer']


class Result:
    def __init__(self, returncode=0):
        self.returncode = returncode


def older(version, than):
    return tuple(map(int, version.split('.'))) < tuple(map(int, than.split('.')))


class Fake:
    """Records the commands, answers dpkg --compare-versions, systemctl is-active and is-failed."""

    def __init__(self, active=(), failed=(), stop_code=0):
        self.commands = []
        self.active = active
        self.failed = failed
        self.stop_code = stop_code

    def run(self, command, **kwargs):
        self.commands.append(command)
        if command[:2] == ['dpkg', '--compare-versions']:
            return Result(0 if older(command[2], command[4]) else 1)
        if command[:3] == ['systemctl', '--quiet', 'is-active']:
            return Result(0 if command[3] in self.active else 3)
        if command[:3] == ['systemctl', '--quiet', 'is-failed']:
            return Result(0 if command[3] in self.failed else 1)
        if command[:2] == ['systemctl', 'stop']:
            return Result(self.stop_code)
        return Result()


SERVICE = 'systemd-sysupdate-reboot.service'
MASKS = [['deb-systemd-helper', 'mask', t] for t in TIMERS]


class TestMaskSysupdate(unittest.TestCase):
    """mask_sysupdate masks the timers, and with systemd running stops the active ones first and
    clears the failed state of the timers and of the reboot service afterwards."""

    def mask(self, fake, systemd=True, dpkg_root=''):
        environ = dict(os.environ)
        environ.pop('DPKG_ROOT', None)
        if dpkg_root:
            environ['DPKG_ROOT'] = dpkg_root
        real_isdir = os.path.isdir

        def isdir(path):
            if path == '/run/systemd/system':
                return systemd
            return real_isdir(path)

        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(postinst.subprocess, 'run', fake.run))
            stack.enter_context(mock.patch.dict(os.environ, environ, clear=True))
            stack.enter_context(mock.patch.object(postinst.os.path, 'isdir', isdir))
            out = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            postinst.mask_sysupdate()
        return out.getvalue()

    def test_the_two_timers(self):
        self.assertEqual(postinst.SYSUPDATE_MASKED, TIMERS)

    def test_stops_masks_and_clears(self):
        fake = Fake(active=TIMERS, failed=[SERVICE])
        out = self.mask(fake)
        self.assertEqual(fake.commands, [
            ['systemctl', '--quiet', 'is-active', TIMERS[0]],
            ['systemctl', 'stop', TIMERS[0]],
            ['systemctl', '--quiet', 'is-active', TIMERS[1]],
            ['systemctl', 'stop', TIMERS[1]],
            *MASKS,
            ['systemctl', '--system', 'daemon-reload'],
            ['systemctl', '--quiet', 'is-failed', TIMERS[0]],
            ['systemctl', '--quiet', 'is-failed', TIMERS[1]],
            ['systemctl', '--quiet', 'is-failed', SERVICE],
            ['systemctl', 'reset-failed', SERVICE],
        ])
        self.assertIn(f'Cleared the failed state of {SERVICE}.', out)

    def test_inactive_timers_are_not_stopped(self):
        fake = Fake()
        out = self.mask(fake)
        self.assertFalse([c for c in fake.commands if c[:2] == ['systemctl', 'stop']])
        self.assertFalse([c for c in fake.commands if c[:2] == ['systemctl', 'reset-failed']])
        self.assertNotIn('Cleared', out)

    def test_a_failed_timer_is_cleared(self):
        fake = Fake(failed=[TIMERS[0]])
        self.mask(fake)
        self.assertIn(['systemctl', 'reset-failed', TIMERS[0]], fake.commands)

    def test_a_failed_stop_does_not_fail(self):
        fake = Fake(active=[TIMERS[0]], failed=[SERVICE], stop_code=5)
        out = self.mask(fake)
        self.assertIn(f'Cannot stop {TIMERS[0]}.', out)
        self.assertIn(['systemctl', 'reset-failed', SERVICE], fake.commands)

    def test_without_systemd_only_masks(self):
        fake = Fake(active=TIMERS)
        self.mask(fake, systemd=False)
        self.assertEqual(fake.commands, MASKS)

    def test_with_dpkg_root_only_masks(self):
        fake = Fake(active=TIMERS)
        self.mask(fake, dpkg_root='/target')
        self.assertEqual(fake.commands, MASKS)


class TestMaskSysupdateOnce(unittest.TestCase):
    """main masks the timers on the first installation and on an upgrade from a version before
    SYSUPDATE_MASKED_SINCE only, so a timer that the admin unmasked stays unmasked."""

    def configure(self, previous):
        steps = ['mask_units', 'empty_motd', 'unmask_units', 'rename_sources', 'remove_excluded',
                 'fix_modes', 'link_resolv_conf', 'divert', 'enable_units', 'fill_domain',
                 'https_sources', 'mask_sysupdate', 'remove_old_keys_dir']
        fake = Fake()
        with contextlib.ExitStack() as stack:
            mocks = {step: stack.enter_context(mock.patch.object(postinst, step))
                     for step in steps}
            stack.enter_context(mock.patch.object(postinst.subprocess, 'run', fake.run))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            argv = ['postinst', 'configure'] + ([previous] if previous else [])
            stack.enter_context(mock.patch.object(sys, 'argv', argv))
            postinst.main()
        return mocks['mask_sysupdate'].called

    def test_first_installation(self):
        self.assertTrue(self.configure(''))

    def test_upgrade_from_before(self):
        self.assertTrue(self.configure('2.34'))

    def test_upgrade_from_since(self):
        self.assertFalse(self.configure(postinst.SYSUPDATE_MASKED_SINCE))

    def test_upgrade_from_later(self):
        self.assertFalse(self.configure('2.40'))


if __name__ == '__main__':
    unittest.main()
