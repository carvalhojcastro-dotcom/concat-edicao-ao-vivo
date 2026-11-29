#!/usr/bin/env python3
"""Rosto centrado e posição fixa por CONJUNTO de takes num projeto do CapCut (Sabrina, 2026-11-28/29).

Ela quer as duas coisas: "centralidade" (o rosto na linha do centro) e "escala" (zoom in, zoom out), sem a imagem
pular de lado a cada corte. Cada conjunto de takes seguidos com a mesma escala ganha UMA posição: a que põe no centro
o rosto mediano dos takes que aparecem (peso = tempo à vista; take debaixo de motion não conta). A posição só muda
junto com o zoom. Olhos em y OLHOS (0,335). Se a folga não deixa centrar, sobe a escala do conjunto.
Histórico: um ponto para o vídeo todo deixava takes longe do centro (35: "olha essa linha"); um ponto por take
fazia a imagem pular a cada corte (36: "variações de eixo x e y de uma forma muito doida"). --por-take = o 2º.
Mexe só em clip.scale e clip.transform da trilha principal (tempos e o resto ficam como ela deixou).

Uso: capcut_centralizar.py <projeto do CapCut> [--olhos=0.335] [--simular] [--cache=medidas.json] [--por-take]
O CapCut precisa estar fechado (sem --simular), a não ser numa cópia do projeto fora da pasta do CapCut.
Faz backup em ~/Desktop/Claude Code Skills/backup-capcut/."""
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
if not SIMULAR and "com.lveditor.draft" in P and not os.environ.get("CAPCUT_TESTE") \
        and subprocess.run(["pgrep", "-x", "CapCut"], capture_output=True).returncode == 0:
    sys.exit("O CapCut está aberto: feche antes de gravar (ou use --simular).")
d = json.load(open(alvos[0]))
principal = next(t for t in d["tracks"] if t["type"] == "video")   # a mesma trilha que o capcut_montar refaz
segs = sorted(principal["segments"], key=lambda s: s["target_timerange"]["start"])
mats = {m["id"]: m for m in d["materials"]["videos"]}
VISTA = os.path.expanduser("~/Library/Containers/com.lemon.lvoverseas/Data")


def caminho(p):
    """o caminho como o CapCut (sandbox) escreve pode não abrir daqui: tira o prefixo do contêiner"""
    if os.path.exists(p) or not p.startswith(VISTA):
        return p
    return os.path.expanduser("~") + p[len(VISTA):]


def fixo(s):
    """take que não é de tela cheia (tela dividida, painel, menor que o quadro) ou com keyframe de posição/escala
    (corte de podcast seguindo a pessoa): fica como está e separa os conjuntos"""
    c = s["clip"]
    kf = any(("Position" in (k.get("property_type") or "") or "Scale" in (k.get("property_type") or ""))
             for k in (s.get("common_keyframes") or []))
    return kf or c["scale"]["x"] < 0.99 or abs(c["transform"]["y"]) > 0.4 or abs(c["transform"]["x"]) > 0.4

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
    if fixo(s):
        med.append(None); continue
    if m.get("width") and m.get("height") and abs(m["width"] / m["height"] - 9 / 16) > 0.01:
        print("aviso: bruto fora de 9:16", m["width"], m["height"])
    a, dur = s["source_timerange"]["start"] / 1e6, s["source_timerange"]["duration"] / 1e6
    chave = f'{m["path"]}|{a:.3f}|{dur:.3f}'
    if chave not in cache:
        pts = [medir(caminho(m["path"]), a + dur * (k + 0.5) / AMOSTRAS) for k in range(AMOSTRAS)]
        pts = [p for p in pts if p]
        cache[chave] = [float(np.median([p[0] for p in pts])), float(np.median([p[1] for p in pts]))] if pts else None
    med.append(cache[chave])
if CACHE:
    json.dump(cache, open(CACHE, "w"))
ok = [x for x in med if x]
if not ok:
    sys.exit(f"{os.path.basename(P)[:40]}: nenhum rosto achado nos takes de tela cheia; nada mudou")
med = [x if x or fixo(s) else [float(np.median([o[0] for o in ok])), float(np.median([o[1] for o in ok]))]
       for x, s in zip(med, segs)]


