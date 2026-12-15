"""Task counters include swap. The disk budget is always system-wide."""

TASK=("task_read","task_write","task_cancel")
DISK=("hdd_read","hdd_write")
COUNTERS=TASK+DISK+("pswpin","pswpout")


class Meter:
    def __init__(self):
        self.last={name:0 for name in COUNTERS}

    def observe(self,row):
        if row.get("event") in ("ready","account","task","end"):
            if (any(type(row.get(k)) is not int or row[k]<self.last[k] for k in COUNTERS)
                    or row["logical"]!=0 or row["hdd_read"]>=32<<20 or row["hdd_write"]>=16<<20):
                raise ValueError("invalid or decreasing I/O counters")
            self.last={name:row[name] for name in COUNTERS}
        elif "step" in row:
            if type(row.get("reader_blocks")) is not int or row["reader_blocks"]<0:
                raise ValueError("invalid reader block counter")
        elif row.get("event")=="released":
            if not (self.last["hdd_read"]<=row["read"]<32<<20 and
                    self.last["hdd_write"]<=row["write"]<16<<20):
                raise ValueError("inconsistent device totals")
