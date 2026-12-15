/* Memory boundaries and unaligned first pages, independent of the model. */
#include <assert.h>
#include <string.h>
static unsigned char data[600*4096],*arena=data;
#include "../qwen/stream/prefetch.h"

int main(void) {
    assert(parse_pages("all")==ALL_PAGES && parse_pages("384")==384);
    assert(parse_pages("0")==0 && parse_pages("-1")==-2 && parse_pages("23")==-2);
    assert(touch_count(1,4096,128)==0);
    assert(touch_count(4095,4097,128)==1);
    assert(touch_count(0,1,128)==1);
    assert(touch_count(4096,4096,128)==0);
    assert(touch_count(4096,4095,128)==0);
    assert(touch_count(0,600*4096,0)==0);
    for (unsigned i=0;i<4096;i+=123) {
        for (int cap=128;cap<=384;cap+=128) {
            unsigned start=4096+i,end=sizeof(data);
            assert(touch_count(start,end,cap)==(unsigned)cap);
            assert(touch_count(start,end,ALL_PAGES)==(i?598u:599u));
        }
    }
    page_limit=256;
    warm_pages(1,sizeof(data));
    warm_pages(4095,4097);
    warm_pages(1,4096);
    assert(touched.jobs==2 && touched.pages==257 && touched.peak==256);
    return 0;
}