def cobre_quadro(e, tx, ty, ang, folga=0.004):
    """com o take girado (graus do CapCut), a imagem ainda cobre os 4 cantos do quadro 9:16?"""
    if abs(ang) < 0.01:
        return abs(tx) <= e - 1 + 1e-9 and abs(ty) <= e - 1 + 1e-9
    W, H = 9.0, 16.0
    for sg in (1, -1):
        th = math.radians(ang) * sg; c, sn = math.cos(th), math.sin(th)
        cx, cy = tx * W / 2, -ty * H / 2
        for X in (-W / 2, W / 2):
            for Y in (-H / 2, H / 2):
                dx, dy = X - cx, Y - cy
                u, v = c * dx + sn * dy, -sn * dx + c * dy
                if abs(u) > e * W / 2 * (1 - folga) or abs(v) > e * H / 2 * (1 - folga):
                    return False
    return True


def sobra(fx, fy, e):
    """quanto o rosto fica fora do alvo (fração do quadro) na escala e, com a posição no limite da folga"""
    lim = (e - 1) / 2
    return max(0.0, abs((fx - 0.5) * e) - lim), max(0.0, abs((fy - 0.5) * e + 0.5 - OLHOS) - lim)


# conjuntos = takes seguidos com a mesma escala
grupos, atual = [], []
for i, s in enumerate(segs):
    if fixo(s):   # take de tela dividida etc.: fecha o conjunto e fica de fora
        if atual:
            grupos.append(atual); atual = []
        continue
    if atual and round(s["clip"]["scale"]["x"], 3) != round(segs[atual[-1]]["clip"]["scale"]["x"], 3):
        grupos.append(atual); atual = []
    atual.append(i)
if atual:
    grupos.append(atual)

# Parte de cada take que aparece (o motion em tela cheia, trilha "B-roll", esconde o take embaixo)
cobre = [(s["target_timerange"]["start"], s["target_timerange"]["start"] + s["target_timerange"]["duration"])
         for t in d["tracks"] if t is not principal and t["type"] == "video" and "roll" in (t.get("name") or "").lower()
         for s in t["segments"] if not mats.get(s["material_id"], {}).get("path", "").lower().endswith(".mov")   # .mov com alfa: ela aparece
         and s["clip"]["scale"]["x"] >= 0.99 and abs(s["clip"]["transform"]["x"]) < 0.05
         and abs(s["clip"]["transform"]["y"]) < 0.05]   # só B-roll de tela cheia esconde o take


def visivel(s):
    a = s["target_timerange"]["start"]; b = a + s["target_timerange"]["duration"]
    return max(0, (b - a) - sum(max(0, min(b, y) - max(a, x)) for x, y in cobre))


def mediana(vals, pesos):
    o = sorted(zip(vals, pesos)); tot = sum(pesos); acc = 0
    for v, w in o:
        acc += w
        if acc >= tot / 2:
            return v
    return o[-1][0]


# 2026-11-29 (Sabrina 36): centrar take a take fazia a imagem pular de lado a cada corte ("essas variações de eixo
# x e y de uma forma muito doida ... centralidade ... e escala ... sempre com zoom in, zoom out"). Uma posição por
# conjunto deixava takes até 9% fora do centro (ela anda no quadro). Então: o conjunto se DIVIDE onde o rosto muda de
# lugar, e o pedaço novo ganha outro zoom; a posição nunca muda sem zoom junto. --por-take = o jeito antigo.
POR_TAKE = "por-take" in OPT
NIVEIS = [1.1, 1.3, 1.5]
TOLX, TOLY = 0.025, 0.03   # quanto o rosto de um take pode ficar fora do alvo (fração do quadro)


def cabe(idx, e):
    v = [j for j in idx if visivel(segs[j]) > 0]
    if not v:
        return True
    xs = [med[j][0] for j in v]; ys = [med[j][1] for j in v]
    return (max(xs) - min(xs)) / 2 * e <= TOLX and (max(ys) - min(ys)) / 2 * e <= TOLY


pedacos = []   # (takes, escala do conjunto original, é o 1º pedaço do conjunto)
for g in grupos:
    e0 = round(segs[g[0]]["clip"]["scale"]["x"], 4)
    if not POR_TAKE and min(abs(n - e0) for n in NIVEIS) <= 0.1:   # volta ao nível do plano (1,18 sobe de novo se precisar)
        e0 = min(NIVEIS, key=lambda n: abs(n - e0))
    if POR_TAKE:
        pedacos += [([i], e0, k == 0) for k, i in enumerate(g)]
        continue
    cur = []
    for i in g:
        if cur and not cabe(cur + [i], e0):
            pedacos.append((cur, e0, not any(cur[0] in x[0] for x in pedacos) and cur[0] == g[0])); cur = []
        cur.append(i)
    pedacos.append((cur, e0, cur[0] == g[0]))

