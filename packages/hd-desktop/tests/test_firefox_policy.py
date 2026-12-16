# Tests for hd-firefox-policy, the policy of Firefox that installs the estate root, in a temporary
# directory: the link on a system with the estate root, nothing on one without it, the removal of
# the link and of the directory it made when the root goes, a second run that changes nothing, and
# a policy of the admin that it leaves alone. Then the policy that hd-desktop ships: Firefox reads
# it as JSON, and it names the estate root of hd-base.

import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE_DIR = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(PACKAGE_DIR, '..', 'hd-base', 'lib'))
from hyprdebian import estate  # noqa: E402


def load(name):
    path = os.path.join(PACKAGE_DIR, name)
    module_name = name.replace('-', '_')
    loader = importlib.machinery.SourceFileLoader(module_name, path)
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


firefox_policy = load('hd-firefox-policy')
SHIPPED = os.path.join(PACKAGE_DIR, 'usr', 'share', 'hd-desktop', 'firefox', 'policies.json')


class FirefoxPolicyTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        self.anchors = estate.Anchors(os.path.join(root, 'ca'))
        os.makedirs(self.anchors.directory)
        self.policy = os.path.join(root, 'usr', 'policies.json')
        os.makedirs(os.path.dirname(self.policy))
        with open(self.policy, 'w') as f:
            f.write('{"policies": {}}\n')
        self.firefox = os.path.join(root, 'etc', 'firefox')
        os.makedirs(self.firefox)
        self.firefox_policy = os.path.join(self.firefox, 'policies', 'policies.json')

    def install_root(self):
        with open(self.anchors.root(), 'w') as f:
            f.write('root\n')

    def run_update(self):
        out = io.StringIO()
        result = firefox_policy.update(self.anchors, self.firefox_policy, self.policy, out)
        return result, out.getvalue()

    def test_without_root_nothing(self):
        result, out = self.run_update()
        self.assertEqual(result, 'unchanged')
        self.assertEqual(out, '')
        self.assertFalse(os.path.lexists(os.path.dirname(self.firefox_policy)))

    def test_with_root_links(self):
        self.install_root()
        result, out = self.run_update()
        self.assertEqual(result, 'linked')
        self.assertEqual(os.readlink(self.firefox_policy), self.policy)
        self.assertEqual(os.stat(os.path.dirname(self.firefox_policy)).st_mode & 0o777, 0o755)
        self.assertIn(self.anchors.root(), out)
        self.assertEqual(os.listdir(os.path.dirname(self.firefox_policy)), ['policies.json'])

    def test_second_run_changes_nothing(self):
        self.install_root()
        self.run_update()
        result, out = self.run_update()
        self.assertEqual(result, 'unchanged')
        self.assertEqual(out, '')
        self.assertEqual(os.readlink(self.firefox_policy), self.policy)

    def test_root_gone_removes_link_and_directory(self):
        self.install_root()
        self.run_update()
        os.remove(self.anchors.root())
        result, out = self.run_update()
        self.assertEqual(result, 'removed')
        self.assertFalse(os.path.lexists(os.path.dirname(self.firefox_policy)))
        self.assertTrue(os.path.isdir(self.firefox))
        self.assertIn('no estate root', out)

    def test_root_gone_keeps_directory_with_other_files(self):
        self.install_root()
        self.run_update()
        other = os.path.join(os.path.dirname(self.firefox_policy), 'other.json')
        with open(other, 'w') as f:
            f.write('{}\n')
        os.remove(self.anchors.root())
        self.assertEqual(self.run_update()[0], 'removed')
        self.assertFalse(os.path.lexists(self.firefox_policy))
        self.assertTrue(os.path.isfile(other))

    def test_admin_policy_left_alone(self):
        os.makedirs(os.path.dirname(self.firefox_policy))
        with open(self.firefox_policy, 'w') as f:
            f.write('{"policies": {"DisableTelemetry": true}}\n')
        self.install_root()
        result, out = self.run_update()
        self.assertEqual(result, 'kept')
        self.assertIn('not the policy of hd-desktop', out)
        os.remove(self.anchors.root())
        self.assertEqual(self.run_update()[0], 'unchanged')
        with open(self.firefox_policy) as f:
            self.assertIn('DisableTelemetry', f.read())

    def test_other_link_left_alone(self):
        os.makedirs(os.path.dirname(self.firefox_policy))
        os.symlink('/somewhere/else.json', self.firefox_policy)
        self.assertEqual(self.run_update()[0], 'unchanged')
        self.install_root()
        self.assertEqual(self.run_update()[0], 'kept')
        self.assertEqual(os.readlink(self.firefox_policy), '/somewhere/else.json')

    def test_leftover_temporary_link(self):
        os.makedirs(os.path.dirname(self.firefox_policy))
        os.symlink('/stale', self.firefox_policy + '.hd-new')
        self.install_root()
        self.assertEqual(self.run_update()[0], 'linked')
        self.assertEqual(os.listdir(os.path.dirname(self.firefox_policy)), ['policies.json'])


class ShippedPolicyTest(unittest.TestCase):

    def test_installs_the_estate_root(self):
        with open(SHIPPED) as f:
            policy = json.load(f)
        self.assertEqual(policy, {'policies': {'Certificates': {
            'Install': [os.path.join(estate.ANCHORS_DIR, estate.ROOT)]}}})

    def test_paths_match_the_package(self):
        self.assertEqual(firefox_policy.POLICY, '/usr/share/hd-desktop/firefox/policies.json')
        with open(os.path.join(PACKAGE_DIR, 'deb', 'postrm')) as f:
            postrm = f.read()
        self.assertIn(f'FIREFOX_POLICY={firefox_policy.FIREFOX_POLICY}\n', postrm)
        self.assertIn(f'POLICY={firefox_policy.POLICY}\n', postrm)


if __name__ == '__main__':
    unittest.main()
