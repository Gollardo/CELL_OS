// Native, offline checks. Include the implementation to exercise private parsers.
#include "../scripts/cellmon/sample.c"
#include "../scripts/cellmon/ui.c"
#include <assert.h>

int interval_ms=1000;
bool paused,ascii_only;

static void reports(void) {
    char dir[]="/tmp/cellmon.test.XXXXXX",file[96];
    assert(mkdtemp(dir));
    snprintf(file,sizeof(file),"%s/ppe.json",dir);
    FILE *f=fopen(file,"w");
    assert(f);
    fputs("{\"generated\":16,\"ttft_s\":0.5,\"decode_tps\":8.25,\"wall_s\":2.5,"
          "\"nonfinite\":0,\"maxrss_kib\":65536}\n",f);
    assert(!fclose(f));
    assert(report(file,"cell","fixture"));
    assert(mon.result.n==16 && mon.result.rate==8.25 && !mon.result.sweep);
    assert(mon.result.peak==64 && mon.result.first==.5 && mon.result.wall==2.5);
    const char *invalid[]={
        "{\"generated\":8,\"decode_tps\":1,\"wall_s\":8,\"nonfinite\":1}",
        "{\"generated\":8,\"decode_tps\":1,\"wall_s\":8,",
        "{\"generated\":8,\"decode_tps\":NaN,\"wall_s\":8}",
        "{\"forward_s\":[0.05,0.05]}",
        "{\"forward_s\":[-1,2]}",
    };
    for(size_t i=0;i<sizeof(invalid)/sizeof(*invalid);i++) {
        f=fopen(file,"w"); assert(f);
        fputs(invalid[i],f);
        assert(!fclose(f));
        assert(!report(file,"bad","partial") && mon.result.rate==8.25);
    }
    f=fopen(file,"w"); assert(f);
    fputs("{\"maxrss_kib\":64512,\"forward_s\":[",f);
    for(int i=0;i<256;i++) fprintf(f,"%s0.03125",i?",":"");
    fputs("]}\n",f);
    assert(!fclose(f));
    assert(report(file,"context-ref","fixture"));
    assert(mon.result.sweep && mon.result.rate==32 && mon.result.wall==8 && mon.result.n==256);
    assert(!unlink(file) && !rmdir(dir));
}

static void alerts(void) {
    int fd[2];
    assert(!pipe(fd));
    mon.klog=fd[0];
    assert(fcntl(fd[0],F_SETFL,O_NONBLOCK)==0);
    const char msg[]="6,1,123,-;PS3 Thermal Alert Zone 2\n";
    assert(write(fd[1],msg,sizeof(msg)-1)==(ssize_t)sizeof(msg)-1);
    thermal();
    assert(mon.alert==2 && !mon.pending && mon.temp_mc[0]==-1 && mon.temp_mc[1]==-1);
    thermal();
    assert(mon.alert==2);
    close(fd[1]); close(fd[0]);
    mon.klog=-1; mon.alert=-1;
}

static bool visible(const char *query) {
    char ln[WIDTH+1];
    for(int j=0;j<rows;j++) {
        for(int i=0;i<cols;i++) ln[i]=grid[j][i].ch?grid[j][i].ch:' ';
        ln[cols]=0;
        if(strstr(ln,query)) return true;
    }
    return false;
}
static void fixture(const char *folder,const char *name,const char *value) {
    char file[256];
    snprintf(file,sizeof(file),"%s/%s",folder,name);
    if(!value) { assert(!unlink(file)); return; }
    FILE *f=fopen(file,"w");
    assert(f && fputs(value,f)>=0 && !fclose(f));
}
static void sensors(void) {
    char root[]="/tmp/cellmon.hwmon.XXXXXX",dir[100],hw[150];
    assert(mkdtemp(root));
    snprintf(dir,sizeof(dir),"%s/hwmon",root);
    snprintf(hw,sizeof(hw),"%s/hwmon7",dir);
    assert(!mkdir(dir,0700) && !mkdir(hw,0700));
    fixture(hw,"name","unrelated\n");
    fixture(hw,"temp1_label","RSX\n"); fixture(hw,"temp1_input","59500\n");
    fixture(hw,"temp2_label","CELL\n"); fixture(hw,"temp2_input","63285\n");
    find_sensors(root); thermal();
    assert(mon.temp_mc[0]==-1 && mon.temp_mc[1]==-1);
    fixture(hw,"name","ps3sm\n");
    find_sensors(root); thermal();
    assert(mon.temp_mc[0]==63285 && mon.temp_mc[1]==59500);
    mon.s=frames;
    render(240,67,true,false,false);
    assert(visible("CELL  63.3 C") && visible("RSX   59.5 C"));
    fixture(hw,"temp2_input","65000junk\n");
    thermal();
    render(80,24,true,false,false);
    assert(visible("CELL  N/A") && visible("RSX   59.5 C"));
    fixture(hw,"temp1_input",NULL); fixture(hw,"temp2_input","128000\n");
    thermal();
    assert(mon.temp_mc[0]==-1 && mon.temp_mc[1]==-1);
    fixture(hw,"temp2_input",NULL); fixture(hw,"temp1_label",NULL);
    fixture(hw,"temp2_label",NULL); fixture(hw,"name",NULL);
    assert(!rmdir(hw) && !rmdir(dir) && !rmdir(root));
    find_sensors(root);
}
static void video_counters(void) {
    Video v={.fb_pid=40,.fb_start=20,.fb_ns=90000000,.sleeps=180,.frame_bytes=8294400};
    Video old={.cache_ok=true,.hit=10,.miss=2,.irq_ok=true,.irq=100,
               .fb_pid=40,.fb_start=20,.fb_ns=10000000,.sleeps=50,.frame_bytes=8294400};
    assert(!fb_interrupts(&v," 44:    600 0 ps3 39 Edge ps3fb2\n"));
    assert(!fb_interrupts(&v," 44:    600 0 ps3 39 Edge ps3fb"));
    assert(!fb_interrupts(&v," 44:     x 0 ps3 39 Edge ps3fb\n"));
    v.irq_ok=fb_interrupts(&v,"    CPU0   CPU1\n 37: 999 2 ps3 32 Edge spu\n"
                   " 63:    200   20  ps3 39 Edge      ps3fb   \n 64: 2 0 ps3 40 Edge ps3disk\n");
    assert(v.irq_ok && v.irq==220);
    assert(!cache_stats(&v,"hit:10\nmiss:"));
    assert(!cache_stats(&v,"hit:-1\nmiss:10\n"));
    assert(!cache_stats(&v,"hit:4294967296\nmiss:0\n"));
    assert(!cache_stats(&v,"hit:40\nmiss:10x\n"));
    v.cache_ok=cache_stats(&v,"hit:74\nmiss:18\n");
    assert(v.cache_ok);
    video_rates(&v,&old,2);
    assert(mon.misses==8 && mon.hits==32 && mon.vram_read[HISTORY-1]==2);
    assert(mon.fb_cpu==4 && mon.fb_irq==60);
    assert(mon.blit==60*8294400./1048576);
    render(240,67,true,false,false);
    assert(visible("60.0 IRQ/s") && visible("4.00%") && visible("2.0 MiB/s"));
    assert(visible("Hit  80.0%") && visible("GPU busy  N/A") && visible("BLIT~ 474.6 MiB/s"));
    video_rates(&v,&v,1);
    render(240,67,true,false,false);
    assert(visible("Peak  2.0 MiB/s") && visible("Idle") && mon.misses==0);
    v.sleeps=80;
    video_rates(&v,&old,2);
    assert(mon.blit==15*8294400./1048576);
    v.frame_bytes=0;
    video_rates(&v,&old,2);
    assert(mon.blit<0 && mon.fb_irq==60);
    old.fb_start++;
    video_rates(&old,&v,1);
    assert(mon.fb_cpu<0 && mon.blit<0 && mon.fb_irq<0 && mon.hits<0 && mon.misses<0);
    video_rates(&v,&(Video){0},1);
    render(80,24,true,false,false);
    assert(visible("FB N/A") && visible("VRAM RD~ N/A") && visible("GPU busy N/A"));
}