rel, telas, novos, ant = [], [], 0, None
for k, (idx, e0, primeiro) in enumerate(pedacos):
    if POR_TAKE or (primeiro and e0 != ant):
        e = e0
    else:   # pedaço novo (ou colado num de mesma escala): outro nível, diferente do anterior e do próximo
        prox = pedacos[k + 1][1] if k + 1 < len(pedacos) and pedacos[k + 1][2] else None
        cands = [n for n in NIVEIS if abs(n - (ant or 0)) > 0.05 and (prox is None or abs(n - prox) > 0.05)] or \
                [n for n in NIVEIS if abs(n - (ant or 0)) > 0.05]
        e = min(cands, key=lambda n: (abs(n - e0), -n if (ant or 0) < e0 else n))
        novos += 1
    v = [j for j in idx if visivel(segs[j]) > 0] or idx
    alvo = ((max(med[j][0] for j in v) + min(med[j][0] for j in v)) / 2,
            (max(med[j][1] for j in v) + min(med[j][1] for j in v)) / 2)
    e1 = e
    while e < 2.0 and max(sobra(*alvo, e)) > TOL:
        e = round(e + 0.01, 2)
    if e != e1 and not POR_TAKE:   # subiu para caber o centro: usa o nível seguinte, longe do zoom de antes e do próximo
        prox = pedacos[k + 1][1] if k + 1 < len(pedacos) and pedacos[k + 1][2] else None
        e = next((n for n in NIVEIS if n >= e and abs(n - (ant or 0)) >= 0.14 and (prox is None or abs(n - prox) >= 0.14)),
                 next((n for n in NIVEIS if n >= e and abs(n - (ant or 0)) >= 0.14), e))
    if e != e1:
        rel.append((round(segs[idx[0]]["target_timerange"]["start"] / 1e6, 2), len(idx), e1, e))
    lim = e - 1
    tx = max(-lim, min(lim, -2 * (alvo[0] - 0.5) * e))
    ty = max(-lim, min(lim, 2 * (0.5 + (alvo[1] - 0.5) * e - OLHOS)))
    ang = segs[idx[0]]["clip"].get("rotation", 0.0) or 0.0
    for f in [x / 100 for x in range(100, -1, -2)]:   # take girado (ex.: -2°): puxa para o centro até cobrir os cantos
        if cobre_quadro(e, tx * f, ty * f, ang):
            tx, ty = tx * f, ty * f; break
    for i in idx:
        c = segs[i]["clip"]
        c["scale"] = {"x": e, "y": e}
        c["transform"] = {"x": round(tx, 4), "y": round(ty, 4)}
        if visivel(segs[i]) > 0:   # onde o rosto do take fica na tela (só os que aparecem)
            telas.append((0.5 + (med[i][0] - 0.5) * e + tx / 2, 0.5 + (med[i][1] - 0.5) * e - ty / 2,
                          segs[i]["target_timerange"]["start"] / 1e6))
    ant = e

xs, ys = [t[0] for t in telas] or [0.5], [t[1] for t in telas] or [OLHOS]
print(f"{os.path.basename(P)[:40]}: {len(segs)} takes em {len(grupos)} conjuntos -> {len(pedacos)} ({novos} zooms "
      f"novos); rosto na tela (takes à vista) x {min(xs):.3f}-{max(xs):.3f}, olhos y {min(ys):.3f}-{max(ys):.3f}"
      + (f"; {sum(1 for x in segs if fixo(x))} takes fora da tela cheia ou com keyframe ficaram como estavam"
         if any(fixo(x) for x in segs) else ""))
for t in telas:
    if abs(t[0] - 0.5) > TOLX + 0.005:
        print(f"  take em {t[2]:.2f}s: rosto em x {t[0]:.3f}")
for r in rel:
    print(f"  pedaço em {r[0]}s ({r[1]} takes): escala {r[2]} -> {r[3]} para caber o centro")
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
