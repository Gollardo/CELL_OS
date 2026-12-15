"""One-token infilling in Qwen's prefix/suffix/middle format."""
MARKERS=(("<|fim_prefix|>",151659),("<|fim_suffix|>",151661),("<|fim_middle|>",151660))


def encode(tok,request):
    if (not isinstance(request,dict) or set(request)-{"before","after","limit"} or
            type(request.get("limit",1)) is not int or request.get("limit",1)!=1):
        raise ValueError("one FIM token requires before, after and optionally limit=1")
    pieces=[]
    for field in ("before","after"):
        text=request.get(field)
        if not isinstance(text,str) or not text.strip() or "<|" in text:
            raise ValueError("expected non-empty FIM parts without special tokens")
        ids=tok.encode(text,add_special_tokens=False).ids
        if not ids or any(type(i) is not int or not 0<=i<151643 for i in ids):
            raise ValueError("invalid code tokens")
        pieces.append(ids)
    if any(tok.token_to_id(t)!=i for t,i in MARKERS):
        raise ValueError("unexpected FIM tokenizer")
    prefix,suffix,middle=(i for _,i in MARKERS)
    ids=[prefix,*pieces[0],suffix,*pieces[1],middle]
    if len(ids)>64:
        raise ValueError("FIM prompt limit is 64 tokens including markers")
    return ids
