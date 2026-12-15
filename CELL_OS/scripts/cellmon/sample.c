// Linux Cell counters. All rates use elapsed monotonic time, including missed ticks.
#define _GNU_SOURCE
#include "cellmon.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <unistd.h>

Monitor mon = {.alert=-1, .klog=-1, .temp_mc={-1,-1},
               .fb_irq=-1, .fb_cpu=-1, .blit=-1, .hits=-1, .misses=-1};
static Sample frames[2];
static long hz, page_kib;
static char home[256], sensor[2][192];

double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}
static U diff(U a,U b) { return a>b ? a-b : 0; }
static double part(U x,U y) { return y ? 100.0*x/y : 0; }
static int readbuf(const char *path, char *buf, size_t cap) {
    int fd=open(path, O_RDONLY|O_CLOEXEC|O_NONBLOCK|O_NOFOLLOW);
    buf[0]=0;
    if(fd<0) return 0;
    ssize_t n=read(fd,buf,cap-1);
    close(fd);
    if(n<1) return 0;
    buf[n]=0;
    return (int)n;
}
static void safe(char *dest,size_t cap,const char *src) {
    size_t i=0;
    for(;i+1<cap && src[i];i++) dest[i]=src[i]>=32 && src[i]<127 ? src[i] : '?';
    dest[i]=0;
}
#define COPY(to,from) safe(to,sizeof(to),from)
static const char *leaf(const char *s) {
    const char *p=strrchr(s,'/');
    return p?p+1:s;
}
static U field(const char *buf,const char *key) {
    const char *p=strstr(buf,key);
    return p?strtoull(p+strlen(key),NULL,10):0;
}
static double metric(const char *buf,const char *key) {
    const char *p=strstr(buf,key);
    double v=p?strtod(p+strlen(key),NULL):0;
    return v>=0 && v<1e8 ? v:0;
}

// Read only completed numeric counters. Never display command lines, prompts or replies.
static bool report(const char *path,const char *name,const char *run) {
    struct stat st;
    char b[12288];
    if(lstat(path,&st) || !S_ISREG(st.st_mode) || st.st_uid!=getuid() ||
       !st.st_size || st.st_size>=(off_t)sizeof(b) || st.st_mtime<mon.result.when) return false;
    int n=readbuf(path,b,sizeof(b));
    if(n!=st.st_size || b[0]!='{' || (b[n-1]!='}' && !(n>1 && b[n-1]=='\n' && b[n-2]=='}'))) return false;
    if(metric(b,"\"nonfinite\":")) return false;
    Result r={.when=st.st_mtime};
    r.peak=metric(b,"\"maxrss_kib\":")/1024;
    const char *k="\"forward_s\":[", *p=strstr(b,k);
    if(p) {
        p+=strlen(k);
        while(*p && r.n<4096) {
            char *end;
            double seconds=strtod(p,&end);
            if(end==p || !(seconds>0 && seconds<600)) return false;
            r.wall+=seconds; r.n++;
            if(*end==']') break;
            if(*end!=',') return false;
            p=end+1;
        }
        if(r.n!=256) return false;
        r.rate=r.n/r.wall;
        r.sweep=true;
    } else {
        r.rate=metric(b,"\"decode_tps\":");
        r.n=(int)metric(b,"\"generated\":");
        r.first=metric(b,"\"ttft_s\":");
        r.wall=metric(b,"\"wall_s\":");
        if(!(r.rate>0 && r.n>0 && r.wall>0)) return false;
    }
    COPY(r.name,name); COPY(r.run,run);
    mon.result=r;
    return true;
}
static void last_saved(void) {
    char dir[320],file[640];
    if(!home[0]) return;
    snprintf(dir,sizeof(dir),"%s/CELL_AI/benchmarks",home);
    DIR *d=opendir(dir);
    if(!d) return;
    struct dirent *e;
    while((e=readdir(d))) {
        if(strncmp(e->d_name,"run.",4)) continue;
        snprintf(file,sizeof(file),"%s/%s/ppe.json",dir,e->d_name);
        report(file,"cell","saved benchmark");
    }
    closedir(d);
}

