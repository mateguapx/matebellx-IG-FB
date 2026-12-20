"""REELS @matebellx: animación matemática vertical (1080×1920, 30 fps, 13 s, H.264) con música original hecha por código.

Estilo fijo (aprobado por Arty, dic 2026): fondo de fractales como el de las publicaciones (bot/fondos.js), dorado y crema,
Playfair + Cormorant. Guion de cada reel:
  0–0.4 s   aparece la figura base (puntos)             · el texto de arriba está fijo TODO el video, sin efectos
  0.5–5 s   se dibuja la figura
  5.2 s     entra la explicación abajo (sube con rebote) · la música pasa a la parte épica en 5 s
  6.4 s     entra la frase de cierre con el nombre de la figura
  hasta 13 s todo se queda fijo, sin efectos de salida.
Todo dentro de la zona segura de Reels (nada bajo la barra de arriba, los botones de la derecha ni el copy de abajo).

Figuras (campo "figura" del reel): desde el 20 dic 2026 cada reel es un CONCEPTO distinto, con su escena en
bot/escenas.py (teseracto, tablero de Galton, Monty Hall, péndulo doble…). Las de abajo son las figuras viejas (retiradas):
  {"tipo": "tabla", "k": 2, "n": 200}                 cada punto i se une con k·i mod n (k=2 cardioide, k=3 nefroide…)
  {"tipo": "rosa", "p": 5, "q": 2}                    r = cos(p/q·θ)
  {"tipo": "espirografo", "R": 5, "r": 3, "d": 5, "modo": "hipo"|"epi"}   hipotrocoide / epitrocoide
  {"tipo": "lissajous", "a": 3, "b": 4, "fase": 0.5}  x = sin(a·t + fase·π), y = sin(b·t)
  {"tipo": "girasol", "n": 700, "angulo": 137.508}    punto i en radio √i y ángulo i·angulo (filotaxis)
Uso: python -m bot.reel reel.json salida.mp4 [--still 2.5,12.9]
"""
import json
import math
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import cairocffi as cairo
import cv2
import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

from .config import BRAND, ROOT

W, H, FPS, DUR = 1080, 1920, 30, 13.0
NF = int(FPS * DUR)
FONTS = Path(__file__).parent / "vendor" / "fonts"
EMOJI_FONT = next((p for p in ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
                               "/usr/share/fonts/noto/NotoColorEmoji.ttf") if Path(p).exists()), None)
FALLBACK = next((p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
                             "/usr/share/fonts/dejavu/DejaVuSerif.ttf") if Path(p).exists()), None)
_rgb = lambda h: tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
FG, GOLD = _rgb(BRAND["fg"]), _rgb(BRAND["accent"])

# Geometría y zona segura (Reels/TikTok: ~250 px arriba, ~140 px a la derecha, ~420 px abajo)
CX, CY, R = 540, 830, 330
TXT_Y, EY, CYF = 400, 1178, 1362
MAXW = 780                      # ancho máximo de texto (centrado en CX: 150–930 px, libre de los botones)
SAFE = dict(top=250, right=940, bottom=1500, left=60)
T0, T1, T_EXP, T_CAR, T_IN = 0.5, 5.0, 5.2, 6.4, 0.4


def c01(x): return max(0.0, min(1.0, x))
def out_back(x, s=2.4):
    x = c01(x) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2
def out_cubic(x): return 1 - (1 - c01(x)) ** 3


# ---------------------------------------------------------------- texto
@lru_cache(None)
def _cmap(path):
    return set(TTFont(path).getBestCmap())

def _es_emoji(ch):
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or o in (0x2B50, 0x2B55, 0x203C, 0x2049)

def _runs(texto, fuente):
    """Divide el texto en tramos: fuente de marca, emoji o respaldo (flechas, símbolos). **x** = dorado."""
    out, oro = [], False
    i = 0
    while i < len(texto):
        if texto.startswith("**", i):
            oro = not oro; i += 2; continue
        ch = texto[i]; i += 1
        if ch in "️‍":
            if out and out[-1][1] == "emoji": out[-1][0] += ch
            continue
        kind = "emoji" if _es_emoji(ch) else ("main" if ord(ch) in _cmap(fuente) or ch == " " else "fb")
        if out and out[-1][1] == kind and out[-1][2] == oro and kind != "emoji":
            out[-1][0] += ch
        else:
            out.append([ch, kind, oro])
    return out

def _emoji_img(e, size):
    im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), e, font=ImageFont.truetype(EMOJI_FONT, 109), embedded_color=True)
    bb = im.getbbox()
    if not bb: return None
    im = im.crop(bb); k = size / max(im.size)
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)

