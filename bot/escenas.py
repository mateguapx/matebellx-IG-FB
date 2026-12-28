"""ESCENAS de los reels @matebellx (dic 2026): cada concepto es una animación distinta, no solo otra curva.

Cada clase sigue la interfaz de bot/reel.py:
  guia(c)      dibujo fijo de fondo (cairo, aditivo)
  lineas(t)    capa aditiva con brillo (se le aplica glow)        -> se implementa con trazos(t, c)
  puntos(t, c) capa nítida encima (textos, bolitas, etiquetas)     -> se implementa con encima(t, c)
  fin          segundo a partir del cual la imagen ya no cambia (13 = se mueve todo el video)

La zona de la figura es el cuadro x 210–870, y 505–1160 (arriba va el gancho y abajo la explicación).
Todo lo aleatorio usa una semilla fija: el mismo reel se ve igual en la vista previa y al publicarse.
"""
import itertools
import math
from functools import lru_cache
from pathlib import Path

import cairocffi as cairo
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .reel import (CX, CY, FALLBACK, FG, FONTS, GOLD, H, T0, T1, W, _cmap, _mezcla, _np, _runs, _surf, c01,
                   out_back, out_cubic)

X0, X1, Y0, Y1 = 210, 870, 505, 1160
PF = "playfair-display-latin-500-normal.ttf"
PFI = "playfair-display-latin-500-italic.ttf"
CG = "cormorant-garamond-latin-600-normal.ttf"
GF, FF = tuple(v / 255 for v in GOLD), tuple(v / 255 for v in FG)


def lerp(a, b, u): return a + (b - a) * u
def suave(x): x = c01(x); return x * x * (3 - 2 * x)
def tramo(t, a, b): return c01((t - a) / (b - a))
def col(flash=0.0, a=1.0): return (*_mezcla(flash), a)
def oro(a=1.0): return (*GF, a)
def crema(a=1.0): return (*FF, a)


# ---------------------------------------------------------------- texto e imágenes sobre cairo
@lru_cache(2048)
def _glifo(s, tam, color, fuente):
    f = ImageFont.truetype(str(FONTS / fuente), tam)
    fb = ImageFont.truetype(FALLBACK, int(tam * 0.85)) if FALLBACK else f
    runs = _runs(s, str(FONTS / fuente))
    tmp = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    ws = [tmp.textlength(r[0], font=f if r[1] == "main" else fb) for r in runs]
    asc, desc = f.getmetrics()
    w, h = int(sum(ws)) + 12, asc + desc + 12
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    x = 6
    for r, wr in zip(runs, ws):
        c = (GOLD if r[2] else color) + (255,)
        if r[1] == "main":
            d.text((x, 6), r[0], font=f, fill=c)
        else:
            d.text((x, 6 + asc - fb.getmetrics()[0]), r[0], font=fb, fill=c)
        x += wr
    a = np.array(im).astype(np.float32)
    al = a[:, :, 3:4] / 255
    bgra = np.concatenate([a[:, :, 2::-1] * al, a[:, :, 3:4]], 2).astype(np.uint8)
    return bgra.tobytes(), w, h


def texto(c, s, x, y, tam=44, color=FG, fuente=PF, ancla="c", alpha=1.0):
    """Texto nítido centrado verticalmente en y. ancla: c (centro), i (izquierda), d (derecha). **x** = dorado."""
    if alpha <= 0.01 or not s:
        return
    data, w, h = _glifo(s, tam, color, fuente)
    surf = cairo.ImageSurface.create_for_data(bytearray(data), cairo.FORMAT_ARGB32, w, h, w * 4)
    dx = {"c": -w / 2, "i": -6, "d": -w + 6}[ancla]
    c.save(); c.set_operator(cairo.OPERATOR_OVER)
    c.set_source_surface(surf, x + dx, y - h / 2); c.paint_with_alpha(min(1.0, alpha)); c.restore()


def imagen(c, bgr, x, y, alpha=None):
    """Pega una imagen BGR (float 0-255) con alfa opcional (0-1) en (x, y)."""
    h, w = bgr.shape[:2]
    al = np.ones((h, w, 1), np.float32) if alpha is None else alpha.reshape(h, w, 1).astype(np.float32)
    bgra = np.concatenate([np.clip(bgr, 0, 255) * al, al * 255], 2).astype(np.uint8)
    surf = cairo.ImageSurface.create_for_data(bytearray(bgra.tobytes()), cairo.FORMAT_ARGB32, w, h, w * 4)
    c.save(); c.set_operator(cairo.OPERATOR_OVER); c.set_source_surface(surf, x, y); c.paint(); c.restore()


def poligono(c, pts):
    c.move_to(*pts[0])
    for p in pts[1:]:
        c.line_to(*p)
    c.close_path()


def circulo(c, x, y, r):
    c.new_sub_path(); c.arc(x, y, max(0.1, r), 0, 2 * math.pi)


def pie(c, t, s, tam=40, color=FG, fuente=PFI, desde=0.3):
    """Contador al pie de la figura: se va antes de que entre la explicación (5.2 s)."""
    texto(c, s, CX, 1128, tam, color, fuente, alpha=tramo(t, desde, desde + 0.3) * (1 - tramo(t, 4.85, 5.15)))


def tope(c, t, s, tam=36, color=FG, fuente=PFI, desde=0.3):
    """Contador arriba de la figura (se queda todo el video)."""
    texto(c, s, CX, 532, tam, color, fuente, alpha=tramo(t, desde, desde + 0.3))


class Escena:
    fin = 13.0

    def guia(self, c):
        pass

    def lineas(self, t):
        s, c = _surf()
        self.trazos(t, c)
        return _np(s)

    def puntos(self, t, c):
        self.encima(t, c)

    def trazos(self, t, c):
        pass

    def encima(self, t, c):
        pass


def _proy3(P, rx, ry, dist=7.0, escala=150.0, cy=CY):
    """Rota puntos 3D (ry alrededor de y, luego rx alrededor de x) y proyecta en perspectiva. Devuelve (xy, z)."""
    x, y, z = P[..., 0], P[..., 1], P[..., 2]
    x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
    y, z = y * math.cos(rx) - z * math.sin(rx), y * math.sin(rx) + z * math.cos(rx)
    k = dist / (dist - z)
    return np.stack([CX + x * k * escala, cy - y * k * escala], -1), z


