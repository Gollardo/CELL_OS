"""Verify the exact Eurus requests and failure paths without hardware or keys."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / 'scripts/wifi/jupiter-sae/cell_jupiter_sae.c').read_text()
assert src.count('ps3_jupiter_exec_eurus_cmd(') == 1
assert 'PS3_EURUS_CMD_ASSOCIATE' not in src and 'PS3_EURUS_CMD_GET_WPA_CONFIG' not in src
code = r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <errno.h>
#include <arpa/inet.h>
typedef uint32_t u32;
#define cpu_to_be32 htonl
#define WLAN_AKM_SUITE_PSK 0x000fac02
#define WLAN_AKM_SUITE_SAE 0x000fac08
#define WLAN_CIPHER_SUITE_CCMP 0x000fac04
#define PS3_EURUS_WPA_PSK_BIN 1
#define PS3_EURUS_WPA_PSK_PASSPHRASE 0
#define PS3_EURUS_WPA_SECURITY_WPA2 1
#define PS3_EURUS_CMD_SET_WPA_CONFIG 0x1019
#define PS3_EURUS_CMD_OK 1
#define pr_info(...) ((void)0)
#define __init
#define BUILD_BUG_ON(x) _Static_assert(!(x), "bad layout")
struct ps3_eurus_cmd_wpa_config {
    uint8_t unknown, security_mode, psk_type, psk[64];
    u32 group_cipher_suite, pairwise_cipher_suite, akm_suite;
} __attribute__((packed));
static bool probe, binary, sae_first, locked, active, carrier, present = true;
static int init_net, calls, fail_at, reject_at, pauses;
static void msleep(int ms) { assert(ms == 250); ++pauses; }
struct net_device {struct {const char *parent;} dev;};
static struct net_device station = {{ "ps3_jupiter_sta" }};
static struct net_device *__dev_get_by_name(int *ns, const char *name) {
    assert(ns == &init_net && !strcmp(name, "enu2i4") && locked);
    return &station;
}
#define netif_device_present(dev) present
#define netif_running(dev) active
#define netif_carrier_ok(dev) carrier
#define dev_driver_string(dev) (dev)
static void rtnl_lock(void) { assert(!locked); locked = true; }
static void rtnl_unlock(void) { assert(locked); locked = false; }
static int ps3_jupiter_exec_eurus_cmd(int cmd, void *payload, unsigned int size,
                                     unsigned int *status, void *len, void *reply) {
    assert(locked && cmd == 0x1019 && size == 79 && len == NULL && reply == NULL);
    uint8_t wire[79] = {1,1, [68]=15,[69]=172,[70]=4, [72]=15,[73]=172,[74]=4,
                       [76]=15,[77]=172,[78]=2};
    assert(pauses == calls);
    wire[2] = binary;
    memset(wire + 3, 'T', 32);
    if (sae_first || calls == 2) wire[78] = 8;
    assert(!memcmp(wire, payload, size));
    ++calls;
    if (calls == fail_at) return -ETIMEDOUT;
    *status = calls == reject_at ? 4 : 1;
    return 0;
}
''' + src[src.index('static int set_suite'):src.index('static void __exit')] + r'''
int main(void) {
    assert(cell_sae_init() == -EINVAL);
    probe = active = true;
    assert(cell_sae_init() == -EBUSY && !locked && calls == 0);
    active = false; carrier = true;
    assert(cell_sae_init() == -EBUSY && !locked && calls == 0);
    carrier = false; present = false;
    assert(cell_sae_init() == -EBUSY && !locked && calls == 0);
    present = true;
    assert(cell_sae_init() == 0 && calls == 1 && !locked);
    sae_first = true; calls = 0;
    assert(cell_sae_init() == 0 && calls == 1 && !locked);
    binary = true; calls = 0;
    assert(cell_sae_init() == -EINVAL && !calls && !locked);
    sae_first = false;
    assert(cell_sae_init() == 0 && calls == 4 && !locked);
    for (reject_at = 1; reject_at <= 4; reject_at++) {
        calls = pauses = 0;
        assert(cell_sae_init() == (reject_at == 4 ? -EIO : 0));
        assert(calls == (reject_at < 3 ? reject_at : 4) && !locked);
    }
    reject_at = 0;
    for (fail_at = 1; fail_at <= 4; fail_at++) {
        calls = pauses = 0;
        assert(cell_sae_init() == -ETIMEDOUT && calls == fail_at && !locked);
    }
}
'''
with tempfile.TemporaryDirectory() as work:
    exe = Path(work) / 'check'
    subprocess.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=code.encode(), check=True)
    subprocess.run([exe], check=True)
print('PASS: offline-only, PSK/SAE/PSK wire bytes, rejected controls, cleanup and transport errors')
