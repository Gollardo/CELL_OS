/* A02-04: publish three independent projections to the same worker.
 * Preserve the single-call kernel, split positions and per-row arithmetic. */
#define CELL_GROUP_QKV
#include "smt.h"

static void matmul_qkv(float *q, float *k, float *v, float *x,
                       float *wq, float *wk, float *wv, int n, int kv) {
    if (n<8 || kv<8) {
        matmul(q,x,wq,n,n);
        matmul(k,x,wk,n,kv);
        matmul(v,x,wv,n,kv);
        return;
    }
    if (!team.running) start_team();
    int a=(n/8)*4, b=(kv/8)*4;
    team.cols=n;
    team.rows=n-a;
    team.out=q+a;
    team.w=wq+(size_t)a*n;
    team.x=x;
    team.kv_rows=kv-b;
    team.k=k+b;
    team.v=v+b;
    team.wk=wk+(size_t)b*n;
    team.wv=wv+(size_t)b*n;
    barrier(&team.launch);
    rows4_kernel(q,x,wq,n,a);
    rows4_kernel(k,x,wk,n,b);
    rows4_kernel(v,x,wv,n,b);
    barrier(&team.done);
}