def linea(d, img, texto, fuente, tam, color, y, maxw=MAXW, medir=False):
    """Dibuja una línea centrada en CX ajustando el tamaño para que quepa en maxw. Devuelve (ancho, tamaño)."""
    while True:
        f = ImageFont.truetype(str(fuente), tam)
        fb = ImageFont.truetype(FALLBACK, int(tam * 0.82)) if FALLBACK else f
        runs = _runs(texto, str(fuente))
        def ancho(r):
            if r[1] == "emoji": return tam * 0.95 + tam * 0.15
            return d.textlength(r[0], font=f if r[1] == "main" else fb)
        tot = sum(ancho(r) for r in runs)
        if tot <= maxw or tam <= 30: break
        tam -= 2
    if medir: return tot, tam
    x = CX - tot / 2
    for r in runs:
        col = (GOLD if r[2] else color) + (255,)
        if r[1] == "emoji":
            e = _emoji_img(r[0], int(tam * 0.95))
            if e: img.alpha_composite(e, (int(x + tam * 0.08), int(y + tam * 0.33)))
        elif r[1] == "fb":
            d.text((x, y + f.getmetrics()[0] - fb.getmetrics()[0]), r[0], font=fb, fill=col)  # misma línea base
        else:
            d.text((x, y), r[0], font=f, fill=col)
        x += ancho(r)
    return tot, tam

def _capa(h, dibujar):
    img = Image.new("RGBA", (W, h), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    dibujar(d, img)
    a = np.array(img).astype(np.float32)
    return a[:, :, :3][:, :, ::-1].copy(), a[:, :, 3:] / 255

def capa_arriba(lineas):
    def dib(d, img):
        if len(lineas) == 1:
            linea(d, img, lineas[0], FONTS / "playfair-display-latin-500-normal.ttf", 96, FG, 95)
            return
        linea(d, img, lineas[0], FONTS / "playfair-display-latin-500-normal.ttf", 92, FG, 20)
        linea(d, img, lineas[1], FONTS / "playfair-display-latin-500-italic.ttf", 104, GOLD, 140)
    return _capa(330, dib)

def capa_explicacion(lineas):
    def dib(d, img):
        linea(d, img, lineas[0], FONTS / "cormorant-garamond-latin-600-normal.ttf", 62, FG, 8)
        if len(lineas) > 1:
            linea(d, img, lineas[1], FONTS / "playfair-display-latin-500-italic.ttf", 54, GOLD, 98)
    return _capa(200, dib)

def capa_cierre(lineas):
    def dib(d, img):
        for i, t in enumerate(lineas[:2]):
            linea(d, img, t, FONTS / "cormorant-garamond-latin-600-italic.ttf", 54, FG, 4 + 62 * i)
    return _capa(140, dib)

def sombra(al):  # como el text-shadow de las publicaciones
    return np.clip(cv2.GaussianBlur(al[:, :, 0], (0, 0), 16) * 2.2, 0, 0.9)[:, :, None]


# ---------------------------------------------------------------- fondo (el de las publicaciones)
def fondo(motivo, semilla, cache_dir):
    cache_dir.mkdir(parents=True, exist_ok=True)
    png = cache_dir / f"bg-{motivo}-{semilla}.png"
    if not png.exists():
        from playwright.sync_api import sync_playwright
        from . import render
        render.W, render.H = W, H
        html = render._page(render._fondo(motivo, semilla) + '<div class="marco"></div>')
        tmp = render.VENDOR.parent / f"_reel_bg_{motivo}_{semilla}.html"
        tmp.write_text(html)
        try:
            with sync_playwright() as p:
                b = p.chromium.launch(); pg = b.new_page(viewport={"width": W, "height": H})
                pg.goto(tmp.as_uri()); pg.wait_for_timeout(1500); pg.screenshot(path=str(png)); b.close()
        finally:
            tmp.unlink(missing_ok=True)
    a = cv2.imread(str(png)).astype(np.float32) * 1.35          # más vivo que en los posts (petición de Arty)
    y, x = np.mgrid[0:H, 0:W]
    dd = np.sqrt(((x - CX) / 430) ** 2 + ((y - CY) / 430) ** 2)
    m = 0.35 + 0.65 * np.clip((dd - 0.75) / 0.6, 0, 1)          # más oscuro detrás de la figura
    m *= (1 - np.exp(-((y - 1300) / 150) ** 2) * 0.45) * (1 - np.exp(-((y - 400) / 110) ** 2) * 0.4)  # y de los textos
    return np.clip(a * m[..., None], 0, 255)


# ---------------------------------------------------------------- figuras
def _surf():
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); c = cairo.Context(s)
    c.set_operator(cairo.OPERATOR_ADD); c.set_line_cap(cairo.LINE_CAP_ROUND); c.set_line_join(cairo.LINE_JOIN_ROUND)
    return s, c

