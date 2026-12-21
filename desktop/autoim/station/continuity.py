"""Match the visible tail against one sealed group checkpoint. No raw pixels persist."""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re


def close_line(a,b):
    if min(len(a),len(b))<80 or abs(len(a)-len(b))>max(2,len(a)//32):return False
    if re.findall(r"\d+",a)!=re.findall(r"\d+",b):return False
    return SequenceMatcher(None,a,b,autojunk=False).ratio()>=.967


def recover_link(previous,current,prose=None):
    """Look for a single review candidate. Never count this alone as fresh."""
    sizes=[]
    for n in range(3,min(len(previous),len(current))+1):
        if n==len(current):continue
        pairs=list(zip(previous[-n:],current[:n]))
        if any(a[1] and b[1] and a[1]!=b[1] for a,b in pairs):continue
        found={a[0] for a,b in pairs if a[0]==b[0]}
        wrong=sum(a[0]!=b[0] for a,b in pairs)
        if not wrong and len(found)>=2:sizes.append(n)
        if wrong==1 and len(found)>=3 and prose:
            a,b=next((a,b) for a,b in pairs if a[0]!=b[0])
            if close_line(prose.get(a[0],""),prose.get(b[0],"")):sizes.append(n)
    return sizes[0] if len(sizes)==1 else 0


@dataclass(frozen=True)
class Link:
    count:int=0
    visual:int=0
    firm:bool=False


def link(prev,seq,boxes,pixels,state,prose=None,labels=(),restored=False):
    before=prev["ids"]
    oldboxes=prev.get("positions",[])
    oldmarks=prev.get("marks",[])
    oldlabels=prev.get("labels",[])
    # On restart a missing nickname can become visible. Accept only an
    # unchanged full page. Never use this exception as a fresh-message anchor.
    if (restored and len(before)==len(seq)==len(boxes)>=4 and oldboxes==boxes and
        len(oldmarks)==len(pixels)==len(seq) and len({a[0] for a in before})>=3):
        gains=[i for i,(a,b) in enumerate(zip(before,seq)) if not a[1] and b[1]]
        if (len(gains)==1 and all(a[0]==b[0] and (i==gains[0] or
                (a[1]==b[1] and oldmarks[i] and oldmarks[i]==pixels[i]))
                for i,(a,b) in enumerate(zip(before,seq)))):
            return Link(len(seq),0,False)
    matches=[]
    for n in range(min(len(before),len(seq)),0,-1):
        old=before[-n:]
        use_pixels=len(oldmarks)==len(before) and len(pixels)==len(seq)
        visual=0
        exact=0
        conflicts=0
        missing=0
        pixel_hits=0
        for i,((body,name),(value,sender)) in enumerate(zip(old,seq)):
            same_tile=use_pixels and pixels[i] and pixels[i]==oldmarks[-n+i]
            same_label=(len(labels)==len(seq) and len(oldlabels)==len(before)
                        and labels[i] and labels[i]==oldlabels[-n+i])
            if same_tile:pixel_hits+=1
            if name!=sender and not (same_tile and same_label):
                if name and sender:
                    # Legacy checkpoints lacked a name strip. Only allow a
                    # provisional recovery, never a confirmed new arrival.
                    if not (restored and not oldlabels and same_tile and n>=3):break
                    conflicts+=1
                elif not (n>=3 and (same_tile or (i==0 and boxes[i][0]<=125))):break
                else:missing+=1
            if body==value:exact+=1
            elif same_tile:visual+=1
            elif prose and body in prose and value in prose and close_line(prose[body],prose[value]):visual+=1
            else:break
        else:
            single=(n==1 and pixel_hits==1 and boxes[0][1]>=150 and
                    oldmarks.count(pixels[0])==1 and pixels.count(pixels[0])==1 and
                    prose and seq[0][0] in prose and old[0][0] in prose)
            if visual and not single and (exact<2 or visual>max(1,n//3)):continue
            steady=False
            consistent=False
            if len(oldboxes)==len(before):
                shifts=[q[0]-p[0] for p,q in zip(oldboxes[-n:],boxes[:n])]
                consistent=(max(shifts)-min(shifts)<=10 and max(shifts)<=6 and
                            all(abs(p[1]-q[1])<=6 and abs(p[2]-q[2])<=6
                                for p,q in zip(oldboxes[-n:],boxes)))
                steady=consistent and max(map(abs,shifts))<=5
            distinct=len({item[0] for item in old})
            if (missing or conflicts) and not (consistent and distinct>=2):continue
            if conflicts and (conflicts>1 or pixel_hits<n):continue
            simple=state=="append" and n==len(before) and not visual and (steady or not oldboxes)
            strong=distinct>=2 and n>=2 and consistent and (
                n==len(before) or min(shifts)<-6)
            if single and consistent and min(shifts)<-6:strong=True
            matches.append(Link(n,visual,bool(not conflicts and (simple or strong))))
    if not matches:return Link()
    chosen=matches[0]
    if len(matches)>1 and chosen.count!=len(before):return Link()
    if chosen.count<min(2,len(before)) and not chosen.firm:return Link()
    return chosen


def common_suffix(known,ids):
    """Only remove already recorded occurrences immediately before the same page."""
    n=0
    for a,b in zip(reversed(known),reversed(ids)):
        if a!=b:break
        n+=1
    return n


def bridge_end(previous,older,current):
    # A single different name, missing anchor or ambiguous alignment leaves the gap open.
    seq=older+current
    candidates=set()
    for n in range(2,min(len(previous),len(seq))+1):
        tail=previous[-n:]
        if len({r[0] for r in tail})<2:continue
        for start in range(len(older)):
            if start+n>len(seq):break
            if start and n!=len(previous):continue
            if seq[start:start+n]==tail:candidates.add(start+n)
    return candidates.pop() if len(candidates)==1 else 0