# ================================================================ 1. triángulo de Sierpinski
class Sierpinski(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        self.niv = int(f.get("niveles", 6))
        lado = 640; h = lado * math.sqrt(3) / 2
        top = (CX, 545); self.base = [(top, (CX - lado / 2, 545 + h), (CX + lado / 2, 545 + h))]
        self.capas = [self.base]
        for _ in range(self.niv):
            nueva = []
            for a, b, cc in self.capas[-1]:
                ab = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2); bc = ((b[0] + cc[0]) / 2, (b[1] + cc[1]) / 2)
                ac = ((a[0] + cc[0]) / 2, (a[1] + cc[1]) / 2)
                nueva += [(a, ab, ac), (ab, b, bc), (ac, bc, cc)]
            self.capas.append(nueva)
        self.paso = (T1 - T0) / (self.niv + 0.4)

    def _nivel(self, t):
        return min(self.niv, int(max(0, t - T0) / self.paso)), tramo(t - T0, 0, self.paso) if t > T0 else 0

    def trazos(self, t, c):
        k = min(self.niv, int(max(0.0, t - T0) // self.paso))
        u = c01((t - T0 - k * self.paso) / 0.35) if t > T0 else 1
        for tri in self.capas[k]:
            poligono(c, tri)
        c.set_source_rgba(*col(0, 0.16)); c.fill_preserve()
        c.set_source_rgba(*col(1 - u if k else 0, 0.9)); c.set_line_width(max(1.2, 3.2 - 0.3 * k)); c.stroke()

    def encima(self, t, c):
        k = min(self.niv, int(max(0.0, t - T0) // self.paso))
        pie(c, t, f"{3 ** k} triángulos", desde=0.1)


# ================================================================ 2. zoom al conjunto de Mandelbrot
class MandelbrotZoom(Escena):
    def __init__(self, f):
        self.c_fin = complex(f.get("c_re", -1.7658), f.get("c_im", 0.0))
        self.w_fin = float(f.get("ancho", 0.06))
        self.c_ini, self.w_ini = complex(-0.65, 0.0), 3.1
        self.N = 300
        yy, xx = np.mgrid[0:self.N, 0:self.N]
        self.u = (xx + 0.5) / self.N - 0.5; self.v = 0.5 - (yy + 0.5) / self.N
        d = np.sqrt(self.u ** 2 + self.v ** 2) * 2
        self.mask = np.clip((1.0 - d) / 0.12, 0, 1).astype(np.float32)
        self._cache = {}

    def _vista(self, t):
        u = suave(tramo(t, T0, 11.0)) ** 0.9
        w = self.w_ini * (self.w_fin / self.w_ini) ** u
        k = (w - self.w_fin) / (self.w_ini - self.w_fin)
        return self.c_fin + (self.c_ini - self.c_fin) * k, w

    def _img(self, t):
        cen, w = self._vista(t)
        key = (round(cen.real, 12), round(cen.imag, 12), round(w, 12))
        if key in self._cache:
            return self._cache[key]
        C = cen + w * (self.u + 1j * self.v)
        Z = np.zeros_like(C); it = np.full(C.shape, self.N * 0 + 0, np.float32); viva = np.ones(C.shape, bool)
        maxit = 120 + int(60 * math.log10(self.w_ini / w + 1))
        for n in range(maxit):
            Z[viva] = Z[viva] ** 2 + C[viva]
            sale = viva & (np.abs(Z) > 4)
            it[sale] = n + 1 - np.log2(np.log2(np.abs(Z[sale]) + 1e-9) + 1e-9)
            viva &= ~sale
            if not viva.any():
                break
        v = np.where(viva, 0, np.clip(it / 40.0, 0, 1) ** 0.55)
        g = np.array(GOLD[::-1], np.float32); fc = np.array(FG[::-1], np.float32)
        img = (v[..., None] * g * 1.1 + np.clip(v - 0.7, 0, 1)[..., None] / 0.3 * (fc - g) * 0.6)
        img = np.where(viva[..., None], np.array([18, 14, 10], np.float32), img)
        import cv2
        out = cv2.resize(img.astype(np.float32), (640, 640), interpolation=cv2.INTER_CUBIC)
        al = cv2.resize(self.mask, (640, 640))
        self._cache = {key: (out, al)}
        return out, al

    def encima(self, t, c):
        img, al = self._img(t)
        imagen(c, img, CX - 320, CY - 320, al * c01((t + 0.1) / 0.5))
        cen, w = self._vista(t)
        z = self.w_ini / w
        tope(c, t, f"zoom × {z:,.0f}".replace(",", " "), desde=T0)


# ================================================================ 3. teseracto (cubo de 4 dimensiones)
class Teseracto(Escena):
    def __init__(self, f):
        self.V = np.array(list(itertools.product([-1.0, 1.0], repeat=4)))
        self.E = [(i, j) for i in range(16) for j in range(i + 1, 16) if np.sum(self.V[i] != self.V[j]) == 1]
        self.dimE = [int(np.argmax(self.V[i] != self.V[j])) for i, j in self.E]
        self.paso = 0.95

    def _xy(self, t):
        e = np.array([out_cubic((t - T0 - k * self.paso) / 0.8) for k in range(4)])
        P = self.V * e
        a = 0.75 * max(0.0, t - (T0 + 3 * self.paso + 0.6))        # giro en 4D (plano x-w)
        x, w = P[:, 0] * math.cos(a) - P[:, 3] * math.sin(a), P[:, 0] * math.sin(a) + P[:, 3] * math.cos(a)
        k4 = 3.2 / (3.2 - w)
        P3 = np.stack([x * k4, P[:, 1] * k4, P[:, 2] * k4], 1)
        xy, z = _proy3(P3, 0.42, 0.55 + 0.28 * t, dist=7, escala=112)
        return xy, z, e

    def trazos(self, t, c):
        xy, z, e = self._xy(t)
        for (i, j), d in zip(self.E, self.dimE):
            if e[d] < 0.01:
                continue
            nuevo = 1 - c01((t - T0 - d * self.paso - 0.8) / 0.6) if d * self.paso + T0 < t else 0
            prof = 0.55 + 0.45 * c01((z[i] + z[j]) / 4 + 0.5)
            c.set_source_rgba(*col(nuevo, 0.85 * prof)); c.set_line_width(3.0)
            c.move_to(*xy[i]); c.line_to(*xy[j]); c.stroke()

    def encima(self, t, c):
        xy, z, e = self._xy(t)
        vistos = {}
        for i, p in enumerate(xy):
            vistos.setdefault((round(p[0], 1), round(p[1], 1)), p)
        for p in vistos.values():
            c.set_source_rgba(*crema(1)); circulo(c, p[0], p[1], 5.5); c.fill()
        nombres = ["punto", "segmento", "cuadrado", "cubo", "teseracto"]
        k = sum(1 for d in range(4) if t > T0 + d * self.paso + 0.4)
        pie(c, t, f"{nombres[k]} · {2 ** k} vértices", desde=0.05)


# ================================================================ 4. el hotel de Hilbert
class HotelHilbert(Escena):
    fin = T1 + 1.0

    def __init__(self, f):
        self.cols, self.filas = 6, 5
        self.cw, self.ch = 104, 112
        self.x0 = CX - self.cols * self.cw / 2; self.y0 = 548
        self.n = self.cols * self.filas

    def _cuarto(self, n):
        k = n - 1; return self.x0 + (k % self.cols + 0.5) * self.cw, self.y0 + (k // self.cols + 0.5) * self.ch

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.22)); c.set_line_width(1.5)
        for n in range(1, self.n + 1):
            x, y = self._cuarto(n)
            c.rectangle(x - self.cw / 2 + 6, y - self.ch / 2 + 6, self.cw - 12, self.ch - 12); c.stroke()

    def trazos(self, t, c):
        if t < 4.3:
            return
        u = tramo(t, 4.3, 4.8)
        for n in range(1, self.n + 1, 2):
            x, y = self._cuarto(n)
            c.set_source_rgba(*col(1, 0.75 * u)); c.set_line_width(3)
            c.rectangle(x - self.cw / 2 + 6, y - self.ch / 2 + 6, self.cw - 12, self.ch - 12); c.stroke()

    def encima(self, t, c):
        for n in range(1, self.n + 1):
            x, y = self._cuarto(n)
            libre = n % 2 == 1 and t > 4.3
            texto(c, str(n), x - self.cw / 2 + 22, y - self.ch / 2 + 26, 26, FG if libre else GOLD, PF, "c",
                  0.95 if libre else 0.65)
            if libre:
                texto(c, "libre", x, y + 14, 28, FG, PFI, alpha=tramo(t, 4.4, 4.8))
        for n in range(1, self.n + 1):
            a = 0.9 + 0.075 * (n - 1); u = suave(tramo(t, a, a + 1.0))
            x0, y0 = self._cuarto(n)
            if 2 * n <= self.n:
                x1, y1 = self._cuarto(2 * n); al = 1
            else:
                x1, y1 = X1 + 30, y0; al = 1 - u
            x = lerp(x0, x1, u); y = lerp(y0, y1, u) - 60 * math.sin(math.pi * u)
            c.set_source_rgba(*oro(al)); circulo(c, x, y + 10, 13); c.fill()


# ================================================================ 5. el área del círculo con rebanadas
class CirculoRectangulo(Escena):
    fin = T1 + 1.0

    def __init__(self, f):
        self.n = int(f.get("rebanadas", 20)); self.r = 165.0
        self.phi = 2 * math.pi / self.n
        self.cc = (CX, 700)
        cuerda = 2 * self.r * math.sin(self.phi / 2); self.h = self.r * math.cos(self.phi / 2)
        ancho = self.n / 2 * cuerda + cuerda / 2
        xb, yb = CX - ancho / 2, 1085
        self.dest = []
        for i in range(self.n):
            k = i // 2
            if i % 2 == 0:
                self.dest.append(((xb + k * cuerda, yb), -math.pi / 2))
            else:
                self.dest.append(((xb + k * cuerda + cuerda / 2, yb - self.h), math.pi / 2))
        self.ancho, self.yb, self.xb = ancho, yb, xb

    def _rebanada(self, i, t):
        ini = (self.cc, self.phi * (i + 0.5))
        a = T0 + 0.6 + i * 0.12; u = suave(tramo(t, a, a + 1.1))
        (x0, y0), b0 = ini; (x1, y1), b1 = self.dest[i]
        d = (b1 - b0 + math.pi) % (2 * math.pi) - math.pi
        return (lerp(x0, x1, u), lerp(y0, y1, u) - 40 * math.sin(math.pi * u)), b0 + d * u, u

    def trazos(self, t, c):
        for i in range(self.n):
            (x, y), b, u = self._rebanada(i, t)
            c.move_to(x, y); c.arc(x, y, self.r, b - self.phi / 2, b + self.phi / 2); c.close_path()
            c.set_source_rgba(*col(0, 0.22 if i % 2 else 0.12)); c.fill_preserve()
            c.set_source_rgba(*col(1 if 0 < u < 1 else 0, 0.85)); c.set_line_width(2.2); c.stroke()

    def encima(self, t, c):
        a = tramo(t, 4.5, 4.9)
        texto(c, "π · r", CX, self.yb + 36, 42, FG, PFI, alpha=a)
        texto(c, "r", self.xb - 22, self.yb - self.h / 2, 42, FG, PFI, alpha=a)


# ================================================================ 6. el cubo que se desarma
class CuboDesarrollo(Escena):
    fin = T1 + 1.2

    def __init__(self, f):
        pass

    def _caras(self, t):
        th = math.pi / 2 * (1 - suave(tramo(t, T0 + 0.4, 3.6)))       # 90° armado → 0° plano
        ps = math.pi / 2 * (1 - suave(tramo(t, 2.2, 4.4)))            # la tapa
        s = np.linspace(0, 2, 2); q = np.linspace(-1, 1, 2)
        caras = [np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], float)]
        for sx in (1, -1):
            caras.append(np.array([[sx * (1 + a * math.cos(th)), b, a * math.sin(th)] for a, b in ((0, -1), (0, 1), (2, 1), (2, -1))]))
        for sy in (1, -1):
            caras.append(np.array([[b, sy * (1 + a * math.cos(th)), a * math.sin(th)] for a, b in ((0, -1), (0, 1), (2, 1), (2, -1))]))
        borde = lambda x: np.array([x, 1 + 2 * math.cos(th), 2 * math.sin(th)])
        d2 = np.array([0, math.cos(th + ps), math.sin(th + ps)])
        caras.append(np.array([borde(-1), borde(1), borde(1) + 2 * d2, borde(-1) + 2 * d2]))
        return caras

    def _vista(self, t):
        u = suave(tramo(t, 4.0, 5.6))
        return lerp(-0.95, -math.pi / 2, u), lerp(0.62, 0.0, u)

    def _xy(self, t):
        rx, ry = self._vista(t)
        out = []
        for k, F in enumerate(self._caras(t)):
            G = F.copy(); G[:, 1] -= 1.0          # centra la cruz (y de −3 a 5)
            P = np.stack([G[:, 0], G[:, 2], -G[:, 1]], 1)
            xy, z = _proy3(P, rx, ry, dist=12, escala=74, cy=CY - 10)
            out.append((z.mean(), xy, k))
        return sorted(out, key=lambda o: o[0])

    def trazos(self, t, c):
        for z, xy, k in self._xy(t):
            poligono(c, xy)
            c.set_source_rgba(*col(0, 0.10 + 0.04 * (k % 3))); c.fill_preserve()
            c.set_source_rgba(*col(0.2 if k == 5 else 0, 0.9)); c.set_line_width(2.6); c.stroke()

    def encima(self, t, c):
        if t > 4.8:
            for z, xy, k in self._xy(t):
                m = xy.mean(0)
                texto(c, str([1, 2, 5, 3, 4, 6][k]), m[0], m[1], 46, FG, PFI, alpha=tramo(t, 4.8, 5.3))


# ================================================================ 7. la conjetura del panal
class Panal(Escena):
    fin = T1 + 0.8

    def __init__(self, f):
        self.s = 39.0; self.hexs = []
        anillos = 4
        for q in range(-anillos, anillos + 1):
            for r in range(max(-anillos, -q - anillos), min(anillos, -q + anillos) + 1):
                x = CX + self.s * 1.5 * q; y = CY + self.s * math.sqrt(3) * (r + q / 2)
                self.hexs.append((x, y, max(abs(q), abs(r), abs(q + r))))
        self.hexs.sort(key=lambda h: (h[2], math.atan2(h[1] - CY, h[0] - CX)))

    def trazos(self, t, c):
        for i, (x, y, ring) in enumerate(self.hexs):
            a = T0 + 0.07 * i; u = tramo(t, a, a + 0.45)
            if u <= 0:
                continue
            sc = self.s * out_back(u, 2.2) * 0.96
            poligono(c, [(x + sc * math.cos(math.pi / 3 * k), y + sc * math.sin(math.pi / 3 * k)) for k in range(6)])
            flash = 1 - c01((t - a - 0.45) / 0.4)
            c.set_source_rgba(*col(flash, 0.14)); c.fill_preserve()
            c.set_source_rgba(*col(flash, 0.9)); c.set_line_width(2.4); c.stroke()


# ================================================================ 8. la cinta de Möbius
class Mobius(Escena):
    def __init__(self, f):
        self.nu, self.nv, self.w = 150, 3, 0.62
        u = np.linspace(0, 2 * math.pi, self.nu + 1); v = np.linspace(-self.w, self.w, self.nv + 1)
        U, Vv = np.meshgrid(u, v, indexing="ij")
        self.P = self._p(U, Vv)

    @staticmethod
    def _p(u, v):
        r = 1 + v * np.cos(u / 2)
        return np.stack([r * np.cos(u), r * np.sin(u), v * np.sin(u / 2)], -1)

    def _normal(self, u):
        e = 1e-4
        du = (self._p(u + e, 0) - self._p(u - e, 0)) / (2 * e); dv = (self._p(u, e) - self._p(u, -e)) / (2 * e)
        n = np.cross(du, dv); return n / np.linalg.norm(n, axis=-1, keepdims=True)

    def _escena(self, t):
        rx, ry = -0.62, 0.25 * t
        Q = np.stack([self.P[..., 0], self.P[..., 2], -self.P[..., 1]], -1)
        xy, z = _proy3(Q, rx, ry, dist=7, escala=240)
        items = []
        for i in range(self.nu):
            for j in range(self.nv):
                quad = [xy[i, j], xy[i + 1, j], xy[i + 1, j + 1], xy[i, j + 1]]
                a, b, d = np.array(quad[0]), np.array(quad[1]), np.array(quad[3])
                cr = (b - a)[0] * (d - a)[1] - (b - a)[1] * (d - a)[0]
                items.append((z[i:i + 2, j:j + 2].mean(), "q", quad, 1 if cr > 0 else 0))
        ua = 4 * math.pi * suave(tramo(t, 0.8, 10.5))
        us = np.linspace(0, ua, max(2, int(ua / 0.04)))
        if ua > 0.05:
            T = self._p(us, 0) + 0.05 * self._normal(us)
            Tq = np.stack([T[:, 0], T[:, 2], -T[:, 1]], -1)
            txy, tz = _proy3(Tq, rx, ry, dist=7, escala=240)
            for k in range(len(us) - 1):
                items.append((tz[k:k + 2].mean() + 0.01, "t", (txy[k], txy[k + 1]), k))
            items.append((tz[-1] + 0.02, "h", txy[-1], 0))
        return sorted(items, key=lambda o: o[0])

    def lineas(self, t):
        s, c = _surf()
        return _np(s)

    def encima(self, t, c):
        for z, tipo, g, k in self._escena(t):
            prof = 0.5 + 0.5 * c01(z / 1.6 + 0.5)
            if tipo == "q":
                poligono(c, g); c.set_source_rgba(*[v * (0.30 if k else 0.12) * prof for v in GF], 1); c.fill_preserve()
                c.set_source_rgba(*oro(0.55 * prof)); c.set_line_width(1.1); c.stroke()
            elif tipo == "t":
                c.set_source_rgba(*crema(0.95)); c.set_line_width(3.2); c.move_to(*g[0]); c.line_to(*g[1]); c.stroke()
            else:
                c.set_source_rgba(*crema(1)); circulo(c, g[0], g[1], 9); c.fill()
        vueltas = 2 * suave(tramo(t, 0.8, 10.5))
        tope(c, t, f"vueltas de la hormiga: {vueltas:.1f}", desde=0.6)


# ================================================================ 9. tablero de Galton
class Galton(Escena):
    def __init__(self, f):
        rng = np.random.default_rng(int(f.get("semilla", 7)))
        self.filas, self.N = 12, int(f.get("bolitas", 560))
        self.sp, self.sy, self.ytop = 40.0, 25.0, 548.0
        self.ybin, self.yfondo = self.ytop + self.filas * self.sy + 18, 1150.0
        self.dec = rng.integers(0, 2, (self.N, self.filas))
        self.sal = T0 + np.arange(self.N) * (9.6 / self.N)
        self.dt = 0.085
        bins = self.dec.sum(1)
        self.llegada = self.sal + self.filas * self.dt + 0.25
        orden = np.argsort(self.llegada, kind="stable")
        cuenta = np.zeros(self.filas + 1, int); self.idx = np.zeros(self.N, int)
        for b in orden:
            self.idx[b] = cuenta[bins[b]]; cuenta[bins[b]] += 1
        self.bins = bins

    def _xbin(self, k): return CX + (k - self.filas / 2) * self.sp

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.55))
        for r in range(self.filas):
            for k in range(r + 1):
                circulo(c, CX + (k - r / 2) * self.sp, self.ytop + r * self.sy + 9, 3.2); c.fill()
        c.set_source_rgba(*col(0, 0.3)); c.set_line_width(1.5)
        for k in range(self.filas + 2):
            x = self._xbin(k) - self.sp / 2
            c.move_to(x, self.ybin); c.line_to(x, self.yfondo); c.stroke()
        c.move_to(self._xbin(0) - self.sp / 2, self.yfondo); c.line_to(self._xbin(self.filas) + self.sp / 2, self.yfondo); c.stroke()

    def trazos(self, t, c):
        u = tramo(t, 10.8, 11.8)
        if u <= 0:
            return
        xs = np.linspace(-0.5, self.filas + 0.5, 200)
        ys = self.N * np.exp(-(xs - self.filas / 2) ** 2 / (2 * self.filas / 4)) / math.sqrt(2 * math.pi * self.filas / 4)
        c.set_source_rgba(*col(1, 0.9 * u)); c.set_line_width(3.5)
        for k, (x, y) in enumerate(zip(xs, ys)):
            p = (self._xbin(x), self.yfondo - 4 - y / 4 * 8.4)
            c.line_to(*p) if k else c.move_to(*p)
        c.stroke()

    def encima(self, t, c):
        for b in range(self.N):
            s = self.sal[b]
            if t < s:
                break
            if t >= self.llegada[b]:
                capa, colm = divmod(self.idx[b], 4)
                x = self._xbin(self.bins[b]) - 14.25 + colm * 9.5; y = self.yfondo - 4.5 - capa * 8.4
                c.set_source_rgba(*oro(1)); circulo(c, x, y, 3.9); c.fill(); continue
            pasos = (t - s) / self.dt
            r = int(pasos)
            if r < self.filas:
                d = self.dec[b]; R0 = d[:r].sum(); fr = pasos - r
                xa = CX + (R0 - r / 2) * self.sp
                xb = CX + (R0 + d[r] - (r + 1) / 2) * self.sp
                x = lerp(xa, xb, fr); y = self.ytop + (r + fr) * self.sy - 8 * math.sin(math.pi * fr) + 1
            else:
                x = self._xbin(self.bins[b]); y = lerp(self.ybin - 10, self.yfondo - 10, min(1, (t - s - self.filas * self.dt) / 0.25))
            c.set_source_rgba(*crema(1)); circulo(c, x, y, 4.2); c.fill()