static const char *ai_role(const char *n) {
    if(!strcmp(n,"cell-chat")) return "TinyStories / chat";
    if(!strcmp(n,"cell") || !strcmp(n,"ref")) return "TinyStories / reference";
    if(!strncmp(n,"trace-",6)) return "Logit verification";
    if(!strcmp(n,"context-stages")) return "Context / stage timing";
    if(!strcmp(n,"context-values")) return "Context / weighted values";
    if(!strcmp(n,"context-scores")) return "Context / attention scores";
    if(!strcmp(n,"context-vmx")) return "Context / AltiVec";
    if(!strcmp(n,"context-ref")) return "Context / reference";
    if(!strncmp(n,"context-",8)) return "Context sweep";
    if(!strcmp(n,"micro")) return "Kernel microbenchmark";
    if(!strcmp(n,"dispatch")) return "Thread dispatch";
    if(!strcmp(n,"streams")) return "Memory streaming";
    if(!strcmp(n,"profile")) return "Stage profiling";
    if(!strcmp(n,"measure")) return "Benchmark controller";
    if(!strcmp(n,"smt")) return "Two-thread inference";
    if(!strcmp(n,"qkv")) return "Grouped QKV projection";
    if(!strcmp(n,"rows4")) return "Four-row matrix kernel";
    if(!strcmp(n,"stages")) return "Inference stage timing";
    if(!strcmp(n,"values")) return "Attention / weighted values";
    if(!strcmp(n,"scores")) return "Attention / score kernel";
    if(!strcmp(n,"vmx")) return "AltiVec inference";
    if(!strcmp(n,"prefetch")) return "Prefetch experiment";
    return "CELL.AI experiment";
}
static const char *role(const char *n) {
    if(!strcmp(n,"sha256sum")) return "Data verification";
    if(!strncmp(n,"sshd",4)) return "Remote session";
    if(!strcmp(n,"ps3fb")) return "Display refresh";
    if(!strcmp(n,"kswapd0")) return "Memory reclaim";
    if(!strcmp(n,"kcompactd0")) return "Memory compaction";
    if(!strcmp(n,"avahi-daemon")) return "Local name discovery";
    if(!strcmp(n,"timeout")) return "Runtime limit";
    if(!strcmp(n,"systemd-journal")) return "System log";
    if(!strcmp(n,"wpa_supplicant")) return "Wireless link";
    if(!strcmp(n,"cellmon")) return "System monitor";
    if(!strcmp(n,"htop")) return "Process viewer";
    if(!strncmp(n,"kworker",7)) return "Kernel worker";
    if(!strncmp(n,"systemd",7)) return "System service";
    if(!strcmp(n,"bash") || !strcmp(n,"sh")) return "Shell";
    return "";
}
static void identify(Task *t) {
    char link[48],exe[512],base[304];
    if(t->rss) {
        snprintf(link,sizeof(link),"/proc/%d/exe",t->pid);
        ssize_t z=readlink(link,exe,sizeof(exe)-1);
        if(z>0 && z<(ssize_t)sizeof(exe)-1) {
            exe[z]=0;
            snprintf(base,sizeof(base),"%s/CELL_AI/bin/",home);
            const char *n=leaf(exe);
            if((home[0] && !strncmp(exe,base,strlen(base))) ||
               !strncmp(exe,"/tmp/cell-lab.",14)) {
                COPY(t->name,n);
                t->ai=!strcmp(n,"measure") ? 1:2;
            }
        }
    }
    COPY(t->role,t->ai?ai_role(t->name):role(t->name));
    if(!t->role[0]) COPY(t->role,t->rss?"User process":"Kernel thread");
}
static void remember(Task *t) {
    if(t->ai!=2) return;
    int i=0;
    while(i<mon.njobs && (mon.jobs[i].pid!=t->pid || mon.jobs[i].start!=t->start)) i++;
    if(i==mon.njobs) {
        if(mon.njobs<JOBS) mon.njobs++;
        memmove(mon.jobs+1,mon.jobs,(mon.njobs-1)*sizeof(Job));
        Job *j=mon.jobs;
        *j=(Job){.pid=t->pid,.start=t->start,.when=time(NULL)};
        COPY(j->name,t->name);
        char path[48],cwd[320],bench[304];
        snprintf(path,sizeof(path),"/proc/%d/cwd",t->pid);
        ssize_t z=readlink(path,cwd,sizeof(cwd)-1);
        snprintf(bench,sizeof(bench),"%s/CELL_AI/benchmarks/run.",home);
        if(z>0 && z<(ssize_t)sizeof(cwd)-1) {
            cwd[z]=0;
            if(!strncmp(cwd,"/tmp/cell-lab.",14) && strstr(cwd,"/results/")) {
                COPY(j->run,leaf(cwd));
                snprintf(j->path,sizeof(j->path),"%s/ppe.json",cwd);
            } else if(home[0] && !strncmp(cwd,bench,strlen(bench))) {
                COPY(j->run,"benchmark");
                snprintf(j->path,sizeof(j->path),"%s/ppe.json",cwd);
            }
        }
        i=0;
    }
    Job *j=mon.jobs+i;
    COPY(t->run,j->run);
    if(t->pct>j->peak) j->peak=t->pct;
}
static int rank_task(const void *pa,const void *pb) {
    const Task *a=pa,*b=pb;
    if(a->ai!=b->ai) return b->ai-a->ai;
    if(a->pct!=b->pct) return a->pct>b->pct?-1:1;
    if(a->rss!=b->rss) return a->rss>b->rss?-1:1;
    return a->pid-b->pid;
}
static void display_worker(Video *v,const Task *t) {
    char path[64],b[2048];
    snprintf(path,sizeof(path),"/proc/%d/schedstat",t->pid);
    if(!readbuf(path,b,sizeof(b)) || sscanf(b,"%llu",&v->fb_ns)!=1) return;
    v->fb_pid=t->pid;
    v->fb_start=t->start;
    snprintf(path,sizeof(path),"/proc/%d/status",t->pid);
    if(!readbuf(path,b,sizeof(b))) return;
    const char *sw=strstr(b,"\nvoluntary_ctxt_switches:");
    if(!sw || sscanf(sw,"\nvoluntary_ctxt_switches: %llu",&v->sleeps)!=1) return;
    // Estimate only the verified single full-screen 1080p, 32 bpp profile.
    if(readbuf("/sys/class/graphics/fb0/virtual_size",b,sizeof(b)) && !strcmp(b,"1920,1080\n") &&
       readbuf("/sys/class/graphics/fb0/bits_per_pixel",b,sizeof(b)) && !strcmp(b,"32\n"))
        v->frame_bytes=1920*1080*4;
}
static void processes(Sample *s,const Sample *prev,double dt) {
    DIR *d=opendir("/proc");
    if(!d) return;
    struct dirent *e;
    while((e=readdir(d))) {
        if(*e->d_name<'1' || *e->d_name>'9') continue;
        int pid=atoi(e->d_name);
        char path[48],buf[1024];
        snprintf(path,sizeof(path),"/proc/%d/stat",pid);
        if(!readbuf(path,buf,sizeof(buf))) continue;
        char *a=strchr(buf,'('),*b=strrchr(buf,')');
        if(!a || !b || b<=a || !b[1] || !b[2] || !b[3]) continue;
        *b=0;
        Task t={.pid=pid,.state=b[2]};
        COPY(t.name,a+1);
        // fields 4..24 in /proc/PID/stat, including comm with embedded ')'.
        char *p=b+4;
        U f[25];
        int i;
        for(i=4;i<=24;i++) {
            char *end;
            f[i]=strtoull(p,&end,10);
            if(end==p) break;
            p=end;
        }
        if(i<=24) continue;
        t.maj=f[12]; t.ticks=f[14]+f[15]; t.threads=(int)f[20];
        t.start=f[22]; t.rss=f[24]*page_kib;
        // PF_KTHREAD. schedstat measures CPU time of the display worker, not GPU time.
        if((f[9]&0x00200000) && !strcmp(t.name,"ps3fb")) display_worker(&s->video,&t);
        t.age=s->uptime-(double)t.start/hz;
        if(t.age<0) t.age=0;
        s->procs++; s->threads+=t.threads;
        const Task *last=NULL;
        if(prev) for(i=0;i<prev->nr;i++) if(prev->tasks[i].pid==pid && prev->tasks[i].start==t.start) {
            last=&prev->tasks[i]; break;
        }
        if(last || (prev && t.age<=dt+.02)) {
            t.pct=100.0*diff(t.ticks,last?last->ticks:0)/hz/dt;
            if(t.pct>200) t.pct=200;
        }
        if(last && (last->rss || !t.rss) && !strncmp(last->name,t.name,15) && last->role[0]) {
            COPY(t.name,last->name); COPY(t.role,last->role); t.ai=last->ai;
        } else identify(&t);
        remember(&t);
        if(s->nr<TASKS) s->tasks[s->nr++]=t;
    }
    closedir(d);
    qsort(s->tasks,s->nr,sizeof(Task),rank_task);
    for(int i=mon.njobs-1;i>=0;i--) {
        Job *j=&mon.jobs[i];
        if(!j->path[0]) continue;
        int k=0;
        while(k<s->nr && (s->tasks[k].pid!=j->pid || s->tasks[k].start!=j->start)) k++;
        if(k==s->nr) {
            if(report(j->path,j->name,j->run)) {
                j->rate=mon.result.rate;
                j->sweep=mon.result.sweep;
            }
            j->path[0]=0;
        }
    }
}

