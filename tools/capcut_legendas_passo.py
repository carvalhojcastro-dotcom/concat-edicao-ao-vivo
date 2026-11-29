"""Regras dela (32): legendas em quadro inteiro, início puxado para o corte até 10 quadros antes, buraco de até 12
quadros fechado esticando a anterior (até a próxima legenda ou o começo do motion), nada dentro do motion/headline."""
import json,sys,glob,os
P=sys.argv[1]; F=1e6/30; SNAP=10; GAP=12
alvos=[p for p in [os.path.join(P,"draft_info.json"),os.path.join(P,"template-2.tmp")]+glob.glob(os.path.join(P,"Timelines","*","draft_info.json"))+glob.glob(os.path.join(P,"Timelines","*","template-2.tmp")) if os.path.exists(p)]
d=json.load(open(alvos[0]))
fr=lambda u: int(round(u/F)); us=lambda q:int(round(q*F))
ini=lambda s: fr(s["target_timerange"]["start"]); fim=lambda s: fr(s["target_timerange"]["start"]+s["target_timerange"]["duration"])
def setr(s,a,b): s["target_timerange"]={"start":us(a),"duration":us(b)-us(a)}
cuts=sorted({ini(s) for s in d["tracks"][0]["segments"]})
H=fim(next(t for t in d["tracks"] if t.get("name")=="Headline")["segments"][0])
mov=[(ini(s),fim(s)) for t in d["tracks"] if t.get("name")=="B-roll" for s in t["segments"]]
proib=[(0,H)]+mov
caps=[s for t in d["tracks"] if t["type"]=="text" for s in t["segments"]]
nsnap=0
for s in caps:
    a,b=ini(s),fim(s)
    c=[x for x in cuts if 0<a-x<=SNAP and not any(p0<x<p1 for p0,p1 in proib) and not any(x<p1<=a for p0,p1 in proib)]
    if c: a=max(c); nsnap+=1
    setr(s,a,b)
for t in d["tracks"]:
    if t["type"]=="text":
        sg=sorted(t["segments"],key=ini)
        for x,y in zip(sg,sg[1:]):
            if fim(x)>ini(y): setr(x,ini(x),ini(y))
inicios=sorted({ini(s) for s in caps}|{p0 for p0,_ in mov})
ext=0
for s in caps:
    b=fim(s); nx=[x for x in inicios if x>=b]
    if nx and 0<nx[0]-b<=GAP: setr(s,ini(s),nx[0]); ext+=1
tx=json.dumps(d,ensure_ascii=False,separators=(",",":"))
for p in alvos: open(p,"w",encoding="utf-8").write(tx)
print(f"{len(caps)} legendas; {nsnap} inícios puxados para o corte; {ext} esticadas")
