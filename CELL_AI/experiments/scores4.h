/* A02-10. Four previous positions share a query load. Each score is a
 * separate scalar reduction with the original left-to-right FP32 order.
 * stride is the full KV width. Only this head's dim channels are read. */
static void scores4(float *att, const float *q, const float *keys,
                    int len, int dim, int stride) {
    int t=0;
    for (;t<=len-4;t+=4) {
        const float *a=keys+(size_t)t*stride;
        const float *b=a+stride, *c=b+stride, *d=c+stride;
        float sa=0,sb=0,sc=0,sd=0;
        for (int i=0;i<dim;i++) {
            float x=q[i];
            sa+=x*a[i]; sb+=x*b[i]; sc+=x*c[i]; sd+=x*d[i];
        }
        att[t]=sa/sqrtf(dim); att[t+1]=sb/sqrtf(dim);
        att[t+2]=sc/sqrtf(dim); att[t+3]=sd/sqrtf(dim);
    }
    for (;t<len;t++) {
        const float *k=keys+(size_t)t*stride;
        float sum=0;
        for (int i=0;i<dim;i++) sum+=q[i]*k[i];
        att[t]=sum/sqrtf(dim);
    }
}
