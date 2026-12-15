"""Execute the optional driver's request and response paths with a mock VUART.

These sequential tests do not model interrupt scheduling or PS3 firmware.
"""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
patch = (root / "patches/optional-ps3-sm-temperature.patch").read_text()
code = "\n".join(line[1:] for line in patch.splitlines() if line.startswith("+"))
driver = code[code.index("static bool sm_temperature;"):code.index("static int sm_temp_label")]
driver += code[code.index("static void sm_temp_stop"):].split("\n}", 1)[0] + "\n}\n"
preamble = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#include "ps3-sm-temperature.h"
#define module_param_named(...)
#define MODULE_PARM_DESC(...)
#define __aligned(x) __attribute__((aligned(x)))
#define DEFINE_MUTEX(n) int n
#define DEFINE_SPINLOCK(n) int n
#define DECLARE_COMPLETION(n) int n
#define READ_ONCE(x) (x)
#define mutex_lock(p) assert(!(*(p))++)
#define mutex_unlock(p) assert((*(p))-- == 1)
#define spin_lock_irqsave(p,f) do { (f)=0; mutex_lock(p); } while(0)
#define spin_unlock_irqrestore(p,f) do { assert(!(f)); mutex_unlock(p); } while(0)
#define reinit_completion(p) (*(p)=0)
#define complete(p) (*(p)=1)
#define msecs_to_jiffies(x) (x)
#define HZ 100
#define time_before(t,limit) ((t)<(limit))
#define dev_warn_once(...) ((void)0)
#define dev_warn(...) ((void)0)
enum hwmon_sensor_types { hwmon_temp };
enum { hwmon_temp_input=1, SYSTEM_RUNNING=1 };
static unsigned long jiffies;
static int system_state=SYSTEM_RUNNING;
struct device {int unused;};
struct ps3_system_bus_device {struct device core;};
struct ps3_sys_manager_header {u32 payload_size; u16 service_id; u32 request_tag;};
static struct ps3_system_bus_device bus;
static struct ps3_system_bus_device *dev_get_drvdata(struct device *d) {
    assert(d==&bus.core); return &bus;
}
enum scenario { OK, WRONG_TAG, LOST, DENIED, TX_ERROR };
static enum scenario mode;
static unsigned sends;
static u8 sent[20], body[8];
static int ps3_vuart_write(struct ps3_system_bus_device *d, const u8 *p, unsigned n) {
    assert(d==&bus && n==20 && p[9]==13 && p[17]<=1);
    sends++;
    memcpy(sent,p,n);
    return mode==TX_ERROR ? -1 : 0;
}
static int ps3_vuart_read(struct ps3_system_bus_device *d,u8 *p,unsigned n) {
    assert(d==&bus && n==8);
    memcpy(p,body,n); return 0;
}
static int wait_for_completion_timeout(int *flag,int timeout);
"""
cases = r"""
static void receive(void) {
    u32 tag=((u32)sent[12]<<24)|((u32)sent[13]<<16)|((u32)sent[14]<<8)|sent[15];
    struct ps3_sys_manager_header h={8, mode==DENIED ? 6:14, tag+(mode==WRONG_TAG)};
    body[0]=1; body[1]=sent[17]; body[4]=sent[17] ? 55:60; body[5]=128;
    assert(sm_temp_reply(&bus,&h)==-EAGAIN);
}
static int wait_for_completion_timeout(int *flag,int timeout) {
    assert(timeout==500 && !*flag && !sm_temp_lock);
    if (mode!=LOST) receive();
    return *flag;
}
static int read_zone(int i,long *v) {
    return sm_temp_read(&bus.core,hwmon_temp,hwmon_temp_input,i,v);
}
int main(void) {
    long v=0;
    assert(read_zone(0,&v)==-ENODATA && !sends);
    sm_temperature=true;
    assert(read_zone(2,&v)==-EOPNOTSUPP && !sends);
    assert(!read_zone(0,&v) && v==60500 && sends==1);
    assert(!read_zone(1,&v) && v==55500 && sends==2);
    jiffies=499;
    assert(!read_zone(0,&v) && v==60500 && sends==2);
    jiffies=500;
    assert(!read_zone(0,&v) && sends==3);
    sm_temp_stop();
    assert(read_zone(1,&v)==-ENODATA && sends==3);
    for(mode=WRONG_TAG;mode<=TX_ERROR;mode++){
        memset(&sm_temp,0,sizeof(sm_temp)); sends=0; v=-1;
        assert(read_zone(0,&v)<0 && sm_temp.failed && sends==1 && v==-1);
        receive(); /* Late reply must neither unlock nor publish a stale value. */
        assert(read_zone(1,&v)==-ENODATA && read_zone(0,&v)==-ENODATA);
        assert(sends==1 && v==-1 && !sm_temp.pending);
    }
    puts("driver mock: opt-in, cache, shutdown gate, timeout, late frame, error latch passed");
}
"""
with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / "mock.c"
    binary = Path(tmp) / "mock"
    source.write_text(preamble + driver + cases)
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-I", root / "scripts/thermal", source, "-o", binary], check=True)
    subprocess.run([binary], check=True)
