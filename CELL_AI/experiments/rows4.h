/* A02-01. Four independent output rows, identical per-row FP32 order.
 * No aligned loads or padding required for the 28-byte model header. */
void matmul(float *out, float *x, float *w, int n, int d) {
    int i = 0;
    for (; i <= d-4; i+=4) {
        const float *r0 = w+(size_t)i*n;
        const float *r1 = r0+n, *r2 = r1+n, *r3 = r2+n;
        float a=0, b=0, c=0, e=0;
        for (int j=0; j<n; ++j) {
            float v=x[j];
            a += r0[j]*v;
            b += r1[j]*v;
            c += r2[j]*v;
            e += r3[j]*v;
        }
        out[i]=a; out[i+1]=b; out[i+2]=c; out[i+3]=e;
    }
    for (; i<d; ++i) {
        float s=0;
        for (int j=0; j<n; ++j) s += w[(size_t)i*n+j]*x[j];
        out[i]=s;
    }
}
