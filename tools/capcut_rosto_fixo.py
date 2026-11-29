#!/usr/bin/env python3
"""SUBSTITUÍDO por capcut_centralizar.py (2026-11-29): com um ponto só, os takes em que ela anda no quadro ficavam
fora do centro. Fica só para referência.

Enquadramento com UM ponto de rosto para o vídeo todo (pedido da Sabrina, 2026-11-28: "pare de fazer essas
variações loucas no eixo X e Y ... só varia a escala ... levante ela um pouquinho mais na tela").
Mede o rosto (Haar, 3 quadros por pedaço, mediana de tudo) e reescreve tx/ty de cada pedaço do plano do
capcut_montar só em função da escala: rosto em x 0,5 e y ALVO (0,355), dentro da folga.
Uso: capcut_rosto_fixo.py <vídeo bruto> <plano.json> [--alvo=0.355]"""
import json, subprocess, sys
import cv2, numpy as np
v, pl = [a for a in sys.argv[1:] if not a.startswith("--")][:2]
ALVO = next((float(a.split("=")[1]) for a in sys.argv if a.startswith("--alvo=")), 0.355)
p = json.load(open(pl)); pd = p["pedacos"]
casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
fs = []
for x in pd:
    for k in range(3):
        t = x["fonte"] + x["fonte_dur"] * (k + 0.5) / 3
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", v, "-frames:v", "1", "-vf", "scale=540:-2",
                              "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
        h = len(raw) // 540; img = np.frombuffer(raw, np.uint8).reshape(h, 540)
        f = [((a + w / 2) / 540, (b + hh / 2) / h, w / 540) for a, b, w, hh in casc.detectMultiScale(img, 1.1, 6, minSize=(40, 40))
             if 0.3 < (a + w / 2) / 540 < 0.75 and 0.15 < (b + hh / 2) / h < 0.5]
        if f: fs.append(max(f, key=lambda z: z[2]))
a = np.array(fs); FX, FY = float(np.median(a[:, 0])), float(np.median(a[:, 1]))
for x in pd:
    e = x["escala"]; lim = e - 1
    x["tx"] = round(max(-lim, min(lim, -2 * (FX - 0.5) * e)), 4)
    x["ty"] = round(max(-lim, min(lim, 2 * (0.5 + (FY - 0.5) * e - ALVO))), 4)
json.dump(p, open(pl, "w"), ensure_ascii=False, indent=1)
print(f"rosto mediano x {FX:.3f} y {FY:.3f} ({len(fs)} medidas); posições por escala:",
      sorted({(x["escala"], x["tx"], x["ty"]) for x in pd}))
