#!/usr/bin/env python3
"""Etapas mecânicas da edição de reels (ver EDICAO.md), num lugar só.

Rode com o python do venv: tools/.venv/bin/python tools/reel.py <comando> ...

  novo <projeto> <video>                 cria o projeto 2160x3840 a 30 fps, importa o vídeo e o põe em T1
  transcrever <video> <trabalho>         áudio 16 kHz, Whisper (tempo por palavra), mapa de silêncios;
                                         imprime as frases com tempo, para escolher as tomadas
  cortes <trabalho> <trechos>            trechos = "ini-fim,ini-fim" (início da 1ª palavra e fim da
                                         última, tempos do Whisper, da tomada boa de cada trecho).
                                         Gera keep.json, words.json (legendas) e cortes.json.
                                         "ini-fim!" usa a borda exata (fim de frase falado baixinho)
  aplicar <projeto> <trabalho>           corta, 1.10x sem folgas, alinha à grade de quadros e salva
  nitidez <projeto>                      camada concat.adjust (sharpen 20.23) em T3
  listar <projeto>                       legendas com índice (para montar os planos)
  fechar <projeto>                       salva e solta o projeto da API (senão a janela não abre)

Fica para quem edita (a skill/o editor): escolher as tomadas, os planos de dinâmicas, zoom e
B-roll, e conferir os quadros.
"""
import json
import os
import subprocess
import sys
import wave

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from concat_api import Concat, timeline  # noqa: E402

VELOCIDADE = 1.10    # padrão do usuário desde 2026-10-21 (antes 1.05)
LIMIAR_PAUSA = -36.0   # dB RMS: abaixo disso por >= 0,15 s é pausa (respiração incluída)
LIMIAR_VOZ = -30.0     # dB RMS: a 1ª/última batida de voz de um trecho
JANELA = 0.025         # s
PAUSA_MIN = 0.21       # s de fonte (~0,19 s na timeline a 1.10x)
RESPIRO = 0.0525       # s deixados de cada lado de um corte de pausa
FOLGA_BORDA = 0.06     # s antes/depois da voz na borda de um trecho
FOLGA_FIM_FALA = 0.12  # s depois do fim da última palavra (o fim de frase é falado baixo)
CAUDA_CORTE = 0.13     # s a mais no FIM de cada take (pausa e trecho): ~4 quadros a 1,1x. A cauda da última
                       # palavra fica abaixo do limiar e era cortada (Sabrina 35, 2026-11-29: "precisei esticar 3 ou 4
                       # frames de cada corte")
# Ponta de palavra (2026-11-28, Sabrina 34/35/36/40): o "S" de "Se" no começo (-50 dB) e o "-s"/"-m" no fim
# ("perdas", "compensam": -38 a -49 dB) ficam abaixo do limiar de pausa e o corte comia a letra. Vale como
# fala: no fim, o REPIQUE depois da queda (o som cai, volta acima de PONTA_FIM_DB em até PONTA_FIM_MAX e só
# então some: é a consoante final), mais a cauda dele até PONTA_FIM_SOME; a queda lisa (eco da sala) continua
# sendo pausa. No começo do trecho, recua enquanto o som estiver acima de PONTA_INI_DB (o "S" de "Se", -50 a
# -54 dB), até PONTA_INI_MAX. O rms já vem nivelado a -25 LUFS, então os limiares absolutos valem para todos.
PONTA_FIM_DB, PONTA_FIM_MAX, PONTA_FIM_SOME = -42.0, 0.20, -48.0
PONTA_INI_DB, PONTA_INI_MAX = -57.0, 0.15


def _repique(rms, k0, limite):
    """Índice logo depois da consoante final que repica após a queda (ou k0 se não houver repique)."""
    fim, minimo, k = k0, 0.0, k0
    while k < min(limite, len(rms)) and (k - k0) * JANELA < PONTA_FIM_MAX:
        minimo = min(minimo, rms[k])
        if rms[k] > PONTA_FIM_DB and rms[k] > minimo + 5:
            fim = k + 1
        k += 1
    while fim > k0 and fim < min(limite, len(rms)) and rms[fim] > PONTA_FIM_SOME:
        fim += 1
    return fim


def _cauda(rms, k, limite, db, maximo, passo=1):
    """Anda de k (índice) enquanto rms > db, sem passar de limite nem de maximo segundos."""
    n = 0
    while 0 <= k < len(rms) and (k - limite) * passo < 0 and n * JANELA < maximo and rms[k] > db:
        k += passo
        n += 1
    return k


