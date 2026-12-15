"""Offline checks for secret transport, WEXT configuration, and boot guards."""
import hashlib
from pathlib import Path
import runpy
import secrets
import subprocess
from unittest.mock import patch
import unittest

root = Path(__file__).resolve().parents[1]
wifi = root/'scripts/wifi'


class Wireless(unittest.TestCase):
    def test_owner_input(self):
        ssid = 'Тестовая "сеть"'
        phrase = secrets.token_hex(14)
        with patch('sys.stdin.isatty', return_value=True), \
             patch('getpass.getpass', side_effect=[ssid, phrase]), \
             patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, stdout=b'')) as cmd:
            runpy.run_path(str(wifi/'connect.command'))
        self.assertEqual(cmd.call_count, 2)
        args, kwargs = cmd.call_args
        self.assertIn('StrictHostKeyChecking=yes', args[0])
        key = hashlib.pbkdf2_hmac('sha1', phrase.encode(), ssid.encode(), 4096, 32)
        self.assertEqual(kwargs['input'].splitlines(), [
            ssid.encode().hex().encode(), key.hex().encode()])
        self.assertNotIn(phrase, str(cmd.call_args_list))
        self.assertNotIn(key.hex(), str(args))

    def test_select_detected_network(self):
        phrase = secrets.token_hex(14)
        scan = b'[ESS]\tother\n[WPA2-PSK-CCMP][ESS]\tsample\\x20ssid\n'
        result = subprocess.CompletedProcess([], 0, stdout=scan)
        with patch('sys.stdin.isatty', return_value=True), patch('builtins.input', return_value='1'), \
             patch('getpass.getpass', return_value=phrase), patch('builtins.print'), \
             patch('subprocess.run', return_value=result) as cmd:
            runpy.run_path(str(wifi/'connect.command'))
        self.assertEqual(bytes.fromhex(cmd.call_args.kwargs['input'].splitlines()[0].decode()), b'sample ssid')
        self.assertNotIn(phrase, str(cmd.call_args_list))

    def test_reject_bad_lengths(self):
        for ssid, phrase in [('', 18), ('я'*17, 18), ('a', 7), ('b', 64)]:
            with patch('sys.stdin.isatty', return_value=True), \
                 patch('getpass.getpass', side_effect=[ssid, 'x'*phrase]), \
                 patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, stdout=b'')) as cmd, self.assertRaises(SystemExit):
                runpy.run_path(str(wifi/'connect.command'))
            self.assertEqual(cmd.call_count, 1)

    def test_service(self):
        conf = root/'configs/wifi'
        unit = (conf/'cell-wifi@.service').read_text()
        self.assertIn('-Dwext', unit)
        self.assertIn('Restart=always', unit)
        network = (conf/'15-cell-jupiter.network').read_text()
        self.assertIn('Driver=ps3_jupiter_sta', network)
        self.assertIn('RouteMetric=600', network)
        self.assertNotIn('eth0', network)
        connect = (wifi/'connect.sh').read_text()
        self.assertIn('umask 077', connect)
        self.assertIn('proto=RSN', connect)
        self.assertIn('key_mgmt=WPA-PSK', connect)
        self.assertNotIn('set -x', connect)

    def test_wireless_only_boot(self):
        online = (wifi/'online.sh').read_text()
        self.assertIn('RequiredForOnline=no', online)
        self.assertIn('20-wired.network.d/90-cell-optional.conf', online)
        self.assertIn('-i eth0 -i $iface --any', online)
        self.assertIn('/sys/class/net/eth0/carrier) = 0', online)
        self.assertNotRegex(online, r'networkctl (down|reconfigure)|systemctl (stop|restart)')
        local = wifi/'local-password.command'
        subprocess.run(['bash', '-n', str(local)], check=True)
        self.assertIn('scripts/wifi/ssh.command', local.read_text())
        self.assertIn("sudo -n /usr/bin/passwd cell", local.read_text())

    def test_pinned_launcher(self):
        launcher = wifi/'ssh.command'
        subprocess.run(['bash', '-n', str(launcher)], check=True)
        for flag in ('StrictHostKeyChecking=yes', 'HostKeyAlias=192.0.2.5',
                     'ClearAllForwardings=yes', 'UserKnownHostsFile=build/region1/hdd-known-hosts'):
            self.assertIn(flag, launcher.read_text())
        self.assertIn(':-cell-ai.local', launcher.read_text())
        self.assertIn('MulticastDNS=yes', (wifi/'mdns.sh').read_text())

    def test_backup_networks(self):
        collect = runpy.run_path(str(wifi/'add-networks.command'))['collect']
        names = [b'first', b'second']
        one, two = secrets.token_hex(12), secrets.token_hex(12)
        for replies, second in [([one, one, ''], one), ([one, one, two, two], two)]:
            with patch.dict(collect.__globals__, getpass=unittest.mock.Mock(side_effect=replies)), \
                 patch('builtins.print') as output:
                data = collect(names)
            self.assertEqual(data.splitlines(), [
                (ssid.hex() + ' ' + hashlib.pbkdf2_hmac('sha1', password.encode(), ssid, 4096, 32).hex()).encode()
                for ssid, password in zip(names, (one, second))])
            self.assertNotIn(one, str(output.call_args_list))
            self.assertNotIn(two, str(output.call_args_list))
        with self.assertRaises(SystemExit):
            collect([b'repeat', b'repeat'])

    def test_wired_mdns_is_independent_of_wifi(self):
        setup = (wifi/'mdns.sh').read_text()
        wired = setup.split('if [[ $# = 1 && $1 = --wired ]]; then', 1)[1].split('exit 0', 1)[0]
        self.assertIn('20-wired.network.d/90-cell-mdns.conf', wired)
        self.assertIn('resolvectl mdns eth0 yes', wired)
        self.assertIn('$(cat "$wired") = "$link_conf"', wired)
        self.assertNotRegex(wired, r'enu2i4|wpa_cli|hostnamectl|networkctl (reload|reconfigure)|systemctl (stop|restart)')

    def test_no_remote_boot(self):
        for path in wifi.glob('*.sh'):
            subprocess.run(['bash', '-n', str(path)], check=True)
            self.assertNotRegex(path.read_text(), r'\b(reboot|kexec|poweroff|shutdown|halt)\b')
        for action in ['probe', 'stage']:
            # Simulate another CPU. The script must refuse before looking at modules.
            cmd = ['bash', '-c', 'uname() { echo x86_64; }; source "$0" "$1"',
                   str(wifi/'install-modules.sh'), action]
            self.assertNotEqual(subprocess.run(cmd).returncode, 0)


if __name__ == '__main__':
    unittest.main()
