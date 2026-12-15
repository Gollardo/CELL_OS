"""Cross-check pageout thresholds against independently generated tensor boundaries."""
from stage import BUILD
from scan_audit import Experiment
import scan_audit
from warm_audit import warm_match, EXTRAS

OUT=BUILD.parent/"q713"
CAPS=(2,3,4,6,10)
PLAN={2:(77,3297280),3:(51,4632576),4:(39,5611520),6:(26,7929856),10:(17,12558336)}


def verify_schedule(pieces):
    for size in CAPS:
        pos=previous=guard=calls=checks=peak=maxgap=0
        for _,n,matrix in pieces:
            pos+=n//64*34 if matrix else 2*n
            end=min(192<<20,pos//4096*4096)
            if previous>=192<<20:
                continue
            release=end>previous and (end==192<<20 or end-previous>=size<<20)
            if release:
                peak=max(peak,end-previous)
                calls+=1
                previous=end
            if release or end-guard>=2<<20:
                maxgap=max(maxgap,end-guard)
                checks+=1
                guard=end
        if ((calls,peak)!=PLAN[size] or checks!=77 or maxgap!=3297280
                or guard!=previous or guard!=192<<20 or pos!=262560000):
            raise ValueError("unexpected pageout or guard geometry")


def recycle_match(r,pages,size):
    return (warm_match(r,pages,2 if r["step"] else 0)
            and r["recycle_mib"]==size and (r["evictions"],r["evict_peak"])==PLAN[size]
            and r["checks"]==77 and 0<r["check_s"]<=r["seconds"])


RECYCLE=Experiment(OUT,CAPS,"recycle_mib",recycle_match,"-DCELL_RECYCLE","packed-recycle",
                   "recycle-2","Q07-12","recycle-2-live.jsonl",
                   lambda r,pages:recycle_match(r,pages,2),EXTRAS+("check_s",))


def analyze(data):
    return scan_audit.analyze(data,RECYCLE)


if __name__=="__main__":
    import audit
    verify_schedule(audit.read(BUILD/"pack.json")["pieces"])
    scan_audit.main(RECYCLE)