def api_de(projeto):
    api = Concat(projeto)
    api.sock.settimeout(600)
    try:
        api.call("project.get", path=projeto)   # aberto na janela? então é ela que responde
    except RuntimeError:
        api.call("project.open", path=projeto)
    return api


def novo(projeto, video, largura=2160, altura=3840, fps=30):
    projeto = os.path.abspath(projeto)
    api = Concat(projeto); api.sock.settimeout(600)
    if not os.path.exists(os.path.join(projeto, "concat.json")):
        api.call("project.create", location=os.path.dirname(projeto), name=os.path.basename(projeto),
                 video={"width": largura, "height": altura, "rateNum": fps, "rateDen": 1})
    v = api.call("project.open", path=projeto)
    if not v["project"]["media"]:
        api.call("media.import", path=projeto, file=os.path.abspath(video))
    v = api.view()
    tl = timeline(v)
    if not tl["clips"]:
        api.edit({"op": "addClip", "mediaId": v["project"]["media"][0]["id"],
                  "trackId": tl["tracks"][0]["id"], "start": 0.0})
    api.call("project.save", path=projeto)
    m = api.view()["project"]["media"][0]
    print(f"projeto {projeto}: {m['width']}x{m['height']}, {m['duration']:.2f}s, {fps} fps na timeline")


def _rms(wav):
    import numpy as np
    w = wave.open(wav); sr = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    h = int(sr * JANELA); n = len(x) // h
    return 20 * np.log10(np.sqrt((x[:n * h].reshape(n, h) ** 2).mean(1)) + 1e-9)


def transcrever(video, trabalho):
    import numpy as np
    os.makedirs(trabalho, exist_ok=True)
    wav = os.path.join(trabalho, "audio.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vn", "-ac", "1", "-ar", "16000", wav], check=True)
    import plataforma  # mlx-whisper no Mac, faster-whisper no Windows (mesmo modelo, mesmo formato)
    r = plataforma.transcrever(wav, language="pt")
    json.dump(r, open(os.path.join(trabalho, "transcript.json"), "w"), ensure_ascii=False)
    rms = _rms(wav)
    # Os limiares (voz -30, pausa -36 dB) valem para um bruto em torno de -25 LUFS. Bruto baixo (-30 a -32 LUFS,
    # Dra. Luciana no consultório, 2026-10-29) tinha a fala baixa tomada por pausa e cortada no meio da palavra:
    # a análise sobe o nível do bruto até -25 LUFS antes de medir (o áudio do vídeo não muda).
    import re
    e = subprocess.run(["ffmpeg", "-nostats", "-i", wav, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", e)
    if lufs:
        rms = rms + (-25.0 - float(lufs[-1]))
    np.save(os.path.join(trabalho, "rms.npy"), rms)
    quieto = rms < LIMIAR_PAUSA; sil = []; i = 0
    while i < len(rms):
        if quieto[i]:
            j = i
            while j < len(rms) and quieto[j]:
                j += 1
            if (j - i) * JANELA >= 0.15:
                sil.append((i * JANELA, j * JANELA))
            i = j
        else:
            i += 1
    json.dump(sil, open(os.path.join(trabalho, "sil_rms.json"), "w"))
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                               capture_output=True, text=True).stdout.strip())
    json.dump({"duracao": dur, "video": os.path.abspath(video)}, open(os.path.join(trabalho, "info.json"), "w"))
    for s in r["segments"]:
        print(f"{s['start']:7.2f}-{s['end']:7.2f} {s['text'].strip()}")


