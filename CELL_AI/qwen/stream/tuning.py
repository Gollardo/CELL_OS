"""Host-side validation for page loading policies with a fixed 6 MiB lead."""

WARM=("touch","will","populate","will-populate","will-touch")


def schedule_index(position):
    """The first step is the control prefill. Each round shifts by two."""
    if position==0:
        return 0
    round_index,slot=divmod(position-1,5)
    return (2*round_index+slot)%5


def match_warm(r,mode):
    do_touch=mode in (0,4)
    want=(192,49152,256) if do_touch else (192,0,0)
    return (mode in range(5) and r["warm"]==mode and r["lead_mib"]==6
            and r["zone_mib"]==192 and r["page_cap"]==-1 and r["ahead"]==1
            and (r["jobs"],r["touches"],r["largest"])==want
            and r["will"]==(192 if mode in (1,3,4) else 0)
            and r["populate"]==(192 if mode in (2,3) else 0)
            and 0<=r["reader_s"]<=r["cpu"]+.01
            and min(r[k] for k in ("rmajor","rminor","rvol","rinvol"))>=0)

RECYCLE=(2,3,4,6,10)


def match_recycle(r,size):
    return (match_warm(r,2 if r["step"] else 0)
            and r["recycle_mib"]==size and size in RECYCLE
            and 0<r["evictions"]<=r["checks"]<=321
            and 0<r["evict_peak"]<=(size+3)*1048576
            and 0<r["check_s"]<=r["seconds"])
