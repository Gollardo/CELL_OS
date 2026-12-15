"""Audit the bounded look-ahead test against the previous page schedule."""
from stage import BUILD
from quad_audit import lead_match
from scan_audit import Experiment
import scan_audit

OUT=BUILD.parent/"q711"
CAPS=(0,4,6,8,12)
LEAD=Experiment(OUT,CAPS,"lead_mib",lead_match,"-DCELL_LEAD","packed-lead",
                "lead-6","Q07-10","lead-6-live.jsonl")


def analyze(data):
    return scan_audit.analyze(data,LEAD)


if __name__=="__main__":
    scan_audit.main(LEAD)
