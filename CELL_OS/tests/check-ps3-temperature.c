#include <stdint.h>
#include <stdio.h>
#include <assert.h>
#include <errno.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#include "../scripts/thermal/ps3-sm-temperature.h"

int main(void)
{
    u8 request[20];
    const u8 expected[] = {1,16,0,0,0,0,0,4,0,13,0,0,0x12,0x34,0x56,0x78,1,1,0,0};
    u8 data[] = {1,0,0,0,0x3f,0x49,0,0};
    long v = -1;
    memset(request, 0xff, sizeof(request));
    assert(!cell_sm_temp_request(request, 1, 0x12345678));
    assert(!memcmp(request, expected, sizeof(expected)));
    assert(!cell_sm_temp_request(request, 0, 7) && !request[17]);
    assert(cell_sm_temp_request(request, 2, 1) == -EINVAL);
    assert(cell_sm_temp_request(request, 0, 0) == -EINVAL);
    /* Published sample payload. The header and RSX case are synthetic. */
    assert(!cell_sm_temp_decode(0, 9, 14, 9, data, 8, &v) && v == 63285);
    assert(cell_sm_temp_decode(1, 9, 14, 9, data, 8, &v) == -EPROTO);
    assert(cell_sm_temp_decode(0, 9, 14, 8, data, 8, &v) == -EPROTO);
    assert(cell_sm_temp_decode(0, 9, 14, 0, data, 8, &v) == -EPROTO);
    for (unsigned int sid=1; sid<=12; sid++)
        assert(cell_sm_temp_decode(0, 9, sid, 9, data, 8, &v) == -EPROTO);
    for (int i=0; i<=16; i++)
        if (i!=8) assert(cell_sm_temp_decode(0,9,13,9,data,i,&v)==-EPROTO);
    data[2]=1;
    assert(cell_sm_temp_decode(0, 9, 14, 9, data, 8, &v) == -EIO);
    data[2]=0; data[4]=255;
    assert(cell_sm_temp_decode(0, 9, 14, 9, data, 8, &v) == -ERANGE);
    assert(v == 63285);
    data[1]=1; data[4]=59; data[5]=128;
    assert(!cell_sm_temp_decode(1, 22, 13, 22, data, 8, &v) && v==59500);
    data[0]=0;
    assert(cell_sm_temp_decode(1, 22, 13, 22, data, 8, &v) == -EPROTO);
    puts("PS3 temperature: request bytes, 8.8 conversion and error paths passed");
}
