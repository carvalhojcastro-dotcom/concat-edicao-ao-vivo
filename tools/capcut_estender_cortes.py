#!/usr/bin/env python3
"""Estica o FIM de cada take da trilha principal em N quadros e empurra o resto da timeline junto (Sabrina,
2026-11-29: "você cortou praticamente uns 3 frames finais em cada corte, então o som de finalização de cada palavra
citada por último ficou cortado, precisei esticar 3 ou 4 frames de cada corte").

- Take: +N quadros de timeline no fim (fonte + N·quadro·velocidade), sem passar do arquivo, sem entrar no trecho de
  outro take e parando antes de uma fala nova que comece ali (subida forte do som depois da queda).
- Resto da timeline: cada ponto anda o que os takes anteriores esticaram. Legenda que acabava no corte acaba no
  corte novo; motion que atravessa cortes fica mais longo e desacelera um pouco (como ela faz à mão); efeito sonoro
  dentro de um motion acompanha a posição relativa nele; música, ajustes e imagens vão até o fim novo.
Uso: capcut_estender_cortes.py <projeto do CapCut> [--quadros=4] [--simular]   (CapCut fechado, ou numa cópia do projeto)"""
import glob, json, os, shutil, subprocess, sys, time, uuid

import numpy as np

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
OPT = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "1") for a in sys.argv[1:] if a.startswith("--"))
P = os.path.abspath(ARGS[0])
Q = int(OPT.get("quadros", 4))
SIMULAR = "simular" in OPT
F = 1e6 / 30
JAN = 0.01

alvos = [p for p in [os.path.join(P, "draft_info.json"), os.path.join(P, "template-2.tmp")]
         + glob.glob(os.path.join(P, "Timelines", "*", "draft_info.json"))
         + glob.glob(os.path.join(P, "Timelines", "*", "template-2.tmp")) if os.path.exists(p)]
if not SIMULAR and "com.lveditor.draft" in P and subprocess.run(["pgrep", "-x", "CapCut"], capture_output=True).returncode == 0:
    sys.exit("O CapCut está aberto: feche antes de gravar (ou use --simular).")
d = json.load(open(alvos[0]))
M = {m["id"]: (k, m) for k, v in d["materials"].items() if isinstance(v, list) for m in v if isinstance(m, dict) and "id" in m}
main = sorted(d["tracks"][0]["segments"], key=lambda s: s["target_timerange"]["start"])

_db = {}


