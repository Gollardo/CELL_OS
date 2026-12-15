/* Q07-09. Keep a second, read-only mapping of the original swap entries.
 * Start before threads and before any SPU context exists. The child never
 * touches the weights, opens a device, sends commands or writes model data. */
#include <signal.h>
#include <sys/prctl.h>
#include <sys/wait.h>

static pid_t keeper;
static int keeper_pipe=-1;

static void keep_entries(unsigned seconds) {
    int quit[2],ack[2];
    CHECK(keeper==0 && keeper_pipe<0 && seconds>=1 && seconds<=3700);
    CHECK(pipe2(quit,O_CLOEXEC)==0 && pipe2(ack,O_CLOEXEC)==0);
    pid_t parent=getpid();
    keeper=fork();
    CHECK(keeper>=0);
    if (!keeper) {
        close(quit[1]);
        close(ack[0]);
        if (prctl(PR_SET_PDEATHSIG,SIGKILL,0,0,0) || getppid()!=parent) _exit(4);
        alarm(seconds);
        close(STDIN_FILENO);
        close(STDOUT_FILENO);
        close(STDERR_FILENO);
        if (write(ack[1],"K",1)!=1) _exit(4);
        close(ack[1]);
        char ch;
        ssize_t got;
        do got=read(quit[0],&ch,1); while (got<0 && errno==EINTR);
        _exit(got==0?0:4);
    }
    keeper_pipe=quit[1];
    close(quit[0]);
    close(ack[1]);
    char c;
    CHECK(read(ack[0],&c,1)==1 && c=='K' && !close(ack[0]));
}

static void release_entries(void) {
    int status;
    CHECK(keeper>0 && keeper_pipe>=0 && !close(keeper_pipe));
    CHECK(waitpid(keeper,&status,0)==keeper && WIFEXITED(status) && WEXITSTATUS(status)==0);
    keeper=0;
    keeper_pipe=-1;
}
