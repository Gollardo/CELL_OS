/* Run the real admission and stop checks without an SSH connection. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#define CHECK(x) assert(x)
static double tick(void) { return 100.; }
#include "../qwen/stream/guard.h"
int main(void) {
    initial=sample();
    min_avail=initial.avail;
    deadline=120.;
    allowed=500;
    read_limit=800;
    write_limit=20;
    max_steps=8;
    assert(admit(500,8)==NULL);
    assert(admit(501,1)!=NULL);
    admitted=500;
    assert(admit(1,1)!=NULL);
    assert(admit(0,8)==NULL);
    total_steps=7;
    assert(admit(0,2)!=NULL);
    assert(admit(0,1)==NULL);
    read_limit=0;
    assert(admit(0,1)!=NULL);
    read_limit=1;
    write_limit=0;
    assert(admit(0,1)!=NULL);
    write_limit=1;
    initial.oom=1;
    assert(admit(0,1)!=NULL);
    initial.oom=0;
    deadline=99.;
    assert(admit(0,1)!=NULL);
    return 0;
}