static void display(void) {
    assert(freopen("/dev/null","w",stdout));
    Sample *s=mon.s=frames;
    s->ram=210000; s->avail=96000; s->zrphys=20480;
    s->swap[0]=250000; s->swap[1]=130000;
    s->mhz=3192; s->nr=2;
    mon.histlen=HISTORY;
    for(int i=0;i<LANES;i++) {
        s->lane[i].present=true;
        s->lane[i].pct=25+i*10;
    }
    for(int i=0;i<HISTORY;i++) mon.hist[LANES][i]=i%101;
    s->tasks[0]=(Task){.name="other",.rss=1036,.pct=109};
    s->tasks[1]=(Task){.name="context-ref",.role="Context sweep",.threads=1,.ai=2,.pid=42,.pct=98,.rss=65536};
    qsort(s->tasks,2,sizeof(Task),rank_task);
    assert(s->tasks[0].pid==42);
    remember(s->tasks);
    s->tasks[0].pct=58; remember(s->tasks);
    assert(mon.njobs==1 && mon.jobs[0].peak==98);
    mon.jobs[0].sweep=true; mon.jobs[0].rate=32;
    int widths[]={35,70,71,80,95,120,128,129,140,159,182,199,206,240,320};
    int heights[]={10,20,24,30,35,36,39,42,43,48,50,53,60,67,90};
    for(size_t i=0;i<sizeof(widths)/sizeof(*widths);i++) {
        for(size_t j=0;j<sizeof(heights)/sizeof(*heights);j++) {
            render(widths[i],heights[j],true,false,false);
            if(cols<70 || rows<20) { assert(visible("Need")); continue; }
            assert(visible("PPE.0") && visible("SPU.5") && visible("TEMP"));
            assert(visible("VRAM RD~") && visible("GPU busy"));
            assert(visible("context-ref"));
            assert(visible("pos/s") || visible("positions / sec"));
            if(widths[i]==240 && heights[j]==67) {
                assert(visible("ZRAM physical  20 KiB") && visible("32.00 pos/s"));
                assert(visible("1 thread ") && !visible("1 threads"));
            }
            render(widths[i],heights[j],false,false,false);
        }
    }
    mon.alert=1;
    render(80,24,true,true,true);
    assert(visible("THERMAL ALERT LOGGED  /  ZONE 1"));
}

int main(void) {
    assert(diff(10,12)==0 && part(2,8)==25 && !part(1,0));
    assert(!strcmp(ai_role("scores"),"Attention / score kernel"));
    assert(!strcmp(ai_role("context-ref"),"Context / reference"));
    assert(!strcmp(ai_role("trace-vmx"),"Logit verification"));
    assert(!strcmp(ai_role("cell-chat"),"TinyStories / chat"));
    assert(!strcmp(role("cellmon"),"System monitor"));
    char cleaned[30];
    COPY(cleaned,"bad\033[2J\n");
    assert(!strcmp(cleaned,"bad?[2J?"));
    reports(); alerts(); display(); sensors(); video_counters();
    fprintf(stderr,"cellmon: reports, alerts, ranking, layouts, dual sensors and RSX counters passed\n");
}
