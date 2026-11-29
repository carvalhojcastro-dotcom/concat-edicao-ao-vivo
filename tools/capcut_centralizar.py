#!/usr/bin/env python3
"""Rosto centrado em TODOS os takes de um projeto do CapCut (Sabrina, 2026-11-29: "olha essa linha e olha o quanto o
rosto dela está mais para a esquerda ... eu preciso de centralidade no rosto dela").

Ela anda no quadro de um take para o outro (no 35, o rosto ia de 0,42 a 0,63 da largura), então um ponto só para o
vídeo todo (capcut_rosto_fixo.py) deixava takes fora do centro. Aqui cada take é medido no bruto (MediaPipe: meio dos
olhos com a ponta do nariz, mediana de 5 quadros) e posto com o rosto em x 0,5 e os olhos em y OLHOS na tela.
Se a folga da escala não deixa centrar, sobe a escala do CONJUNTO de takes seguidos com a mesma escala (o zoom
continua mudando só entre conjuntos). Mexe só em clip.scale e clip.transform da trilha principal.

Uso: capcut_centralizar.py <projeto do CapCut> [--olhos=0.335] [--simular] [--cache=medidas.json]
O CapCut precisa estar fechado (sem --simular), a não ser numa cópia do projeto fora da pasta do CapCut. Faz backup em ~/Desktop/Claude Code Skills/backup-capcut/."""
import glob, json, math, os, shutil, subprocess, sys, time

import numpy as np

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
OPT = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "1") for a in sys.argv[1:] if a.startswith("--"))
P = os.path.abspath(ARGS[0])
OLHOS = float(OPT.get("olhos", 0.335))
SIMULAR = "simular" in OPT
CACHE = OPT.get("cache")
TOL = 0.008          # sobra de até 0,8% da largura/altura não justifica mexer na escala
AMOSTRAS = 5
MODELO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "modelos", "face_landmarker.task")

alvos = [p for p in [os.path.join(P, "draft_info.json"), os.path.join(P, "template-2.tmp")]
         + glob.glob(os.path.join(P, "Timelines", "*", "draft_info.json"))
         + glob.glob(os.path.join(P, "Timelines", "*", "template-2.tmp")) if os.path.exists(p)]
if not SIMULAR and "com.lveditor.draft" in P and subprocess.run(["pgrep", "-x", "CapCut"], capture_output=True).returncode == 0:
    sys.exit("O CapCut está aberto: feche antes de gravar (ou use --simular).")
d = json.load(open(alvos[0]))
segs = d["tracks"][0]["segments"]
mats = {m["id"]: m for m in d["materials"]["videos"]}

cache = json.load(open(CACHE)) if CACHE and os.path.exists(CACHE) else {}
lm = None


def medir(path, t):
    global lm
    if lm is None:
        import mediapipe as mp
        from mediapipe.tasks.python import vision, BaseOptions
        lm = (mp, vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=MODELO), num_faces=1)))
    mp, det = lm
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1", "-vf", "scale=540:960",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    if len(raw) != 540 * 960 * 3:
        return None
    r = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.frombuffer(raw, np.uint8).reshape(960, 540, 3).copy()))
    if not r.face_landmarks:
        return None
    L = r.face_landmarks[0]
    olho_e = ((L[33].x + L[133].x) / 2, (L[33].y + L[133].y) / 2)
    olho_d = ((L[362].x + L[263].x) / 2, (L[362].y + L[263].y) / 2)
    mx, my = (olho_e[0] + olho_d[0]) / 2, (olho_e[1] + olho_d[1]) / 2
    return ((mx + L[1].x) / 2, my)


med = []
for s in segs:
    m = mats[s["material_id"]]
    if m.get("width") and m.get("height") and abs(m["width"] / m["height"] - 9 / 16) > 0.01:
        print("aviso: bruto fora de 9:16", m["width"], m["height"])
    a, dur = s["source_timerange"]["start"] / 1e6, s["source_timerange"]["duration"] / 1e6
    chave = f'{m["path"]}|{a:.3f}|{dur:.3f}'
    if chave not in cache:
        pts = [medir(m["path"], a + dur * (k + 0.5) / AMOSTRAS) for k in range(AMOSTRAS)]
        pts = [p for p in pts if p]
        cache[chave] = [float(np.median([p[0] for p in pts])), float(np.median([p[1] for p in pts]))] if pts else None
    med.append(cache[chave])
if CACHE:
    json.dump(cache, open(CACHE, "w"))
ok = [x for x in med if x]
med = [x if x else [float(np.median([o[0] for o in ok])), float(np.median([o[1] for o in ok]))] for x in med]


def sobra(fx, fy, e):
    """quanto o rosto fica fora do alvo (fração do quadro) na escala e, com a posição no limite da folga"""
    lim = (e - 1) / 2
    return max(0.0, abs((fx - 0.5) * e) - lim), max(0.0, abs((fy - 0.5) * e + 0.5 - OLHOS) - lim)


# conjuntos = takes seguidos com a mesma escala
grupos, atual = [], []
for i, s in enumerate(segs):
    if atual and round(s["clip"]["scale"]["x"], 3) != round(segs[atual[-1]]["clip"]["scale"]["x"], 3):
        grupos.append(atual); atual = []
    atual.append(i)
grupos.append(atual)

rel, telas = [], []
for g in grupos:
    e0 = round(segs[g[0]]["clip"]["scale"]["x"], 4)
    e = e0
    while e < 2.0 and any(max(sobra(*med[i], e)) > TOL for i in g):
        e = round(e + 0.01, 2)
    if e != e0:
        rel.append((round(segs[g[0]]["target_timerange"]["start"] / 1e6, 2), len(g), e0, e))
    lim = e - 1
    for i in g:
        fx, fy = med[i]
        c = segs[i]["clip"]
        tx = max(-lim, min(lim, -2 * (fx - 0.5) * e))
        ty = max(-lim, min(lim, 2 * (0.5 + (fy - 0.5) * e - OLHOS)))
        c["scale"] = {"x": e, "y": e}
        c["transform"] = {"x": round(tx, 4), "y": round(ty, 4)}
        telas.append((0.5 + (fx - 0.5) * e + tx / 2, 0.5 + (fy - 0.5) * e - ty / 2))

xs, ys = [t[0] for t in telas], [t[1] for t in telas]
print(f"{os.path.basename(P)[:40]}: {len(segs)} takes; rosto na tela x {min(xs):.3f}-{max(xs):.3f}, "
      f"olhos y {min(ys):.3f}-{max(ys):.3f}")
for r in rel:
    print(f"  conjunto em {r[0]}s ({r[1]} takes): escala {r[2]} -> {r[3]} para caber o centro")
if SIMULAR:
    sys.exit(0)
copia = os.path.expanduser(f"~/Desktop/Claude Code Skills/backup-capcut/{os.path.basename(P)} "
                           f"{time.strftime('%Y-%m-%d %H%M%S')} (antes de centralizar)")
for p in (alvos + glob.glob(os.path.join(P, "*.json"))) if "com.lveditor.draft" in P else []:   # cópia: sem backup
    dd = os.path.join(copia, os.path.relpath(p, P)); os.makedirs(os.path.dirname(dd), exist_ok=True); shutil.copy2(p, dd)
txt = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
for p in alvos:
    open(p, "w", encoding="utf-8").write(txt)
print("  gravado; backup:", copia)