static void find_sensors(const char *root) {
    char base[144],file[192],b[80];
    memset(sensor,0,sizeof(sensor));
    for(int i=0;i<16;i++) {
        snprintf(base,sizeof(base),"%s/hwmon/hwmon%d",root,i);
        snprintf(file,sizeof(file),"%s/name",base);
        if(!readbuf(file,b,sizeof(b))) continue;
        b[strcspn(b,"\n")]=0;
        if(strcmp(b,"ps3sm")) continue;
        // The class number is not stable. Never infer the chip from it.
        for(int ch=1;ch<=2;ch++) {
            snprintf(file,sizeof(file),"%s/temp%d_label",base,ch);
            if(!readbuf(file,b,sizeof(b))) continue;
            b[strcspn(b,"\n")]=0;
            int zone=!strcmp(b,"CELL")?0:!strcmp(b,"RSX")?1:-1;
            if(zone>=0) snprintf(sensor[zone],sizeof(sensor[zone]),"%s/temp%d_input",base,ch);
        }
        return;
    }
    // Keep the original single-Cell fallback for older kernels.
    for(int i=0;i<16 && !sensor[0][0];i++) {
        snprintf(base,sizeof(base),"%s/thermal/thermal_zone%d",root,i);
        snprintf(file,sizeof(file),"%s/type",base);
        if(readbuf(file,b,sizeof(b)) && (strcasestr(b,"cell") || strcasestr(b,"cpu") || strcasestr(b,"ppe")))
            snprintf(sensor[0],sizeof(sensor[0]),"%s/temp",base);
        if(sensor[0][0]) break;
        snprintf(base,sizeof(base),"%s/hwmon/hwmon%d",root,i);
        snprintf(file,sizeof(file),"%s/name",base);
        if(readbuf(file,b,sizeof(b)) && (!strncmp(b,"cell",4) || !strncmp(b,"cbe",3)))
            snprintf(sensor[0],sizeof(sensor[0]),"%s/temp1_input",base);
    }
}
static void thermal(void) {
    char buf[8192];
    for(int i=0;i<2;i++) {
        mon.temp_mc[i]=-1;
        if(!sensor[i][0] || !readbuf(sensor[i],buf,40)) continue;
        char *end;
        long v=strtol(buf,&end,10);
        if(end>buf && (!*end || !strcmp(end,"\n")) && v>=1000 && v<128000)
            mon.temp_mc[i]=(int)v;
    }
    // /dev/kmsg has a private cursor per reader. Never clear the system log.
    if(mon.klog<0) return;
    mon.pending=true;
    for(int i=0;i<256;i++) {
        ssize_t n=read(mon.klog,buf,sizeof(buf)-1);
        if(n<0 && errno==EPIPE) { mon.lost=true; continue; }
        if(n<0 && (errno==EAGAIN || errno==EINTR)) {mon.pending=errno!=EAGAIN; break;}
        if(n<1) { close(mon.klog); mon.klog=-1; break; }
        buf[n]=0;
        char *msg=strchr(buf,';');
        int zone;
        if(msg && sscanf(msg+1,"PS3 Thermal Alert Zone %d",&zone)==1) mon.alert=zone;
    }
}
static void init(void) {
    const char *h=getenv("HOME");
    if(h && *h=='/' && strlen(h)<sizeof(home)) COPY(home,h);
    hz=sysconf(_SC_CLK_TCK);
    page_kib=sysconf(_SC_PAGESIZE)/1024;
    mon.klog=open("/dev/kmsg",O_RDONLY|O_NONBLOCK|O_CLOEXEC);
    find_sensors("/sys/class");
    last_saved();
}
static void cores(Sample *s,const Sample *prev) {
    char b[2048],path[100];
    readbuf("/proc/stat",b,sizeof(b));
    for(int i=0;i<LANES;i++) {
        Lane *c=s->lane+i;
        if(i<PPE) {
            U u,n,k,idle,irq,soft,steal;
            snprintf(path,sizeof(path),"\ncpu%d ",i);
            char *p=strstr(b,path);
            if(!p || sscanf(p+strlen(path),"%llu %llu %llu %llu %llu %llu %llu %llu",
                &u,&n,&k,&idle,&c->wait,&irq,&soft,&steal)!=8) continue;
            c->busy=u+n+k+irq+soft+steal;
            c->total=c->busy+idle+c->wait;
            COPY(c->state,"SMT");
        } else {
            U u,k,idle;
            snprintf(path,sizeof(path),"/sys/devices/system/spu/spu%d/stat",i-PPE);
            if(!readbuf(path,b,sizeof(b)) ||
               sscanf(b,"%11s %llu %llu %llu %llu",c->state,&u,&k,&c->wait,&idle)!=5) continue;
            c->busy=u+k;
            c->total=c->busy+idle+c->wait;
        }
        c->present=true;
        if(!prev || !prev->lane[i].present) continue;
        const Lane *o=prev->lane+i;
        U ticks=diff(c->total,o->total);
        c->pct=part(diff(c->busy,o->busy),ticks);
        if(c->pct>100) c->pct=100;
        c->stall=part(diff(c->wait,o->wait),ticks);
    }
    if(readbuf("/proc/spu_loadavg",b,sizeof(b)))
        sscanf(b,"%lf %*s %*s %d/%d",&s->spu_load,&s->active,&s->contexts);
    if(readbuf("/proc/loadavg",b,sizeof(b)))
        sscanf(b,"%lf %lf %lf %d/",&s->load[0],&s->load[1],&s->load[2],&s->runnable);
    if(prev) s->mhz=prev->mhz;
    else if(readbuf("/proc/cpuinfo",b,sizeof(b))) {
        char *p=strstr(b,"clock");
        if(p && (p=strchr(p,':'))) s->mhz=strtod(p+1,NULL);
    }
}
static void memory(Sample *s) {
    char b[16384];
    if(readbuf("/proc/meminfo",b,sizeof(b))) {
        s->ram=field(b,"MemTotal:"); s->avail=field(b,"MemAvailable:");
        if(s->avail>s->ram) s->avail=s->ram;
        s->cache=field(b,"\nCached:");
    }
    if(readbuf("/proc/vmstat",b,sizeof(b))) {
        s->pin=field(b,"pswpin "); s->pout=field(b,"pswpout ");
        s->maj=field(b,"pgmajfault "); s->oom=field(b,"oom_kill ");
    }
    if(readbuf("/proc/swaps",b,sizeof(b))) {
        for(int i=0;i<2;i++) {
            char *p=strstr(b,i?"/dev/zram0":"/dev/ps3vram");
            if(p) sscanf(p,"%*s %*s %llu %llu",&s->swap[i],&s->used[i]);
        }
    }
    if(readbuf("/sys/block/zram0/mm_stat",b,sizeof(b))) sscanf(b,"%*s %*s %llu",&s->zrphys);
}
static bool cache_stats(Video *v,const char *b) {
    // ps3vram exposes two unsigned 32-bit counters, even on ppc64.
    char *end;
    if(strncmp(b,"hit:",4) || b[4]<'0' || b[4]>'9') return false;
    U hit=strtoull(b+4,&end,10);
    if(strncmp(end,"\nmiss:",6) || end[6]<'0' || end[6]>'9') return false;
    U miss=strtoull(end+6,&end,10);
    if(strcmp(end,"\n") || hit>0xffffffffULL || miss>0xffffffffULL) return false;
    v->hit=hit; v->miss=miss;
    return true;
}
static bool fb_interrupts(Video *v,const char *b) {
    // The IRQ number and the CPU that receives it may change.
    for(const char *p=b,*nl; (nl=strchr(p,'\n')); p=nl+1) {
        const char *end=nl;
        while(end>p && (end[-1]==' ' || end[-1]=='\t')) --end;
        if(end-p<6 || memcmp(end-5,"ps3fb",5) || (end[-6]!=' ' && end[-6]!='\t')) continue;
        const char *q=memchr(p,':',end-p);
        if(!q) return false;
        ++q;
        U sum=0;
        int cpus=0;
        for(;;) {
            while(*q==' ' || *q=='\t') q++;
            if(*q<'0' || *q>'9') break;
            char *next;
            U count=strtoull(q,&next,10);
            if(count>0xffffffffULL || (*next!=' ' && *next!='\t')) return false;
            sum+=count; ++cpus;
            q=next;
        }
        if(!cpus || strncmp(q,"ps3",3) || (q[3]!=' ' && q[3]!='\t')) return false;
        v->irq=sum;
        return true;
    }
    return false;
}
static void video_rates(const Video *v,const Video *prev,double dt) {
    mon.fb_irq=mon.fb_cpu=mon.blit=mon.hits=mon.misses=-1;
    if(v->irq_ok && prev->irq_ok && v->irq>=prev->irq)
        mon.fb_irq=(v->irq-prev->irq)/dt;
    if(v->fb_pid && v->fb_pid==prev->fb_pid && v->fb_start==prev->fb_start && v->fb_ns>=prev->fb_ns) {
        mon.fb_cpu=(v->fb_ns-prev->fb_ns)/1e7/dt;
        // ps3fbd sleeps after a synchronous blit. Lock contention can also
        // put it to sleep, so cap the estimate at the observed IRQ rate.
        if(mon.fb_irq>=0 && v->frame_bytes && v->frame_bytes==prev->frame_bytes && v->sleeps>=prev->sleeps) {
            double rate=(v->sleeps-prev->sleeps)/dt;
            mon.blit=(rate<mon.fb_irq?rate:mon.fb_irq)*v->frame_bytes/1048576.;
        }
    }
    if(v->cache_ok && prev->cache_ok && v->hit>=prev->hit && v->miss>=prev->miss) {
        mon.hits=(v->hit-prev->hit)/dt;
        mon.misses=(v->miss-prev->miss)/dt;
    }
    // One cache miss requests a 256 KiB download. Dirty writebacks are uncounted.
    memmove(mon.vram_read,mon.vram_read+1,(HISTORY-1)*sizeof(double));
    mon.vram_read[HISTORY-1]=mon.misses<0?-1:mon.misses*.25;
}
static void traffic(Sample *s) {
    char b[4096];
    s->video.cache_ok=readbuf("/proc/ps3vram",b,sizeof(b)) && cache_stats(&s->video,b);
    s->video.irq_ok=readbuf("/proc/interrupts",b,sizeof(b)) && fb_interrupts(&s->video,b);
    struct statvfs v;
    if(!statvfs("/",&v)) {
        s->space=(U)v.f_bavail*v.f_frsize;
        s->capacity=(U)v.f_blocks*v.f_frsize;
    }
    if(readbuf("/sys/block/cellr1/stat",b,sizeof(b)) || readbuf("/sys/class/block/cellr1/stat",b,sizeof(b)))
        sscanf(b,"%*s %*s %llu %*s %*s %*s %llu",&s->read,&s->write);
    if(readbuf("/proc/net/dev",b,sizeof(b))) {
        for(int i=0;i<2;i++) {
            char *p=strstr(b,i?"enu2i4:":"eth0:");
            U a,t;
            if(p && sscanf(strchr(p,':')+1,"%llu %*s %*s %*s %*s %*s %*s %*s %llu",&a,&t)==2) {
                s->rx+=a; s->tx+=t;
            }
        }
    }
    bool lan=readbuf("/sys/class/net/eth0/carrier",b,sizeof(b)) && *b=='1';
    bool wifi=readbuf("/sys/class/net/enu2i4/carrier",b,sizeof(b)) && *b=='1';
    COPY(s->link,lan?(wifi?"LAN + WLAN":"ETHERNET"):(wifi?"WI-FI":"OFFLINE"));
}
void sample(void) {
    Sample *old=mon.s, *s=old==frames?frames+1:frames;
    if(!old) init();
    memset(s,0,sizeof(*s));
    s->at=now();
    char b[80];
    if(readbuf("/proc/uptime",b,sizeof(b))) s->uptime=strtod(b,NULL);
    double dt=old?s->at-old->at:1;
    if(dt<=0) dt=1;
    cores(s,old);
    memory(s);
    traffic(s);
    processes(s,old,dt);
    thermal();
    struct rusage ru;
    getrusage(RUSAGE_SELF,&ru);
    s->cpu=(U)(ru.ru_utime.tv_sec+ru.ru_stime.tv_sec)*1000000+ru.ru_utime.tv_usec+ru.ru_stime.tv_usec;
    mon.s=s;
    if(!old) return;
    video_rates(&s->video,&old->video,dt);
    mon.in=diff(s->pin,old->pin)*page_kib/dt; mon.out=diff(s->pout,old->pout)*page_kib/dt;
    mon.faults=diff(s->maj,old->maj)/dt;
    mon.rd=diff(s->read,old->read)*.5/dt; mon.wr=diff(s->write,old->write)*.5/dt;
    mon.rx=diff(s->rx,old->rx)/1024.0/dt; mon.tx=diff(s->tx,old->tx)/1024.0/dt;
    mon.overhead=diff(s->cpu,old->cpu)/10000.0/dt;
    mon.ppe=(s->lane[0].pct+s->lane[1].pct)*.5;
    mon.spu=0;
    for(int i=PPE;i<LANES;i++) mon.spu+=s->lane[i].pct/SPUS;
    mon.ram=part(diff(s->ram,s->avail),s->ram);
    mon.elapsed+=dt;
    if(mon.histlen<HISTORY) mon.histlen++;
    for(int i=0;i<LANES+2;i++) {
        double *p=mon.hist[i];
        memmove(p,p+1,(HISTORY-1)*sizeof(*p));
        p[HISTORY-1]=i<LANES?s->lane[i].pct:(i==LANES?mon.ppe:mon.spu);
    }
}
