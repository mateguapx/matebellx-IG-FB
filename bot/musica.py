"""Música original de los reels, compuesta por código (sin derechos de terceros): SOLO piano (decisión de Arty,
16 dic 2026: nada de cuerdas, sintes ni timbal, y nada muy agudo). Primera parte suave (arpegio) mientras se dibuja
la figura; en `golpe` (cuando la figura queda completa) entra un acorde grave más lleno y la melodía en registro
medio; se apaga en el último 1.2 s.
`variante` (entero) elige tonalidad, progresión y melodía, para que los reels no suenen todos igual."""
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

SR = 44100
# progresiones en grados (0 = tónica mayor); la parte épica empieza en el 3er acorde (sobre el golpe)
PROGRESIONES = [
    ["vi", "IV", "I", "V", "IV", "I"],
    ["vi", "V", "IV", "V", "IV", "I"],
    ["I", "iii", "IV", "V", "vi", "I"],
    ["vi", "IV", "I", "V", "ii", "I"],
    ["IV", "V", "vi", "IV", "V", "I"],
]
GRADOS = {"I": (0, [7, 12, 16]), "ii": (2, [5, 9, 14]), "iii": (4, [7, 11, 16]), "IV": (5, [9, 12, 17]),
          "V": (7, [7, 11, 14]), "vi": (9, [9, 12, 16])}  # (bajo, voces) en semitonos sobre la tónica
ESCALA = [0, 2, 4, 5, 7, 9, 11, 12, 14, 16]
MELODIAS = [[6, 5, 5, 3, 4, 4, 2], [4, 5, 6, 5, 4, 3, 2], [7, 6, 4, 5, 3, 4, 2], [2, 4, 6, 7, 6, 5, 4]]
TONOS = [48, 50, 51, 53, 46, 47]  # do, re, mi♭, fa, si♭, si (graves)


def hz(m): return 440 * 2 ** ((m - 69) / 12)


def componer(salida, variante: int = 0, dur: float = 13.0, golpe: float = 5.0):
    rng = np.random.default_rng(1000 + variante)
    N = int(SR * dur); L = np.zeros(N); Rr = np.zeros(N)
    tono = TONOS[variante % len(TONOS)]
    prog = PROGRESIONES[(variante // len(TONOS)) % len(PROGRESIONES)]
    mel = MELODIAS[variante % len(MELODIAS)]
    compas = golpe / 2                       # 2 compases antes del golpe

    def add(sig, t0, pan=0.0, g=1.0):
        i = int(t0 * SR); n = min(len(sig), N - i)
        if n <= 0: return
        L[i:i + n] += sig[:n] * g * np.sqrt(0.5 * (1 - pan)); Rr[i:i + n] += sig[:n] * g * np.sqrt(0.5 * (1 + pan))

    def piano(m, d=2.2, vel=0.5):
        t = np.arange(int(d * SR)) / SR; f = hz(m); s = 0
        for k, a in enumerate([1, .45, .2, .08], 1):
            s = s + a * np.sin(2 * np.pi * f * k * np.sqrt(1 + 0.0002 * k * k) * t) * np.exp(-t * (1.2 + 0.8 * k))
        s = sosfilt(butter(2, 2500, fs=SR, output="sos"), s)
        return s * np.minimum(1, t / 0.006) * vel

    inicios = [0, compas, golpe, golpe + 2.5, golpe + 5.0, golpe + 6.25]
    for j, g in enumerate(prog):
        t0 = inicios[j]; t1 = inicios[j + 1] if j + 1 < len(inicios) else dur
        if t0 >= dur: break
        b, v = GRADOS[g]; b += tono - 12; v = [tono + x for x in v]; epico = t0 >= golpe
        notas = [v[0], v[1], v[2], v[1]]
        paso = compas / 8; k = 0; t = t0
        while t < t1 - 0.01:
            add(piano(notas[k % 4], vel=0.36 if epico else 0.32), t, pan=0.35 * (-1) ** k); k += 1; t += paso
        add(piano(b + 12, 3.0, 0.45), t0, -0.1)
        if epico:
            add(piano(b, 3.5, 0.4), t0, -0.2)
            for x in v:
                add(piano(x, 3.0, 0.22), t0 + 0.01, 0.1)
    largos = [1.25, 1.25, 0.625, 0.625, 1.25, 1.25, 1.7]
    t = golpe
    for grado, d in zip(mel, largos):
        if t >= dur - 0.5: break
        add(piano(tono + 12 + ESCALA[grado], 2.6, 0.42), t, 0.1); t += d

    tt = np.arange(int(2.4 * SR)) / SR
    for ch in (L, Rr):
        ir = rng.normal(0, 1, len(tt)) * np.exp(-tt * 2.6); ir[0] = 0
        ir = sosfilt(butter(1, 4000, fs=SR, output="sos"), ir)
        ch[:] = ch + fftconvolve(ch, ir)[:N] * 0.35 / np.abs(ir).sum() * 60
    st = np.stack([L, Rr], 1)
    st *= np.minimum(1, np.arange(N) / (0.02 * SR))[:, None]
    st *= np.clip((dur - np.arange(N) / SR) / 1.2, 0, 1)[:, None]
    st = np.tanh(st / np.abs(st).max() * 1.4) * 0.89
    wavfile.write(str(salida), SR, (st * 32767).astype(np.int16))