def _np(s):
    return np.ndarray((H, W, 4), np.uint8, s.get_data())[:, :, :3].astype(np.float32)

def _mezcla(flash):
    return [(g + (f - g) * flash) / 255 for g, f in zip(GOLD, FG)]


class Tabla:
    """Cada punto i del círculo se une con k·i mod n. El punto 0 abajo: la figura queda simétrica respecto a la vertical
    (con k=2 la cúspide de la cardioide queda arriba y se lee como corazón)."""
    def __init__(self, f):
        self.k, self.n = int(f.get("k", 2)), int(f.get("n", 200))
        rot = math.radians(f.get("rot", 0))
        a = [math.pi / 2 + rot + 2 * math.pi * i / self.n for i in range(self.n)]
        self.P = [(CX + R * math.cos(t), CY + R * math.sin(t)) for t in a]
        self.LD = 0.32
        self.TL = [T0 + (T1 - self.LD - T0) * (i / (self.n - 1)) ** 0.85 for i in range(self.n)]
        self.SRC = {j: [i for i in range(self.n) if (self.k * i) % self.n == j] for j in range(self.n)}

    def guia(self, c):
        c.arc(CX, CY, R, 0, 2 * math.pi); c.set_source_rgba(*[v / 255 for v in GOLD], 0.16); c.set_line_width(1.5); c.stroke()

    def lineas(self, t):
        s, c = _surf()
        for i in range(self.n):
            j = (self.k * i) % self.n
            u = (t - self.TL[i]) / self.LD
            if j == i or u <= 0: continue
            p = out_cubic(u); (x0, y0), (x1, y1) = self.P[i], self.P[j]
            flash = math.exp(-max(0, t - self.TL[i] - self.LD) / 0.25) if u >= 1 else 1.0
            c.set_source_rgba(*_mezcla(flash), 0.30 + 0.30 * flash); c.set_line_width(1.6 + 0.8 * flash)
            c.move_to(x0, y0); c.line_to(x0 + (x1 - x0) * p, y0 + (y1 - y0) * p); c.stroke()
        return _np(s)

    def puntos(self, t, c):
        for i in range(self.n):
            st = 0.4 * ((i * 37) % self.n) / self.n * 0.62
            sc = out_back((t - st) / 0.15, 3.0)
            if sc <= 0: continue
            hit = any(abs(t - self.TL[q] - self.LD) < 0.12 for q in self.SRC[i])
            c.set_source_rgba(*[v / 255 for v in (FG if (i == 0 or hit) else GOLD)], 1)
            c.arc(*self.P[i], 4.0 * sc * (1.5 if hit else 1), 0, 2 * math.pi); c.fill()


