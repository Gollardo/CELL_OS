// SPDX-License-Identifier: GPL-2.0-only
// One installed ext4. Offsets are relative to the measured Region 1.
// The last 4 KiB are a transaction record outside the filesystem.
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#ifndef CELL_FULL_FILE_TEST
#include <linux/fs.h>
#include <sys/ioctl.h>
#include <sys/sysmacros.h>
#endif

#define GIB (UINT64_C(1) << 30)
#define SIZE (UINT64_C(620423840) * 512)
#define RECORD (SIZE - 4096)
#define OLD (4 * GIB - 512)
#define SAVE "../R1SAVE.BIN"
#define CHUNK (1 << 20)
static unsigned char data[CHUNK] __attribute__((aligned(4096)));
static unsigned char copy[CHUNK] __attribute__((aligned(4096)));
static unsigned char tail[4096] __attribute__((aligned(4096)));
static unsigned char legacy[4096] __attribute__((aligned(4096)));

static void require(int ok, const char *why)
{
    if (!ok) {
        fprintf(stderr, "STOP: %s\n", why);
        exit(1);
    }
}

static void io(int fd, void *b, size_t n, uint64_t pos, bool write_data)
{
    require(n && pos < SIZE && n <= SIZE-pos && !((pos | n) % 512), "out of Region 1");
    ssize_t r;
    do {
        r = write_data ? pwrite(fd, b, n, pos) : pread(fd, b, n, pos);
    } while (r < 0 && errno == EINTR);
    require(r == (ssize_t)n, write_data ? "write failed or short" : "read failed or short");
}

static void write_verify(int fd, void *b, size_t n, uint64_t pos)
{
    io(fd,b,n,pos,true);
    require(!fsync(fd), "flush failed");
    io(fd,copy,n,pos,false);
    require(!memcmp(copy,b,n), "read-back mismatch");
}

static int regular(const char *file, off_t length, int mode)
{
    struct stat st;
    int fd = open(file,mode|O_CLOEXEC|O_NOFOLLOW,0600);
    require(fd >= 0 && !fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size == length, file);
    return fd;
}

#ifndef CELL_FULL_FILE_TEST
static int device(bool writing)
{
    unsigned ma,mi;
    FILE *f = fopen("/sys/class/block/cellr1/dev","r");
    require(f && fscanf(f,"%u:%u",&ma,&mi)==2, "missing cellr1 dev");
    fclose(f);
    f = fopen("/sys/class/block/cellr1/region_map","r");
    char line[128];
    require(f && fgets(line,sizeof(line),f) && !strcmp(line,"1 1 524304 620423840 1\n"),"region map");
    fclose(f);
    int fd=open("/dev/cellr1",(writing ? O_RDWR : O_RDONLY)|O_EXCL|O_DIRECT|O_NOFOLLOW);
    struct stat st;
    uint64_t bytes;
    int sector,ro;
    require(fd>=0 && !fstat(fd,&st) && S_ISBLK(st.st_mode) && st.st_rdev==makedev(ma,mi)
        && !ioctl(fd,BLKGETSIZE64,&bytes) && bytes==SIZE && !ioctl(fd,BLKSSZGET,&sector)
        && sector==512 && !ioctl(fd,BLKROGET,&ro) && (!writing || !ro), "exclusive full device");
    return fd;
}
#endif

static uint32_t le32(const unsigned char *p)
{
    return p[0] | p[1]<<8 | p[2]<<16 | (uint32_t)p[3]<<24;
}

static void super(int fd, uint32_t blocks)
{
    io(fd,data,4096,0,false);
    unsigned char *s = data+1024;
    require(s[56]==0x53 && s[57]==0xef && le32(s+24)==2 && le32(s+4)==blocks &&
            !le32(s+336) && !(le32(s+96)&0x80) && !memcmp(s+120,"CELLR1ROOT\0",11),
            "unexpected ext4 identity or block count");
}

enum action { SNAPSHOT, COMPARE, RECOVER };
static void transfer(int fd, enum action op)
{
    int image = op==SNAPSHOT ? regular(SAVE,0,O_CREAT|O_EXCL|O_WRONLY) : regular(SAVE,GIB,O_RDONLY);
    for (uint64_t off=0; off<GIB; off+=CHUNK) {
        io(op==SNAPSHOT ? fd : image,data,CHUNK,off,false);
        if (op==COMPARE) {
            io(fd,copy,CHUNK,off,false);
            require(!memcmp(data,copy,CHUNK), "snapshot differs from installed Debian");
        } else io(op==RECOVER ? fd : image,data,CHUNK,off,true);
    }
    if (op!=COMPARE) require(!fsync(op==RECOVER ? fd : image), "snapshot flush");
    require(!close(image), "snapshot close");
}