# ================================================================ 10. las agujas de Buffon
class Buffon(Escena):
    def __init__(self, f):
        rng = np.random.default_rng(int(f.get("semilla", 3)))
        self.N = int(f.get("agujas", 900)); self.d = 70.0; self.L = 70.0
        self.ys = [560 + k * self.d for k in range(9)]
        cy = rng.uniform(self.ys[0], self.ys[-1], self.N); cx = rng.uniform(250, 830, self.N)
        th = rng.uniform(0, math.pi, self.N)
        dx, dy = self.L / 2 * np.cos(th), self.L / 2 * np.sin(th)
        self.seg = np.stack([cx - dx, cy - dy, cx + dx, cy + dy], 1)
        y0, y1 = cy - np.abs(dy), cy + np.abs(dy)
        self.cruza = np.array([any(a <= yl <= b for yl in self.ys) for a, b in zip(y0, y1)])
        self.tc = T0 + 11.2 * (np.arange(self.N) / self.N) ** 1.6

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.45)); c.set_line_width(2)
        for y in self.ys:
            c.move_to(230, y); c.line_to(850, y); c.stroke()

    def trazos(self, t, c):
        n = int(np.searchsorted(self.tc, t))
        for k in range(n):
            x0, y0, x1, y1 = self.seg[k]
            flash = math.exp(-(t - self.tc[k]) / 0.25)
            c.set_source_rgba(*col(max(flash, 0.0), (0.42 if self.cruza[k] else 0.10) + 0.3 * flash))
            c.set_line_width(1.6); c.move_to(x0, y0); c.line_to(x1, y1); c.stroke()

    def encima(self, t, c):
        n = int(np.searchsorted(self.tc, t)); k = int(self.cruza[:n].sum())
        texto(c, f"{n} agujas · {k} cruzan", CX, 1150, 32, FG, PFI, alpha=tramo(t, 0.4, 0.8) * (1 - tramo(t, 4.85, 5.15)))
        if k:
            tope(c, t, f"π ≈ 2 × {n} ÷ {k} = **{2 * n / k:.3f}**", 40, FG, PF, desde=0.6)


# ================================================================ 11. la ley de Benford
class Benford(Escena):
    fin = T1 + 1.0

    def __init__(self, f):
        self.N = int(f.get("potencias", 1000)); self.base = int(f.get("base", 2))
        self.prim = [int(str(self.base ** n)[0]) for n in range(1, self.N + 1)]
        self.bw, self.gap, self.yb, self.hmax = 54, 14, 1040.0, 430.0

    def _x(self, d): return CX + (d - 5) * (self.bw + self.gap)

    def _n(self, t): return int(self.N * suave(tramo(t, T0, T1 - 0.2)) ** 1.4)

    def trazos(self, t, c):
        n = self._n(t)
        cnt = np.bincount(self.prim[:n], minlength=10)[1:] if n else np.zeros(9)
        for d in range(1, 10):
            h = (cnt[d - 1] / max(n, 1)) / 0.35 * self.hmax
            x = self._x(d) - self.bw / 2
            c.rectangle(x, self.yb - h, self.bw, h)
            c.set_source_rgba(*col(0, 0.3)); c.fill_preserve(); c.set_source_rgba(*col(0, 0.95)); c.set_line_width(2.2); c.stroke()
        u = tramo(t, 4.6, 5.2)
        if u > 0:
            c.set_source_rgba(*col(1, 0.9 * u)); c.set_line_width(3)
            for d in range(1, 10):
                p = (self._x(d), self.yb - math.log10(1 + 1 / d) / 0.35 * self.hmax)
                c.line_to(*p) if d > 1 else c.move_to(*p)
            c.stroke()

    def encima(self, t, c):
        n = max(1, self._n(t))
        s = str(self.base ** n)
        num = s if len(s) <= 9 else s[:7] + "…"
        texto(c, f"{self.base}^{n} = {num}", CX, 560, 46, FG, PF, alpha=tramo(t, T0, T0 + 0.3))
        cnt = np.bincount(self.prim[:n], minlength=10)[1:]
        for d in range(1, 10):
            texto(c, str(d), self._x(d), self.yb + 34, 40, GOLD, PF)
            if t > 4.4:
                texto(c, f"{100 * cnt[d - 1] / n:.0f}%", self._x(d), self.yb - (cnt[d - 1] / n) / 0.35 * self.hmax - 24,
                      30, FG, PF, alpha=tramo(t, 4.4, 4.8))


# ================================================================ 12. la caminata aleatoria
class Caminata(Escena):
    def __init__(self, f):
        rng = np.random.default_rng(int(f.get("semilla", 5)))
        self.M = int(f.get("caminantes", 260)); self.paso = 8.5
        pasos = int((13 - T0) * 30) + 2
        ang = rng.uniform(0, 2 * math.pi, (self.M, pasos))
        self.pos = np.concatenate([np.zeros((self.M, 1, 2)),
                                   np.cumsum(np.stack([np.cos(ang), np.sin(ang)], -1) * self.paso, 1)], 1)

    def _k(self, t): return max(0, int((t - T0) * 30))

    def trazos(self, t, c):
        k = self._k(t)
        r = math.sqrt(k) * self.paso
        if r > 2:
            c.set_source_rgba(*col(1, 0.7)); c.set_line_width(2.5); c.set_dash([10, 8])
            circulo(c, CX, CY, r); c.stroke(); c.set_dash([])
        for m in range(0, self.M, 26):
            P = self.pos[m, max(0, k - 45):k + 1]
            if len(P) > 1:
                c.set_source_rgba(*col(0, 0.35)); c.set_line_width(1.4); c.move_to(CX + P[0, 0], CY + P[0, 1])
                for x, y in P[1:]:
                    c.line_to(CX + x, CY + y)
                c.stroke()

    def encima(self, t, c):
        k = self._k(t)
        for m in range(self.M):
            x, y = self.pos[m, k]
            c.set_source_rgba(*oro(0.95)); circulo(c, CX + x, CY + y, 3.6); c.fill()
        tope(c, t, f"{k} pasos  ·  distancia típica √{k} ≈ {math.sqrt(k):.1f}", desde=0.4)


# ================================================================ 13. el problema de Monty Hall
class MontyHall(Escena):
    def __init__(self, f):
        rng = np.random.default_rng(int(f.get("semilla", 11)))
        self.N = int(f.get("juegos", 1000))
        auto = rng.integers(0, 3, self.N); elige = rng.integers(0, 3, self.N)
        self.quedarse = np.cumsum(auto == elige); self.cambiar = np.cumsum(auto != elige)
        self.auto, self.elige = auto, elige

    def _n(self, t): return int(self.N * tramo(t, T0, 10.5) ** 2)

    def trazos(self, t, c):
        n = self._n(t)
        for k in range(3):
            x = CX + (k - 1) * 170
            g = n - 1 if n else 0
            gana = n and k == self.auto[g]
            c.rectangle(x - 60, 560, 120, 170)
            c.set_source_rgba(*col(1 if gana else 0, 0.25 if gana else 0.1)); c.fill_preserve()
            c.set_source_rgba(*col(0, 0.9)); c.set_line_width(2.5); c.stroke()
        for j, (y, arr) in enumerate(((905, self.quedarse), (1055, self.cambiar))):
            frac = arr[n - 1] / n if n else 0
            c.set_source_rgba(*col(0, 0.25)); c.set_line_width(1.5); c.rectangle(240, y, 600, 46); c.stroke()
            c.rectangle(240, y, 600 * frac, 46); c.set_source_rgba(*col(j, 0.55)); c.fill()

    def encima(self, t, c):
        n = self._n(t)
        for k in range(3):
            x = CX + (k - 1) * 170
            texto(c, str(k + 1), x, 645, 64, FG, PF)
            if n and k == self.elige[n - 1]:
                texto(c, "tu puerta", x, 760, 28, GOLD, PFI)
        texto(c, f"juegos: {n}", CX, 820, 40, FG, PFI)
        for j, (y, arr, lab) in enumerate(((905, self.quedarse, "te quedas"), (1055, self.cambiar, "cambias"))):
            frac = arr[n - 1] / n if n else 0
            texto(c, f"{lab}: gana {100 * frac:.0f}%", 240, y - 24, 36, GOLD if j else FG, PF, "i")


# ================================================================ 14. la paradoja del cumpleaños
class Cumpleanos(Escena):
    fin = T1 + 1.0

    def __init__(self, f):
        self.nmax = 60
        p, q = [0.0], 1.0
        for n in range(1, self.nmax + 1):
            q *= (365 - (n - 1)) / 365; p.append(1 - q)
        self.p = p
        self.ax = (250, 850, 1090, 560)

    def _xy(self, n, p):
        x0, x1, yb, yt = self.ax
        return x0 + (x1 - x0) * n / self.nmax, yb - (yb - yt) * p

    def guia(self, c):
        x0, x1, yb, yt = self.ax
        c.set_source_rgba(*col(0, 0.4)); c.set_line_width(2)
        c.move_to(x0, yt); c.line_to(x0, yb); c.line_to(x1, yb); c.stroke()

    def _n(self, t): return self.nmax * suave(tramo(t, T0, 4.4))

    def trazos(self, t, c):
        nf = self._n(t)
        if nf < 0.2:
            return
        ns = np.linspace(0, nf, 300)
        c.set_source_rgba(*col(0, 0.95)); c.set_line_width(3.4)
        for k, n in enumerate(ns):
            i = int(n); fr = n - i
            p = self.p[i] if i >= self.nmax else lerp(self.p[i], self.p[i + 1], fr)
            c.line_to(*self._xy(n, p)) if k else c.move_to(*self._xy(n, p))
        c.stroke()
        if nf >= 23:
            x, y = self._xy(23, self.p[23]); x0, _, yb, _ = self.ax
            c.set_source_rgba(*col(1, 0.8)); c.set_line_width(2); c.set_dash([8, 7])
            c.move_to(x, yb); c.line_to(x, y); c.line_to(x0, y); c.stroke(); c.set_dash([])

    def encima(self, t, c):
        x0, x1, yb, yt = self.ax
        texto(c, "100%", x0 - 12, yt, 28, FG, PF, "d", 0.8); texto(c, "50%", x0 - 12, (yt + yb) / 2, 28, FG, PF, "d", 0.8)
        texto(c, "personas", x1, yb + 30, 30, FG, PFI, "d", 0.8)
        nf = self._n(t); n = int(round(nf))
        if nf > 0.5:
            x, y = self._xy(nf, self.p[min(self.nmax, int(nf))])
            c.set_source_rgba(*crema(1)); circulo(c, x, y, 7); c.fill()
        texto(c, f"{n} personas → {100 * self.p[n]:.1f}%", CX + 60, 1040, 40, FG, PF, alpha=tramo(t, T0, T0 + 0.3) * (1 - tramo(t, 4.5, 4.8)))
        if nf >= 23:
            x, y = self._xy(23, self.p[23])
            texto(c, f"23 → **{100 * self.p[23]:.1f}%**", x + 16, y - 34, 40, FG, PF, "i", tramo(t, 2.2, 2.6))


# ================================================================ 15. Pitágoras con agua
def _recorta(poly, yh):
    """Parte del polígono con y >= yh (debajo de la línea de agua en pantalla)."""
    out = []
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        pin, qin = p[1] >= yh, q[1] >= yh
        if pin:
            out.append(p)
        if pin != qin:
            u = (yh - p[1]) / (q[1] - p[1]); out.append((p[0] + u * (q[0] - p[0]), yh))
    return out