class Curva:
    """Curva paramétrica que se traza con una pluma brillante entre 0.5 y 5 s."""
    def __init__(self, f):
        tipo = f["tipo"]
        if tipo == "rosa":
            p, q = int(f.get("p", 5)), int(f.get("q", 1)); k = p / q
            per = math.pi * q if (p % 2 and q % 2) else 2 * math.pi * q
            ts = np.linspace(0, per, 4000); r = np.cos(k * ts)
            xy = np.stack([r * np.cos(ts), r * np.sin(ts)], 1)
        elif tipo == "espirografo":
            Rg, rg, d = float(f.get("R", 5)), float(f.get("r", 3)), float(f.get("d", 5))
            vueltas = int(rg / math.gcd(int(Rg), int(rg))) if float(Rg).is_integer() and float(rg).is_integer() else 10
            ts = np.linspace(0, 2 * math.pi * vueltas, 6000)
            if f.get("modo", "hipo") == "epi":
                x = (Rg + rg) * np.cos(ts) - d * np.cos((Rg + rg) / rg * ts)
                y = (Rg + rg) * np.sin(ts) - d * np.sin((Rg + rg) / rg * ts)
            else:
                x = (Rg - rg) * np.cos(ts) + d * np.cos((Rg - rg) / rg * ts)
                y = (Rg - rg) * np.sin(ts) - d * np.sin((Rg - rg) / rg * ts)
            xy = np.stack([x, y], 1)
        elif tipo == "lissajous":
            a, b, fase = float(f.get("a", 3)), float(f.get("b", 4)), float(f.get("fase", 0.5))
            ts = np.linspace(0, 2 * math.pi, 4000)
            xy = np.stack([np.sin(a * ts + fase * math.pi), np.sin(b * ts)], 1)
        else:
            raise ValueError(f"figura desconocida: {tipo}")
        rot = math.radians(f.get("rot", -90 if tipo == "rosa" else 0))
        xy = xy @ np.array([[math.cos(rot), math.sin(rot)], [-math.sin(rot), math.cos(rot)]])
        xy = xy / np.abs(xy).max() * R
        self.P = np.stack([CX + xy[:, 0], CY - xy[:, 1]], 1)

    def guia(self, c):
        pass

    def lineas(self, t):
        s, c = _surf()
        n = len(self.P); u = out_cubic((t - T0) / (T1 - T0)) if t > T0 else 0
        m = int(u * (n - 1))
        if m < 1: return _np(s)
        # trazo asentado + estela brillante cerca de la pluma
        c.set_source_rgba(*_mezcla(0), 0.85); c.set_line_width(3.0)
        c.move_to(*self.P[0])
        for x, y in self.P[1:m + 1]: c.line_to(x, y)
        c.stroke()
        if t < T1 + 0.4:
            cola = max(0, m - 140)
            for k in range(cola, m, 10):
                a = (k - cola) / max(1, m - cola)
                c.set_source_rgba(*_mezcla(1), 0.5 * a); c.set_line_width(3 + 2 * a)
                c.move_to(*self.P[k])
                for x, y in self.P[k + 1:min(m, k + 10) + 1]: c.line_to(x, y)
                c.stroke()
        return _np(s)

    def puntos(self, t, c):
        if T0 < t < T1 + 0.2:
            n = len(self.P); m = int(out_cubic((t - T0) / (T1 - T0)) * (n - 1))
            c.set_source_rgba(*[v / 255 for v in FG], 1); c.arc(*self.P[m], 7, 0, 2 * math.pi); c.fill()


class Girasol:
    """Filotaxis: el punto i va en radio √i y ángulo i·(ángulo de oro). Aparecen de adentro hacia afuera."""
    def __init__(self, f):
        self.n = int(f.get("n", 700)); ang = math.radians(float(f.get("angulo", 137.508)))
        i = np.arange(1, self.n + 1)
        r = np.sqrt(i) / math.sqrt(self.n) * (R - 8)
        self.P = np.stack([CX + r * np.cos(i * ang), CY + r * np.sin(i * ang)], 1)
        self.TL = T0 + (T1 - 0.3 - T0) * (i - 1) / (self.n - 1)
        self.rad = 2.5 + 3.5 * np.sqrt(i / self.n)

    def guia(self, c):
        pass

    def lineas(self, t):
        s, c = _surf()
        for k in range(self.n):
            u = (t - self.TL[k]) / 0.18
            if u <= 0: break
            flash = math.exp(-max(0, t - self.TL[k] - 0.18) / 0.3)
            c.set_source_rgba(*_mezcla(flash), 0.45 + 0.4 * flash)
            c.arc(*self.P[k], self.rad[k] * out_back(u, 2.5), 0, 2 * math.pi); c.fill()
        return _np(s)

    def puntos(self, t, c):
        pass


def figura(f):
    from .escenas import ESCENAS
    if f["tipo"] in ESCENAS:
        return ESCENAS[f["tipo"]](f)
    return {"tabla": Tabla, "girasol": Girasol}.get(f["tipo"], Curva)(f)


