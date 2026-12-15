/* Exercise rollback after a reported I/O error or loss of the maintenance process.
 * The included test-mode main refuses block devices. Never shipped in initramfs. */
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static ssize_t fault_pwrite(int fd, const void *buf, size_t n, off_t pos)
{
	static int injected;
	const char *fault = getenv("CELL_R1_IO_FAULT");
	ssize_t ret = pwrite(fd, buf, n, pos);
	if (ret != (ssize_t)n || injected || !fault) return ret;
	if (!strcmp(fault, "sector") && n == 512 && pos == 4294966784LL) {
		injected = 1;
		errno = EIO;  /* Data reached the target, but the application saw failure. */
		return -1;
	}
	if (!strcmp(fault, "interrupt") && pos == 0 && n == 1048576) {
		if (fsync(fd)) _exit(48);
		_exit(47);
	}
	return ret;
}
#define pwrite fault_pwrite
#define CELL_R1_FILE_TEST
#include "../scripts/region1/r1-io.c"