def _area(poly):
    if len(poly) < 3:
        return 0.0
    return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                   for i in range(len(poly)))) / 2


class PitagorasAgua(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        a, b = 3.0, 4.0; c_ = 5.0
        A, B = np.array([0.0, 0.0]), np.array([c_, 0.0])
        Cp = np.array([a * a / c_, -a * b / c_])                   # vértice del ángulo recto (arriba)
        def cuadro(p, q):                                          # cuadrado hacia fuera del triángulo
            d = q - p; n = np.array([d[1], -d[0]])
            if np.dot(n, (Cp + A + B) / 3 - p) > 0:
                n = -n
            return [p, q, q + n, p + n]
        sq = [cuadro(A, Cp), cuadro(Cp, B), cuadro(B, A)]
        todos = np.array([p for s in sq for p in s] + [A, B, Cp])
        lo, hi = todos.min(0), todos.max(0)
        k = min(600 / (hi[0] - lo[0]), 640 / (hi[1] - lo[1]))
        off = np.array([CX, CY + 5]) - (lo + hi) / 2 * k
        T = lambda p: tuple(np.asarray(p) * k + off)
        self.sq = [[T(p) for p in s] for s in sq]; self.tri = [T(A), T(B), T(Cp)]
        self.lab = ["a²", "b²", "c²"]

    def _nivel(self, poly, frac):
        ys = [p[1] for p in poly]; lo, hi = min(ys), max(ys); total = _area(poly)
        if frac <= 0:
            return hi + 1
        for _ in range(40):
            m = (lo + hi) / 2
            if _area(_recorta(poly, m)) > frac * total:
                lo = m
            else:
                hi = m
        return (lo + hi) / 2

    def _fracs(self, t):
        u = suave(tramo(t, 1.0, 4.6)); return [1 - u, 1 - u, u]

    def trazos(self, t, c):
        for poly, fr in zip(self.sq, self._fracs(t)):
            if fr > 0.002:
                yh = self._nivel(poly, fr); w = _recorta(poly, yh)
                if len(w) >= 3:
                    poligono(c, w); c.set_source_rgba(*col(0.15, 0.32)); c.fill()
                    xs = [p[0] for p in w if abs(p[1] - yh) < 1e-6]
                    if len(xs) >= 2 and fr < 0.999:
                        c.set_source_rgba(*col(1, 0.9)); c.set_line_width(2.5)
                        c.move_to(min(xs), yh); c.line_to(max(xs), yh); c.stroke()
            poligono(c, poly); c.set_source_rgba(*col(0, 0.9)); c.set_line_width(2.4); c.stroke()
        poligono(c, self.tri); c.set_source_rgba(*col(1, 0.8)); c.set_line_width(2.4); c.stroke()

    def encima(self, t, c):
        for poly, lab in zip(self.sq, self.lab):
            m = np.mean(poly, 0); texto(c, lab, m[0], m[1], 52, FG, PFI)


# ================================================================ 16. la suma de los impares
class Impares(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        self.n = int(f.get("n", 8)); self.sp = 62.0
        self.x0 = CX - (self.n - 1) * self.sp / 2; self.y0 = CY + 20 + (self.n - 1) * self.sp / 2 - 40
        self.paso = (T1 - T0 - 0.4) / self.n

    def _k(self, t): return int(max(0, t - T0) / self.paso)

    def trazos(self, t, c):
        for i in range(self.n):
            for j in range(self.n):
                k = max(i, j); a = T0 + k * self.paso + 0.02 * (i + j - k)
                u = tramo(t, a, a + 0.3)
                if u <= 0:
                    continue
                flash = 1 - c01((t - a - 0.3) / 0.4)
                c.set_source_rgba(*col(max(flash, 0.0) if k % 2 == 0 else 1, 0.9))
                circulo(c, self.x0 + i * self.sp, self.y0 - j * self.sp, 13 * out_back(u)); c.fill()

    def encima(self, t, c):
        k = min(self.n - 1, self._k(t))
        sumas = " + ".join(str(2 * i + 1) for i in range(k + 1)) if k < 4 else f"1 + 3 + … + {2 * k + 1}"
        pie(c, t, f"{sumas} = {(k + 1) ** 2} = {k + 1}²", 42, FG, PF, desde=T0)


# ================================================================ 17. la suma de Gauss (dos escaleras)
class SumaGauss(Escena):
    fin = T1 + 0.8

    def __init__(self, f):
        self.n = int(f.get("n", 10)); self.sp = 40.0
        self.x0 = CX - (self.n - 1) * self.sp / 2; self.yb = 1040.0

    def _pos(self, col_, fila): return self.x0 + col_ * self.sp, self.yb - fila * self.sp

    def trazos(self, t, c):
        for j in range(self.n):
            for i in range(j + 1):
                a = T0 + 0.11 * j; u = tramo(t, a, a + 0.25)
                if u > 0:
                    c.set_source_rgba(*col(0, 0.95)); circulo(c, *self._pos(j, i), 13 * out_back(u)); c.fill()
        u = suave(tramo(t, 2.2, 4.4)); ap = tramo(t, 1.7, 2.1)
        if ap <= 0:
            return
        for j in range(self.n):
            for i in range(self.n - j):
                x1, y1 = self._pos(j, self.n - i)
                x0 = x1 + 260 * (1 - u); y0 = y1 - 40 * (1 - u)
                c.set_source_rgba(*col(1, 0.95 * ap)); circulo(c, x0, y0, 13); c.fill()

    def encima(self, t, c):
        n = self.n
        texto(c, f"1 + 2 + … + {n} = {n * (n + 1) // 2}", CX, 1110, 44, FG, PF, alpha=tramo(t, T0, T0 + 0.3) * (1 - tramo(t, 4.3, 4.5)))
        texto(c, f"{n} × {n + 1} ÷ 2 = **{n * (n + 1) // 2}**", CX, 1110, 48, FG, PF, alpha=tramo(t, 4.5, 4.9))


# ================================================================ 18. la serie geométrica
class SerieGeometrica(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        self.k = 10; L = 560.0; x, y, w, h = CX - L / 2, CY - L / 2 + 10, L, L
        self.piezas = []
        for i in range(self.k):
            if i % 2 == 0:
                self.piezas.append((x, y, w / 2, h)); x += w / 2; w /= 2
            else:
                self.piezas.append((x, y, w, h / 2)); y += h / 2; h /= 2
        self.cuadro = (CX - L / 2, CY - L / 2 + 10, L, L)
        self.lab = ["½", "¼", "1/8", "1/16", "1/32"]

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.4)); c.set_line_width(2); c.rectangle(*self.cuadro); c.stroke()

    def trazos(self, t, c):
        for i, (x, y, w, h) in enumerate(self.piezas):
            a = T0 + 0.42 * i; u = tramo(t, a, a + 0.35)
            if u <= 0:
                continue
            flash = 1 - c01((t - a - 0.35) / 0.4)
            c.rectangle(x + 3, y + 3, w - 6, h - 6)
            c.set_source_rgba(*col(flash, (0.12 + 0.10 * (i % 2)) * u)); c.fill_preserve()
            c.set_source_rgba(*col(flash, 0.9 * u)); c.set_line_width(2.4); c.stroke()

    def encima(self, t, c):
        for i, (x, y, w, h) in enumerate(self.piezas[:5]):
            texto(c, self.lab[i], x + w / 2, y + h / 2, [80, 64, 48, 36, 28][i], FG, PFI, alpha=tramo(t, T0 + 0.42 * i + 0.2, T0 + 0.42 * i + 0.5))


# ================================================================ 19. los ángulos del triángulo
class AngulosTriangulo(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        self.V = [np.array(p, float) for p in ((290, 930), (800, 930), (610, 560))]
        self.ang = []
        for i in range(3):
            p = self.V[i]; q, r = self.V[(i + 1) % 3], self.V[(i + 2) % 3]
            a1 = math.atan2(q[1] - p[1], q[0] - p[0]); a2 = math.atan2(r[1] - p[1], r[0] - p[0])
            d = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
            if d < 0:
                a1, d = a2, -d
            self.ang.append((a1, d))
        self.P = np.array([CX, 1095.0]); self.rad = 62
        acc = math.pi
        self.dest = []
        for a1, d in self.ang:                      # en pantalla, "hacia arriba" es ángulo negativo
            self.dest.append((-acc, d)); acc -= d

    def _cuña(self, i, t):
        a = 1.3 + 0.35 * i; u = suave(tramo(t, a, a + 1.6))
        (a1, d), (b1, _) = self.ang[i], self.dest[i]
        dd = (b1 - a1 + math.pi) % (2 * math.pi) - math.pi
        pos = self.V[i] + (self.P - self.V[i]) * u - np.array([0, 50 * math.sin(math.pi * u)])
        return pos, a1 + dd * u, d, u

    def trazos(self, t, c):
        poligono(c, [tuple(v) for v in self.V]); c.set_source_rgba(*col(0, 0.85)); c.set_line_width(2.6); c.stroke()
        lt = tramo(t, 3.2, 3.6)
        c.set_source_rgba(*col(0, 0.6 * lt)); c.set_line_width(2.2); c.move_to(250, self.P[1]); c.line_to(830, self.P[1]); c.stroke()
        for i in range(3):
            pos, a, d, u = self._cuña(i, t)
            c.move_to(*pos); c.arc(*pos, self.rad, a, a + d); c.close_path()
            c.set_source_rgba(*col(i / 2, 0.30 + 0.15 * i)); c.fill_preserve()
            c.set_source_rgba(*col(i / 2, 0.95)); c.set_line_width(2.2); c.stroke()

    def encima(self, t, c):
        texto(c, "180°", self.P[0], self.P[1] + 34, 40, FG, PFI, alpha=tramo(t, 4.4, 4.8))


# ================================================================ 20. la constante de Kaprekar
def kaprekar(n):
    pasos = []
    while True:
        s = f"{n:04d}"; gr = "".join(sorted(s, reverse=True)); ch = "".join(sorted(s))
        m = int(gr) - int(ch); pasos.append((gr, ch, m))
        if m == n or len(pasos) > 8:
            return pasos
        n = m


class Kaprekar(Escena):
    fin = T1 + 0.8

    def __init__(self, f):
        self.n = int(f.get("inicio", 3524)); self.pasos = kaprekar(self.n)
        self.dy = min(112, 520 / max(1, len(self.pasos)))

    def encima(self, t, c):
        texto(c, f"{self.n:04d}", CX, 570, 72, GOLD, PF, alpha=tramo(t, 0.1, 0.4))
        for i, (gr, ch, m) in enumerate(self.pasos):
            a = T0 + 0.3 + 0.95 * i
            y = 570 + (i + 1) * self.dy
            u = tramo(t, a, a + 0.35)
            gold = m == 6174
            texto(c, f"{gr} − {ch} = " + (f"**{m:04d}**" if gold else f"{m:04d}"), CX, y + 20 * (1 - u), 56, FG, PF, alpha=u)

    def trazos(self, t, c):
        if t > T0 + 0.3 + 0.95 * (len(self.pasos) - 1) + 0.4:
            y = 570 + len(self.pasos) * self.dy
            u = tramo(t, 4.2, 4.6)
            c.set_source_rgba(*col(1, 0.6 * u)); c.set_line_width(2.5)
            c.rectangle(CX + 105, y - 38, 170, 76); c.stroke()


# ================================================================ 21. la conjetura de Collatz
class Collatz(Escena):
    fin = T1 + 0.8

    def __init__(self, f):
        n = int(f.get("inicio", 27)); self.seq = [n]
        while n != 1:
            n = n // 2 if n % 2 == 0 else 3 * n + 1; self.seq.append(n)
        self.mx = max(self.seq); self.L = len(self.seq) - 1
        self.ax = (240, 850, 1110, 600)

    def _xy(self, i, v):
        x0, x1, yb, yt = self.ax; return x0 + (x1 - x0) * i / self.L, yb - (yb - yt) * v / self.mx

    def guia(self, c):
        x0, x1, yb, yt = self.ax
        c.set_source_rgba(*col(0, 0.35)); c.set_line_width(2); c.move_to(x0, yt - 20); c.line_to(x0, yb); c.line_to(x1, yb); c.stroke()

    def _m(self, t): return self.L * tramo(t, T0, 4.6)

    def trazos(self, t, c):
        m = self._m(t); k = int(m)
        if m <= 0:
            return
        c.set_source_rgba(*col(0, 0.95)); c.set_line_width(2.6); c.move_to(*self._xy(0, self.seq[0]))
        for i in range(1, k + 1):
            c.line_to(*self._xy(i, self.seq[i]))
        if k < self.L:
            fr = m - k; c.line_to(*self._xy(m, lerp(self.seq[k], self.seq[k + 1], fr)))
        c.stroke()

    def encima(self, t, c):
        m = self._m(t); k = min(self.L, int(m))
        ip = self.seq.index(self.mx)
        if k >= ip:
            x, y = self._xy(ip, self.mx)
            texto(c, f"**{self.mx}**", x, y - 30, 44, FG, PF, alpha=tramo(t, T0 + (ip / self.L) * 4.1, T0 + (ip / self.L) * 4.1 + 0.3))
        x, y = self._xy(k, self.seq[k])
        c.set_source_rgba(*crema(1)); circulo(c, x, y, 6.5); c.fill()
        texto(c, f"paso {k}:  {self.seq[k]}", 260, 590, 36, FG, PFI, "i", tramo(t, 0.3, 0.6))


# ================================================================ 22. la espiral de Ulam
def _espiral(n):
    x = y = 0; out = [(0, 0)]; dx, dy = 1, 0; largo = 1
    while len(out) < n:
        for _ in range(2):
            for _ in range(largo):
                x += dx; y += dy; out.append((x, y))
                if len(out) >= n:
                    return out
            dx, dy = -dy, dx
        largo += 1
    return out


def _criba(n):
    s = np.ones(n + 1, bool); s[:2] = False
    for i in range(2, int(n ** 0.5) + 1):
        if s[i]:
            s[i * i::i] = False
    return s


class Ulam(Escena):
    fin = T1 + 0.8

    def __init__(self, f):
        lado = int(f.get("lado", 71)); self.n = lado * lado; self.cel = 620 / lado
        self.pos = _espiral(self.n); self.primo = _criba(self.n)

    def _k(self, t): return int(self.n * tramo(t, T0, T1 - 0.3) ** 1.25)

    def trazos(self, t, c):
        k = self._k(t)
        c.set_source_rgba(*col(0, 0.95))
        for i in range(1, k + 1):
            if self.primo[i]:
                x, y = self.pos[i - 1]; circulo(c, CX + x * self.cel, CY + y * self.cel, self.cel * 0.42)
        c.fill()

    def encima(self, t, c):
        c.set_source_rgba(*crema(1)); circulo(c, CX, CY, 4.5); c.fill()
        k = self._k(t)
        if 0 < k < self.n:
            x, y = self.pos[k - 1]; circulo(c, CX + x * self.cel, CY + y * self.cel, 5); c.fill()


# ================================================================ 23. Fibonacci escondido en el triángulo de Pascal
class PascalFibonacci(Escena):
    fin = T1 + 0.8

    def __init__(self, f):
        self.filas = 10; self.dx, self.dy = 56.0, 52.0
        self.y0 = 575.0
        self.val = [[math.comb(n, k) for k in range(n + 1)] for n in range(self.filas)]

    def _pos(self, n, k): return CX + (k - n / 2) * self.dx, self.y0 + n * self.dy

    def _diag(self, d): return [(d - k, k) for k in range(d // 2 + 1)]

    def trazos(self, t, c):
        for d in range(self.filas):
            a = 2.6 + 0.24 * d
            u = tramo(t, a, a + 0.25)
            if u <= 0:
                break
            pts = [self._pos(n, k) for n, k in self._diag(d)]
            flash = 1 - c01((t - a - 0.25) / 0.6)
            c.set_source_rgba(*col(flash, 0.10 + 0.25 * flash)); c.set_line_width(20); c.set_line_cap(cairo.LINE_CAP_ROUND)
            c.move_to(*pts[0])
            for p in pts[1:]:
                c.line_to(*p)
            if len(pts) == 1:
                c.line_to(pts[0][0] + 0.1, pts[0][1])
            c.stroke()

    def encima(self, t, c):
        for n in range(self.filas):
            a = T0 + 0.2 * n
            for k in range(n + 1):
                texto(c, str(self.val[n][k]), *self._pos(n, k), 30, FG, PF, alpha=tramo(t, a, a + 0.25))
        for d in range(self.filas):
            a = 2.6 + 0.24 * d
            s = sum(self.val[n][k] for n, k in self._diag(d))
            x, y = self._pos(d, 0)
            texto(c, str(s), x - 44, y, 34, GOLD, PF, "d", tramo(t, a + 0.1, a + 0.35))


# ================================================================ 24. una caminata con los dígitos de π
def pi_digitos(n):
    """Los primeros n dígitos de π (incluye el 3) con la fórmula de Machin y enteros de Python."""
    prec = n + 10; uno = 10 ** prec
    def arctan_inv(x):
        s = t = uno // x; x2 = x * x; k = 1; sig = -1
        while t:
            t //= x2; s += sig * (t // (2 * k + 1)); sig = -sig; k += 1
        return s
    pi = 4 * (4 * arctan_inv(5) - arctan_inv(239))
    return str(pi)[:n]


class PiCamino(Escena):
    def __init__(self, f):
        self.n = int(f.get("digitos", 2400))
        dig = [int(ch) for ch in pi_digitos(self.n)]
        ang = np.array(dig) * 2 * math.pi / 10 - math.pi / 2
        P = np.concatenate([[[0.0, 0.0]], np.cumsum(np.stack([np.cos(ang), np.sin(ang)], 1), 0)])
        lo, hi = P.min(0), P.max(0); k = min(600 / (hi[0] - lo[0]), 600 / (hi[1] - lo[1]))
        self.P = (P - (lo + hi) / 2) * k + np.array([CX, CY]); self.dig = dig

    def _m(self, t): return int(self.n * tramo(t, T0, 11.5) ** 1.2)

    def trazos(self, t, c):
        m = self._m(t)
        if m < 1:
            return
        c.set_source_rgba(*col(0, 0.75)); c.set_line_width(2.0); c.move_to(*self.P[0])
        for p in self.P[1:m + 1]:
            c.line_to(*p)
        c.stroke()
        a = max(0, m - 40)
        c.set_source_rgba(*col(1, 0.9)); c.set_line_width(3.2); c.move_to(*self.P[a])
        for p in self.P[a + 1:m + 1]:
            c.line_to(*p)
        c.stroke()

    def encima(self, t, c):
        m = self._m(t)
        c.set_source_rgba(*crema(1)); circulo(c, *self.P[m], 6); c.fill()
        s = "3." + "".join(map(str, self.dig[1:min(m, 9) + 1])) if m < 9 else f"dígito {m}: {self.dig[m - 1]}"
        tope(c, t, s)


# ================================================================ 25. los cocientes de Fibonacci y φ
class FiboPhi(Escena):
    fin = T1 + 0.8

    def __init__(self, f):
        F = [1, 1]
        while len(F) < 16:
            F.append(F[-1] + F[-2])
        self.F = F; self.m = 12
        self.r = [F[i + 1] / F[i] for i in range(self.m)]
        self.ax = (260, 850, 1080, 600, 0.9, 2.1)

    def _xy(self, i, v):
        x0, x1, yb, yt, lo, hi = self.ax
        return x0 + (x1 - x0) * i / (self.m - 1), yb - (yb - yt) * (v - lo) / (hi - lo)

    def trazos(self, t, c):
        phi = (1 + math.sqrt(5)) / 2
        x0, x1, *_ = self.ax
        _, y = self._xy(0, phi)
        c.set_source_rgba(*col(1, 0.55)); c.set_line_width(2); c.set_dash([9, 8]); c.move_to(x0, y); c.line_to(x1, y); c.stroke(); c.set_dash([])
        m = (self.m - 1) * tramo(t, T0, 4.3); k = int(m)
        c.set_source_rgba(*col(0, 0.95)); c.set_line_width(2.8); c.move_to(*self._xy(0, self.r[0]))
        for i in range(1, k + 1):
            c.line_to(*self._xy(i, self.r[i]))
        if k < self.m - 1:
            fr = m - k; c.line_to(*self._xy(m, lerp(self.r[k], self.r[k + 1], fr)))
        c.stroke()

    def encima(self, t, c):
        m = (self.m - 1) * tramo(t, T0, 4.3)
        for i in range(min(self.m, int(m) + 1)):
            x, y = self._xy(i, self.r[i])
            c.set_source_rgba(*crema(1)); circulo(c, x, y, 6.5); c.fill()
            if i < 6:
                texto(c, f"{self.F[i + 1]}/{self.F[i]}", x, y + (-36 if i % 2 else 36), 30, FG, PF)
        _, y = self._xy(0, (1 + math.sqrt(5)) / 2)
        texto(c, "φ = 1.618…", 850, y - 30, 38, GOLD, PFI, "d", tramo(t, 3.6, 4.0))
        i = min(self.m - 1, int(m))
        tope(c, t, f"{self.F[i + 1]} ÷ {self.F[i]} = {self.r[i]:.6f}", 40, FG, PF, desde=T0)


# ================================================================ 26. el péndulo doble (caos)
class PenduloDoble(Escena):
    def __init__(self, f):
        from scipy.integrate import solve_ivp
        th, dif = float(f.get("angulo", 2.0)), float(f.get("diferencia", 0.001))
        g = 9.81
        def rhs(_, s):
            t1, t2, w1, w2 = s; d = t1 - t2
            den = 3 - math.cos(2 * d)
            a1 = (-3 * g * math.sin(t1) - g * math.sin(t1 - 2 * t2) - 2 * math.sin(d) * (w2 ** 2 + w1 ** 2 * math.cos(d))) / den
            a2 = 2 * math.sin(d) * (2 * w1 ** 2 + 2 * g * math.cos(t1) + w2 ** 2 * math.cos(d)) / den
            return [w1, w2, a1, a2]
        ts = np.arange(0, 13 - T0 + 0.05, 1 / 30)
        self.sol = []
        for d0 in (0.0, dif):
            s = solve_ivp(rhs, (0, ts[-1]), [th + d0, th + d0, 0, 0], t_eval=ts, rtol=1e-10, atol=1e-10, method="DOP853")
            self.sol.append(s.y[:2].T)
        self.L = 150.0; self.piv = (CX, 828.0)

    def _xy(self, k, i):
        t1, t2 = self.sol[k][i]
        x1 = self.piv[0] + self.L * math.sin(t1); y1 = self.piv[1] + self.L * math.cos(t1)
        return (x1, y1), (x1 + self.L * math.sin(t2), y1 + self.L * math.cos(t2))

    def _i(self, t): return min(len(self.sol[0]) - 1, max(0, int((t - T0) * 30)))

    def trazos(self, t, c):
        i = self._i(t)
        for k in (0, 1):
            pts = [self._xy(k, j)[1] for j in range(max(0, i - 40), i + 1)]
            if len(pts) > 1:
                c.set_source_rgba(*col(k, 0.55)); c.set_line_width(2.2); c.move_to(*pts[0])
                for p in pts[1:]:
                    c.line_to(*p)
                c.stroke()

    def encima(self, t, c):
        i = self._i(t)
        for k in (1, 0):
            (x1, y1), (x2, y2) = self._xy(k, i); color = crema if k else oro
            c.set_source_rgba(*color(0.9)); c.set_line_width(4); c.move_to(*self.piv); c.line_to(x1, y1); c.line_to(x2, y2); c.stroke()
            circulo(c, x1, y1, 10); c.fill(); circulo(c, x2, y2, 13); c.fill()
        c.set_source_rgba(*crema(1)); circulo(c, *self.piv, 6); c.fill()


# ================================================================ 27. la onda de péndulos
class OndaPendulos(Escena):
    def __init__(self, f):
        self.k = int(f.get("pendulos", 15)); self.base = int(f.get("base", 10)); self.ciclo = float(f.get("ciclo", 12.0))
        self.ys = [560 + i * (540 / (self.k - 1)) for i in range(self.k)]

    def _xs(self, t):
        tt = max(0.0, t - T0)
        return [CX + 250 * math.cos(2 * math.pi * (self.base + i) * tt / self.ciclo) for i in range(self.k)]

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.18)); c.set_line_width(1.2)
        for y in self.ys:
            c.move_to(270, y); c.line_to(810, y); c.stroke()

    def trazos(self, t, c):
        xs = self._xs(t)
        c.set_source_rgba(*col(0, 0.55)); c.set_line_width(2.2); c.move_to(xs[0], self.ys[0])
        for x, y in zip(xs[1:], self.ys[1:]):
            c.line_to(x, y)
        c.stroke()

    def encima(self, t, c):
        for i, (x, y) in enumerate(zip(self._xs(t), self.ys)):
            c.set_source_rgba(*(oro(1) if i % 2 else crema(1))); circulo(c, x, y, 13); c.fill()


# ================================================================ 28. la catenaria
class Catenaria(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        self.a = float(f.get("a", 150)); self.semi = 270.0
        self.xs = np.linspace(-self.semi, self.semi, 41)
        self.flecha = self.a * (math.cosh(self.semi / self.a) - 1)
        self.ycol, self.yarc = 600.0, 1100.0

    def _pts(self, t):
        cuelga = suave(tramo(t, T0, 2.2)); voltea = suave(tramo(t, 2.6, 4.4))
        yc = self.a * (np.cosh(self.xs / self.a) - 1)                     # 0 en el centro, flecha en los extremos
        colg = self.ycol + (self.flecha - yc) * cuelga
        arco = self.yarc - (self.flecha - yc)
        return np.stack([CX + self.xs, lerp(colg, arco, voltea)], 1), voltea

    def trazos(self, t, c):
        P, v = self._pts(t)
        c.set_source_rgba(*col(0, 0.95)); c.set_line_width(3 + 9 * v); c.move_to(*P[0])
        for p in P[1:]:
            c.line_to(*p)
        c.stroke()
        if v > 0.98:
            c.set_source_rgba(*col(1, 0.5)); c.set_line_width(2); c.move_to(CX - self.semi - 40, self.yarc); c.line_to(CX + self.semi + 40, self.yarc); c.stroke()

    def encima(self, t, c):
        P, v = self._pts(t)
        if v < 0.5:
            for p in P:
                c.set_source_rgba(*crema(1 - 2 * v)); circulo(c, p[0], p[1], 6); c.fill()
        for x in (P[0], P[-1]):
            c.set_source_rgba(*crema(1)); circulo(c, x[0], x[1], 9); c.fill()


# ================================================================ 29. la braquistócrona (carrera de canicas)
class Braquistocrona(Escena):
    fin = 9.0

    def __init__(self, f):
        self.A = np.array([255.0, 575.0]); ancho = 570.0
        self.r = ancho / math.pi; self.B = self.A + np.array([math.pi * self.r, 2 * self.r])
        g_px = 1.0                                     # unidades arbitrarias: se reescalan a la duración del video
        self.Tc = math.pi * math.sqrt(self.r / g_px)
        Lr = np.linalg.norm(self.B - self.A); sa = (self.B[1] - self.A[1]) / Lr
        self.Tl = math.sqrt(2 * Lr / (g_px * sa)); self.Lr, self.sa, self.g = Lr, sa, g_px
        self.esc = 3.0 / self.Tc                       # la cicloide tarda 3 s de video
        self.t0 = 0.9

    def _cic(self, th): return self.A + self.r * np.array([th - math.sin(th), 1 - math.cos(th)])

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.9)); c.set_line_width(4)
        c.move_to(*self.A); c.line_to(*self.B); c.stroke()
        for k, th in enumerate(np.linspace(0, math.pi, 120)):
            c.line_to(*self._cic(th)) if k else c.move_to(*self._cic(th))
        c.stroke()

    def encima(self, t, c):
        tau = max(0.0, t - self.t0) / self.esc
        th = min(math.pi, tau * math.sqrt(self.g / self.r))
        s = min(self.Lr, 0.5 * self.g * self.sa * tau ** 2)
        pc = self._cic(th); pl = self.A + (self.B - self.A) * s / self.Lr
        c.set_source_rgba(*oro(1)); circulo(c, *pc, 15); c.fill()
        c.set_source_rgba(*crema(1)); circulo(c, *pl, 15); c.fill()
        tc_v, tl_v = self.t0 + 3.0, self.t0 + self.Tl * self.esc
        texto(c, "cicloide", 300, 1040, 36, GOLD, PFI, "i")
        texto(c, f"{min(t - self.t0, 3.0):.2f} s" if t > self.t0 else "0.00 s", 300, 1085, 36, GOLD, PF, "i")
        texto(c, "recta", 780, 1040, 36, FG, PFI, "d")
        texto(c, f"{min(t - self.t0, tl_v - self.t0):.2f} s" if t > self.t0 else "0.00 s", 780, 1085, 36, FG, PF, "d")
        if t > tc_v:
            texto(c, "¡gana!", 300, 1130, 36, GOLD, PFI, "i", tramo(t, tc_v, tc_v + 0.3))


# ================================================================ 30. el círculo máximo (ruta de avión)
class CirculoMaximo(Escena):
    fin = T1 + 1.0

    def __init__(self, f):
        self.a = (math.radians(f.get("lat1", 19.43)), math.radians(f.get("lon1", -99.13)))
        self.b = (math.radians(f.get("lat2", 35.68)), math.radians(f.get("lon2", 139.69)))
        self.lon0 = math.radians(f.get("lon0", -160.0)); self.lat0 = math.radians(f.get("lat0", 30.0))
        self.nombres = (f.get("ciudad1", "CDMX"), f.get("ciudad2", "Tokio"))
        v = lambda la, lo: np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
        p, q = v(*self.a), v(*self.b); om = math.acos(np.clip(p @ q, -1, 1))
        s = np.linspace(0, 1, 160)
        P = (np.sin((1 - s) * om)[:, None] * p + np.sin(s * om)[:, None] * q) / math.sin(om)
        self.ruta = np.stack([np.arcsin(P[:, 2]), np.arctan2(P[:, 1], P[:, 0])], 1)
        self.recta = np.stack([np.linspace(self.a[0], self.b[0], 160),
                               self.lon0 + np.linspace(self._rel(self.a[1]), self._rel(self.b[1]), 160)], 1)
        self.R = 300.0

    def _rel(self, lo): return (lo - self.lon0 + math.pi) % (2 * math.pi) - math.pi

    def _xy(self, la, lo, t):
        la, lo = np.asarray(la, float), np.asarray(lo, float)
        m = suave(tramo(t, 3.6, 5.0))
        rot = self.lon0 + 0.25 * (1 - m) * (t - 2.0) * 0.0
        dl = self._rel(lo)
        x = np.cos(la) * np.sin(dl); y = np.cos(self.lat0) * np.sin(la) - np.sin(self.lat0) * np.cos(la) * np.cos(dl)
        z = np.sin(self.lat0) * np.sin(la) + np.cos(self.lat0) * np.cos(la) * np.cos(dl)
        gx, gy = CX + self.R * x, CY - self.R * y
        mx, my = CX + dl / math.pi * 320, CY - la / (math.pi / 2) * 160 - 20
        vis = np.clip(z * 8 + 1, 0, 1) * (1 - m) + m
        return lerp(gx, mx, m), lerp(gy, my, m), vis

    def _linea(self, c, pts, t, color, ancho, alfa=1.0):
        x, y, v = self._xy(pts[:, 0], pts[:, 1], t)
        for k in range(len(x) - 1):
            a = min(v[k], v[k + 1]) * alfa
            if a <= 0.02 or abs(x[k + 1] - x[k]) > 150:
                continue
            c.set_source_rgba(*color[:3], color[3] * a); c.set_line_width(ancho); c.move_to(x[k], y[k]); c.line_to(x[k + 1], y[k + 1]); c.stroke()

    def trazos(self, t, c):
        m = suave(tramo(t, 3.6, 5.0))
        if m < 1:
            c.set_source_rgba(*col(0, 0.5 * (1 - m))); c.set_line_width(2); circulo(c, CX, CY, self.R); c.stroke()
        for lat in range(-60, 61, 30):
            lo = np.linspace(-math.pi, math.pi, 121) + self.lon0
            self._linea(c, np.stack([np.full_like(lo, math.radians(lat)), lo], 1), t, col(0, 0.28), 1.3)
        for lon in range(-180, 180, 30):
            la = np.linspace(-math.pi / 2, math.pi / 2, 61)
            self._linea(c, np.stack([la, np.full_like(la, math.radians(lon))], 1), t, col(0, 0.28), 1.3)
        n = int(len(self.ruta) * tramo(t, 1.2, 3.2))
        if n > 1:
            self._linea(c, self.ruta[:n], t, col(1, 1.0), 4.0)
        if m > 0.6:
            self._linea(c, self.recta, t, col(0, 0.8), 2.2, tramo(t, 4.9, 5.4))

    def encima(self, t, c):
        for (la, lo), nombre, d in zip((self.a, self.b), self.nombres, ("i", "d")):
            x, y, v = self._xy(la, lo, t)
            if v > 0.3:
                c.set_source_rgba(*crema(float(v))); circulo(c, float(x), float(y), 8); c.fill()
                texto(c, nombre, float(x) + (16 if d == "i" else -16), float(y) - 30, 34, FG, PFI, d, float(v))
        tope(c, t, "la ruta más corta, vista en el mapa", 34, GOLD, desde=4.9)


# ================================================================ 31. un rumor que se vuelve viral (red de oyentes)
class Rumor(Escena):
    def __init__(self, f):
        rng = np.random.default_rng(int(f.get("semilla", 4)))
        n = int(f.get("nodos", 130)); p = float(f.get("contagio", 0.22))
        pts = []
        while len(pts) < n:
            q = rng.uniform(-1, 1, 2)
            if q @ q <= 1 and all(np.hypot(*(q - o)) > 0.11 for o in pts):
                pts.append(q)
        self.P = np.array(pts) * np.array([300, 245]) + np.array([CX, 770])
        D = np.hypot(*(self.P[:, None, :] - self.P[None, :, :]).transpose(2, 0, 1))
        self.E = [(i, j) for i in range(n) for j in range(i + 1, n) if D[i, j] < 82]
        vec = [[] for _ in range(n)]
        for i, j in self.E:
            vec[i].append(j); vec[j].append(i)
        self.tinf = np.full(n, np.inf); self.tinf[int(np.argmin(np.hypot(*(self.P - [CX - 250, 770]).T)))] = 0
        paso = 0
        while paso < 200 and np.isinf(self.tinf).any():
            paso += 1
            for i in np.where(self.tinf < paso)[0]:
                for j in vec[i]:
                    if np.isinf(self.tinf[j]) and rng.random() < p:
                        self.tinf[j] = paso
        self.dt = 9.0 / max(1, np.nanmax(np.where(np.isinf(self.tinf), np.nan, self.tinf)))
        self.tv = T0 + self.tinf * self.dt
        self.n = n

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.16)); c.set_line_width(1.2)
        for i, j in self.E:
            c.move_to(*self.P[i]); c.line_to(*self.P[j]); c.stroke()

    def trazos(self, t, c):
        for i, j in self.E:
            if self.tv[i] <= t and self.tv[j] <= t:
                c.set_source_rgba(*col(0, 0.55)); c.set_line_width(1.8); c.move_to(*self.P[i]); c.line_to(*self.P[j]); c.stroke()
        xs = np.linspace(0, 1, 120); x0, x1, yb, yt = 300, 780, 1150, 1060
        tt = T0 + xs * 9.6
        frac = [(self.tv <= v).mean() for v in tt]
        c.set_source_rgba(*col(0, 0.35)); c.set_line_width(1.5); c.move_to(x0, yt); c.line_to(x0, yb); c.line_to(x1, yb); c.stroke()
        c.set_source_rgba(*col(1, 0.9)); c.set_line_width(3)
        k = 0
        for x, v, fr in zip(xs, tt, frac):
            if v > t:
                break
            c.line_to(lerp(x0, x1, x), lerp(yb, yt, fr)) if k else c.move_to(lerp(x0, x1, x), lerp(yb, yt, fr)); k += 1
        c.stroke()

    def encima(self, t, c):
        for i in range(self.n):
            on = self.tv[i] <= t
            flash = math.exp(-(t - self.tv[i]) / 0.3) if on else 0
            c.set_source_rgba(*(crema(1) if on else oro(0.45))); circulo(c, *self.P[i], 6 + 6 * flash); c.fill()
        texto(c, f"{100 * (self.tv <= t).mean():.0f}% ya la escucha", 790, 1040, 32, FG, PFI, "d", tramo(t, 0.4, 0.8))