# ---------------------------------------------------------------- video
class Reel:
    def __init__(self, item, cache_dir):
        self.fig = figura(item["figura"])
        bg = fondo(item.get("fondo", "fractal"), int(item.get("semilla", 9)), cache_dir)
        s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); c = cairo.Context(s)
        self.fig.guia(c)
        self.bg = bg + _np(s)
        self.arriba = capa_arriba(item["arriba"])
        self.exp = capa_explicacion(item["explicacion"])
        self.cie = capa_cierre(item["cierre"])
        self._fija = None

    def _figura(self, t):
        fin = getattr(self.fig, "fin", T1 + 1.0)
        if t >= fin and self._fija is not None:
            return self._fija.copy()
        L = self.fig.lineas(t)
        glow = cv2.GaussianBlur(L, (0, 0), 14) * 1.6 + cv2.GaussianBlur(L, (0, 0), 40) * 1.2
        img = self.bg + L + glow
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); c = cairo.Context(s)
        self.fig.puntos(t, c)
        a = np.ndarray((H, W, 4), np.uint8, s.get_data()).astype(np.float32)
        img = img * (1 - a[:, :, 3:] / 255) + a[:, :, :3]
        if t >= fin: self._fija = img.copy()
        return img

    @staticmethod
    def _pegar(img, capa, y, t0, t):
        rgb, al = capa
        if t0 is not None:  # entrada: sube 40 px con rebote y aparece rápido; luego fija
            u = (t - t0) / T_IN
            if u <= 0: return
            if u < 1:
                p = out_back(u, 2.0); sc = 0.9 + 0.1 * p; k = c01(u * 2.5)
                M = np.float32([[sc, 0, CX * (1 - sc)], [0, sc, rgb.shape[0] / 2 * (1 - sc) + 40 * (1 - p)]])
                rgb = cv2.warpAffine(rgb, M, (W, rgb.shape[0])); al = cv2.warpAffine(al, M, (W, rgb.shape[0]))[:, :, None] * k
        h = rgb.shape[0]; reg = img[y:y + h]
        reg *= 1 - sombra(al); img[y:y + h] = reg * (1 - al) + rgb * al

    def frame(self, f):
        t = f / FPS
        img = self._figura(t)
        self._pegar(img, self.arriba, TXT_Y - self.arriba[0].shape[0] // 2, None, t)   # fijo, sin efectos
        self._pegar(img, self.exp, EY, T_EXP, t)
        self._pegar(img, self.cie, CYF, T_CAR, t)
        return np.clip(img, 0, 255).astype(np.uint8)


def avisos_texto(item) -> list[str]:
    """Revisa que cada línea quepa sin encogerse demasiado (el tamaño mínimo legible)."""
    out = []
    d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    specs = [("arriba", 0, "playfair-display-latin-500-normal.ttf", 92, 70),
             ("arriba", 1, "playfair-display-latin-500-italic.ttf", 104, 76),
             ("explicacion", 0, "cormorant-garamond-latin-600-normal.ttf", 62, 50),
             ("explicacion", 1, "playfair-display-latin-500-italic.ttf", 54, 42),
             ("cierre", 0, "cormorant-garamond-latin-600-italic.ttf", 54, 44),
             ("cierre", 1, "cormorant-garamond-latin-600-italic.ttf", 54, 44)]
    for campo, i, fuente, tam, minimo in specs:
        ls = item.get(campo) or []
        if i < len(ls):
            _, t = linea(d, None, ls[i], FONTS / fuente, tam, FG, 0, medir=True)
            if t < minimo:
                out.append(f"{campo}[{i}] demasiado largo («{ls[i]}»): se encoge a {t}px (mín. {minimo})")
    return out


def render(item, salida: Path, cache_dir: Path, musica: bool = True):
    from .musica import componer
    salida = Path(salida); salida.parent.mkdir(parents=True, exist_ok=True)
    reel = Reel(item, cache_dir)
    mudo = salida.with_suffix(".mudo.mp4")
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                          "-pix_fmt", "yuv420p", "-profile:v", "high", "-movflags", "+faststart", str(mudo)],
                         stdin=subprocess.PIPE)
    for f in range(NF):
        p.stdin.write(reel.frame(f).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg falló al codificar el video")
    if not musica:
        mudo.replace(salida); return salida
    wav = salida.with_suffix(".wav")
    componer(wav, int(item.get("musica", 0)), DUR, golpe=T1)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mudo), "-i", str(wav), "-c:v", "copy",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                    "-shortest", "-movflags", "+faststart", str(salida)], check=True)
    mudo.unlink(); wav.unlink()
    return salida


def stills(item, ts, carpeta: Path, cache_dir: Path) -> list[Path]:
    reel = Reel(item, cache_dir); out = []
    carpeta.mkdir(parents=True, exist_ok=True)
    for t in ts:
        p = carpeta / f"{item.get('id', 'reel')}-{t:04.1f}s.png"
        cv2.imwrite(str(p), reel.frame(int(t * FPS))); out.append(p)
    return out


if __name__ == "__main__":
    item = json.loads(Path(sys.argv[1]).read_text())
    if "--still" in sys.argv:
        ts = [float(x) for x in sys.argv[sys.argv.index("--still") + 1].split(",")]
        print(stills(item, ts, Path(sys.argv[2]), ROOT / "out" / "cache"))
    else:
        print(render(item, Path(sys.argv[2]), ROOT / "out" / "cache"))
