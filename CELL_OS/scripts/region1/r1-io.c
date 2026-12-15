// SPDX-License-Identifier: GPL-2.0-only
// Owner-console maintenance for a fixed 4 GiB view. All offsets are relative.
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdbool.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#ifndef CELL_R1_FILE_TEST
#include <linux/fs.h>
#include <sys/ioctl.h>
#include <sys/sysmacros.h>
#endif

#define GIB (UINT64_C(1) << 30)
#define WINDOW (4 * GIB)
#define SECTOR 512
#define LAST (WINDOW - SECTOR)
#define CHUNK (1024 * 1024)
static unsigned char source[CHUNK] __attribute__((aligned(4096)));
static unsigned char target[CHUNK] __attribute__((aligned(4096)));
static unsigned char original[4096] __attribute__((aligned(4096)));
static unsigned char marker[4096] __attribute__((aligned(4096)));

static int error(const char *msg) { fprintf(stderr, "CELL R1: %s\n", msg); return -1; }

static int exact(int fd, void *data, size_t n, uint64_t pos, bool write_data)
{
	unsigned char *p = data;
	while (n) {
		ssize_t used = write_data ? pwrite(fd, p, n, pos) : pread(fd, p, n, pos);
		if (used < 0 && errno == EINTR) continue;
		if (used <= 0) return error(write_data ? "short or failed write" : "short or failed read");
		pos += used;
		p += used;
		n -= used;
	}
	return 0;
}

static int input(const char *name, uint64_t size)
{
	struct stat st;
	int fd = open(name, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode) || (uint64_t)st.st_size != size) {
		if (fd >= 0) close(fd);
		return error(name);
	}
	return fd;
}

static int block(int fd, void *data, size_t n, uint64_t pos, bool write_data)
{
	if (!n || pos >= WINDOW || n > WINDOW - pos || (pos | n) % SECTOR)
		return error("out of window or unaligned");
	return exact(fd, data, n, pos, write_data);
}

static int flush(int fd)
{
	if (fsync(fd)) return error("flush failed");
	return 0;
}

/* Source files are authenticated on a read-only USB mount by /init. */
static int transfer(int disk, const char *path, uint64_t start, uint64_t size, bool write_data)
{
	int fd = input(path, size);
	if (fd < 0) return -1;
	fprintf(stderr, "%s %s at byte %" PRIu64 "\n", write_data ? "Writing" : "Comparing", path, start);
	int rc = 0;
	for (uint64_t done = 0; done < size; done += CHUNK) {
		size_t n = size - done < CHUNK ? (size_t)(size - done) : CHUNK;
		if (exact(fd, source, n, done, false) ||
		    block(disk, write_data ? source : target, n, start + done, write_data)) {
			rc = -1;
			break;
		}
		if (!write_data && memcmp(source, target, n)) {
			fprintf(stderr, "CELL R1: mismatch in %s at offset %" PRIu64 "\n", path, done);
			rc = -1;
			break;
		}
	}
	close(fd);
	return rc;
}

static const char *parts[] = {"original.0", "original.1", "original.2", "original.3"};

static int backup(int disk, unsigned first, bool write_data)
{
	for (unsigned i = first; i < 4; i++)
		if (transfer(disk, parts[i], i * GIB, GIB, write_data)) return -1;
	return 0;
}

static int last_original(void)
{
	int fd = input(parts[3], GIB);
	if (fd < 0) return -1;
	int rc = exact(fd, original, SECTOR, GIB - SECTOR, false);
	close(fd);
	return rc;
}

static int write_check_sector(int fd, unsigned char *data)
{
	if (block(fd, data, SECTOR, LAST, true) || flush(fd) ||
	    block(fd, target, SECTOR, LAST, false)) return -1;
	return memcmp(data, target, SECTOR) ? error("sector read-back mismatch") : 0;
}

static int probe(int fd)
{
	if (backup(fd, 0, false) || last_original()) return -1;
	for (int i = 0; i < SECTOR; i++) source[i] = original[i] ^ 0xa5;
	sigset_t signals, previous;
	sigemptyset(&signals);
	sigaddset(&signals, SIGINT);
	sigaddset(&signals, SIGTERM);
	sigaddset(&signals, SIGHUP);
	if (sigprocmask(SIG_BLOCK, &signals, &previous)) return error("cannot protect rollback");
	int test_failed = write_check_sector(fd, source);
	/* Even a failed write or failed flush can have changed the medium. */
	if (write_check_sector(fd, original) || backup(fd, 0, false))
		return error("original not verified; full RESTORE required");
	if (sigprocmask(SIG_SETMASK, &previous, NULL)) return -1;
	return test_failed;
}

static int deploy(int fd)
{
	if (backup(fd, 0, false) || transfer(fd, "debian.ext4", 0, GIB, true) ||
	    flush(fd) || transfer(fd, "debian.ext4", 0, GIB, false) ||
	    backup(fd, 1, false)) return -1;
	/* Commit only after verifying the filesystem and remaining original bytes. */
	return write_check_sector(fd, marker);
}

static int restore(int fd)
{
	for (unsigned i = 0; i < 4; i++) {
		int in = input(parts[i], GIB);
		if (in < 0) return -1;
		close(in);
	}
	/* Invalidate the boot marker durably before any partial restore. */
	if (last_original() || write_check_sector(fd, original) || backup(fd, 0, true) ||
	    flush(fd)) return -1;
	return backup(fd, 0, false);
}