# ================================================================ 32. tu cumpleaños dentro de π
class PiCumple(Escena):
    fin = T1 + 1.0

    def __init__(self, f):
        self.fecha = str(f["fecha"]); self.pos = int(f["pos"]); self.ctx = str(f["contexto"]); self.ini = int(f["inicio"])
        self.cols = 20; self.fil = 11; self.dx, self.dy = 30.0, 46.0
        self.k = self.pos - self.ini                                    # índice de la fecha dentro del contexto
        self.fila_obj = self.k // self.cols
        self.y_obj = CY

    def _scroll(self, t):
        u = 1 - (1 - tramo(t, T0, 4.2)) ** 3
        filas_tot = self.fila_obj
        return u * filas_tot

    def encima(self, t, c):
        s = self._scroll(t); f0 = int(s); fr = s - f0
        x0 = CX - (self.cols - 1) * self.dx / 2
        listo = tramo(t, 4.2, 4.6)
        for r in range(-6, 7):
            fila = f0 + r
            if fila < 0 or (fila + 1) * self.cols > len(self.ctx):
                continue
            y = self.y_obj + (r - fr) * self.dy
            if not (Y0 + 30 < y < Y1 - 70):
                continue
            borde = min(1, (y - Y0 - 30) / 80, (Y1 - 70 - y) / 80)
            for j in range(self.cols):
                idx = fila * self.cols + j
                es = self.k <= idx < self.k + len(self.fecha)
                col_ = GOLD if es and listo > 0 else FG
                texto(c, self.ctx[idx], x0 + j * self.dx, y, 38 if not es else int(38 + 10 * listo), col_, PF,
                      alpha=borde * (0.55 + 0.45 * (es and listo > 0)))
        decimal = self.ini + int(s) * self.cols
        texto(c, f"decimal {decimal:,}".replace(",", " "), CX, 545, 36, FG, PFI, alpha=tramo(t, 0.2, 0.5) * (1 - listo))
        texto(c, f"¡**{self.fecha[:2]}/{self.fecha[2:]}** en el decimal {self.pos:,}!".replace(",", " "), CX, 545, 40, FG, PF, alpha=listo)

    def trazos(self, t, c):
        listo = tramo(t, 4.2, 4.6)
        if listo > 0:
            x0 = CX - (self.cols - 1) * self.dx / 2; col0 = self.k % self.cols
            c.set_source_rgba(*col(1, 0.6 * listo)); c.set_line_width(3)
            c.rectangle(x0 + (col0 - 0.6) * self.dx, self.y_obj - 30, (len(self.fecha) + 0.2) * self.dx, 60); c.stroke()



