// SPDX-License-Identifier: GPL-2.0-only
// Hold the block device exclusively across the write, fsync and read-back.
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>

static void fail(const char *msg) { perror(msg); exit(EXIT_FAILURE); }

static void copy_bytes(int in, int out, uint64_t remaining)
{
	char buf[65536];
	while (remaining) {
		size_t want = remaining < sizeof(buf) ? remaining : sizeof(buf);
		ssize_t n = read(in, buf, want);
		if (n <= 0) fail("short read");
		for (ssize_t done = 0; done < n;) {
			ssize_t w = write(out, buf + done, n - done);
			if (w <= 0) fail("write");
			done += w;
		}
		remaining -= n;
	}
}

int main(int argc, char **argv)
{
	unsigned int maj, min, idx, id, writable;
	unsigned long long start, sectors;
	struct stat st;
	uint64_t capacity;
	char *end, extra;

	// Only PID 1's local maintenance script may orchestrate the copy.
	char cmdline[512];
	FILE *init = fopen("/proc/1/cmdline", "r");
	if (argc != 2 || !init) return EXIT_FAILURE;
	size_t used = fread(cmdline, 1, sizeof(cmdline), init);
	bool installer = false;
	for (size_t pos = 0; pos < used;) {
		size_t len = strnlen(cmdline + pos, used - pos);
		if (len == used - pos) return EXIT_FAILURE;
		if (!strcmp(cmdline + pos, "/usr/local/sbin/install-otheros")) installer = true;
		pos += len + 1;
	}
	if (!installer) return EXIT_FAILURE;
	errno = 0;
	uint64_t count = strtoull(argv[1], &end, 10);
	if (errno || *end || !count || count % 512) return EXIT_FAILURE;
	FILE *map = fopen("/sys/class/block/ps3dd/region_map", "r");
	FILE *dev = fopen("/sys/class/block/ps3dd/dev", "r");
	if (!map || !dev || fscanf(map, "%u %u %llu %llu %u", &idx, &id, &start, &sectors, &writable) != 5 ||
	    idx != 3 || id != 3 || writable != 1 || !start || !sectors ||
	    fscanf(dev, "%u:%u", &maj, &min) != 2) return EXIT_FAILURE;
	int fd = open("/dev/ps3dd", O_RDWR | O_EXCL | O_NOFOLLOW);
	if (fd < 0) fail("exclusive open /dev/ps3dd");
	if (fstat(fd, &st) || !S_ISBLK(st.st_mode) || st.st_rdev != makedev(maj, min) ||
	    ioctl(fd, BLKGETSIZE64, &capacity) || capacity / 512 != sectors || count > capacity)
		return EXIT_FAILURE;
	copy_bytes(STDIN_FILENO, fd, count);
	if (read(STDIN_FILENO, &extra, 1) != 0) return EXIT_FAILURE;
	if (fsync(fd) || ioctl(fd, BLKFLSBUF) || lseek(fd, 0, SEEK_SET) != 0) fail("read-back");
	copy_bytes(fd, STDOUT_FILENO, count);
	if (close(fd)) fail("close");
	return 0;
}
