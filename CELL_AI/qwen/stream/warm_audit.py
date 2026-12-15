"""Audit PS3 counters for pagewise reads and Linux read-only advice."""
from stage import BUILD
from scan_audit import Experiment
import scan_audit

OUT=BUILD.parent/"q712"
CAPS=(0,1,2,3,4)
EXTRAS=("reader_s","rmajor","rminor","rvol","rinvol")


def warm_match(r,pages,mode):
    # Independent of the launcher's mode parser. Counts are per full step.
    requested=[(49152,0,0),(0,192,0),(0,0,192),(0,192,192),(49152,192,0)]
    user,hint,pop=requested[mode]
    return (r["warm"]==mode and (r["lead_mib"],r["zone_mib"],r["page_cap"],r["ahead"])==(6,192,-1,1)
            and (r["jobs"],r["touches"],r["largest"])==(192,user,256 if user else 0)
            and (r["will"],r["populate"])==(hint,pop) and 0<r["reader_s"]<=r["cpu"]+.01
            and all(type(r[k]) is int and r[k]>=0 for k in EXTRAS[1:]))


WARM=Experiment(OUT,CAPS,"warm",warm_match,"-DCELL_WARM","packed-warm",
                "warm-populate","Q07-11","warm-populate-live.jsonl",
                lambda r,pages:warm_match(r,pages,2),EXTRAS)


def analyze(data):
    return scan_audit.analyze(data,WARM)


if __name__=="__main__":
    scan_audit.main(WARM)
