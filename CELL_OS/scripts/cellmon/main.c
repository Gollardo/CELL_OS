#define _GNU_SOURCE
#include "cellmon.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <sys/ioctl.h>
#include <sys/resource.h>
#include <termios.h>
#include <unistd.h>

static struct termios original;
static volatile sig_atomic_t done,resize;
static bool interactive;
int interval_ms=1000;
bool paused,ascii_only;
static const int speeds[]={500,1000,2000,5000};
static void on_sig(int sig) {
    if(sig==SIGWINCH) resize=1;
    else done=1;
}
static void finish(void) {
    if(interactive) {
        tcsetattr(STDIN_FILENO,TCSANOW,&original);
        fputs("\033[0m\033[?25h\033[H\033[2J\033[?1049l",stdout);
        fflush(stdout);
        interactive=false;
    }
}
static void usage(void) {
    puts("cellmon [-d 0.5|1|2|5] [--ascii] [--once | --plain] [--size COLSxROWS] [--frames N] [--stats]\n"
         "Q quits, Space freezes, +/- changes refresh speed, A switches drawing mode.\n"
         "PPE = two SMT threads. SPU = user + system time on six accelerators.\n"
         "RSX: BLIT~ estimates display copies, VRAM RD~ estimates cache fills.\n"
         "Driver CPU is ps3fb worker CPU time. Hardware GPU busy is unavailable.\n"
         "One busy thread = 100% CPU per task. LAST REPORT is a completed inference or context run.");
}
// A preceding shell can contribute to ru_maxrss across exec. Use this image's
// own high-water mark when available. Only read status once, on --stats exit.
static long peak_kib(long fallback) {
    FILE *f=fopen("/proc/self/status","r");
    if(!f) return fallback;
    char line[256];
    long k;
    while(fgets(line,sizeof(line),f)) {
        if(sscanf(line,"VmHWM: %ld kB",&k)==1) {fallback=k; break;}
    }
    fclose(f);
    return fallback;
}
int main(int argc,char **argv) {
    int width=0,height=0,limit=0,speed=1;
    bool once=false,plain=false,stats=false;
    for(int i=1;i<argc;i++) {
        if(!strcmp(argv[i],"--once")) once=true;
        else if(!strcmp(argv[i],"--plain")) {plain=once=ascii_only=true;}
        else if(!strcmp(argv[i],"--ascii")) ascii_only=true;
        else if(!strcmp(argv[i],"--stats")) stats=true;
        else if(!strcmp(argv[i],"--size") && i+1<argc) {
            if(sscanf(argv[++i],"%dx%d",&width,&height)!=2 || width<1 || height<1 || width>1000 || height>500) return 2;
        } else if(!strcmp(argv[i],"--frames") && i+1<argc) {
            limit=atoi(argv[++i]); if(limit<1) return 2;
        } else if(!strcmp(argv[i],"-d") && i+1<argc) {
            double sec=atof(argv[++i]);
            for(speed=0;speed<4 && speeds[speed]*.001!=sec;speed++) {}
            if(speed>3) {usage(); return 2;}
        } else { usage(); return strcmp(argv[i],"--help") && strcmp(argv[i],"-h")?2:0; }
    }
    interval_ms=speeds[speed];
    bool terminal=isatty(STDIN_FILENO) && isatty(STDOUT_FILENO);
    if(!terminal && !limit && !once) once=plain=ascii_only=true;
    if(once) limit=1;
    (void)nice(10);
    static char output[32768];
    setvbuf(stdout,output,_IOFBF,sizeof(output));
    double start=now();
    if(terminal && !once) {
        struct sigaction sa={0}; sigemptyset(&sa.sa_mask); sa.sa_handler=on_sig;
        int signals[]={SIGWINCH,SIGINT,SIGHUP,SIGTERM,SIGQUIT,SIGTSTP,SIGPIPE};
        for(size_t i=0;i<sizeof(signals)/sizeof(*signals);i++) sigaction(signals[i],&sa,NULL);
        if(tcgetattr(0,&original)) return 1;
        struct termios raw=original;
        raw.c_lflag&=~(ECHO|ICANON);
        raw.c_cc[VMIN]=1; raw.c_cc[VTIME]=0;
        if(tcsetattr(0,TCSANOW,&raw)) return 1;
        interactive=true;
        atexit(finish);
        fputs("\033[?1049h\033[?25l\033[0m\033[2J\033[H",stdout);
        fflush(stdout);
    }
    sample();
    bool reset=true,paint=false;
    int count=0;
    double next=now()+(once?interval_ms*.001:.25);
    while(!done) {
        double left=next-now();
        if(!paused && left<=0) {
            sample(); next=mon.s->at+interval_ms*.001; paint=true; count++;
        }
        if(resize) {resize=0;reset=true;paint=true;}
        if(paint) {
            struct winsize sz={0};
            if(!width) ioctl(1,TIOCGWINSZ,&sz);
            int w=width?width:sz.ws_col?sz.ws_col:120;
            int h=height?height:sz.ws_row?sz.ws_row:30;
            render(w,h,reset,once,plain);
            if(ferror(stdout) || (limit && count>=limit)) break;
            paint=reset=false;
        }
        int ms=(int)((next-now())*1000)+1;
        struct pollfd in={.fd=interactive?0:-1,.events=POLLIN};
        int rc=poll(&in,1,paused?-1:ms<0?0:ms);
        if(rc<0 && errno!=EINTR) break;
        if(rc<1) continue;
        if(in.revents&(POLLHUP|POLLERR|POLLNVAL)) break;
        char key;
        if(read(0,&key,1)!=1 || key=='q' || key=='Q' || key==27) break;
        if(key=='a'||key=='A') {ascii_only=!ascii_only;reset=paint=true;}
        if(key==' ') {
            paused=!paused;
            if(!paused) {sample();next=now()+.25;}
            paint=true;
        }
        if(key=='+'||key=='='||key=='-') {
            if(key=='-' && speed<3) speed++;
            if(key!='-' && speed>0) speed--;
            interval_ms=speeds[speed];next=now()+interval_ms*.001;paint=true;
        }
    }
    finish();
    if(stats) {
        struct rusage ru; getrusage(RUSAGE_SELF,&ru);
        double cpu=ru.ru_utime.tv_sec+ru.ru_stime.tv_sec+(ru.ru_utime.tv_usec+ru.ru_stime.tv_usec)/1e6;
        double wall=now()-start;
        fprintf(stderr,"samples=%d wall=%.2fs CPU=%.4fs (%.3f%% of one thread) maxRSS=%ld KiB\n",count,wall,cpu,100*cpu/wall,peak_kib(ru.ru_maxrss));
    }
    return 0;
}
