/* Run only in the Linux build container. Exercise keeper lifetime without
 * a model, swap activity, SPU resources or privileged operations. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#define CHECK(v) do { if (!(v)) {perror(#v); exit(2);} } while (0)
#include "qwen/stream/keeper.h"

int main(void) {
    alarm(12);
    CHECK(!prctl(PR_SET_CHILD_SUBREAPER,1,0,0,0));
    for (int i=0;i<5;i++) {
        keep_entries(8);
        CHECK(keeper>0 && keeper_pipe>=0);
        release_entries();
        CHECK(keeper==0 && keeper_pipe==-1);
    }
    /* Exiting without release must not leave the helper behind. The test
     * adopts the orphan and waits for it even if it dies before reparenting. */
    pid_t parent=fork();
    CHECK(parent>=0);
    if (!parent) {
        keep_entries(8);
        _exit(0);
    }
    int status;
    CHECK(waitpid(parent,&status,0)==parent && WIFEXITED(status) && WEXITSTATUS(status)==0);
    CHECK(waitpid(-1,&status,0)>0);
    CHECK((WIFSIGNALED(status) && WTERMSIG(status)==SIGKILL)
          || (WIFEXITED(status) && WEXITSTATUS(status)==0));
    CHECK(waitpid(-1,&status,WNOHANG)==-1 && errno==ECHILD);
    puts("keeper lifetime OK");
    return 0;
}