def db(path):
    """nível em dB por janela de 10 ms do áudio do bruto"""
    if path not in _db:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                             capture_output=True).stdout
        a = np.frombuffer(raw, np.float32)
        n = int(16000 * JAN); a = a[: len(a) // n * n].reshape(-1, n)
        _db[path] = 10 * np.log10(np.mean(a ** 2, axis=1) + 1e-12)
    return _db[path]


# 1) quanto cada take pode esticar
ks, notas = [], []
for i, s in enumerate(main):
    k_, m = M[s["material_id"]]
    sp = s["speed"]; a = s["source_timerange"]["start"]; e = a + s["source_timerange"]["duration"]
    fim_max = m["duration"]
    for o in main:   # não entrar no trecho de outro take do mesmo arquivo
        if o is not s and M[o["material_id"]][1]["path"] == m["path"] and o["source_timerange"]["start"] >= e - 1000:
            fim_max = min(fim_max, o["source_timerange"]["start"])
    colado = fim_max - e < F * sp   # o take seguinte continua dali (só troca de zoom, não houve corte de som)
    lv = db(m["path"])
    ref = np.percentile(lv[int(a / 1e6 / JAN): int(e / 1e6 / JAN)], 90)
    ext = lv[int(e / 1e6 / JAN): int((e + Q * F * sp) / 1e6 / JAN) + 6]
    n_ext = int(Q * F * sp / 1e6 / JAN) + 1
    mn, nova = ext[0] if len(ext) else 0, None
    for j in range(min(n_ext, len(ext))):
        # fala nova: sobe 12 dB acima do mínimo, perto do nível da fala, e FICA alta (o "-s"/"-f" final que repica
        # e cai logo é a ponta da palavra de antes e entra no take)
        v = ext[j]; mn = min(mn, v)
        if j >= 3 and v > mn + 12 and v > ref - 15 and len(ext[j:j + 5]) == 5 and min(ext[j:j + 5]) > mn + 10:
            nova = e + (j - 2) * JAN * 1e6; break
    if nova:
        fim_max = min(fim_max, nova)
    k = max(0, min(Q, int((fim_max - e) / (F * sp) + 1e-6)))
    ks.append(k)
    if k < Q:
        motivo = ("take seguinte continua daqui" if colado else
                  "fala nova logo depois" if nova and nova <= fim_max else "encosta no próximo trecho")
        notas.append(f"take {i} ({s['target_timerange']['start'] / 1e6:.2f}s): +{k} quadros ({motivo})")

cortes = [s["target_timerange"]["start"] + s["target_timerange"]["duration"] for s in main]   # fim de cada take
acum = np.cumsum([0] + ks)   # acum[i] = quadros somados antes do take i


def novo(t):
    """posição nova de um ponto da timeline antiga (no corte exato, já depois do take que esticou)"""
    i = sum(1 for c in cortes if c <= t + 500)
    return t + acum[min(i, len(ks))] * F


# 2) takes
for i, s in enumerate(main):
    tt, st = s["target_timerange"], s["source_timerange"]
    fim = int(round(tt["start"] + tt["duration"] + acum[i + 1] * F))   # início e fim arredondados à parte: take
    tt["start"] = int(round(tt["start"] + acum[i] * F))                 # colado no seguinte continua colado
    tt["duration"] = fim - tt["start"]
    st["duration"] = int(round(st["duration"] + ks[i] * F * s["speed"]))

# 3) resto da timeline
motions = []
for t in d["tracks"]:
    if t.get("name") == "B-roll":
        motions += [(s["target_timerange"]["start"], s["target_timerange"]["start"] + s["target_timerange"]["duration"])
                    for s in t["segments"]]
fim_antigo, fim_novo = d["duration"], novo(d["duration"])
mud = {"desaceleradas": 0, "legendas": 0, "sfx": 0}
for t in d["tracks"][1:]:
    sfx = (t.get("name") or "").startswith("SFX")
    for s in t["segments"]:
        tt = s["target_timerange"]; a, b = tt["start"], tt["start"] + tt["duration"]
        if sfx:
            mo = next(((x, y) for x, y in motions if x <= a < y), None)
            na = novo(mo[0]) + (a - mo[0]) * (novo(mo[1]) - novo(mo[0])) / (mo[1] - mo[0]) if mo else novo(a)
            tt["start"] = int(round(na)); mud["sfx"] += 1
            continue
        na, nb = novo(a), (fim_novo if b >= fim_antigo - 500 else novo(b))
        tt["start"], tt["duration"] = int(round(na)), int(round(nb)) - int(round(na))
        if t["type"] == "text":
            mud["legendas"] += 1
        if abs((nb - na) - (b - a)) < 1 or not s.get("source_timerange"):
            continue
        kind, m = M.get(s["material_id"], ("", {}))
        st = s["source_timerange"]
        if m.get("type") == "photo" or kind == "audios":   # imagem e música só esticam (música nunca desacelera)
            st["duration"] = int(round((nb - na) * s["speed"]))
        else:   # vídeo com duração fixa (motion): desacelera para cobrir
            v = st["duration"] / (nb - na)
            s["speed"] = v
            for r in s["extra_material_refs"]:
                if M.get(r, ("",))[0] == "speeds":
                    M[r][1]["speed"] = v
            mud["desaceleradas"] += 1
d["duration"] = int(round(fim_novo))

print(f"{os.path.basename(P)[:40]}: {len(main)} takes, +{sum(ks)} quadros ({sum(ks) / 30:.2f}s); "
      f"duração {fim_antigo / 1e6:.2f}s -> {fim_novo / 1e6:.2f}s; {mud['desaceleradas']} motions desacelerados, "
      f"{mud['legendas']} legendas, {mud['sfx']} sfx")
for n in notas:
    print("  " + n)
for t in d["tracks"]:
    if t.get("name") == "B-roll":
        for s in t["segments"]:
            print(f"  motion {s['target_timerange']['start'] / 1e6:.2f}s dur {s['target_timerange']['duration'] / 1e6:.2f}s velocidade {s['speed']:.3f}")
if SIMULAR:
    sys.exit(0)
copia = os.path.expanduser(f"~/Desktop/Claude Code Skills/backup-capcut/{os.path.basename(P)} "
                           f"{time.strftime('%Y-%m-%d %H%M%S')} (antes de esticar cortes)")
for p in (alvos + glob.glob(os.path.join(P, "*.json"))) if "com.lveditor.draft" in P else []:   # cópia: sem backup
    dd = os.path.join(copia, os.path.relpath(p, P)); os.makedirs(os.path.dirname(dd), exist_ok=True); shutil.copy2(p, dd)
txt = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
for p in alvos:
    open(p, "w", encoding="utf-8").write(txt)
print("  gravado; backup:", copia)