# ================================================================ 33. las manecillas del reloj se enciman 11 veces en 12 h
class Reloj(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        self.R = 250.0; self.cy = CY - 10
        self.enc = [12 * k / 11 for k in range(11)]       # horas (desde las 12:00) en que se enciman

    def _h(self, t): return 12 * suave(tramo(t, T0, 4.7)) if t < 4.7 else 12.0

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.55)); c.set_line_width(2.4); circulo(c, CX, self.cy, self.R); c.stroke()
        for k in range(60):
            a = 2 * math.pi * k / 60; l = 22 if k % 5 == 0 else 9
            c.set_line_width(3 if k % 5 == 0 else 1.4)
            c.move_to(CX + (self.R - l) * math.sin(a), self.cy - (self.R - l) * math.cos(a))
            c.line_to(CX + (self.R - 2) * math.sin(a), self.cy - (self.R - 2) * math.cos(a)); c.stroke()

    def trazos(self, t, c):
        h = self._h(t)
        for ang, lon, w in ((2 * math.pi * h / 12, 0.55, 7), (2 * math.pi * (h % 1), 0.86, 4)):
            c.set_source_rgba(*col(0, 0.95)); c.set_line_width(w); c.set_line_cap(cairo.LINE_CAP_ROUND)
            c.move_to(CX, self.cy); c.line_to(CX + self.R * lon * math.sin(ang), self.cy - self.R * lon * math.cos(ang)); c.stroke()
        for e in self.enc:
            if h >= e - 1e-9 and (e > 0 or t > T0 + 0.1):
                a = 2 * math.pi * e / 12; fl = math.exp(-max(0.0, h - e) * 3)
                c.set_source_rgba(*col(1, 0.9)); circulo(c, CX + (self.R + 26) * math.sin(a), self.cy - (self.R + 26) * math.cos(a), 9 + 8 * fl); c.fill()

    def encima(self, t, c):
        h = self._h(t); k = sum(1 for e in self.enc if h >= e - 1e-9) if t > T0 + 0.1 else 0
        hh = int(h) % 12 or 12; mm = int((h % 1) * 60)
        c.set_source_rgba(*crema(1)); circulo(c, CX, self.cy, 9); c.fill()
        texto(c, f"{hh}:{mm:02d}", CX, self.cy + 95, 46, FG, PF, alpha=tramo(t, 0.2, 0.5))
        tope(c, t, f"se han encimado **{k}** veces", 38, FG, PFI, desde=0.2)