def cortes(trabalho, trechos):
    import numpy as np
    r = json.load(open(os.path.join(trabalho, "transcript.json")))
    palavras = [w for s in r["segments"] for w in s["words"]]
    sil = json.load(open(os.path.join(trabalho, "sil_rms.json")))
    rms = np.load(os.path.join(trabalho, "rms.npy"))
    dur = json.load(open(os.path.join(trabalho, "info.json")))["duracao"]
    # "ini-fim!" = borda exata (sem procurar a voz): para fim de frase falado baixinho, abaixo do limiar
    escolhas = [(tuple(float(x) for x in t.rstrip("!").split("-")), t.endswith("!")) for t in trechos.split(",")]
    keep = []
    for (a, b), exato in escolhas:
        if exato:
            keep.append([round(a - FOLGA_BORDA, 3), round(b + FOLGA_BORDA, 3)])
            continue
        # não invade a palavra de antes nem a de depois (outra tomada), mesmo que o Whisper erre
        antes = [w["end"] for w in palavras if w["end"] <= a + 0.05]
        depois = [w["start"] for w in palavras if w["start"] >= b - 0.05]
        ini_busca = max(a - 0.4, (max(antes) + 0.02) if antes else 0.0)
        fim_busca = min(b + 0.5, (min(depois) - 0.02) if depois else b + 0.5)
        i = int(ini_busca / JANELA)
        while i < len(rms) and rms[i] <= LIMIAR_VOZ:
            i += 1
        # Palavra falada baixo ("Então", -34 a -37 dB) fica abaixo do limiar de voz e o trecho começava
        # tarde (ou na palavra seguinte). Vale o 1º ponto com 50 ms acima do limiar de pausa, se for antes.
        k = int(max(ini_busca, a - 0.15) / JANELA)   # sem ir atrás de respiração antes do trecho pedido
        while k + 1 < len(rms) and k < i and not (rms[k] > LIMIAR_PAUSA and rms[k + 1] > LIMIAR_PAUSA):
            k += 1
        if k < i and k * JANELA < b:
            i = k
        i = _cauda(rms, i - 1, int(ini_busca / JANELA) - 1, PONTA_INI_DB, PONTA_INI_MAX, -1) + 1
        j = min(int(fim_busca / JANELA), len(rms) - 1)
        while j > i and rms[j] <= LIMIAR_VOZ:
            j -= 1
        fim = (j + 1) * JANELA + FOLGA_BORDA
        # O fim de frase sai baixinho ("pe-so", "u-so": -36 a -40 dB, quase o ruído), abaixo do limiar de
        # voz: o corte comia o fim da palavra (Ozempic, 2026-10-21). Vai até 0,12 s depois do fim da
        # última palavra do trecho, sem passar da palavra seguinte.
        ult = [w["end"] for w in palavras if w["start"] < b and w["end"] > b - 0.4]
        if ult:
            fim = max(fim, min(max(ult) + FOLGA_FIM_FALA, fim_busca))
        fim = max(fim, min(_repique(rms, j + 1, int(fim_busca / JANELA)) * JANELA + FOLGA_BORDA, fim_busca))
        # a folga nunca entra na palavra vizinha (de outra tomada): sobrava um "e…" no corte (2026-10-22)
        keep.append([round(max(i * JANELA - FOLGA_BORDA, ini_busca), 3), round(min(fim + CAUDA_CORTE, fim_busca), 3)])
    # Trechos que ficam colados no bruto (o fim esticado até o fim da palavra encosta no próximo, ou se
    # sobrepõem) viram um só: senão sobra um corte que não tira nada e só faz a imagem pular no meio da
    # frase (Ozempic, 32;28, 2026-10-21). Uma troca de zoom no meio de fala contínua é do zoom, não daqui.
    keep.sort()
    junto_keep = [keep[0]]
    for s_, e_ in keep[1:]:
        if s_ - junto_keep[-1][1] < 0.08:
            junto_keep[-1][1] = max(junto_keep[-1][1], e_)
        else:
            junto_keep.append([s_, e_])
    keep = junto_keep
    # palavras que cruzam os trechos; a 1ª costuma vir marcada cedo, então o corte de borda vale
    kw = []
    for w in palavras:
        for s, e in keep:
            if w["end"] > s + 0.1 and w["start"] < e - 0.05:
                kw.append(dict(w, start=max(w["start"], s + 0.06), end=min(w["end"], e - 0.06)))
                break
    # junta pedaços com hífen ("sente" + "-se") e põe maiúscula em início de frase
    junto = []
    for w in kw:
        t = w["word"].strip()
        if t.startswith("-") and junto:
            junto[-1] = dict(junto[-1], word=" " + junto[-1]["word"].strip() + t, end=w["end"])
        else:
            junto.append(w)
    for i, w in enumerate(junto):
        t = w["word"].strip()
        if t and (i == 0 or junto[i - 1]["word"].strip().endswith((".", "?", "!"))):
            w["word"] = " " + t[0].upper() + t[1:]
    json.dump(keep, open(os.path.join(trabalho, "keep.json"), "w"))
    json.dump(junto, open(os.path.join(trabalho, "words.json"), "w"), ensure_ascii=False)
    corte, prev = [], 0.0
    for s, e in keep:
        if s - prev > 0.01:
            corte.append([round(prev, 4), round(s, 4)])
        for a, b in sil:
            lo, hi = max(a, s), min(b, e)
            if hi - lo >= PAUSA_MIN and lo > s + 0.05 and hi < e - 0.05:
                ia, ib = int(lo / JANELA), int(hi / JANELA)
                lo, hi = lo + RESPIRO, hi - RESPIRO
                # fala corrida: uma palavra começa dentro da "pausa" e a de antes não fecha frase (ou a pausa é curta):
                # é consoante baixa, não pausa ("porque era" virava "para", 2026-10-29)
                k = next((k for k, w in enumerate(palavras) if lo + 0.03 < w["start"] < hi - 0.03), None)
                if k and (not palavras[k - 1]["word"].strip()[-1:] in ".,?!:;" or hi - lo < 0.3):
                    continue
                # consoante final ("-s", "-m") que repica depois da queda: fica com a palavra de antes. Só olha a
                # 1ª parte da pausa (o fim dela já é a subida da palavra seguinte).
                ka = _repique(rms, ia, ib - int(0.1 / JANELA))
                lo = max(lo, ka * JANELA + RESPIRO) + CAUDA_CORTE
                if hi - lo < 0.1:
                    continue
                corte.append([round(lo, 4), round(hi, 4)])
        prev = e
    corte.append([round(prev, 4), dur])
    json.dump(corte, open(os.path.join(trabalho, "cortes.json"), "w"))
    fica = dur - sum(b - a for a, b in corte)
    print("trechos:", keep)
    print(f"{len(junto)} palavras: " + " ".join(w["word"].strip() for w in junto))
    print(f"{len(corte)} cortes; fica {fica:.2f}s -> {fica / VELOCIDADE:.2f}s a {VELOCIDADE}x")
    print("confira o texto: erros do Whisper se corrigem editando words.json antes das legendas")


