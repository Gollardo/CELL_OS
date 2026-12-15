#include <assert.h>
#include <stdio.h>
#include <string.h>
#define CHECK(x) assert(x)
enum { PROMPT=64 };
#include "qwen/stream/prefix.h"

int main(void) {
    int a[PROMPT],b[PROMPT];
    for (int i=0;i<PROMPT;i++) a[i]=i+1;
    struct Prefix cache={0};
    CHECK(start_prefix(&cache,a,64,0)==0);
    CHECK(start_prefix(&cache,a,64,0)==63);
    CHECK(start_prefix(&cache,a,1,0)==0);
    CHECK(start_prefix(&cache,a,64,0)==1);
    CHECK(start_prefix(&cache,a,64,1)==0);
    for (int n=1;n<=64;n++) for (int k=0;k<=n;k++) {
        memcpy(b,a,sizeof a);
        if (k<n) b[k]=100+k;
        CHECK(start_prefix(&cache,a,64,1)==0);
        CHECK(start_prefix(&cache,b,n,0)==(k<n?k:n-1));
        CHECK(start_prefix(&cache,a,64,0)==(k<64?k:63));
    }
    puts("KV prefix boundaries OK");
    return 0;
}
