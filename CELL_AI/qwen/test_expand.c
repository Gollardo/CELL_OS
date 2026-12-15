/* Every bit pattern in every source lane, including subnormals and NaNs. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "expand.h"

int main(void) {
    unsigned char bytes[65536*2] __attribute__((aligned(128)));
    float out[65536] __attribute__((aligned(128)));
    for (int shift=0;shift<8;shift++) {
        for (int i=0;i<65536;i++) {
            uint16_t u=(uint16_t)(i+shift);
            bytes[2*i]=(unsigned char)u;
            bytes[2*i+1]=(unsigned char)(u>>8);
        }
        expand_bf16(bytes,out,65536);
        for (int i=0;i<65536;i++) {
            uint32_t bits;
            memcpy(&bits,out+i,sizeof bits);
            if (bits!=((uint32_t)(i+shift)<<16)) return 1;
        }
    }
    puts("524288 identical values");
    return 0;
}
