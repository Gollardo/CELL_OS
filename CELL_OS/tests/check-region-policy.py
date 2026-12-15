"""Compile the actual kernel policy with a minimal model of its data types."""
import pathlib
import subprocess
import sys
import tempfile

source = pathlib.Path(sys.argv[1]).read_text()
start = source.index("static bool ps3disk_confirmed_otheros")
end = source.index("\n}", start) + 2
prelude = """
#include <assert.h>
#include <stdbool.h>
typedef unsigned long long u64;
struct ps3_storage_region { unsigned id; u64 start, size; };
struct ps3_storage_device { unsigned num_regions; struct ps3_storage_region regions[5]; };
static bool otheros_rw;
"""
cases = """
int main(void) {
    struct ps3_storage_device valid = {4, {{0,0,1000},{1,10,700},{2,710,90},{3,800,195}}};
    struct ps3_storage_device d = valid;
    assert(!ps3disk_confirmed_otheros(&d, 1000));
    otheros_rw = true;
    assert(ps3disk_confirmed_otheros(&d, 1000));
    d.num_regions = 3; assert(!ps3disk_confirmed_otheros(&d, 1000));
    d.num_regions = 5; assert(!ps3disk_confirmed_otheros(&d, 1000));
    d = valid; d.regions[3].id = 2; assert(!ps3disk_confirmed_otheros(&d, 1000));
    d = valid; d.regions[3].start = 799; assert(!ps3disk_confirmed_otheros(&d, 1000));
    d = valid; d.regions[3].size = ~0ULL; assert(!ps3disk_confirmed_otheros(&d, 1000));
    d = valid; d.regions[2].size = 0; assert(!ps3disk_confirmed_otheros(&d, 1000));
    d = valid; assert(!ps3disk_confirmed_otheros(&d, 0));
    assert(!ps3disk_confirmed_otheros(&d, 900));
}
"""
with tempfile.TemporaryDirectory() as name:
    path = pathlib.Path(name)
    (path / "policy.c").write_text(prelude + source[start:end] + cases)
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", str(path / "policy.c"),
                    "-o", str(path / "policy")], check=True)
    subprocess.run([str(path / "policy")], check=True)
print("Region policy: valid map, opt-out, missing/extra regions, invalid ID, overlap, overflow, unknown capacity passed.")
