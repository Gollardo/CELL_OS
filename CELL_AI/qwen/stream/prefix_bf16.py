"""Run a small counterfactual against the verified BF16 reference on the host."""
import os
import json
import hashlib
from pathlib import Path
import numpy as np
from tokenizers import Tokenizer
from accuracy import ref
import ask
import prefix_cases as cases


def results():
    saved=Path.cwd()
    try:
        os.chdir(ask.MODEL)
        shapes,offs=ref.layout()
        tok=Tokenizer.from_file("tokenizer.json")
        rows=[]
        for item in cases.tasks():
            ids=ask.encode(tok,item["task"])
            scores,_=ref.evaluate(ids,shapes,offs)
            winner=int(scores.argmax())
            rows.append(dict(top=winner,text=tok.decode([winner]),a=float(scores[32]),b=float(scores[33]),
                             difference=float(scores[32]-scores[33]),
                             logits=hashlib.sha256(scores.astype(">f4").tobytes()).hexdigest()))
        return dict(model=ref.SHA,rows=rows)
    finally:
        os.chdir(saved)


if __name__=="__main__":
    data=results()
    (cases.OUT/"bf16.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
    print([x["top"] for x in data["rows"]])
