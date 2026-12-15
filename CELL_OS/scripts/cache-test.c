// Confirm that the CPU model clears the same cache line size reported to glibc.
#include <stdio.h>
#include <string.h>
#include <sys/auxv.h>
#include <asm/cputable.h>

static volatile unsigned char bytes[512] __attribute__((aligned(128)));

int main(void)
{
    for (unsigned i = 0; i < sizeof(bytes); ++i) bytes[i] = 1;
    __asm__ volatile ("dcbz 0,%0" :: "r"(bytes + 128) : "memory");
    unsigned cleared = 0;
    for (unsigned i = 0; i < sizeof(bytes); ++i) cleared += bytes[i] == 0;
    unsigned long hw = getauxval(AT_HWCAP), size = getauxval(AT_DCACHEBSIZE);
    printf("dcbz=%u AT_DCACHEBSIZE=%lu HWCAP=%lx\n", cleared, size, hw);
    if (cleared != 128 || size != cleared || !(hw & PPC_FEATURE_HAS_ALTIVEC) ||
        (hw & PPC_FEATURE_HAS_VSX)) return 1;
    for (unsigned i = 0; i < sizeof(bytes); ++i) bytes[i] = 1;
    memset((void *)(bytes + 128), 0, 129);
    for (unsigned i = 0; i < sizeof(bytes); ++i)
        if (bytes[i] != (i < 128 || i >= 257)) return 1;
    return 0;
}