# ================================================================ 34. una parábola hecha solo con rectas (arte de hilos)
class ParabolaHilos(Escena):
    fin = T1 + 0.8

    def __init__(self, f):
        self.n = int(f.get("n", 20)); self.L = 300.0; self.cy = CY
        O = np.array([CX, self.cy])
        ejes = [np.array(v, float) for v in ((0, -1), (1, 0), (0, 1), (-1, 0))]
        self.pares = [(O + ejes[k] * self.L, O, O + ejes[(k + 1) % 4] * self.L) for k in range(4)]

    def _lineas(self, A, O, B):
        n = self.n
        return [(A + (O - A) * i / n, O + (B - O) * i / n) for i in range(n + 1)]

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.4)); c.set_line_width(2)
        for A, O, B in self.pares:
            c.move_to(*A); c.line_to(*O); c.stroke()

    def trazos(self, t, c):
        for q, (A, O, B) in enumerate(self.pares):
            for i, (P, Q) in enumerate(self._lineas(A, O, B)):
                a = T0 + 0.85 * q + 0.032 * i; u = tramo(t, a, a + 0.25)
                if u <= 0:
                    continue
                fl = 1 - c01((t - a - 0.25) / 0.5)
                c.set_source_rgba(*col(fl, 0.75)); c.set_line_width(1.8)
                c.move_to(*P); c.line_to(*(P + (Q - P) * u)); c.stroke()
        g = tramo(t, 4.3, 4.9)
        if g > 0:                                   # la envolvente: Bézier cuadrática = arco de parábola
            c.set_source_rgba(*col(1, 0.95 * g)); c.set_line_width(4.5)
            for A, O, B in self.pares:
                s = np.linspace(0, 1, 80)[:, None]
                pts = (1 - s) ** 2 * A + 2 * s * (1 - s) * O + s ** 2 * B
                c.move_to(*pts[0])
                for p in pts[1:]:
                    c.line_to(*p)
                c.stroke()

    def encima(self, t, c):
        k = min(4 * (self.n + 1), int(max(0.0, t - T0) / 0.85 * (self.n + 1))) if t < T0 + 3.4 else 4 * (self.n + 1)
        pie(c, t, f"{k} rectas", 40, FG, PFI, desde=T0)


# ================================================================ 35. las torres de Hanói
def _hanoi(n, a, b, c_, out):
    if n:
        _hanoi(n - 1, a, c_, b, out); out.append((n, a, c_)); _hanoi(n - 1, b, a, c_, out)


class Hanoi(Escena):
    fin = T1 + 0.4

    def __init__(self, f):
        self.n = int(f.get("discos", 5)); self.mov = []; _hanoi(self.n, 0, 1, 2, self.mov)
        self.xs = [CX - 215, CX, CX + 215]; self.yb = 1040.0; self.h = 34.0
        self.dur = (4.6 - T0) / len(self.mov)

    def _estado(self, k):
        pos = [list(range(self.n, 0, -1)), [], []]
        for d, a, b in self.mov[:k]:
            pos[a].pop(); pos[b].append(d)
        return pos

    def _ancho(self, d): return 60 + 140 * (d - 1) / max(1, self.n - 1)

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.5)); c.set_line_width(3)
        c.move_to(CX - 330, self.yb + 2); c.line_to(CX + 330, self.yb + 2); c.stroke()
        for x in self.xs:
            c.move_to(x, self.yb); c.line_to(x, self.yb - (self.n + 2) * self.h); c.stroke()

    def _k(self, t):
        m = max(0.0, t - T0) / self.dur
        return min(len(self.mov), int(m)), min(1.0, m - int(m)) if m < len(self.mov) else 0.0

    def trazos(self, t, c):
        k, fr = self._k(t); pos = self._estado(k)
        mueve = self.mov[k] if k < len(self.mov) and t > T0 else None
        if mueve:
            pos[mueve[1]].pop()
        for p, pila in enumerate(pos):
            for j, d in enumerate(pila):
                self._disco(c, d, self.xs[p], self.yb - (j + 0.5) * self.h, 0)
        if mueve:
            d, a, b = mueve
            ya = self.yb - (len(pos[a]) + 0.5) * self.h; yb = self.yb - (len(pos[b]) + 0.5) * self.h
            ytop = self.yb - (self.n + 3) * self.h
            u = suave(fr)
            if u < 1 / 3:
                x, y = self.xs[a], lerp(ya, ytop, u * 3)
            elif u < 2 / 3:
                x, y = lerp(self.xs[a], self.xs[b], u * 3 - 1), ytop
            else:
                x, y = self.xs[b], lerp(ytop, yb, u * 3 - 2)
            self._disco(c, d, x, y, 1)

    def _disco(self, c, d, x, y, flash):
        w = self._ancho(d); h = self.h - 6; r = h / 2
        c.new_sub_path(); c.arc(x - w / 2 + r, y, r, math.pi / 2, 3 * math.pi / 2); c.arc(x + w / 2 - r, y, r, -math.pi / 2, math.pi / 2); c.close_path()
        c.set_source_rgba(*col(flash, 0.25 + 0.1 * (d % 2))); c.fill_preserve()
        c.set_source_rgba(*col(flash, 0.95)); c.set_line_width(2.4); c.stroke()

    def encima(self, t, c):
        k, _ = self._k(t)
        tope(c, t, f"movimientos: **{k}**", 40, FG, PFI, desde=0.2)


# ================================================================ 36. cuatro bichos que se persiguen (curva de persecución)
class Persecucion(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        self.m = int(f.get("bichos", 4)); L = 270.0
        P = np.array([[CX + L * math.cos(2 * math.pi * k / self.m + math.pi / 4), CY - L * math.sin(2 * math.pi * k / self.m + math.pi / 4)] for k in range(self.m)])
        self.lado = float(np.hypot(*(P[1] - P[0])))
        dt = self.lado / 3000; self.tr = [P.copy()]; self.dist = [0.0]
        while np.hypot(*(P[1] - P[0])) > 2.0:
            d = np.roll(P, -1, 0) - P; d /= np.hypot(d[:, 0], d[:, 1])[:, None]
            P = P + d * dt; self.tr.append(P.copy()); self.dist.append(self.dist[-1] + dt)
        self.tr = np.array(self.tr); self.N = len(self.tr)

    def _i(self, t): return int((self.N - 1) * suave(tramo(t, T0, 4.7)))

    def trazos(self, t, c):
        i = self._i(t)
        paso = max(1, self.N // 22)
        for j in range(0, i + 1, paso):            # los "cuadrados" que forman los bichos en cada instante
            c.set_source_rgba(*col(0, 0.45)); c.set_line_width(1.6); poligono(c, [tuple(p) for p in self.tr[j]]); c.stroke()
        c.set_source_rgba(*col(1, 0.95)); c.set_line_width(3)
        for b in range(self.m):
            c.move_to(*self.tr[0, b])
            for p in self.tr[1:i + 1:3, b]:
                c.line_to(*p)
            c.line_to(*self.tr[i, b]); c.stroke()

    def encima(self, t, c):
        i = self._i(t)
        for b in range(self.m):
            c.set_source_rgba(*crema(1)); circulo(c, *self.tr[i, b], 9); c.fill()
        fr = self.dist[i] / self.lado
        tope(c, t, f"cada uno ha caminado **{fr:.2f}** lados", 36, FG, PFI, desde=0.2)


# ================================================================ 37. doblar una hoja 42 veces (crecimiento exponencial)
class DoblarPapel(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        self.N = int(f.get("dobleces", 42)); self.g0 = 1e-4          # grosor de la hoja: 0.1 mm en metros
        self.marcas = [(1e-4, "una hoja"), (1.7, "una persona"), (8849.0, "el Everest"), (3.844e8, "la Luna")]
        self.yb, self.yt = 1130.0, 660.0
        self.lmin, self.lmax = math.log10(1e-4), math.log10(1e-4 * 2 ** self.N)

    def _y(self, m): return self.yb - (self.yb - self.yt) * (math.log10(m) - self.lmin) / (self.lmax - self.lmin)

    def _n(self, t): return self.N * tramo(t, T0, 4.6)

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.35)); c.set_line_width(2); c.move_to(330, self.yt - 10); c.line_to(330, self.yb); c.stroke()
        for m, _ in self.marcas:
            y = self._y(m); c.set_line_width(1.4); c.set_source_rgba(*col(0, 0.3))
            c.move_to(330, y); c.line_to(760, y); c.stroke()

    def trazos(self, t, c):
        n = self._n(t); y = self._y(self.g0 * 2 ** n)
        c.rectangle(345, y, 70, self.yb - y); c.set_source_rgba(*col(0.3, 0.35)); c.fill_preserve()
        c.set_source_rgba(*col(1, 0.95)); c.set_line_width(2.6); c.stroke()

    def encima(self, t, c):
        n = self._n(t); g = self.g0 * 2 ** int(n)
        for m, nom in self.marcas:
            ok = self.g0 * 2 ** n >= m
            texto(c, f"**{nom}**" if ok else nom, 440, self._y(m) - 22, 34, FG, PFI, "i", alpha=tramo(t, 0.2, 0.5) * (1 if ok else 0.6))
        if g < 1:
            s = f"{g * 1000:,.1f} mm".replace(",", " ")
        elif g < 1000:
            s = f"{g:,.1f} m".replace(",", " ")
        else:
            s = f"{g / 1000:,.0f} km".replace(",", " ")
        tope(c, t, f"doblez {int(n)}:  **{s}**", 40, FG, PF, desde=0.2)


# ================================================================ 38. el teorema de Tales (ángulo en el semicírculo)
class Tales(Escena):
    fin = 13.0

    def __init__(self, f):
        self.R = 300.0; self.cy = CY + 120
        self.A = np.array([CX - self.R, self.cy]); self.B = np.array([CX + self.R, self.cy])

    def _ang(self, t):                                  # el punto va y viene por el semicírculo todo el video
        return math.pi * (0.5 + 0.42 * math.sin(2 * math.pi * (t - T0) / 4.6)) if t > T0 else math.pi * 0.5

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.5)); c.set_line_width(2.4)
        c.arc_negative(CX, self.cy, self.R, 0, -math.pi); c.close_path(); c.stroke()

    def trazos(self, t, c):
        a = self._ang(t); P = np.array([CX + self.R * math.cos(a), self.cy - self.R * math.sin(a)])
        u = tramo(t, 0.3, 0.8)
        c.set_source_rgba(*col(1, 0.95 * u)); c.set_line_width(3.2)
        c.move_to(*self.A); c.line_to(*P); c.line_to(*self.B); c.stroke()
        d1 = (self.A - P) / np.hypot(*(self.A - P)); d2 = (self.B - P) / np.hypot(*(self.B - P)); s = 30
        c.set_line_width(2.4); c.move_to(*(P + d1 * s)); c.line_to(*(P + d1 * s + d2 * s)); c.line_to(*(P + d2 * s)); c.stroke()

    def encima(self, t, c):
        a = self._ang(t); P = np.array([CX + self.R * math.cos(a), self.cy - self.R * math.sin(a)])
        for q in (self.A, self.B):
            c.set_source_rgba(*crema(1)); circulo(c, *q, 7); c.fill()
        c.set_source_rgba(*crema(1)); circulo(c, *P, 10); c.fill()
        o = (P - np.array([CX, self.cy])); o /= np.hypot(*o)
        texto(c, "**90°**", *(P + o * 48), 38, FG, PF, alpha=tramo(t, 0.6, 0.9))


