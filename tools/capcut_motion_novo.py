#!/usr/bin/env python3
"""Põe motions NOVOS (vídeos de tela cheia) num projeto do CapCut já montado, na trilha "B-roll", sem refazer nada:
copia o jeito de um motion que já está lá (escala, canvas etc.), põe cada vídeo na janela pedida a 1x e tira as
legendas de baixo dele (regra dela: sem legenda enquanto o motion está na tela). Legenda que só encosta na janela é
aparada; a que fica quase toda dentro sai. O resto do projeto (o que ela mexeu) fica como está.
Pedido de 2026-11-29 (Sabrina 37/39/40): "um ou 2 motions a mais em cada um".

Plano: {"motions": [{"arquivo": "<caminho do mp4 ou .mov com alfa em ~/Movies/CapCut/User Data/...>", "inicio": s, "dur": s}, ...],
        "trocar": true}   (trocar: tira os motions que já estavam na trilha "B-roll" e põe só os do plano)
Um .mov com alfa (ProRes 4444) é motion "sobre ela": fica na mesma trilha, por cima dela, e também tira a legenda.
Uso: capcut_motion_novo.py <projeto do CapCut> <plano.json>   (CapCut fechado; depois: capcut_sfx.py e
capcut_legendas_passo.py)"""
import copy, glob, json, os, shutil, subprocess, sys, time, uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from capcut_montar import segmento_de  # noqa: E402

P, plano_arq = os.path.abspath(sys.argv[1]), sys.argv[2]
F = 1e6 / 30
VISTA = os.path.expanduser("~/Library/Containers/com.lemon.lvoverseas/Data")
alvos = [p for p in [os.path.join(P, "draft_info.json"), os.path.join(P, "template-2.tmp")]
         + glob.glob(os.path.join(P, "Timelines", "*", "draft_info.json"))
         + glob.glob(os.path.join(P, "Timelines", "*", "template-2.tmp")) if os.path.exists(p)]
if "com.lveditor.draft" in P and not os.environ.get("CAPCUT_TESTE") \
        and subprocess.run(["pgrep", "-x", "CapCut"], capture_output=True).returncode == 0:
    sys.exit("O CapCut está aberto: feche antes de gravar.")
d = json.load(open(alvos[0]))
plano = json.load(open(plano_arq))
q = lambda s: int(round(round(s * 30) * F))   # segundos -> µs num quadro inteiro

trilha = next(t for t in d["tracks"] if t.get("name") == "B-roll" and t["segments"])
molde = trilha["segments"][0]
mat_molde = next(m for m in d["materials"]["videos"] if m["id"] == molde["material_id"])
novos, cortadas, aparadas = [], 0, 0
velhos = list(trilha["segments"]) if plano.get("trocar") else []
if velhos:
    trilha["segments"] = []
for mo in plano["motions"]:
    arq = os.path.abspath(os.path.expanduser(mo["arquivo"]))
    vista = arq if arq.startswith(VISTA) else VISTA + arq[len(os.path.expanduser("~")):]
    dur_arq = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", arq],
                                   capture_output=True, text=True).stdout)
    a, dur = q(mo["inicio"]), q(mo["inicio"] + mo["dur"]) - q(mo["inicio"])
    for s in trilha["segments"]:
        x = s["target_timerange"]["start"]; y = x + s["target_timerange"]["duration"]
        if x < a + dur and a < y:
            sys.exit(f"o motion em {mo['inicio']}s cai em cima de outro ({x / 1e6:.2f}-{y / 1e6:.2f}s)")
    m = copy.deepcopy(mat_molde)
    m.update(id=str(uuid.uuid4()).upper(), unique_id=uuid.uuid4().hex, local_material_id=str(uuid.uuid4()),
             path=vista, material_name=os.path.basename(arq), duration=int(round(dur_arq * 1e6)), md5="")
    d["materials"]["videos"].append(m)
    fonte_dur = min(dur, m["duration"])
    s = segmento_de(molde, d, d, m["id"], 0, fonte_dur / 1e6, a / 1e6, dur / 1e6)
    s["target_timerange"] = {"start": a, "duration": dur}
    s["source_timerange"] = {"start": 0, "duration": fonte_dur}
    s["speed"] = fonte_dur / dur
    for r in s["extra_material_refs"]:
        for sp in d["materials"].get("speeds", []):
            if sp["id"] == r:
                sp["speed"] = s["speed"]
    trilha["segments"].append(s)
    novos.append((a, a + dur, os.path.basename(arq)))
    # legendas de baixo
    for t in d["tracks"]:
        if t["type"] != "text":
            continue
        fica = []
        for x in t["segments"]:
            ini = x["target_timerange"]["start"]; fim = ini + x["target_timerange"]["duration"]
            b = a + dur
            if fim <= a or ini >= b:
                fica.append(x); continue
            dentro = min(fim, b) - max(ini, a)
            antes, depois = max(0, a - ini), max(0, fim - b)
            if antes >= max(3 * F, dentro) and antes >= depois:
                x["target_timerange"] = {"start": ini, "duration": a - ini}; fica.append(x); aparadas += 1
            elif depois >= max(3 * F, dentro):
                x["target_timerange"] = {"start": b, "duration": fim - b}; fica.append(x); aparadas += 1
            else:
                cortadas += 1
        t["segments"] = fica
trilha["segments"].sort(key=lambda s: s["target_timerange"]["start"])

copia = os.path.expanduser(f"~/Desktop/Claude Code Skills/backup-capcut/{os.path.basename(P)} "
                           f"{time.strftime('%Y-%m-%d %H%M%S')} (antes de motions novos)")
ids_velhos = {s["material_id"] for s in velhos}
d["materials"]["videos"] = [m for m in d["materials"]["videos"] if m["id"] not in ids_velhos or m is mat_molde
                            or any(s["material_id"] == m["id"] for t in d["tracks"] for s in t["segments"])]
for p in (alvos + glob.glob(os.path.join(P, "*.json"))) if "com.lveditor.draft" in P else []:
    dd = os.path.join(copia, os.path.relpath(p, P)); os.makedirs(os.path.dirname(dd), exist_ok=True); shutil.copy2(p, dd)
txt = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
for p in alvos:
    open(p, "w", encoding="utf-8").write(txt)
for a, b, n in novos:
    print(f"  motion {n}: {a / 1e6:.2f}-{b / 1e6:.2f}s")
print((f"{len(velhos)} motions antigos tirados; " if velhos else "") + f"{len(novos)} motions novos; {cortadas} legendas tiradas e {aparadas} aparadas embaixo deles"
      + (f"; backup: {copia}" if "com.lveditor.draft" in P else ""))
