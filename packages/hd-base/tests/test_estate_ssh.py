# Tests for hd-estate-ssh, which writes the ssh config of the estate: the host certificate and the
# user CA of sshd, the client config and the host CA of ssh. On a fake folder: nothing written without the anchors,
# the domain, host-ca.pub or host.krl, the files it removes and those it leaves, a run that changes
# nothing, a drop-in that sshd refuses, and the client settings of other packages. Then with the real ssh: the options ssh takes for a host
# of the estate and for one outside it, and a connection to an sshd of the user on a free port with
# the drop-in, through the certificate, refused once the host key is in the KRL, and refused for a
# host without a certificate; a login with a user certificate next to the authorized_keys, before
# hd-harden --ssh. And the file for the tab completion of the hosts of the estate (SSH-19): written
# and removed with the list of hosts, the same options of ssh with it and without it, and the names
# that bash-completion takes from it.

import importlib.machinery
import importlib.util
import io
import json
import os
import pwd
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, '..', 'lib'))
sys.dont_write_bytecode = True

from hyprdebian import estate  # noqa: E402


def load_hd_estate_ssh():
    # hd-estate-ssh has no .py extension, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader('hd_estate_ssh', os.path.join(HERE, '..', 'hd-estate-ssh'))
    spec = importlib.util.spec_from_loader('hd_estate_ssh', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


estate_ssh = load_hd_estate_ssh()

TEMPLATES = os.path.join(HERE, '..', 'templates')
DOMAIN = 'hdtest.internal'
SSH_KEYGEN = '/usr/bin/ssh-keygen'
SSH = '/usr/bin/ssh'
SSHD = '/usr/sbin/sshd'
BASH_COMPLETION = '/usr/share/bash-completion/bash_completion'


def run(command, **arguments):
    return subprocess.run(command, capture_output=True, text=True, **arguments)


def new_key(path, comment='key'):
    run([SSH_KEYGEN, '-q', '-t', 'ed25519', '-N', '', '-C', comment, '-f', path], check=True)
    with open(path + '.pub') as f:
        return f.read().strip()


class EstateSshCase(unittest.TestCase):
    """A system in a temporary folder: anchors, configuration, host key and the files of ssh."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.anchors = estate.Anchors(self.path('ca'))
        self.config = self.path('config.json')
        self.host_key = self.path('ssh', 'ssh_host_ed25519_key')
        self.sshd_conf = self.path('ssh', 'sshd_config.d', '05-hd-host-certificate.conf')
        self.user_ca_conf = self.path('ssh', 'sshd_config.d', '06-hd-user-ca.conf')
        self.client_conf = self.path('ssh', 'ssh_config.d', '20-hd-estate.conf')
        self.hosts_conf = self.path('ssh', 'ssh_config.d', '21-hd-estate-hosts.conf')
        self.known_hosts = self.path('ssh', 'ssh_known_hosts')
        os.makedirs(self.path('ssh'))
        os.makedirs(self.path('cas'))
        # The online and the standby host CA.
        self.ca_keys = [new_key(self.path('cas', name), name) for name in ('host-ca', 'standby-host-ca')]
        self.user_ca_keys = [new_key(self.path('cas', name), name) for name in ('user-ca', 'standby-user-ca')]
        self.checks = []
        self.check_ok = True
        self.reloads = 0

    def path(self, *names):
        return os.path.join(self.dir, *names)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)

    def read(self, path):
        with open(path) as f:
            return f.read()

    def enrol(self, domain=DOMAIN, krl=True, certificate=True, name='client', user_krl=True, hosts=None):
        """Installs what enrolment installs: the anchors, the host KRL, the user KRL, the domain,
        and a host key with its certificate of the online host CA."""
        self.write(self.anchors.root(), 'root\n')
        self.write(self.anchors.path('host-ca.pub'), ''.join(key + '\n' for key in self.ca_keys))
        self.write(self.anchors.path('user-ca.pub'), ''.join(key + '\n' for key in self.user_ca_keys))
        if krl:
            run([SSH_KEYGEN, '-q', '-k', '-f', self.anchors.path('host.krl')], check=True)
        if user_krl:
            run([SSH_KEYGEN, '-q', '-k', '-f', self.anchors.path('user.krl')], check=True)
        self.write(self.config, json.dumps({'hd-network': {'domain': domain} if domain else {}}))
        if hosts is not None:
            self.write(self.anchors.path('hosts'), hosts)
        new_key(self.host_key, f'root@{name}')
        if certificate:
            self.sign(self.host_key + '.pub', name)

    def sign(self, public, name, ca='host-ca'):
        run([SSH_KEYGEN, '-q', '-s', self.path('cas', ca), '-I', f'{name}.{DOMAIN}', '-h',
             '-n', f'{name},{name}.{DOMAIN}', '-V', '-5m:+1h', public], check=True)

    def revoke(self, public):
        run([SSH_KEYGEN, '-q', '-k', '-u', '-f', self.anchors.path('host.krl'), public], check=True)

    def check(self):
        self.checks.append(self.read(self.sshd_conf) if os.path.exists(self.sshd_conf) else None)
        return self.check_ok

    def reload(self):
        self.reloads += 1

    def run_it(self):
        self.out = io.StringIO()
        writer = estate_ssh.EstateSsh(
            anchors=self.anchors, config_file=self.config, template_dir=TEMPLATES,
            client_dir=self.path('client.d'), host_key=self.host_key, sshd_conf=self.sshd_conf, client_conf=self.client_conf,
            known_hosts=self.known_hosts, lock_dir=self.path('ssh'), check=self.check,
            reload=self.reload, out=self.out, user_ca_conf=self.user_ca_conf, hosts_conf=self.hosts_conf)
        return writer.run()


class TestFiles(EstateSshCase):

    def test_nothing_without_the_anchors(self):
        self.write(self.config, json.dumps({'hd-network': {'domain': DOMAIN}}))
        new_key(self.host_key)
        self.assertEqual(self.run_it(), 0)
        for path in (self.sshd_conf, self.user_ca_conf, self.client_conf, self.known_hosts):
            self.assertFalse(os.path.exists(path), path)
        self.assertEqual((self.checks, self.reloads), ([], 0))
        self.assertEqual(self.out.getvalue(), '')

    def test_an_enrolled_system(self):
        self.enrol()
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.read(self.sshd_conf).splitlines()[-2:],
                         [f'HostKey {self.host_key}', f'HostCertificate {self.host_key}-cert.pub'])
        client = self.read(self.client_conf)
        for line in ('CanonicalizeHostname yes', f'CanonicalDomains {DOMAIN}', 'CanonicalizeMaxDots 0',
                     f'RevokedHostKeys {self.anchors.path("host.krl")}', f'Host *.{DOMAIN}',
                     '    StrictHostKeyChecking yes', '    UserKnownHostsFile none'):
            self.assertIn(line + '\n', client)
        lines = [line for line in self.read(self.known_hosts).splitlines() if not line.startswith('#')]
        self.assertEqual(lines, [f'@cert-authority *.{DOMAIN} {" ".join(key.split()[:2])}'
                                 for key in self.ca_keys])
        self.assertEqual(self.read(self.user_ca_conf).splitlines()[-2:],
                         [f'TrustedUserCAKeys {self.anchors.path("user-ca.pub")}',
                          f'RevokedKeys {self.anchors.path("user.krl")}'])
        for path in (self.sshd_conf, self.user_ca_conf, self.client_conf, self.known_hosts):
            self.assertTrue(self.read(path).startswith(estate_ssh.MARK), path)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o644, path)
        # sshd checked the new drop-ins once, then it was reloaded.
        self.assertEqual(len(self.checks), 1)
        self.assertIsNotNone(self.checks[0])
        self.assertEqual(self.reloads, 1)

    def test_a_second_run_changes_nothing(self):
        self.enrol()
        self.assertEqual(self.run_it(), 0)
        before = {path: os.stat(path).st_ino
                  for path in (self.sshd_conf, self.user_ca_conf, self.client_conf, self.known_hosts)}
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.out.getvalue(), '')
        self.assertEqual(before, {path: os.stat(path).st_ino for path in before})
        self.assertEqual((len(self.checks), self.reloads), (1, 1))

    def test_no_client_config_without_the_krl(self):
        """ssh refuses every host while RevokedHostKeys names a file that is not there (SSH-14)."""
        self.enrol(krl=False)
        self.assertEqual(self.run_it(), 0)
        self.assertTrue(os.path.exists(self.sshd_conf))
        self.assertFalse(os.path.exists(self.client_conf))
        self.assertFalse(os.path.exists(self.known_hosts))
        self.assertIn('host.krl', self.out.getvalue())

    def test_no_user_ca_without_the_user_krl(self):
        """sshd refuses every key while RevokedKeys names a file that is not there (SSH-14)."""
        self.enrol(user_krl=False)
        self.assertEqual(self.run_it(), 0)
        self.assertTrue(os.path.exists(self.sshd_conf))
        self.assertFalse(os.path.exists(self.user_ca_conf))
        # It comes with the user KRL, and the path unit runs it then.
        run([SSH_KEYGEN, '-q', '-k', '-f', self.anchors.path('user.krl')], check=True)
        self.assertEqual(self.run_it(), 0)
        self.assertTrue(os.path.exists(self.user_ca_conf))
        self.assertEqual(self.reloads, 2)

    def test_the_user_ca_without_the_host_certificate(self):
        self.enrol(certificate=False)
        self.assertEqual(self.run_it(), 0)
        self.assertFalse(os.path.exists(self.sshd_conf))
        self.assertTrue(os.path.exists(self.user_ca_conf))
        self.assertEqual(self.reloads, 1)

    def test_no_client_config_without_the_domain(self):
        self.enrol(domain=None)
        self.assertEqual(self.run_it(), 0)
        self.assertTrue(os.path.exists(self.sshd_conf))
        self.assertFalse(os.path.exists(self.client_conf))
        self.assertIn('the estate domain is not set', self.out.getvalue())

    def test_no_sshd_drop_in_without_the_host_certificate(self):
        self.enrol(certificate=False, user_krl=False)
        self.assertEqual(self.run_it(), 0)
        self.assertFalse(os.path.exists(self.sshd_conf))
        self.assertTrue(os.path.exists(self.client_conf))
        self.assertEqual((self.checks, self.reloads), ([], 0))

    def test_the_files_go_with_the_anchors(self):
        self.enrol()
        self.assertEqual(self.run_it(), 0)
        os.remove(self.anchors.root())
        self.assertEqual(self.run_it(), 0)
        for path in (self.sshd_conf, self.user_ca_conf, self.client_conf, self.known_hosts):
            self.assertFalse(os.path.exists(path), path)
        # sshd checked and reloaded without the drop-in too.
        self.assertEqual(self.checks, [self.checks[0], None])
        self.assertEqual(self.reloads, 2)

    def test_a_known_hosts_of_another_is_left_alone_outside_the_estate(self):
        self.write(self.known_hosts, 'somehost ssh-ed25519 AAAA\n')
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.read(self.known_hosts), 'somehost ssh-ed25519 AAAA\n')

    def test_a_known_hosts_of_another_is_replaced_in_the_estate(self):
        self.write(self.known_hosts, f'client.{DOMAIN} ssh-ed25519 AAAA\n')
        self.enrol()
        self.assertEqual(self.run_it(), 0)
        self.assertNotIn('AAAA\n', self.read(self.known_hosts))
        self.assertIn(f'Replacing {self.known_hosts}', self.out.getvalue())

    def test_a_drop_in_that_sshd_refuses_is_put_back(self):
        self.enrol()
        self.write(self.sshd_conf, f'{estate_ssh.MARK}: old\n')
        self.check_ok = False
        self.assertEqual(self.run_it(), 1)
        self.assertEqual(self.read(self.sshd_conf), f'{estate_ssh.MARK}: old\n')
        self.assertEqual(self.reloads, 0)
        self.assertIn('sshd does not accept', self.out.getvalue())
        # The client config does not depend on sshd.
        self.assertTrue(os.path.exists(self.client_conf))

    def test_a_new_drop_in_that_sshd_refuses_is_removed(self):
        self.enrol()
        self.check_ok = False
        self.assertEqual(self.run_it(), 1)
        self.assertFalse(os.path.exists(self.sshd_conf))
        self.assertFalse(os.path.exists(self.user_ca_conf))

    def test_the_client_settings_of_other_packages(self):
        self.write(self.path('client.d', '50-b.conf.j2'), 'Host *.{{ domain }}\n    ControlPersist 2m\n')
        self.write(self.path('client.d', '10-a.conf.j2'), '# a {{ domain }}\n')
        self.write(self.path('client.d', 'README'), 'not a template\n')
        self.enrol()
        self.assertEqual(self.run_it(), 0)
        client = self.read(self.client_conf)
        self.assertTrue(client.startswith(estate_ssh.MARK))
        self.assertTrue(client.endswith(f'\n\n# a {DOMAIN}\n\nHost *.{DOMAIN}\n    ControlPersist 2m\n'), client)
        self.assertNotIn('not a template', client)
        # A template that goes takes its settings with it at the next run.
        os.remove(self.path('client.d', '50-b.conf.j2'))
        self.assertEqual(self.run_it(), 0)
        self.assertNotIn('ControlPersist', self.read(self.client_conf))

    def test_the_hosts_of_the_estate(self):
        self.enrol(hosts='ca\ndash\nmetabunker\nrepo-dev\n')
        self.assertEqual(self.run_it(), 0)
        text = self.read(self.hosts_conf)
        self.assertTrue(text.startswith(estate_ssh.MARK))
        self.assertTrue(text.endswith(f'\nHost !*\n    GlobalKnownHostsFile {self.anchors.path("hosts")}\n'), text)
        self.assertEqual(os.stat(self.hosts_conf).st_mode & 0o777, 0o644)
        self.assertIn(f'The hosts of the estate for the tab completion of bash: {self.hosts_conf}.',
                      self.out.getvalue())
        # The file does not change with the list, nor does a second run change it.
        inode = os.stat(self.hosts_conf).st_ino
        self.write(self.anchors.path('hosts'), 'ca\n')
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.out.getvalue(), '')
        self.assertEqual(os.stat(self.hosts_conf).st_ino, inode)

    def test_no_hosts_file_without_a_list(self):
        self.enrol()
        self.assertEqual(self.run_it(), 0)
        self.assertTrue(os.path.exists(self.client_conf))
        self.assertFalse(os.path.exists(self.hosts_conf))
        # Empty, a line that is no host name, a last line cut off.
        for hosts in ('', 'ca\nnot a host\n', 'ca\nclient'):
            with self.subTest(hosts=hosts):
                self.write(self.anchors.path('hosts'), hosts)
                self.assertEqual(self.run_it(), 0)
                self.assertFalse(os.path.exists(self.hosts_conf))

    def test_the_hosts_file_goes_with_the_list(self):
        self.enrol(hosts='ca\n')
        self.assertEqual(self.run_it(), 0)
        self.assertTrue(os.path.exists(self.hosts_conf))
        self.write(self.anchors.path('hosts'), '')
        self.assertEqual(self.run_it(), 0)
        self.assertFalse(os.path.exists(self.hosts_conf))
        self.assertIn(f'Removed {self.hosts_conf}: {self.anchors.path("hosts")} holds no host.', self.out.getvalue())
        self.write(self.anchors.path('hosts'), 'ca\n')
        self.assertEqual(self.run_it(), 0)
        self.assertTrue(os.path.exists(self.hosts_conf))
        self.write(self.anchors.path('hosts'), 'ca\nHost *\n')
        self.assertEqual(self.run_it(), 0)
        self.assertFalse(os.path.exists(self.hosts_conf))
        self.assertIn('is no host name', self.out.getvalue())

    def test_the_hosts_file_goes_with_the_anchors_and_the_domain(self):
        self.enrol(hosts='ca\n')
        self.assertEqual(self.run_it(), 0)
        self.write(self.config, json.dumps({'hd-network': {}}))
        self.assertEqual(self.run_it(), 0)
        self.assertFalse(os.path.exists(self.hosts_conf))
        self.write(self.config, json.dumps({'hd-network': {'domain': DOMAIN}}))
        self.assertEqual(self.run_it(), 0)
        self.assertTrue(os.path.exists(self.hosts_conf))
        os.remove(self.anchors.root())
        self.assertEqual(self.run_it(), 0)
        self.assertFalse(os.path.exists(self.hosts_conf))

    def test_a_hosts_file_of_another_is_left_alone(self):
        self.write(self.hosts_conf, 'Host mine\n')
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.read(self.hosts_conf), 'Host mine\n')

    def test_a_host_ca_that_is_no_key(self):
        self.enrol()
        self.assertEqual(self.run_it(), 0)
        before = self.read(self.known_hosts)
        self.write(self.anchors.path('host-ca.pub'), 'not a key\n')
        self.assertEqual(self.run_it(), 1)
        self.assertEqual(self.read(self.known_hosts), before)
        self.assertIn('no ssh public key', self.out.getvalue())

    def test_a_new_host_ca(self):
        self.enrol()
        self.assertEqual(self.run_it(), 0)
        self.ca_keys = self.ca_keys[1:] + [new_key(self.path('cas', 'third'))]
        self.write(self.anchors.path('host-ca.pub'), ''.join(key + '\n' for key in self.ca_keys))
        self.assertEqual(self.run_it(), 0)
        self.assertIn(' '.join(self.ca_keys[1].split()[:2]), self.read(self.known_hosts))
        self.assertEqual(self.reloads, 1)


@unittest.skipUnless(os.path.exists(SSH), 'ssh is not installed')
class TestSsh(EstateSshCase):
    """The client config with the real ssh, through a config file that includes it as the
    ssh_config of Debian does."""

    def setUp(self):
        super().setUp()
        self.enrol(hosts='ca\ndash\nmetabunker\nrepo-dev\n')
        self.assertEqual(self.run_it(), 0)
        self.user_known_hosts = self.path('user_known_hosts')
        self.write(self.path('ssh_config'), '\n'.join([
            f'Include {self.path("ssh", "ssh_config.d", "*.conf")}', '',
            'Host *', f'    UserKnownHostsFile {self.user_known_hosts}',
            f'    GlobalKnownHostsFile {self.known_hosts}', '']))

    def options(self, host):
        result = run([SSH, '-G', '-F', self.path('ssh_config'), host], check=True)
        return dict(line.split(' ', 1) for line in result.stdout.splitlines() if ' ' in line)

    def test_the_hosts_file_changes_no_option(self):
        """SSH-19: ssh takes the same options with the file of the hosts and without it, also those
        of a file that comes after it."""
        self.write(self.path('ssh', 'ssh_config.d', '30-later.conf'), 'ForwardAgent yes\n')
        hosts = ('metabunker', f'metabunker.{DOMAIN}', 'ca', 'github.com', 'nothere')
        self.assertTrue(os.path.exists(self.hosts_conf))
        with_it = {host: self.options(host) for host in hosts}
        os.rename(self.hosts_conf, self.path('aside.conf'))
        without = {host: self.options(host) for host in hosts}
        self.assertEqual(with_it, without)
        for host in hosts:
            self.assertEqual(with_it[host]['forwardagent'], 'yes', host)
            self.assertEqual(with_it[host]['globalknownhostsfile'], self.known_hosts, host)

    @unittest.skipUnless(os.path.exists(BASH_COMPLETION), 'bash-completion is not installed')
    def test_bash_completion_offers_the_hosts(self):
        """SSH-19: bash-completion takes the names of the list, with the aliases of the Host lines
        as ssh asks for them and without, as ping does."""
        def complete(word, *options):
            script = (f'source {BASH_COMPLETION}\n'
                      f'_comp_compgen_known_hosts {" ".join(options)} -F "$1" -- "$2"\n'
                      'printf "%s\\n" "${COMPREPLY[@]}"\n')
            result = run(['bash', '-c', script, 'bash', self.path('ssh_config'), word], check=True)
            return sorted(set(result.stdout.split()))

        self.assertEqual(complete('meta'), ['metabunker'])
        self.assertEqual(complete('re'), ['repo-dev'])
        self.assertEqual(complete('meta', '-a'), ['metabunker'])
        self.assertEqual(complete('d', '-a'), ['dash'])
        os.remove(self.hosts_conf)
        self.assertEqual(complete('meta'), [])

    def test_the_options_of_a_host_of_the_estate(self):
        options = self.options(f'client.{DOMAIN}')
        self.assertEqual((options['stricthostkeychecking'], options['userknownhostsfile']), ('true', 'none'))
        self.assertEqual(options['revokedhostkeys'], self.anchors.path('host.krl'))
        self.assertEqual(options['canonicaldomains'], DOMAIN)

    def test_a_host_outside_the_estate_is_taken_on_first_use(self):
        """SSH-3: ssh asks for a host outside the domain, and keeps it in the user's known_hosts."""
        options = self.options('github.com')
        self.assertEqual(options['stricthostkeychecking'], 'ask')
        self.assertEqual(options['userknownhostsfile'], self.user_known_hosts)

    @unittest.skipUnless(os.path.exists(SSHD), 'sshd is not installed')
    def test_a_connection_through_the_certificate(self):
        # The estate serves ssh on port 22; on another port ssh looks up [name]:port, so the
        # connections name the host for the known hosts with HostKeyAlias.
        port = self.sshd()

        def connect(name='client'):
            return run([SSH, '-F', self.path('ssh_config'), '-p', str(port), '-o', 'HostName=127.0.0.1',
                        '-o', f'HostKeyAlias={name}.{DOMAIN}', '-o', 'BatchMode=yes',
                        '-o', 'PreferredAuthentications=none', '-o', 'ConnectTimeout=10',
                        f'nobody@{name}.{DOMAIN}', 'true'], timeout=30)

        # The host key is checked through the certificate, and the login is refused after it.
        result = connect()
        self.assertIn('Permission denied', result.stderr)
        self.assertNotIn('Host key verification failed', result.stderr)
        # A personal known_hosts entry for another key does not count.
        other = new_key(self.path('other'))
        self.write(self.user_known_hosts, f'client.{DOMAIN} {other}\n')
        self.assertIn('Permission denied', connect().stderr)
        # The certificate is for client: another name is refused.
        self.assertIn('Host key verification failed', connect('dash').stderr)
        # The host key revoked: refused.
        self.revoke(self.host_key + '.pub')
        result = connect()
        self.assertIn('Host key verification failed', result.stderr)
        self.assertIn('revoked by file', result.stderr)

    @unittest.skipUnless(os.path.exists(SSHD), 'sshd is not installed')
    def test_a_host_of_the_estate_without_a_certificate_is_refused(self):
        os.remove(self.host_key + '-cert.pub')
        self.assertEqual(self.run_it(), 0)
        port = self.sshd()
        new_key(self.path('plain'))
        result = run([SSH, '-F', self.path('ssh_config'), '-p', str(port), '-o', 'HostName=127.0.0.1',
                      '-o', f'HostKeyAlias=client.{DOMAIN}', '-o', 'BatchMode=yes',
                      '-o', 'PreferredAuthentications=none',
                      f'nobody@client.{DOMAIN}', 'true'], timeout=30)
        self.assertIn('Host key verification failed', result.stderr)

    @unittest.skipUnless(os.path.exists(SSHD), 'sshd is not installed')
    def test_a_login_with_a_user_certificate_before_the_hardening(self):
        """ENR-6, step 9: with the drop-ins alone, the owner's certificate logs in, next to the keys
        of an authorized_keys, and a key in the user KRL does not."""
        user = pwd.getpwuid(os.getuid()).pw_name
        new_key(self.path('owner'))
        new_key(self.path('plain'))
        with open(self.path('plain.pub')) as f:
            self.write(self.path('authorized_keys'), f.read())
        run([SSH_KEYGEN, '-q', '-s', self.path('cas', 'standby-user-ca'), '-I', f'{user}@key-a', '-n', user,
             '-V', '-5m:+1h', self.path('owner.pub')], check=True)
        port = self.sshd(authorized_keys=self.path('authorized_keys'))

        def login(key):
            return run([SSH, '-F', 'none', '-p', str(port), '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
                        '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
                        '-i', self.path(key), f'{user}@127.0.0.1', 'echo in'], timeout=30).stdout.strip() == 'in'

        self.assertTrue(login('owner'))
        self.assertTrue(login('plain'))
        run([SSH_KEYGEN, '-q', '-k', '-u', '-f', self.anchors.path('user.krl'), self.path('owner.pub')], check=True)
        self.assertFalse(login('owner'))

    def sshd(self, authorized_keys='none'):
        """sshd of the user on a free port, with the drop-ins of hd-estate-ssh when there are
        any, or the host key alone. Returns the port."""
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        lines = [f'Port {port}', 'ListenAddress 127.0.0.1', f'PidFile {self.dir}/sshd.pid', 'UsePAM no',
                 'StrictModes no', f'AuthorizedKeysFile {authorized_keys}', 'PasswordAuthentication no',
                 'KbdInteractiveAuthentication no']
        for path in (self.user_ca_conf, self.sshd_conf):
            if os.path.exists(path):
                lines.insert(0, f'Include {path}')
        else:
            lines.append(f'HostKey {self.host_key}')
        self.write(self.path('sshd_config'), '\n'.join(lines) + '\n')
        server = subprocess.Popen([SSHD, '-D', '-e', '-f', self.path('sshd_config')],
                                  stderr=subprocess.PIPE, text=True)
        self.addCleanup(server.stderr.close)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with socket.socket() as connection:
                if connection.connect_ex(('127.0.0.1', port)) == 0:
                    return port
            if server.poll() is not None:
                self.skipTest(f'sshd does not run as this user: {server.stderr.read().strip()}')
            time.sleep(0.1)
        self.fail('sshd did not start')


if __name__ == '__main__':
    unittest.main()
