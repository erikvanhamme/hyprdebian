# Tests of hd-vmctl, run as a program with a fake virsh first on the PATH.

import json
import os
import subprocess
import sys
import tempfile
import unittest

PACKAGE = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
HD_VMCTL = os.path.join(PACKAGE, 'hd-vmctl')
FAKE_VIRSH = os.path.join(PACKAGE, 'tests', 'fake-virsh')


class VmctlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        bin_dir = os.path.join(self.tmp.name, 'bin')
        os.mkdir(bin_dir)
        os.symlink(FAKE_VIRSH, os.path.join(bin_dir, 'virsh'))
        self.state_file = os.path.join(self.tmp.name, 'state.json')
        self.env = dict(os.environ, PATH=bin_dir + os.pathsep + os.environ['PATH'],
                        FAKE_VIRSH_STATE=self.state_file)

    def given(self, vms, stuck=(), refuse=()):
        with open(self.state_file, 'w', encoding='utf-8') as f:
            json.dump({'vms': vms, 'stuck': list(stuck), 'refuse': list(refuse), 'calls': []}, f)

    def state(self):
        with open(self.state_file, encoding='utf-8') as f:
            return json.load(f)

    def run_vmctl(self, *args):
        return subprocess.run([sys.executable, HD_VMCTL, *args], env=self.env,
                              capture_output=True, text=True, timeout=30)

    def commands(self):
        # The calls after "-c qemu:///system", which every call must have.
        calls = self.state()['calls']
        for call in calls:
            self.assertEqual(call[:2], ['-c', 'qemu:///system'])
        return [call[2:] for call in calls]


class StartTest(VmctlTest):
    def test_starts_every_vm_that_is_shut_off(self):
        self.given({'a': 'shut off', 'b': 'running', 'c': 'shut off'})
        result = self.run_vmctl('--start')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.state()['vms'], {'a': 'running', 'b': 'running', 'c': 'running'})
        self.assertNotIn(['start', 'b'], self.commands())
        self.assertEqual(result.stdout, 'a started.\nc started.\n')

    def test_nothing_to_start(self):
        self.given({'a': 'running'})
        result = self.run_vmctl('--start')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'No virtual machine to start.\n')

    def test_a_failed_start_does_not_stop_the_others_and_fails(self):
        self.given({'a': 'shut off', 'b': 'shut off'}, refuse=['a'])
        result = self.run_vmctl('--start')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state()['vms'], {'a': 'shut off', 'b': 'running'})
        self.assertIn("a did not start: error: Failed to start domain 'a'", result.stderr)
        self.assertEqual(result.stdout, 'b started.\n')

    def test_timeout_does_not_go_with_start(self):
        self.given({'a': 'shut off'})
        result = self.run_vmctl('--start', '--timeout', '300')
        self.assertEqual(result.returncode, 2)
        self.assertIn('--timeout only goes with --stop', result.stderr)
        self.assertEqual(self.state()['calls'], [])


class StopTest(VmctlTest):
    def test_shuts_every_running_vm_down_before_waiting(self):
        self.given({'a': 'running', 'b': 'shut off', 'c': 'running'})
        result = self.run_vmctl('--stop')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.state()['vms'], {'a': 'shut off', 'b': 'shut off', 'c': 'shut off'})
        # Both shutdowns go out right after the first list, before any wait.
        self.assertEqual(self.commands()[:3],
                         [['list', '--name'], ['shutdown', 'a'], ['shutdown', 'c']])
        self.assertNotIn(['shutdown', 'b'], self.commands())
        self.assertEqual(result.stdout, 'a is shutting down.\nc is shutting down.\n'
                                        'a is shut down.\nc is shut down.\n')

    def test_nothing_running(self):
        self.given({'a': 'shut off'})
        result = self.run_vmctl('--stop')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'No virtual machine is running.\n')

    def test_a_vm_still_running_at_the_timeout_fails(self):
        self.given({'a': 'running', 'b': 'running'}, stuck=['a'])
        result = self.run_vmctl('--stop', '--timeout', '0')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state()['vms'], {'a': 'running', 'b': 'shut off'})
        self.assertIn('b is shut down.', result.stdout)
        self.assertIn('a is still running after 0 seconds.', result.stderr)

    def test_waits_up_to_the_timeout(self):
        self.given({'a': 'running'}, stuck=['a'])
        result = self.run_vmctl('--stop', '--timeout', '2')
        self.assertEqual(result.returncode, 1)
        # One look right away, and then about one a second until the timeout.
        looks = self.commands().count(['list', '--name'])
        self.assertGreaterEqual(looks, 3)
        self.assertLessEqual(looks, 5)

    def test_a_refused_shutdown_does_not_stop_the_others_and_fails(self):
        self.given({'a': 'running', 'b': 'running'}, refuse=['a'])
        result = self.run_vmctl('--stop')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state()['vms'], {'a': 'running', 'b': 'shut off'})
        self.assertIn("a did not take the shutdown: error: Failed to shutdown domain 'a'",
                      result.stderr)
        self.assertIn('b is shut down.', result.stdout)

    def test_negative_timeout_is_refused(self):
        self.given({'a': 'running'})
        result = self.run_vmctl('--stop', '--timeout', '-1')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.state()['calls'], [])


class ArgumentsTest(VmctlTest):
    def test_needs_start_or_stop(self):
        self.given({})
        self.assertEqual(self.run_vmctl().returncode, 2)

    def test_start_and_stop_exclude_each_other(self):
        self.given({})
        self.assertEqual(self.run_vmctl('--start', '--stop').returncode, 2)


if __name__ == '__main__':
    unittest.main()
