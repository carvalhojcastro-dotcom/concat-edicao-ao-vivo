#!/usr/bin/env python3
"""Folha de conferência do enquadramento de um projeto do CapCut: o quadro do meio de cada take como o CapCut mostra
(escala + posição do draft), com a linha do centro (vertical) e a altura dos olhos (y 0,335) desenhadas.
O rosto tem de estar na linha e o fundo parado dentro de cada conjunto de zoom (regra geral, EDICAO.md seção 3).
Uso: capcut_folha_centro.py <projeto do CapCut> <saida.jpg>"""
import json, subprocess, sys, os
import numpy as np, cv2
P, saida = sys.argv[1], sys.argv[2]
OLHOS = 0.335
d = json.load(open(os.path.join(P, "draft_info.json")))
mats = {m["id"]: m for m in d["materials"]["videos"]}
principal = next(t for t in d["tracks"] if t["type"] == "video")
VISTA = os.path.expanduser("~/Library/Containers/com.lemon.lvoverseas/Data")
caminho = lambda p: p if os.path.exists(p) or not p.startswith(VISTA) else os.path.expanduser("~") + p[len(VISTA):]
W, H = 540, 960; tw, th = 180, 320
ims = []
for s in sorted(principal["segments"], key=lambda s: s["target_timerange"]["start"]):
    m = mats[s["material_id"]]
    t = (s["source_timerange"]["start"] + s["source_timerange"]["duration"] / 2) / 1e6
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", caminho(m["path"]), "-frames:v", "1", "-vf", f"scale={W}:{H}",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    img = np.frombuffer(raw, np.uint8).reshape(H, W, 3)
    c = s["clip"]; e = c["scale"]["x"]; tx, ty = c["transform"]["x"], c["transform"]["y"]
    # tela = e*(fonte - centro) + centro + desloc
    M = np.array([[e, 0, W / 2 * (1 - e) + tx * W / 2], [0, e, H / 2 * (1 - e) - ty * H / 2]], np.float32)
    out = cv2.warpAffine(img, M, (W, H), borderValue=(255, 0, 255))
    cv2.line(out, (W // 2, 0), (W // 2, H), (230, 220, 40), 2)
    cv2.line(out, (0, int(OLHOS * H)), (W, int(OLHOS * H)), (40, 220, 230), 1)
    out = cv2.resize(out, (tw, th))
    cv2.putText(out, f"{s['target_timerange']['start']/1e6:.1f}s x{e:.2f}", (4, th - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
    ims.append(out)
cols = 9
while len(ims) % cols: ims.append(np.zeros((th, tw, 3), np.uint8))
rows = [np.hstack(ims[i:i + cols]) for i in range(0, len(ims), cols)]
cv2.imwrite(saida, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
print(saida)
