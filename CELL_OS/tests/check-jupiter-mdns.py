"""Exercise the actual filter with a stub Jupiter command."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root/'scripts/wifi/jupiter-mdns/ps3_jupiter_mdns.c').read_text()
code = r'''
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <errno.h>
#include <assert.h>
typedef uint8_t u8;
typedef uint32_t u32;
#define ETH_ALEN 6
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
enum ps3_eurus_cmd_id { PS3_EURUS_CMD_SET_MCAST_ADDR_FILTER = 0x1161,
    PS3_EURUS_CMD_CLEAR_MCAST_ADDR_FILTER = 0x1163 };
#define PS3_EURUS_CMD_OK 1
#if __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
#define cpu_to_le32(x) ((u32)(x))
#else
#define cpu_to_le32(x) __builtin_bswap32((u32)(x))
#endif
struct ps3_eurus_cmd_mcast_addr_filter { u32 word[8]; };
static unsigned int response = 1;
static int expected, error, calls;
static int ps3_jupiter_exec_eurus_cmd(int cmd, void *data, unsigned int length,
                                     unsigned int *status, void *len, void *buf) {
    /* Fixed independent vectors for the three multicast hash positions. */
    u8 wire[32] = { [31] = 0x20 };
    if (expected) { wire[0] = 0x40; wire[10] = 0x10; }
    assert(cmd == (calls % 2 ? 0x1161 : 0x1163) && length == sizeof(wire));
    assert(!memcmp(wire, data, sizeof(wire)));
    assert(len == NULL && buf == NULL);
    ++calls;
    *status = response;
    return error;
}
''' + src[src.index('enum {'):src.index('static int __init')] + r'''
int main(void) {
    expected = 1;
    assert(apply_filter(true) == 0);
    expected = 0;
    assert(apply_filter(false) == 0);
    expected = 1;
    response = 0;
    assert(apply_filter(true) == -EIO);
    assert(calls == 5);
    calls = 0;
    error = -EAGAIN;
    assert(apply_filter(true) == -EAGAIN);
    assert(calls == 1);
}
'''
with tempfile.TemporaryDirectory() as work:
    exe = Path(work)/'check'
    subprocess.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=code.encode(), check=True)
    subprocess.run([exe], check=True)
print('PASS: broadcast preserved, IPv4/IPv6 mDNS filter, rollback, error propagation')
