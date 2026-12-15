#include "cellmon.h"
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <stdlib.h>

// 16 colours and the VGA box-drawing repertoire work on the PS3 framebuffer.
enum { FG, LOW, EDGE, TEAL, ICE, PINK, GOLD, GREEN, HOT, WHITE, BLUE, NIGHT, BADGE, TAG, REDTAG, PIX, VIOLET };
enum { LINE=128, LEFT, RIGHT, BOTL, BOTR, VERT, FILL, HALF, DOT, FADE, SHADE };
typedef struct { unsigned char ch, ink; } Pixel;
static Pixel grid[HEIGHT][WIDTH],last[HEIGHT][WIDTH];
static int cols,rows,margin,top;
static const char *style[]={"0;37","0;1;30","0;36","0;1;36","0;1;37","0;1;35","0;1;33",
    "0;1;32","0;1;31","0;37","0;1;34","0;30;46","0;30;42","0;30;43","0;1;37;41","0;35","0;1;34"};
static void put(int x,int y,int c,int ch) {
    if(x>=0 && x<cols && y>=0 && y<rows) grid[y][x]=(Pixel){ch,c};
}
static void line(int x,int y,int n,int c,int ch) {
    for(int i=0;i<n;i++) put(x+i,y,c,ch);
}
static void text(int x,int y,int c,const char *fmt,...) {
    char tmp[384];
    va_list ap; va_start(ap,fmt); vsnprintf(tmp,sizeof(tmp),fmt,ap); va_end(ap);
    for(int i=0;tmp[i];i++) put(x+i,y,c,tmp[i]>=32 && tmp[i]<127?tmp[i]:'?');
}
static int heat(double q) {return q>=95?HOT:q>=80?GOLD:TEAL;}
static void meter(int x,int y,int n,double q,int color) {
    int num=(int)(q*n/100+.5);
    for(int i=0;i<n;i++) {
        if(i%6==5 && n>=23) continue;
        put(x+i,y,i<num?color:LOW,i<num?FILL:FADE);
    }
}
static void box(int x,int y,int w,int h,const char *title,const char *note,int c) {
    line(x,y,w,EDGE,LINE);
    line(x,y+h-1,w,EDGE,LINE);
    for(int i=1;i<h-1;i++) {put(x,y+i,EDGE,VERT); put(x+w-1,y+i,EDGE,VERT);}
    put(x,y,c,LEFT); put(x+w-1,y,c,RIGHT);
    put(x,y+h-1,EDGE,BOTL); put(x+w-1,y+h-1,EDGE,BOTR);
    text(x+2,y,c," %s ",title);
    if(note && (int)(strlen(title)+strlen(note))+10<w) text(x+w-4-(int)strlen(note),y,WHITE," %s ",note);
}
static void stamp(char *dst,size_t cap,time_t t,const char *fmt) {
    struct tm tm;
    localtime_r(&t,&tm);
    strftime(dst,cap,fmt,&tm);
}
static void duration(char *dst,size_t cap,double sec) {
    unsigned long n=(unsigned long)sec;
    if(n>=86400) snprintf(dst,cap,"%lud%02luh",n/86400,(n/3600)%24);
    else snprintf(dst,cap,"%02lu:%02lu:%02lu",n/3600,n/60%60,n%60);
}
static const char *state(char c) {
    switch(c) {
        case 'R':return "RUN";
        case 'S':return "WAIT";
        case 'D':return "I/O";
        case 'I':return "IDLE";
        case 'T':return "STOP";
        case 'Z':return "ZOMB";
        default:return "--";
    }
}
static void rate(char *s,size_t n,double v) {
    if(v>=1024) snprintf(s,n,"%.1f MiB/s",v/1024);
    else snprintf(s,n,"%.1f KiB/s",v);
}
static void temperatures(int x,int y) {
    text(x,y,GOLD,"TEMP");
    for(int i=0;i<2;i++) {
        int col=x+7+18*i;
        text(col,y,i?PINK:TEAL,i?"RSX":"CELL");
        if(mon.temp_mc[i]>=0) text(col+6,y,ICE,"%.1f C",mon.temp_mc[i]/1000.);
        else text(col+6,y,FG,"N/A");
    }
}
static void status(int x,int y,int n) {
    char b[64];
    if(mon.alert>=0) snprintf(b,sizeof(b),"THERMAL ALERT LOGGED  /  ZONE %d",mon.alert);
    else if(mon.s->oom) snprintf(b,sizeof(b),"OOM KILLS SINCE BOOT  %llu",mon.s->oom);
    else if(mon.out>0 || mon.in>0) snprintf(b,sizeof(b),"SWAP I/O  %.0f KiB/s",mon.out+mon.in);
    else if(mon.s->avail<32000) snprintf(b,sizeof(b),"LOW AVAILABLE MEMORY");
    else if(mon.klog<0 || mon.lost) snprintf(b,sizeof(b),"THERMAL LOG INCOMPLETE");
    else if(mon.pending) snprintf(b,sizeof(b),"READING THERMAL LOG");
    else snprintf(b,sizeof(b),"NO THERMAL ALERT IN LOG");
    text(x,y,mon.alert>=0?REDTAG:mon.s->oom || mon.in+mon.out>0 || mon.s->avail<32000?GOLD:FG,
         "%.*s",n,b);
}
static void glyphs(int x,int y,int c,const char *s,int scale) {
    static const char keys[]="0123456789:CEL/MON.";
    static const unsigned char font[][5]={
      {7,5,5,5,7},{2,6,2,2,7},{7,1,7,4,7},{7,1,7,1,7},{5,5,7,1,1},
      {7,4,7,1,7},{7,4,7,5,7},{7,1,1,2,2},{7,5,7,5,7},{7,5,7,1,7},
      {0,2,0,2,0},{15,8,8,8,15},{15,8,14,8,15},{8,8,8,8,15},
      {1,2,2,4,8},{17,27,21,17,17},{15,9,9,9,15},{17,25,21,19,17},{0,0,0,0,2}};
    for(;*s;s++) {
        const char *p=strchr(keys,*s);
        if(!p) continue;
        int n=p-keys,w=n<11 || n==18?3:(n==15 || n==17?5:4);
        for(int j=0;j<5;j++) for(int i=0;i<w;i++)
            if(font[n][j]&(1<<(w-1-i))) line(x+i*scale,y+j,scale,c,FILL);
        x+=(w+1)*scale;
    }
}
static int mast(Sample *s) {
    char now[16],up[24],date[20];
    time_t t=time(NULL);
    stamp(now,sizeof(now),t,"%H:%M:%S"); stamp(date,sizeof(date),t,"%d %b %Y");
    duration(up,sizeof(up),s->uptime);
    if(cols>=140 && rows>=43) {
        int f=cols>=198?2:1, x=2+47*f;
        glyphs(1,0,TEAL,"CELL",f); glyphs(1+20*f,0,PINK,"//",f); glyphs(1+30*f,0,ICE,"MON",f);
        text(x+3,0,TEAL,"CELL.AI   /   PS3");
        text(x+3,2,WHITE,"PPE %.3f GHz   +   6 SPU",s->mhz/1000);
        text(x+3,4,FG,"%s   /   UP %s",date,up);
        glyphs(cols-32*f,0,TEAL,now,f);
        if(cols-32*f-x>69) {
            text(x+42,0,paused?TAG:BADGE,paused?" HOLD ":" LIVE ");
            text(x+42,2,FG,"%s",s->link);
            text(x+42,4,PINK,"PPC64  /  BE");
        }
        return 6;
    }
    text(0,0,NIGHT," CELL//MON ");
    text(12,0,TEAL,"PS3  /  %.3f GHz",s->mhz/1000);
    if(cols>=90) text(36,0,FG,"UP %s",up);
    text(cols-25,0,paused?TAG:BADGE,paused?" HOLD ":" LIVE ");
    text(cols-9,0,ICE,"%s",now);
    return 2;
}
static void spark(int x,int y,int n,int lane,int c) {
    int count=mon.histlen<n?mon.histlen:n;
    for(int i=0;i<n;i++) {
        if(i<n-count) {put(x+i,y,LOW,DOT); continue;}
        double v=mon.hist[lane][HISTORY-n+i];
        put(x+i,y,v>0?c:EDGE,v>=70?FILL:v>=40?SHADE:v>=15?HALF:v>0?'+':'_');
    }
}
static void video(int x,int y,int w,int h) {
    char irq[24]="N/A",cpu[24]="N/A",rd[24]="N/A",blit[24]="N/A";
    if(mon.fb_irq>=0) snprintf(irq,sizeof(irq),"%.1f IRQ/s",mon.fb_irq);
    if(mon.fb_cpu>=0) snprintf(cpu,sizeof(cpu),"%.2f%%",mon.fb_cpu);
    if(mon.misses>=0) snprintf(rd,sizeof(rd),"%.1f MiB/s",mon.misses*.25);
    if(mon.blit>=0) snprintf(blit,sizeof(blit),"%.1f MiB/s",mon.blit);
    if(h==1) {
        text(x,y,GOLD,"RSX");
        text(x+5,y,FG,"BLIT~ %s",blit);
        text(x+25,y,mon.misses>0?GOLD:ICE,"VRAM RD~ %s",rd);
        if(w>=79) text(x+49,y,FG,"FB %s",irq);
        if(w>=98) text(x+66,y,FG,"FB CPU %s",cpu);
        text(x+w-14,y,FG,"GPU busy N/A");
        return;
    }
    box(x,y,w,h,"RSX   /   VIDEO","GPU busy  N/A",GOLD);
    text(x+3,y+1,TEAL,"PS3FB");
    text(x+15,y+1,ICE,"%s",irq);
    text(x+30,y+1,TEAL,"BLIT~ %s",blit);
    if(w>=95 && mon.blit>=0) text(x+53,y+1,FG,"1920 x 1080  /  32 bpp");
    text(x+w-20,y+1,FG,"Driver CPU %s",cpu);
    int row=y+h/2;
    text(x+3,row,GOLD,"VRAM RD~");
    text(x+15,row,mon.misses>0?GOLD:ICE,"%s",rd);
    // Scale to the visible window, never to an assumed RSX throughput ceiling.
    int n=w-56;
    if(n>HISTORY) n=HISTORY;
    double peak=-1;
    for(int i=0;i<n && i<mon.histlen;i++) {
        double v=mon.vram_read[HISTORY-i-1];
        if(v>peak) peak=v;
    }
    for(int i=0;i<n;i++) {
        double v=mon.vram_read[HISTORY-i-1];
        int ch=i>=mon.histlen?DOT:v<0?'-':v==0?'_':v>=.75*peak?FILL:v>=.5*peak?SHADE:v>=.25*peak?HALF:'+';
        put(x+30+n-1-i,row,i>=mon.histlen || v<0?LOW:v>0?GOLD:EDGE,ch);
    }
    if(peak>=0) text(x+w-23,row,FG,"Peak  %.1f MiB/s",peak);
    row=y+h-2;
    text(x+3,row,PINK,"CACHE");
    if(mon.hits<0) text(x+15,row,FG,"N/A");
    else {
        text(x+15,row,FG,"%.0f hits/s",mon.hits);
        text(x+32,row,FG,"%.1f misses/s",mon.misses);
        if(mon.hits+mon.misses>0) text(x+w-16,row,PINK,"Hit %5.1f%%",100*mon.hits/(mon.hits+mon.misses));
        else text(x+w-16,row,FG,"Idle");
    }
}
static void engine(int x,int y,int w,int h) {
    Sample *s=mon.s;
    char tag[60];
    snprintf(tag,sizeof(tag),"PPE %4.1f%%   /   SPU %4.1f%%",mon.ppe,mon.spu);
    int panel=h>=22?7:h>=20?6:0;
    h-=panel;
    box(x,y,w,h,"01   CELL ENGINE",tag,TEAL);
    int hlen=w>=95?24:12, gauge=w-hlen-34;
    text(x+3,y+1,FG,"UNIT       LOAD");
    text(x+19,y+1,FG,"UTILIZATION");
    text(x+w-hlen-12,y+1,FG,"STATE     HISTORY");
    for(int i=0;i<LANES;i++) {
        Lane *a=s->lane+i;
        int c=i<PPE?TEAL:PINK;
        int row=y+2+i+((i>=PPE && h>=14)?1:0);
        text(x+3,row,c,"%s.%d",i<PPE?"PPE":"SPU",i<PPE?i:i-PPE);
        if(!a->present) {text(x+11,row,GOLD,"  N/A"); continue;}
        text(x+10,row,a->pct>=90?GOLD:a->pct>0?ICE:LOW,"%5.1f%%",a->pct);
        meter(x+19,row,gauge,a->pct,c);
        text(x+w-hlen-12,row,a->pct>0?c:FG,"%-6.6s",a->state);
        spark(x+w-hlen-3,row,hlen,i,c);
    }
    if(panel) video(x,y+h,w,panel);
    else video(x+3,y+h-3,w-6,1);
    if(h>=13) {
        text(x+3,y+h-2,FG,"Load   %.2f   %.2f   %.2f",s->load[0],s->load[1],s->load[2]);
        text(x+w-30,y+h-2,PINK,"SPU contexts  %d / %d",s->active,s->contexts);
    }
}
static void graph(int x,int y,int w,int h) {
    int n=w-11;
    char msg[56];
    if(n>HISTORY) n=HISTORY;
    snprintf(msg,sizeof(msg),"%d samples   /   %.1fs",mon.histlen<n?mon.histlen:n,interval_ms*.001);
    box(x,y,w,h,"03   LOAD HISTORY",msg,TEAL);
    text(x+3,y+1,TEAL,"PPE  %5.1f%%",mon.ppe);
    text(x+21,y+1,PINK,"SPU  %5.1f%%",mon.spu);
    text(x+w-26,y+1,FG,"I/O WAIT   %5.1f%%",(mon.s->lane[0].stall+mon.s->lane[1].stall)*.5);
    int height=h-4;
    for(int j=0;j<height;j++) {
        int yy=y+2+j,step=height-j-1;
        if(!j || j==height/2 || !step) text(x+2,yy,FG,"%3d%%",j==0?100:!step?0:50);
        for(int i=0;i<n;i++) {
            int xx=x+8+i;
            if(!step || j==0 || j==height/2 || i%10==0) put(xx,yy,LOW,!step?LINE:DOT);
            if(i<n-mon.histlen) continue;
            double p=mon.hist[LANES][HISTORY-n+i]*height/100;
            double s=mon.hist[LANES+1][HISTORY-n+i]*height/100;
            if(p>step) put(xx,yy,p<=step+1?TEAL:EDGE,p<=step+.5?HALF:p<=step+1?FILL:FADE);
            if(s>step && s<=step+1) put(xx,yy,PINK,s<=step+.5?HALF:FILL);
        }
    }
}
static void ram(int x,int y,int w,int h) {
    Sample *s=mon.s;
    char b[50];
    snprintf(b,sizeof(b),"%.1f MiB available",s->avail/1024.);
    box(x,y,w,h,"04   MEMORY",b,TEAL);
    const char *names[]={"XDR RAM","VRAM SWAP","ZRAM SWAP"};
    double used[]={s->ram-s->avail,s->used[0],s->used[1]},tot[]={s->ram,s->swap[0],s->swap[1]};
    int gap=h>=11?2:1;
    for(int i=0;i<3;i++) {
        int row=y+1+i*gap+(h>=10);
        double pct=tot[i]?100*used[i]/tot[i]:0;
        text(x+3,row,ICE,"%s",names[i]);
        if(!tot[i]) {text(x+15,row,GOLD,"N/A"); continue;}
        meter(x+15,row,w-43,pct,i?PINK:heat(pct));
        text(x+w-26,row,FG,"%5.1f / %5.1f MiB",used[i]/1024,tot[i]/1024);
        text(x+w-8,row,i?PINK:TEAL,"%4.0f%%",pct);
    }
    if(h>=12) text(x+3,y+h-5,FG,"File cache  %.1f MiB    ZRAM physical  %.0f KiB",s->cache/1024.,s->zrphys/1024.);
    text(x+3,y+h-3,mon.in+mon.out>0?GOLD:FG,"Swap in  %.0f KiB/s     out  %.0f KiB/s",mon.in,mon.out);
    text(x+3,y+h-2,mon.faults>0?GOLD:FG,"Major faults  %.1f/s",mon.faults);
    text(x+w-19,y+h-2,s->oom?HOT:FG,"OOM kills  %llu",s->oom);
}
static void neural(int x,int y,int w,int h) {
    Sample *s=mon.s;
    Task *a=s->nr && s->tasks[0].ai?&s->tasks[0]:NULL;
    Result *r=&mon.result;
    bool large=h>=20;
    char b[70]="",when[40]="",age[20];
    box(x,y,w,h,"02   NEURAL WORKLOAD","CELL.AI",PINK);
    int row=y+1+large;
    if(a) {
        text(x+3,row,a->pct>0?BADGE:TAG," %s ",a->pct>0?"ACTIVE":"LOADED");
        text(x+14,row,ICE,"%.27s",a->role);
        text(x+3,row+1,PINK,"%.22s",a->name);
        text(x+27,row+1,FG,"%.*s",w-30,a->run);
        duration(age,sizeof(age),a->age);
        text(x+3,row+2,FG,"PID %d    %d thread%s    %5.1f%%    %s",a->pid,a->threads,a->threads==1?"":"s",a->pct,age);
        if(large) text(x+3,row+3,FG,"RSS %.1f MiB   /   major faults %llu   /   %s",a->rss/1024.,a->maj,state(a->state));
    } else {
        text(x+3,row,NIGHT," STANDBY ");
        text(x+14,row,ICE,"Waiting for a CELL.AI job");
        text(x+3,row+2,FG,"Tracking inference, chat and lab runs");
    }
    int hr=y+(large?7:5);
    line(x+2,hr,w-4,LOW,LINE);
    text(x+3,hr,PINK," LAST REPORT ");
    if(r->when) {
        stamp(when,sizeof(when),r->when,"%d %b %H:%M:%S");
        text(x+w-21,hr,FG," %s ",when);
        if(large && w>=68 && r->rate<1000) {
            snprintf(b,sizeof(b),"%.2f",r->rate);
            int scale=w>=88?2:1, label=x+4+25*scale;
            glyphs(x+3,hr+2,PINK,b,scale);
            text(label,hr+2,ICE,"%s",r->sweep?"positions / sec":"tokens / sec");
            text(label,hr+4,FG,"%d %s   /   %.2f s",r->n,r->sweep?"positions":"tokens",r->wall);
            if(r->sweep) text(label,hr+6,TEAL,"Forward pass   %.1f MiB peak",r->peak);
            else text(label,hr+6,TEAL,"First token   %.3f s",r->first);
            text(x+3,hr+8,ICE,"%.*s  /  %.*s",w>84?30:20,r->name,w>84?39:28,r->run);
        } else {
            text(x+3,hr+1,PINK,"%.2f %s   /   %.2f s",r->rate,r->sweep?"pos/s":"tok/s",r->wall);
            text(x+3,hr+2,FG,"%.*s   /   %.*s",17,r->name,w-28,r->run);
            if(!r->sweep) text(x+3,hr+3,FG,"First token  %.3f s  /  %d tokens",r->first,r->n);
            else text(x+3,hr+3,FG,"Context   %d positions",r->n);
        }
    } else text(x+3,hr+2,FG,"Waiting for a completed run");
    int q=hr+(large && w>=68?10:4);
    if(q<y+h-2) {
        text(x+3,q,PINK,"RECENT JOBS");
        if(!mon.njobs) text(x+18,q,LOW,"none sampled");
        for(int i=0;i<mon.njobs && q+i+1<y+h-1;i++) {
            Job *j=mon.jobs+i;
            stamp(when,sizeof(when),j->when,"%H:%M:%S");
            text(x+3,q+1+i,FG,"%s  %-18.18s",when,j->name);
            if(w>=68 && j->rate>0) text(x+34,q+1+i,PINK,"%7.2f %s",j->rate,j->sweep?"pos/s":"tok/s");
            if(w>=88) text(x+51,q+1+i,FG,"%.*s",w-70,j->run);
            text(x+w-17,q+1+i,TEAL,"peak %5.1f%%",j->peak);
        }
    }
}
static void tasks(int x,int y,int w,int h) {
    Sample *s=mon.s;
    char b[64];
    snprintf(b,sizeof(b),"%d processes   /   %d threads",s->procs,s->threads);
    box(x,y,w,h,"05   ACTIVE TASKS",b,PINK);
    int n=w>=106?25:w>=81?18:13;
    bool detail=w>=84;
    int z=x+w-(detail?47:32);
    int yy=y+1+(h>=15);
    text(x+3,yy,TEAL,"   PID   PROGRAM");
    if(z-x-n>=22) text(x+12+n,yy,TEAL,"WORK");
    text(z,yy,TEAL,"STATE    THR    CPU %%   MiB");
    if(detail) text(z+32,yy,TEAL," ELAPSED");
    int k=0;
    for(int i=0;i<s->nr && yy<y+h-2;i++) {
        const Task *t=s->tasks+i;
        if(!t->rss && t->pct<.1) continue;
        ++yy; k++;
        char dur[24];
        duration(dur,sizeof(dur),t->age);
        text(x+3,yy,FG,"%6d",t->pid);
        text(x+12,yy,t->ai?PINK:t->pct>=.1?ICE:FG,"%.*s",n-1,t->name);
        if(z-x-n>=22) text(x+12+n,yy,t->ai?ICE:FG,"%.*s",z-x-13-n,t->role);
        text(z,yy,t->state=='R'?GREEN:FG,"%-4s    %4d",state(t->state),t->threads);
        text(z+14,yy,t->pct>70?GOLD:t->pct>0?TEAL:LOW,"%6.1f",t->pct);
        text(z+21,yy,FG,"%6.1f",t->rss/1024.);
        if(detail) text(z+32,yy,FG,"%8s",dur);
    }
    if(!k) text(x+3,yy+1,LOW,"No activity");
}
static void io(int x,int y,int w,int h) {
    Sample *s=mon.s;
    char a[28],b[28];
    box(x,y,w,h,"06   SYSTEM",s->link,TEAL);
    int row=y+1+(h>=15);
    temperatures(x+3,row);
    status(x+3,++row,w-6);
    int gap=h>=15?2:1;
    row+=gap;
    if(h>=12) {
        line(x+2,row,w-4,LOW,LINE);
        text(x+3,row,TEAL," TRANSFER "); row+=gap;
    }
    rate(a,sizeof(a),mon.rd); rate(b,sizeof(b),mon.wr);
    text(x+3,row,ICE,"HDD");
    text(x+10,row,FG,"R  %12s   W  %12s",a,b);
    row+=gap;
    rate(a,sizeof(a),mon.rx); rate(b,sizeof(b),mon.tx);
    text(x+3,row,ICE,"NET");
    text(x+10,row,FG,"RX %12s   TX %12s",a,b);
    if(row+gap<y+h-2) {
        row+=gap;
        text(x+3,row,FG,"HDD free  %.1f / %.1f GiB",s->space/1073741824.,s->capacity/1073741824.);
    }
    if(row+gap<y+h-2) text(x+3,row+gap,FG,"Running  %d   /   SPU load  %.2f",s->runnable,s->spu_load);
    text(x+3,y+h-2,TEAL,"Monitor CPU   %.2f%%",mon.overhead);
}
static void compact(int y) {
    Sample *s=mon.s;
    int w=cols/2,sz=w-19;
    char a[32],b[32],c[24];
    for(int i=0;i<LANES;i++) {
        int xx=i%2*w, yy=y+i/2,ink=i<PPE?TEAL:PINK;
        text(xx,yy,ink,"%s.%d",i<PPE?"PPE":"SPU",i<PPE?i:i-PPE);
        if(!s->lane[i].present) {text(xx+7,yy,LOW,"N/A"); continue;}
        meter(xx+7,yy,sz,s->lane[i].pct,ink);
        text(xx+w-10,yy,ICE,"%5.1f%%",s->lane[i].pct);
    }
    temperatures(0,y+4);
    y+=5;
    text(0,y,TEAL,"PPE");
    spark(5,y,cols-27,LANES,TEAL);
    text(cols-20,y,FG,"SPU active  %d / %d",s->active,s->contexts);
    y++;
    text(0,y,ICE,"RAM  %.0f/%.0f MiB", (s->ram-s->avail)/1024.,s->ram/1024.);
    text(21,y,PINK,"VRAM %.0f/%.0f",s->used[0]/1024.,s->swap[0]/1024.);
    text(38,y,PINK,"ZRAM %.0f/%.0f",s->used[1]/1024.,s->swap[1]/1024.);
    ++y;
    text(0,y,mon.in+mon.out?GOLD:FG,"Swap in/out %.0f/%.0f KiB/s",mon.in,mon.out);
    status(cols-36,y,35);
    video(0,y+1,cols,1);
    y+=2;
    Task *t=s->nr && s->tasks[0].ai?&s->tasks[0]:NULL;
    text(0,y,t?TAG:NIGHT," CELL.AI ");
    if(t) text(11,y,ICE,"%.16s  /  %.24s  %5.1f%%",t->name,t->role,t->pct);
    else text(11,y,FG,"Standby   /   waiting for inference");
    Result *r=&mon.result;
    text(0,++y,PINK,"LAST RUN");
    if(r->when) {
        stamp(c,sizeof(c),r->when,"%d %b %H:%M");
        text(11,y,ICE,"%.2f %s  /  %.2f s  /  %.13s  %s",r->rate,r->sweep?"pos/s":"tok/s",r->wall,r->name,c);
    } else text(11,y,FG,"No report yet");
    rate(a,sizeof(a),mon.rd+mon.wr); rate(b,sizeof(b),mon.rx+mon.tx);
    text(0,++y,TEAL,"HDD %s    NET %s    %s",a,b,s->link);
    if(rows>=30) {
        ++y; int h=(rows-y-9)/2;
        if(h>=6) {graph(0,y,cols>168?168:cols,h);y+=h;}
    }
    if(rows-y-2>=5) tasks(0,y+1,cols,rows-y-2);
}
static void draw(bool reset,bool snapshot,bool plain) {
    static const char *shape[]={"─","┌","┐","└","┘","│","█","▄","·","░","▓"};
    static const char alt[]="-++++|#_.:=";
    int attr=-1;
    if(reset && !snapshot) fputs("\033[0m\033[2J",stdout);
    for(int y=0;y<rows;y++) {
        int next=-1;
        for(int x=0;x<cols;x++) {
            Pixel g=grid[y][x],old=last[y][x];
            if(!snapshot && ((!reset && g.ch==old.ch && g.ink==old.ink) || (reset && !g.ch))) continue;
            if(!snapshot && x!=next) printf("\033[%d;%dH",y+top+1,x+margin+1);
            next=x+1;
            if(!plain && attr!=g.ink) {printf("\033[%sm",style[g.ink]);attr=g.ink;}
            if(g.ch<128) putchar(g.ch?g.ch:' ');
            else if(ascii_only) putchar(alt[g.ch-LINE]);
            else fputs(shape[g.ch-LINE],stdout);
        }
        if(snapshot) putchar('\n');
    }
    if(!plain) fputs("\033[0m",stdout);
    fflush(stdout);
    memcpy(last,grid,sizeof(grid));
}
void render(int width,int height,bool reset,bool snapshot,bool plain) {
    int w=width-(snapshot?0:1);
    cols=w>=206?w-6:w;
    rows=height>=48?height-2:height;
    if(cols>WIDTH) cols=WIDTH;
    if(rows>HEIGHT) rows=HEIGHT;
    margin=(width-cols)/2; top=(height-rows)/2;
    memset(grid,0,sizeof(grid));
    if(cols<70 || rows<20) {
        text(0,0,TEAL,"CELL//MON   Need 71 x 20   [Q] quit");
        draw(reset,snapshot,plain); return;
    }
    Sample *s=mon.s;
    int header=mast(s);
    int avail=rows-header-2;
    if(cols>=128 && avail>=32) {
        int split=cols*55/100, right=split+2,rw=cols-right;
        int a=avail>=45?22:avail>=42?20:avail>=36?15:13;
        int b=(avail-a)*43/100;
        if(b<8) b=8;
        if(b>15) b=15;
        int d=avail-a-b;
        engine(0,header,split,a);
        neural(right,header,rw,a);
        graph(0,header+a,split,b);
        ram(right,header+a,rw,b);
        tasks(0,header+a+b,split,d);
        io(right,header+a+b,rw,d);
    } else compact(header);
    if(snapshot) text(0,rows-1,TEAL," CELL//MON   /   SNAPSHOT    %.1f s",interval_ms*.001);
    else {
        text(0,rows-1,NIGHT," Q ");
        text(4,rows-1,FG,"Quit    SPACE  %s    +/-  Rate    A  ASCII",paused?"Resume":"Pause");
        text(cols-17,rows-1,TEAL,"REFRESH  %.1f s",interval_ms*.001);
    }
    if(cols>=116) text(cols/2-9,rows-1,LOW,"100%% CPU = 1 SMT thread");
    if(cols>=160) text(cols-48,rows-1,FG,"cell-ai.local");
    if(mon.alert>=0) text(1,rows-1,REDTAG," THERMAL ALERT LOGGED  /  ZONE %d    Q  QUIT ",mon.alert);
    draw(reset,snapshot,plain);
}