# ================================================================ 39. rachas al lanzar una moneda 200 veces
def racha_mas_larga(xs):
    mejor, ini, k = 1, 0, 0
    for i in range(1, len(xs) + 1):
        if i == len(xs) or xs[i] != xs[k]:
            if i - k > mejor:
                mejor, ini = i - k, k
            k = i
    return mejor, ini


class Rachas(Escena):
    fin = T1 + 0.6

    def __init__(self, f):
        rng = np.random.default_rng(int(f.get("semilla", 3))); self.n = int(f.get("volados", 200))
        self.x = rng.integers(0, 2, self.n); self.largo, self.ini = racha_mas_larga(list(self.x))
        self.cols = 20; self.sp = 30.0
        self.x0 = CX - (self.cols - 1) * self.sp / 2; self.y0 = 640.0

    def _p(self, i): return self.x0 + (i % self.cols) * self.sp, self.y0 + (i // self.cols) * self.sp * 1.6

    def trazos(self, t, c):
        g = tramo(t, 4.2, 4.7)
        if g > 0:
            c.set_source_rgba(*col(1, 0.9 * g)); c.set_line_width(3)
            for i in range(self.ini, self.ini + self.largo):
                x, y = self._p(i); circulo(c, x, y, 17); c.stroke()

    def encima(self, t, c):
        k = int(self.n * tramo(t, T0, 4.0))
        for i in range(k):
            x, y = self._p(i)
            if self.x[i]:
                c.set_source_rgba(*oro(1)); circulo(c, x, y, 10); c.fill()
            else:
                c.set_source_rgba(*crema(0.9)); c.set_line_width(2.2); circulo(c, x, y, 9); c.stroke()
        tope(c, t, "● águila    ○ sol", 34, FG, PFI, desde=0.2)
        lado = "águilas" if self.x[self.ini] else "soles"
        pie(c, t, f"volados: {k}", 40, FG, PFI, desde=T0) if t < 4.4 else \
            texto(c, f"**{self.largo} {lado} seguidos**", CX, 1128, 44, FG, PF, alpha=tramo(t, 4.4, 4.8))


# ================================================================ 40. el algoritmo de Euclides con cuadrados
class EuclidesCuadrados(Escena):
    fin = T1 + 0.8

    def __init__(self, f):
        a, b = int(f.get("a", 52)), int(f.get("b", 20)); self.a, self.b = a, b
        self.s = min(620 / a, 560 / b); W_, H_ = a * self.s, b * self.s
        x, y, w, h = CX - W_ / 2, CY - H_ / 2, float(a), float(b)
        self.rect = (x, y, W_, H_); self.cuad = []
        while w > 0 and h > 0:
            if w >= h:
                self.cuad.append((x, y, h)); x += h * self.s; w -= h
            else:
                self.cuad.append((x, y, w)); y += w * self.s; h -= w
        self.mcd = int(self.cuad[-1][2])

    def guia(self, c):
        c.set_source_rgba(*col(0, 0.55)); c.set_line_width(2.4); c.rectangle(*self.rect); c.stroke()

    def _a(self, i): return T0 + 0.6 * i

    def trazos(self, t, c):
        for i, (x, y, l) in enumerate(self.cuad):
            a = self._a(i); u = tramo(t, a, a + 0.4)
            if u <= 0:
                continue
            ult = i == len(self.cuad) - 1; fl = 1 if ult else 1 - c01((t - a - 0.4) / 0.4)
            L = l * self.s
            c.rectangle(x + 3, y + 3, (L - 6) * out_cubic(u), L - 6)
            c.set_source_rgba(*col(fl, 0.13 + 0.12 * ult)); c.fill_preserve()
            c.set_source_rgba(*col(fl, 0.95)); c.set_line_width(2.4); c.stroke()

    def encima(self, t, c):
        for i, (x, y, l) in enumerate(self.cuad):
            L = l * self.s
            texto(c, str(int(l)), x + L / 2, y + L / 2, int(min(64, max(26, L * 0.35))), FG, PFI, alpha=tramo(t, self._a(i) + 0.3, self._a(i) + 0.6))
        texto(c, f"{self.a} × {self.b}", CX, self.rect[1] - 40, 40, FG, PF, alpha=tramo(t, 0.2, 0.5))
        fin_ = self._a(len(self.cuad) - 1) + 0.6
        texto(c, f"mcd({self.a}, {self.b}) = **{self.mcd}**", CX, self.rect[1] + self.rect[3] + 50, 44, FG, PF, alpha=tramo(t, fin_, fin_ + 0.4))


# ================================================================ 41. la curva del dragón (doblar una tira de papel)
def _dragon(k):
    P = np.array([[0.0, 0.0], [1.0, 0.0]])
    for _ in range(k):
        e = P[-1]; R = np.array([[0, -1], [1, 0]])
        Q = (P[::-1][1:] - e) @ R.T + e
        P = np.vstack([P, Q])
    return P


class Dragon(Escena):
    fin = T1 + 0.4

    def __init__(self, f):
        self.K = int(f.get("dobleces", 12))
        self.base = [_dragon(k) for k in range(self.K)]
        self.dur = (4.7 - T0) / self.K

    def _curva(self, t):
        m = min(self.K - 1e-6, max(0.0, t - T0) / self.dur); k = int(m); u = suave((m - k) * 1.25)
        P = self.base[k]; e = P[-1]; a = math.pi / 2 * u
        R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        Q = (P[::-1][1:] - e) @ R.T + e
        return np.vstack([P, Q]), k

    def _ajuste(self, k):
        F = _dragon(k + 1); mn, mx = F.min(0), F.max(0)
        s = min(600 / (mx - mn)[0], 560 / max(1e-9, (mx - mn)[1]) if (mx - mn)[1] > 0 else 1e9)
        return s, (mn + mx) / 2

    def trazos(self, t, c):
        P, k = self._curva(t)
        s0, c0 = self._ajuste(k)
        if k + 1 < self.K:
            s1, c1 = self._ajuste(k + 1); v = suave(tramo(max(0.0, t - T0) / self.dur - k, 0.8, 1.0))
            s0, c0 = lerp(s0, s1, v), c0 + (c1 - c0) * v
        X = (P - c0) * s0 * np.array([1, -1]) + np.array([CX, CY])
        n = len(X); c.set_line_width(max(1.4, 4.5 - 0.3 * k)); c.set_line_cap(cairo.LINE_CAP_ROUND); c.set_line_join(cairo.LINE_JOIN_ROUND)
        h = n // 2
        for seg, fl in ((X[:h + 1], 0.0), (X[h:], 1.0)):
            c.set_source_rgba(*col(fl, 0.95)); c.move_to(*seg[0])
            for p in seg[1:]:
                c.line_to(*p)
            c.stroke()

    def encima(self, t, c):
        _, k = self._curva(t)
        tope(c, t, f"doblez **{k + 1}**", 40, FG, PFI, desde=0.2)


# ================================================================ 42. el teorema de Morley (trisectrices)
def _cruce(P, d1, Q, d2):
    M = np.array([d1, -d2]).T; s = np.linalg.solve(M, Q - P); return P + d1 * s[0]


def morley(A, B, C):
    V = [np.array(A, float), np.array(B, float), np.array(C, float)]
    def ang(i):
        p, q, r = V[i], V[(i + 1) % 3], V[(i + 2) % 3]
        u, v = q - p, r - p; return math.acos(np.dot(u, v) / np.hypot(*u) / np.hypot(*v))
    def rot(v, a): return np.array([v[0] * math.cos(a) - v[1] * math.sin(a), v[0] * math.sin(a) + v[1] * math.cos(a)])
    def tri(i, j):                                   # trisectriz desde V[i] más cercana al lado V[i]V[j]
        k = 3 - i - j; d = V[j] - V[i]; d /= np.hypot(*d)
        a = ang(i) / 3; cand = [rot(d, a), rot(d, -a)]
        e = V[k] - V[i]
        return max(cand, key=lambda w: np.dot(w, e / np.hypot(*e)))
    pts = []
    for i, j in ((1, 2), (2, 0), (0, 1)):
        pts.append(_cruce(V[i], tri(i, j), V[j], tri(j, i)))
    return pts


class Morley(Escena):
    fin = 13.0

    def __init__(self, f):
        pass

    def _V(self, t):
        w = 2 * math.pi * max(0.0, t - T0) / 6.5
        return [(CX - 300 + 30 * math.sin(w), 1100.0), (CX + 300, 1100.0 - 25 * math.sin(w * 0.7)),
                (CX - 90 + 230 * math.sin(w + 0.6), 640 + 30 * math.cos(w))]

    def trazos(self, t, c):
        V = [np.array(v) for v in self._V(t)]; M = morley(*V)
        u = tramo(t, 0.3, 0.8); g = tramo(t, 1.6, 2.2)
        c.set_source_rgba(*col(0, 0.9 * u)); c.set_line_width(2.6); poligono(c, [tuple(v) for v in V]); c.stroke()
        tr = tramo(t, 0.8, 1.6)
        c.set_source_rgba(*col(0, 0.35 * tr)); c.set_line_width(1.5)
        for m, (i, j) in zip(M, ((1, 2), (2, 0), (0, 1))):
            for k in (i, j):
                c.move_to(*V[k]); c.line_to(*(V[k] + (m - V[k]) * tr)); c.stroke()
        if g > 0:
            poligono(c, [tuple(m) for m in M]); c.set_source_rgba(*col(1, 0.3 * g)); c.fill_preserve()
            c.set_source_rgba(*col(1, 0.95 * g)); c.set_line_width(3); c.stroke()

    def encima(self, t, c):
        V = [np.array(v) for v in self._V(t)]; M = morley(*V)
        tope(c, t, "tres lados iguales, siempre", 36, FG, PFI, desde=2.2)


# ---------------------------------------------------------------- conceptos pendientes (ronda del 27 dic 2026)
# Programados arriba y usados en la semana del 31 dic: reloj, parabola_hilos, hanoi, persecucion, doblar_papel, tales,
# rachas, euclides_cuadrados, dragon, morley. Siguientes por programar (uno por reel, sin repetir):
# criba de Eratóstenes · copo de Koch (perímetro infinito) · teorema de Pick · cuatro colores en un mapa (Voronoi) ·
# lúnulas de Hipócrates · elipse del jardinero (dos clavos y un hilo) · contar hasta 1023 con los dedos (binario) ·
# esfera y cilindro de Arquímedes (2/3) · teorema de Napoleón · cicloide (rueda que rueda, arco 8r) ·
# ley de los grandes números (proporción de águilas → 1/2) · suma de dos dados (el 7 sale 6/36) ·
# granos de trigo en el ajedrez (2⁶⁴ − 1) · teorema de Viviani · triángulos en un círculo (ángulo inscrito) ·
# empaquetamiento de círculos (hexagonal 90.7 %) · curva de Hilbert · problema de la aguja de Kakeya · camino de Euler ·
# el juego de la vida de Conway.

ESCENAS = {
    "sierpinski": Sierpinski, "mandelbrot_zoom": MandelbrotZoom, "teseracto": Teseracto, "hotel_hilbert": HotelHilbert,
    "circulo_rectangulo": CirculoRectangulo, "cubo_desarrollo": CuboDesarrollo, "panal": Panal, "mobius": Mobius,
    "galton": Galton, "buffon": Buffon, "benford": Benford, "caminata": Caminata, "monty_hall": MontyHall,
    "cumpleanos": Cumpleanos, "pitagoras_agua": PitagorasAgua, "impares": Impares, "suma_gauss": SumaGauss,
    "serie_geometrica": SerieGeometrica, "angulos_triangulo": AngulosTriangulo, "kaprekar": Kaprekar,
    "collatz": Collatz, "ulam": Ulam, "pascal_fibonacci": PascalFibonacci, "pi_camino": PiCamino, "fibo_phi": FiboPhi,
    "pendulo_doble": PenduloDoble, "onda_pendulos": OndaPendulos, "catenaria": Catenaria,
    "braquistocrona": Braquistocrona, "circulo_maximo": CirculoMaximo, "rumor": Rumor, "pi_cumple": PiCumple,
    "reloj": Reloj, "parabola_hilos": ParabolaHilos, "hanoi": Hanoi, "persecucion": Persecucion,
    "doblar_papel": DoblarPapel, "tales": Tales, "rachas": Rachas, "euclides_cuadrados": EuclidesCuadrados,
    "dragon": Dragon, "morley": Morley,
}