static bool digest(const char *s)
{
    return strlen(s)==64 && strspn(s,"0123456789abcdef")==64;
}

int main(int argc, char **argv)
{
#ifndef CELL_FULL_FILE_TEST
    if (argc==3 && !strcmp(argv[1],"samples")) {
        int disk=device(false), whole=open(argv[2],O_RDONLY|O_DIRECT|O_NOFOLLOW);
        uint64_t bytes;
        require(whole>=0 && !ioctl(whole,BLKGETSIZE64,&bytes) && bytes==UINT64_C(625142448)*512,
                "whole HDD view");
        const uint64_t points[]={0,4*GIB,128*GIB,256*GIB,RECORD};
        for (size_t i=0;i<sizeof(points)/sizeof(*points);i++) {
            io(disk,data,4096,points[i],false);
            require(pread(whole,copy,4096,524304ULL*512+points[i])==4096 &&
                    !memcmp(data,copy,4096),"region and physical LBA read disagree");
        }
        close(whole);
        close(disk);
        puts("Region 1: five physical samples verified through the final block.");
        return 0;
    }
#endif
    require((argc==3 || argc==4) && digest(argv[2]), "usage or kit hash");
    const char *op=argv[1], *pin=argv[2];
    bool small=!strcmp(op,"small"), ready=!strcmp(op,"ready"), save=!strcmp(op,"save");
    bool begin=!strcmp(op,"begin"), finish=!strcmp(op,"commit"), undo=!strcmp(op,"undo");
    bool writing=begin || finish || undo;
    require((writing && argc==4 && digest(argv[3])) || ((small || ready || save) && argc==3), "operation");
#ifndef CELL_FULL_FILE_TEST
    require(getppid()==1 && isatty(0) && isatty(1), "local maintenance console required");
    int fd=device(writing);
#else
    int fd=regular("disk", SIZE+4096,writing ? O_RDWR : O_RDONLY);
#endif
    snprintf((char *)legacy,sizeof(legacy),"CELL-R1-ROOT/1 %s\n",pin);
    io(fd,data,sizeof(tail),RECORD,false);
    if (small || save || begin) {
        require(memcmp(data,"CELL-R1-FULL/",13)!=0,"dedicated migration already started");
        super(fd,GIB/4096);
        io(fd,data,512,OLD,false);
        require(!memcmp(data,legacy,512),"old root marker missing");
        if (save) transfer(fd,SNAPSHOT);
        if (begin) {
            transfer(fd,COMPARE);
            snprintf((char *)tail,sizeof(tail),"CELL-R1-FULL/2 pending %s %s\n",pin,argv[3]);
            write_verify(fd,tail,sizeof(tail),RECORD);
            memset(data,0,512);
            write_verify(fd,data,512,OLD);
        }
    } else if (ready) {
        snprintf((char *)tail,sizeof(tail),"CELL-R1-FULL/2 ready %s\n",pin);
        require(!memcmp(data,tail,sizeof(tail)), "no complete dedicated installation");
        super(fd,RECORD/4096);
    } else {
        snprintf((char *)tail,sizeof(tail),"CELL-R1-FULL/2 pending %s %s\n",pin,argv[3]);
        require(!memcmp(data,tail,sizeof(tail)),"pending record or Debian snapshot mismatch");
        memset(tail,0,sizeof(tail));
        if (finish) {
            super(fd,RECORD/4096);
            snprintf((char *)tail,sizeof(tail),"CELL-R1-FULL/2 ready %s\n",pin);
        } else {
            // Recover only the pre-migration Debian. Never reconstruct GameOS.
            int ref=regular("after-window.bin",4096,O_RDONLY);
            io(ref,data,4096,0,false);
            close(ref);
            write_verify(fd,data,4096,4*GIB);
            transfer(fd,RECOVER);
            transfer(fd,COMPARE);
            super(fd,GIB/4096);
            write_verify(fd,legacy,512,OLD);
        }
        write_verify(fd,tail,sizeof(tail),RECORD);
    }
    require(!close(fd),"block close failed");
    return 0;
}
