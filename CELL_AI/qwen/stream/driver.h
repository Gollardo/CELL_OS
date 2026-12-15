#include "window.h"
#ifdef CELL_RSX_STATS
#include "rsx.h"
#endif
#ifdef CELL_KEEPER
#include "keeper.h"
#endif

static unsigned number(const char *s,unsigned max) {
    char *end=NULL;
    unsigned long v=strtoul(s,&end,10);
    CHECK(s!=end && end && !*end && v<=max);
    return (unsigned)v;
}

#ifdef CELL_PREFIX
#if defined(CELL_MULTI) || !defined(CELL_METER)
#error "reuse is available only in the single-stream metered mode"
#endif
#include "prefix.h"
#endif
#ifdef CELL_MULTI
#include "lane_io.h"
#endif

int main(int argc,char **argv) {
    /* path, packed format, policy, logical/read/write MiB, seconds, tokens, trace */
    CHECK(argc==10 || argc==11);
    fmt=number(argv[2],FORMATS-1);
    policy=number(argv[3],RESIDENT);
    allowed=number(argv[4],16384)*MIB;
    read_limit=number(argv[5],18432)*MIB;
    write_limit=number(argv[6],256)*MIB;
    deadline=tick()+number(argv[7],86400);
    max_steps=number(argv[8],65536);
#ifdef CELL_RANK
    int trace=number(argv[9],2);
    CHECK(trace==0 || trace==2);
#elif defined(CELL_WIRETRACE)
    int trace=number(argv[9],2);
    CHECK(trace==2);
#else
    int trace=number(argv[9],1);
#endif
    CHECK(max_steps>0 && (!trace || max_steps<=32));
#ifdef CELL_METER
    CHECK(sysconf(_SC_PAGESIZE)==4096);
    io_base=task_io();
#endif
    initial=sample();
    min_avail=initial.avail;
    require_guard();
    CHECK(initial.avail>=100000);
    if (!strcmp(argv[1],"-")) {
#ifdef CELL_UPLINK
        CHECK(policy==RESIDENT && fmt==0 && !allowed);
#else
        CHECK(0 && "stdin requires the uplink binary");
#endif
        fd=STDIN_FILENO;
    } else {
#if defined(CELL_UPLINK) && defined(__powerpc64__)
        CHECK(0 && "uplink cannot open a weight file");
#endif
        fd=open(argv[1],O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
        struct stat st;
        CHECK(fd>=0 && !fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size==file_bytes[fmt]);
    }
    if (argc==11) {
        CHECK(fd==STDIN_FILENO && policy==RESIDENT);
        select_window(argv[10]);
        CHECK(!replay || (trace && max_steps==REPLAY_STEPS));
        CHECK(!probe || (trace && max_steps==11));
    }
#ifdef CELL_PREFIX
    struct Prefix cache={0};
#endif
#if defined(CELL_MULTI) || defined(CELL_PREFIX)
    CHECK(argc==11 && !strcmp(argv[10],"recycle-2") && !replay && !probe && fd==STDIN_FILENO);
#endif
    int threaded=(policy==PIPELINE || ahead || replay);
    double init=tick();
    if (policy==RESIDENT) fill_arena();
#ifdef CELL_KEEPER
    CHECK(arena && fd==-1 && paged==192*MIB);
#ifdef CELL_LEAD
    CHECK(argc==11 && !probe && (replay || lead_mib>0));
#elif defined(CELL_SCAN)
    CHECK(argc==11 && !probe && (replay || !strncmp(argv[10],"pages-",6)));
#else
    CHECK(!threaded && !replay);
#endif
    /* Leave the resident suffix and trace files with the parent. */
    CHECK(!madvise(arena+paged,file_bytes[fmt]-paged,MADV_DONTFORK));
    keep_entries(number(argv[7],3600)+5);
    require_guard();
#endif
    FILE *out=NULL,*states=NULL;
    if (trace==2) {
        /* Follow each JSON step with one big-endian logits/hidden pair
         * per active lane. Ranking sends the selected score bits inside
         * JSON and follows it with hidden states only. No trace on disk. */
        out=states=stdout;
    } else if (trace) {
        out=fopen("steps.logits","wb");
        states=fopen("steps.hidden","wb");
        CHECK(out && states);
    }
    if (threaded) {
        CHECK(!sem_init(&request,0,0) && !sem_init(&complete,0,0));
#ifdef CELL_LEAD
        CHECK(!sem_init(&credit,0,0));
#endif
        CHECK(!pthread_create(&reader,NULL,read_next,NULL));
    }
#ifdef OFFLOAD
    begin_spu();
#endif
    printf("{\"event\":\"setup\",\"seconds\":%.9f,\"pageout\":%.9f}\n",tick()-init,pageout_time);
    require_guard();
    stats("ready","ok");
    int task=0;
    for (;;) {
#ifdef CELL_MULTI
        struct Batch batch;
        struct Frame frame;
        int ids[LANES];
        if (!read_batch(&batch)) break;
        int n=batch.rows,limit=NEW;
        const char *why=admit(0,batch.budget);
        if (why) { stats("denied",why); break; }
#else
        int n,limit,input[PROMPT];
        int scan=scanf("%d",&n);
        if (scan==EOF) break;
        CHECK(scan==1 && n>=1 && n<=PROMPT && scanf("%d",&limit)==1 && limit>=1 && limit<=NEW);
        for (int j=0;j<n;j++)
            CHECK(scanf("%d",input+j)==1 && input[j]>=0 && input[j]<V);
#ifdef CELL_PREFIX
        int reset,saved=0;
        CHECK(scanf("%d",&reset)==1 && (reset==0 || reset==1));
#endif
        uint64_t worst=arena?0:(uint64_t)limit*file_bytes[fmt]+(uint64_t)(n+limit-1)*row_size();
        const char *why=admit(worst,limit);
        if (why) { stats("denied",why); break; }
        /* One unmodified greedy generation, then five identical decode
         * positions against a fresh prefill without switching the policy. */
        if (probe) {
            CHECK(task<2 && n==18 && limit==(task?6:5));
            replay=task==1;
        } else CHECK(!replay || (task==0 && limit==REPLAY_STEPS));
        int id=0,first=0;
#endif
        for (int i=0;i<limit;i++) {
#ifdef CELL_MULTI
            int produced=make_frame(&frame,&batch,i);
            if (!produced) break;
#else
            int produced=1;
#endif
            uint64_t want=arena?0:file_bytes[fmt]+(uint64_t)(i?1:n)*row_size();
            why=admit(want,produced);
            if (why) { stats("denied",why); goto done; }
            double before=tick();
            prepare_step(i);
            step_avail=LONG_MAX;
            require_guard();
            long in0=latest.in,out0=latest.out;
            double prep=tick()-before;
            part=recycled=0;
            touched=(struct TouchStats){0};
            bytes=0;
            io=unpack=body=head=head_io=head_unpack=pageout_time=0;
#ifdef CELL_RSX_STATS
            double sample_at=tick();
            struct RsxCounters rsx_before=rsx_sample();
            double sampling=tick()-sample_at;
#endif
            double t=tick(),cpu=tick_cpu();
#ifdef CELL_MULTI
            forward_frame(&frame,ids);
#else
#ifdef CELL_PREFIX
            if (!i) {
                saved=start_prefix(&cache,input,n,reset);
                first=id=forward(input+saved,n-saved,saved);
            }
#else
            if (!i) first=id=forward(input,n,0);
#endif
            else if (replay) id=forward(&first,1,n);
            else id=forward(&id,1,n+i-1);
#endif
            double elapsed=tick()-t;
            cpu=tick_cpu()-cpu;
#ifdef CELL_RSX_STATS
            sample_at=tick();
            struct RsxCounters rsx_after=rsx_sample();
            sampling+=tick()-sample_at;
#endif
            CHECK(bytes==want && part==PARTS && !in_flight);
            CHECK(!arena || recycled==paged);
#ifdef CELL_RECYCLE
            CHECK(recycle_calls && guard_mark==paged && recycle_checks>=recycle_calls);
            CHECK(recycle_peak<=(recycle_mib+3)*MIB);
#endif
#ifdef CELL_LEAD
            if (lead_mib) {
                CHECK(granted==LEAD_MIB && received==LEAD_MIB);
#ifdef CELL_WARM
                check_warm();
#else
                CHECK(touched.jobs==LEAD_MIB && touched.pages==paged/PAGE_BYTES);
#endif
            }
#endif
            require_guard();
            if (replay) replay_check(i);
            admitted+=bytes;
            total_steps+=produced;
            struct rusage ru;
            CHECK(!getrusage(RUSAGE_SELF,&ru));
            printf("{\"step\":%d,\"task\":%d,\"prompt\":%d,",i,task,n);
#ifdef CELL_MULTI
            accept_frame(&batch,&frame,ids);
            print_batch(&batch,&frame,ids);
#else
            printf("\"id\":%d,",id);
#ifdef CELL_PREFIX
            printf("\"cached\":%d,\"positions\":%d,\"reset\":%d,",i?0:saved,i?1:n-saved,reset);
#endif
#endif
#ifdef CELL_RSX_STATS
            rsx_print(rsx_before,rsx_after,sampling);
#if defined(CELL_METER) && !defined(CELL_LEAD)
            CHECK(!threaded);
            printf("\"reader_blocks\":0,");
#endif
#endif
            printf("\"seconds\":%.9f,"
                   "\"cpu\":%.9f,\"io\":%.9f,\"unpack\":%.9f,\"body\":%.9f,\"head\":%.9f,"
#ifdef CELL_LEAD
                   "\"lead_mib\":%d,"
#ifdef CELL_WARM
#ifdef CELL_RECYCLE
                   "\"recycle_mib\":%u,\"evictions\":%u,\"evict_peak\":%u,"
                   "\"checks\":%u,\"check_s\":%.9f,"
#endif
                   "\"warm\":%d,\"will\":%u,\"populate\":%u,\"reader_s\":%.9f,"
#ifdef CELL_METER
                   "\"reader_blocks\":%ld,"
#endif
                   "\"rmajor\":%ld,\"rminor\":%ld,\"rvol\":%ld,\"rinvol\":%ld,"
#endif
#endif
                   "\"page_cap\":%d,\"jobs\":%u,\"touches\":%u,\"largest\":%u,"
                   "\"zone_mib\":%u,\"ahead\":%d,\"replay\":%d,\"prepare_s\":%.9f,"
                   "\"swapin\":%ld,\"swapout\":%ld,\"floor_kib\":%ld,"
                   "\"pageout\":%.9f,\"bytes\":%llu,\"rss_kib\":%ld,\"major\":%ld,\"minor\":%ld}\n",
                   elapsed,cpu,io,unpack,body,head,
#ifdef CELL_LEAD
                   lead_mib,
#ifdef CELL_WARM
#ifdef CELL_RECYCLE
                   recycle_mib,recycle_calls,recycle_peak,recycle_checks,recycle_guard_time,
#endif
                   warm_mode,warmed.will,warmed.populate,warmed.cpu,
#ifdef CELL_METER
                   warmed.blocks,
#endif
                   warmed.major,warmed.minor,warmed.voluntary,warmed.involuntary,
#endif
#endif
                   ahead?page_limit:0,touched.jobs,touched.pages,touched.peak,
                   arena?paged>>20:0,ahead,replay,prep,latest.in-in0,latest.out-out0,step_avail,
                   pageout_time,(unsigned long long)bytes,
                   ru.ru_maxrss,ru.ru_majflt,ru.ru_minflt);
            if (trace && (!replay || i<2)) {
#ifdef CELL_MULTI
                dump_frame(out,states,&frame);
#else
                dump(out,logits,V);
                dump(states,&layer_end[0][0],L*D);
#endif
            }
            require_guard();
            stats("account","ok");
#ifndef CELL_MULTI
            if (id==151645 || id==151643) {
                CHECK(!replay);
                break;
            }
#endif
        }
        task++;
        stats("task","ok");
    }
done:
#ifdef OFFLOAD
    stop_workers(pool,6);
#endif
    if (threaded) {
        submit(-1);
        CHECK(!pthread_join(reader,NULL));
#ifdef CELL_LEAD
        CHECK(!sem_destroy(&credit));
#endif
        CHECK(!sem_destroy(&request) && !sem_destroy(&complete));
    }
#ifdef CELL_KEEPER
    release_entries();
#endif
    if (arena) CHECK(!munmap(arena,file_bytes[fmt]));
    if (fd>=0) CHECK(!close(fd));
    if (trace==1) CHECK(!fclose(out) && !fclose(states));
    require_guard();
    stats("end","ok");
    return 0;
}
