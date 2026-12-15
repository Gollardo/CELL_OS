/* Run only known expressions from the C benchmark, never generated text.
 * Exercise low unsigned values and boundary cases around wraparound. */
#include <assert.h>
#include <limits.h>
#include <stdio.h>

static void check(unsigned x,unsigned y) {
    unsigned larger=x>y?x:y,smaller=x<y?x:y;
    assert(larger>=x && larger>=y && (larger==x || larger==y));
    assert(smaller<=x && smaller<=y && (smaller==x || smaller==y));
    assert((x&y)==~(~x|~y));
    assert((x|y)==~(~x&~y));
    assert((x+y)-x==y && (x-y)+y==x);
    assert((x<<1)==2u*x && (x>>1)==x/2u);
    assert(((x&1)==0)==(x%2u==0));
    assert(((x&1)!=0)==(x%2u==1));
    assert((x==y)==((x^y)==0) && (x!=y)==((x^y)!=0));
}

int main(void) {
    const unsigned edge[]={0,1,2,INT_MAX,(unsigned)INT_MAX+1,UINT_MAX-1,UINT_MAX};
    for (unsigned x=0;x<256;x++) for (unsigned y=0;y<256;y++) check(x,y);
    for (unsigned i=0;i<7;i++) for (unsigned j=0;j<7;j++) check(edge[i],edge[j]);
    puts("12 unsigned expressions, 65585 input pairs OK");
    return 0;
}
