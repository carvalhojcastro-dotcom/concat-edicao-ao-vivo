"""Gira os takes da trilha principal (graus do CapCut) e, se algum canto do quadro ficar descoberto, puxa a posição
para o centro só o necessário (escala, cortes e o resto ficam)."""
import json,sys,glob,os,shutil,time,math
P,ANG=sys.argv[1],float(sys.argv[2])
alvos=[p for p in [os.path.join(P,"draft_info.json"),os.path.join(P,"template-2.tmp")]+glob.glob(os.path.join(P,"Timelines","*","draft_info.json"))+glob.glob(os.path.join(P,"Timelines","*","template-2.tmp")) if os.path.exists(p)]
copia=os.path.expanduser(f"~/Desktop/Claude Code Skills/backup-capcut/{os.path.basename(P)} {time.strftime('%Y-%m-%d %H%M%S')} (antes de girar {ANG})")
for p in alvos+glob.glob(os.path.join(P,"*.json")):
    dd=os.path.join(copia,os.path.relpath(p,P)); os.makedirs(os.path.dirname(dd),exist_ok=True); shutil.copy2(p,dd)
d=json.load(open(alvos[0]))
W,H=9.0,16.0
def cobre(s,tx,ty,ang,folga=0.004):
    for sg in (1,-1):   # confere os dois sentidos de giro (conservador)
        th=math.radians(ang)*sg; c,sn=math.cos(th),math.sin(th)
        cx,cy=tx*W/2,-ty*H/2
        for X in (-W/2,W/2):
            for Y in (-H/2,H/2):
                dx,dy=X-cx,Y-cy
                u,v=c*dx+sn*dy,-sn*dx+c*dy
                if abs(u)>s*W/2*(1-folga) or abs(v)>s*H/2*(1-folga): return False
    return True
mud=[]
for i,s in enumerate(d["tracks"][0]["segments"]):
    c=s["clip"]; e=c["scale"]["x"]; tx,ty=c["transform"]["x"],c["transform"]["y"]
    c["rotation"]=ANG
    if not cobre(e,tx,ty,ANG):
        best=None
        for a in range(0,101):
            for b in range(0,101):
                nx,ny=tx*a/100,ty*b/100
                if cobre(e,nx,ny,ANG):
                    dist=(tx-nx)**2+(ty-ny)**2
                    if best is None or dist<best[0]: best=(dist,nx,ny)
        c["transform"]={"x":round(best[1],4),"y":round(best[2],4)}
        mud.append((i,e,(round(tx,4),round(ty,4)),(c["transform"]["x"],c["transform"]["y"])))
tx_=json.dumps(d,ensure_ascii=False,separators=(",",":"))
for p in alvos: open(p,"w",encoding="utf-8").write(tx_)
print(len(d["tracks"][0]["segments"]),"takes girados;",len(mud),"com posição puxada para dentro:")
for m in sorted({(m[1],m[2],m[3]) for m in mud}): print("  escala",m[0],m[1],"->",m[2])
print("backup:",copia)
