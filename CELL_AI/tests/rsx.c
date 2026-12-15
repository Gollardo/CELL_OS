/* No access to an actual VRAM device is required. */
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdio.h>
#include <string.h>
#define CHECK(x) assert(x)
#include "qwen/stream/rsx.h"

int main(void) {
    struct RsxCounters a,b;
    CHECK(rsx_parse("hit:4294967295\nmiss:4294967294\n",&a));
    CHECK(a.hits==UINT32_MAX && a.misses==UINT32_MAX-1);
    CHECK(rsx_parse("hit:1\nmiss:0\n",&b));
    struct RsxCounters delta=rsx_difference(a,b);
    CHECK(delta.hits==2 && delta.misses==2);
    CHECK(rsx_parse("hit:64093993\nmiss:1206117\n",&b));
    CHECK(b.hits==64093993 && b.misses==1206117);
    const char *bad[]={"","hit:-1\nmiss:0\n","hit:1\n","hit:1\nmiss:2","hit:1\nmiss:4294967296\n",
                       "hit:1\nmiss:0\nextra","hi:1\nmiss:3\n","hit:\nmiss:1\n","hit:0\nmiss: 3\n"};
    for (unsigned i=0;i<sizeof bad/sizeof bad[0];i++) CHECK(!rsx_parse(bad[i],&b));
    puts("RSX ps3vram cache counter parser, overflow and wrap OK");
    return 0;
}