#ifndef CELL_R1_FILE_TEST
static int open_window(bool write_data)
{
	unsigned int maj, min, idx, id, writable;
	unsigned long long start, sectors;
	FILE *map = fopen("/sys/class/block/cellr1/region_map", "r");
	FILE *dev = fopen("/sys/class/block/cellr1/dev", "r");
	if (!map || !dev || fscanf(map, "%u %u %llu %llu %u", &idx, &id, &start, &sectors, &writable) != 5 ||
	    idx != 1 || id != 1 || start != 524304 || sectors != 620423840 || writable != 1 ||
	    fscanf(dev, "%u:%u", &maj, &min) != 2) return error("wrong sysfs mapping");
	fclose(dev); fclose(map);
	int fd = open("/dev/cellr1", (write_data ? O_RDWR : O_RDONLY) | O_DIRECT | O_EXCL | O_NOFOLLOW);
	struct stat st;
	uint64_t bytes;
	int sector, ro;
	if (fd < 0 || fstat(fd, &st) || !S_ISBLK(st.st_mode) || st.st_rdev != makedev(maj, min) ||
	    ioctl(fd, BLKGETSIZE64, &bytes) || bytes != WINDOW || ioctl(fd, BLKSSZGET, &sector) ||
	    sector != SECTOR || ioctl(fd, BLKROGET, &ro) || ro)
		return error("exclusive 4 GiB window unavailable");
	return fd;
}

/* Direct reads avoid stale cache in the overlapping whole-disk (read-only) view. */
static int witness(const char *device, bool vflash, bool outer_only)
{
	int fd = open(device, O_RDONLY | O_DIRECT | O_NOFOLLOW);
	struct stat st;
	uint64_t bytes;
	if (fd < 0 || fstat(fd, &st) || !S_ISBLK(st.st_mode) ||
	    ioctl(fd, BLKGETSIZE64, &bytes) || bytes != UINT64_C(625142448) * SECTOR)
		return error("whole disk witness unavailable");
	if (vflash) {
		for (unsigned i = 0; i < 256; i++)
			if (exact(fd, source, CHUNK, 4096 + (uint64_t)i * CHUNK, false) ||
			    fwrite(source, 1, CHUNK, stdout) != CHUNK) return -1;
		return fflush(stdout);
	}
	const char *names[] = {"label.bin","before-window.bin","after-window.bin","before-cache.bin"};
	const uint64_t lbas[] = {0,524296,8912912,620948144};
	for (unsigned i = 0; i < 4; i++) {
		/* LBA 8912912 is inside the new filesystem after expansion. */
		if (outer_only && i == 2) continue;
		int ref = input(names[i], 4096);
		if (ref < 0) return -1;
		int rc = exact(ref, original, 4096, 0, false);
		close(ref);
		if (rc) return error(names[i]);
		fprintf(stderr, "HDD check %s at physical LBA %" PRIu64 "\n", names[i], lbas[i]);
		if (exact(fd, target, 4096, lbas[i] * SECTOR, false)) return -1;
		if (memcmp(original, target, 4096)) return error("HDD bytes differ from USB reference");
	}
	close(fd);
	return 0;
}
#endif

int main(int argc, char **argv)
{
#ifndef CELL_R1_FILE_TEST
	if (argc == 3 && !strcmp(argv[1],"guards")) return witness(argv[2],false,false) != 0;
	if (argc == 3 && !strcmp(argv[1],"outer")) return witness(argv[2],false,true) != 0;
	if (argc == 3 && !strcmp(argv[1],"vflash")) return witness(argv[2],true,false) != 0;
	if (argc != 3 || getppid() != 1 || !isatty(STDIN_FILENO) || !isatty(STDOUT_FILENO))
		return error("use the physical CELL maintenance console") != 0;
#else
	if (argc != 4) return 1;
#endif
	const char *op = argv[1], *hash = argv[2];
	if (strlen(hash) != 64 || strspn(hash,"0123456789abcdef") != 64)
		return error("invalid kit SHA-256") != 0;
	snprintf((char *)marker, SECTOR, "CELL-R1-ROOT/1 %s\n", hash);
	bool writing = strcmp(op, "check-root") != 0 && strcmp(op, "compare") != 0;
#ifndef CELL_R1_FILE_TEST
	int fd = open_window(writing);
#else
	int fd = open(argv[3], (writing ? O_RDWR : O_RDONLY) | O_NOFOLLOW);
	struct stat st;
	/* Test binaries can only open an ordinary file with room for an external canary. */
	if (fd < 0 || fstat(fd,&st) || !S_ISREG(st.st_mode) || st.st_size != (off_t)(WINDOW + 4096)) return 1;
#endif
	if (fd < 0) return 1;
	int rc;
	if (!strcmp(op,"compare")) rc = backup(fd, 0, false);
	else if (!strcmp(op,"test")) rc = probe(fd);
	else if (!strcmp(op,"restore")) rc = restore(fd);
	else if (!strcmp(op,"deploy")) rc = deploy(fd);
	else if (!writing) rc = block(fd, target, SECTOR, LAST, false) || memcmp(marker,target,SECTOR);
	else rc = error("unknown operation");
	if (close(fd)) rc = -1;
	return rc != 0;
}
