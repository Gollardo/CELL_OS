"""Audit one repeat of the Q07-11 live suite over the verified LAN connection."""
from pathlib import Path
import argparse
import json
import audit
from prefetch_audit import ARCHIVE
from quad_audit import check, metrics
from keeper_audit import collect_run, confirm_replies, traffic
from packed_audit import compare_vectors
from lead_audit import OUT, LEAD, analyze as check_original


def analyze(data,original):
    if check_original(original)!=original["summary"]:
        raise ValueError("unverified original")
    item=data["run"]
    events=item["events"]
    old=original["runs"]["live"]
    if events[0]!=old["events"][0]:
        raise ValueError("version or limits changed")
    rows=check(events,"live",original["pages_per_job"],LEAD.window)
    compare_vectors(item,old,rows)
    confirm_replies(data["replies"],original,rows)
    stats=metrics(events,"live",rows)
    stats.update(traffic(events,rows))
    return stats


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("session",type=Path)
    args=p.parse_args()
    original=audit.read(ARCHIVE/"Q07-11/summary.json")
    data=dict(run=collect_run(args.session,"live",original["pages_per_job"],LEAD.window),
              replies=audit.lines(OUT/"lead-6-live-lan.jsonl"))
    data["summary"]=analyze(data,original)
    (OUT/"lan.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
    print(data["summary"])