def aplicar(projeto, trabalho):
    subprocess.run([sys.executable, os.path.join(AQUI, "cortar_ao_vivo.py"), projeto,
                    os.path.join(trabalho, "cortes.json"), "--pausa", "0"], check=True)
    api = api_de(projeto)
    clips = sorted([c for c in timeline(api.view())["clips"] if c["kind"] == "video"], key=lambda c: c["start"])
    cmds, t, moves = [{"op": "setClipSpeed", "clipId": c["id"], "speed": VELOCIDADE} for c in clips], 0.0, []
    for c in clips:
        moves.append({"clipId": c["id"], "start": t, "trackId": c["trackId"]}); t += c["duration"] / VELOCIDADE
    cmds.append({"op": "moveClips", "moves": moves})
    api.batch(cmds)
    api.call("project.save", path=projeto)
    subprocess.run([sys.executable, os.path.join(AQUI, "alinhar_quadros.py"), projeto], check=True)
    api.call("project.save", path=projeto)
    v = sorted([c for c in timeline(api.view())["clips"] if c["kind"] == "video"], key=lambda c: c["start"])
    print(f"{len(v)} clipes a {VELOCIDADE}x; duração {v[-1]['start'] + v[-1]['duration']:.2f}s")


def nitidez(projeto):
    api = api_de(projeto)
    tl = timeline(api.view())
    fim = max(c["start"] + c["duration"] for c in tl["clips"] if c["kind"] == "video")
    for c in [c for c in tl["clips"] if c["kind"] == "layer"]:
        api.edit({"op": "removeClips", "clipIds": [c["id"]], "ripple": False})
    tl = timeline(api.edit({"op": "addLayerClip", "trackId": "T3", "start": 0.0, "duration": fim,
                            "effectId": "concat.adjust", "name": "Ajuste"}))
    camada = next(c for c in tl["clips"] if c["kind"] == "layer")
    api.edit({"op": "updateClip", "clipId": camada["id"], "patch": {"videoEffects": [
        {"enabled": True, "id": "concat.adjust", "params": {"sharpen": 20.23}}]}})
    api.call("project.save", path=projeto)
    print(f"nitidez 20.23 em T3, 0 a {fim:.2f}s")


def listar(projeto):
    api = api_de(projeto)
    t = sorted([c for c in timeline(api.view())["clips"] if c["kind"] == "text"], key=lambda c: c["start"])
    print(" ".join(f"{i}:{c['text']['content']}" for i, c in enumerate(t)))
    print("tempos:", " ".join(f"{i}@{c['start']:.2f}" for i, c in enumerate(t)))


def fechar(projeto):
    api = Concat(projeto)
    try:
        api.call("project.close", path=projeto, save=True)
        print("projeto salvo e solto da API")
    except RuntimeError as e:
        print("nada a fechar:", e)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    {"novo": novo, "transcrever": transcrever, "cortes": cortes, "aplicar": aplicar,
     "nitidez": nitidez, "listar": listar, "fechar": fechar}[cmd](*args)
