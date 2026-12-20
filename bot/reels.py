"""COLA DE REELS @matebellx: 3 reels al día (horarios en .github/workflows/reels.yml), sin la API de Claude.

Los reels los escribe la tarea programada de Claude "Posts semanales @matebellx" (cada domingo) y los deja en
state/reels/<horario 1-3>/<fecha>-<sello>-<n>.json. En cada horario el workflow renderiza el que toca (bot/reel.py +
música original de bot/musica.py), lo publica como Reel en Instagram y Facebook y como video en Threads, y lo borra.

Uso:
  python -m bot.reels estado                      # cuántos reels quedan por horario (y hasta qué fecha)
  python -m bot.reels guia                        # las reglas para escribir los reels (léelas completas)
  python -m bot.reels usados                      # figuras y ganchos ya publicados o en cola (no repetir)
  python -m bot.reels vista reels.json carpeta    # fotogramas fijos (3 s y 12.9 s) + avisos; --video 1 renderiza el 1er mp4
  python -m bot.reels agregar reels.json          # valida y mete los reels a la cola
  python -m bot.reels revisar 2                   # (workflow) si la cola del horario 2 está vacía, avisa y marca SKIP=1
  python -m bot.reels publicar 2 [--dry]          # (workflow) renderiza el reel que toca en out/reel.mp4
  python -m bot.reels publicar-paso               # (workflow) publica out/reel.mp4 en IG, FB y Threads

Formato de cada reel (reels.json es una lista):
  {"fecha": "AAAA-MM-DD", "horario": 1|2|3, "figura": {...ver bot/reel.py...},
   "arriba": ["línea 1", "línea 2 (dorada, cursiva)"], "explicacion": ["frase", "fórmula o ejemplo"],
   "cierre": ["Y así queda esta bonita figura,", "llamada **nombre**"],
   "caption": "copy de IG/FB con llamado a la acción", "threads": "texto de Threads (≤ 480)",
   "musica": 0-29, "fondo": "fractal", "semilla": 1-30}
"""
import argparse
import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .cola import dia_del_horario
from .config import ROOT

STATE = ROOT / "state"
COLA = STATE / "reels"
OUT = ROOT / "out"
HORARIOS = (1, 2, 3)
VIEJAS = {"tabla", "rosa", "espirografo", "lissajous", "girasol"}   # retiradas (dic 2026): eran todas la misma idea


def _figuras() -> set:
    from .escenas import ESCENAS
    return VIEJAS | set(ESCENAS)
MAX_CAPTION, MAX_THREADS = 1200, 480
SEMILLAS_FRACTAL = (7, 8, 9, 12, 14)  # fondos de fractal revisados: llenan bien el formato vertical

GUIA = """REGLAS PARA ESCRIBIR LOS REELS DE @matebellx (3 al día; objetivo único: ganar seguidores y que se compartan)

Formato fijo (no lo cambies): animación de 13 s con el estilo aprobado por Arty (fondo de fractales, dorado y crema).
Arriba, fijo todo el video, el GANCHO; en medio se dibuja la figura; al terminar, abajo, la EXPLICACIÓN y el CIERRE.
Música original por código (campo "musica", 0-29: varíalo para que no se repita en el mismo día ni en días seguidos).

1. UN CONCEPTO DISTINTO POR REEL (decisión de Arty, 20 dic 2026). Distinto quiere decir otra idea, no otra ecuación
   ni otros parámetros de la misma idea: nada de "otra curva paramétrica" u "otra tabla en el círculo". Cada concepto
   (tipo de escena de bot/escenas.py) se publica UNA sola vez. Mira los ya usados con python -m bot.reels usados.
   Las figuras viejas (tabla, rosa, espirografo, lissajous, girasol) están retiradas: no las uses.
   Cuando ya no quede ningún tipo de escena sin usar, inventa una lista nueva de 30 conceptos totalmente distintos entre
   sí y de todo lo publicado (azar, física, demostraciones visuales, números, geometría 3D, topología, mapas, juegos,
   paradojas…), programa la escena de cada uno en bot/escenas.py (misma interfaz y estilo; pruébala con vista) y úsalos.
   Si un concepto puede ligarse a un simulador de mateguapo.com que esté en línea, la CTA del caption invita a probarlo.
2. "arriba" (1 o 2 líneas, ≤ 22 caracteres cada una): gancho corto, en minúsculas, voz mexicana natural, con
   sorpresa o humor ligero; la 2a línea (dorada, cursiva) remata y puede llevar UN emoji.
   Modelo aprobado: ["yo sólo multipliqué", "por 2 😭"].
3. "explicacion" (2 líneas): la regla, concisa pero no confusa, que cualquiera entienda.
   Línea 1 en palabras (≤ 34 caracteres); línea 2 un ejemplo o la fórmula (≤ 30 caracteres; usa → · × √ π θ °, sin LaTeX
   ni $). Modelo: ["Cada punto se une con su doble", "1 → 2,     2 → 4,     3 → 6…"].
4. "cierre" (2 líneas, ≤ 34 caracteres cada una): nombra la figura con su nombre real, con **nombre** en dorado.
   Modelo: ["Y así queda esta bonita figura,", "llamada **cardioide**"]. Varía la redacción entre reels.
5. "caption" (IG y FB): sencillo, 2 a 4 líneas cortas + 2 a 4 hashtags al final (#matematicas #matebellx …):
   un remate o dato curioso verificable, y un llamado a la acción que impulse seguidores y compartidos
   (p. ej. "Síguenos para ver qué dibuja la tabla del 3", "Mándaselo a quien dice que las mates son aburridas",
   "Guárdalo y pruébalo tú"). Una sola CTA principal por reel y varíalas. No menciones libros ni palabras clave.
6. "threads": el mismo mensaje en ≤ 480 caracteres, sin hashtags.
7. Rigor: la figura y su nombre deben ser correctos. Comprueba con Python cada dato (que la regla produzca de verdad
   esa figura, conteos de pétalos, ángulos, etc.). Nada de datos históricos dudosos.
8. Escenas disponibles (campo "figura": {"tipo": ..., parámetros opcionales}): ver la lista y los parámetros en
   bot/escenas.py (ESCENAS). Cada escena trae sus propios contadores y etiquetas; el texto debe coincidir con lo que se ve
   (números de la simulación, conteos, fechas): verifícalo con Python leyendo los mismos parámetros.
9. Variedad: no repitas un tipo de escena que ya salió o está en cola (python -m bot.reels usados) y alterna
   temas (azar, física, números, geometría…) para que dos reels seguidos no se parezcan.
10. Antes de agregar: python -m bot.reels vista reels.json /tmp/vista_reels y MIRA las hojas (figura centrada,
    textos legibles, nada fuera de la zona segura). Corrige cualquier AVISO.
"""


def archivos(h: int) -> list[Path]:
    d = COLA / str(h)
    return sorted(d.glob("*.json")) if d.exists() else []


def _leer(f: Path) -> dict | None:
    try:
        return json.loads(f.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def estado() -> dict:
    out = {}
    for h in HORARIOS:
        items = [i for i in (_leer(f) for f in archivos(h)) if i]
        out[str(h)] = {"reels": len(items), "hasta": max((i["fecha"] for i in items), default=None)}
    return out


def validar(item: dict) -> list[str]:
    e = []
    for k in ("fecha", "horario", "figura", "arriba", "explicacion", "cierre", "caption", "threads"):
        if not item.get(k):
            e.append(f"falta {k}")
    if e:
        return e
    if item["horario"] not in HORARIOS:
        e.append("horario debe ser 1, 2 o 3")
    if item["figura"].get("tipo") not in _figuras():
        e.append(f"figura.tipo inválido: {item['figura'].get('tipo')}")
    for k, mx in (("arriba", 2), ("explicacion", 2), ("cierre", 2)):
        if not isinstance(item[k], list) or not 1 <= len(item[k]) <= mx:
            e.append(f"{k}: 1 a {mx} líneas")
    if len(item["caption"]) > MAX_CAPTION:
        e.append(f"caption de {len(item['caption'])} caracteres (máx {MAX_CAPTION})")
    if len(item["threads"]) > MAX_THREADS:
        e.append(f"threads de {len(item['threads'])} caracteres (máx {MAX_THREADS})")
    if "$" in item["caption"] + item["threads"] + "".join(item["explicacion"] + item["arriba"] + item["cierre"]):
        e.append("sin $ ni LaTeX")
    try:
        datetime.strptime(item["fecha"], "%Y-%m-%d")
    except ValueError:
        e.append("fecha inválida")
    return e


def _clave(item: dict) -> str:
    return json.dumps(item.get("figura", {}), sort_keys=True)


def usados() -> list[dict]:
    hechos = json.loads((STATE / "reels_posts.json").read_text()) if (STATE / "reels_posts.json").exists() else []
    cola = [i for h in HORARIOS for i in (_leer(f) for f in archivos(h)) if i]
    return [{"fecha": i.get("fecha"), "figura": i.get("figura"), "arriba": i.get("arriba"), "estado": e}
            for e, lst in (("publicado", hechos), ("en cola", cola)) for i in lst]


def agregar(lista: list[dict]) -> tuple[int, list[str]]:
    errores, ok = [], 0
    ya = {_clave(u) for u in usados()}
    sello = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    for n, item in enumerate(lista, 1):
        e = validar(item)
        if _clave(item) in ya:
            e.append("figura repetida (mismos parámetros ya publicados o en cola)")
        if e:
            errores.append(f"reel {n}: {'; '.join(e)}")
            continue
        item.setdefault("fondo", "fractal")
        item.setdefault("semilla", random.choice(SEMILLAS_FRACTAL))
        item.setdefault("musica", random.randrange(30))
        d = COLA / str(item["horario"]); d.mkdir(parents=True, exist_ok=True)
        (d / f"{item['fecha']}-{sello}-{n:03d}.json").write_text(json.dumps(item, ensure_ascii=False, indent=1))
        ya.add(_clave(item)); ok += 1
    return ok, errores


def tomar(h: int) -> tuple[dict | None, Path | None]:
    """El de hoy; si no hay, el atrasado más antiguo. Los inválidos se descartan."""
    hoy = dia_del_horario().isoformat()
    validos = []
    for f in archivos(h):
        item = _leer(f)
        if item is None or validar(item):
            print(f"::warning::Reel inválido en la cola, se descarta ({f.name}): {validar(item) if item else 'ilegible'}")
            f.unlink(); continue
        validos.append((item, f))
    for item, f in validos:
        if item["fecha"] == hoy:
            return item, f
    atrasados = [(i, f) for i, f in validos if i["fecha"] < hoy]
    return atrasados[0] if atrasados else (None, None)  # los de días futuros esperan su día (no se adelantan)


def _skip():
    if os.getenv("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a") as f:
            f.write("SKIP=1\n")


def revisar(h: int) -> bool:
    if archivos(h):
        hoy = dia_del_horario().isoformat()
        if any((i or {}).get("fecha", "") <= hoy for i in map(_leer, archivos(h))):
            print(f"Cola de reels del horario {h}: {len(archivos(h))}")
            return True
        print(f"::notice::El reel del horario {h} de hoy ya salió; los demás de la cola son de días siguientes.")
        _skip(); return False
    print(f"::warning title=Cola vacía::No hay reels en la cola del horario {h}; no se publica.")
    if os.getenv("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a") as f:
            f.write("SKIP=1\n")
    return False


def vista(lista: list[dict], carpeta: Path, video: int = 0) -> list[str]:
    import cv2
    import numpy as np
    from .reel import avisos_texto, render, stills
    carpeta.mkdir(parents=True, exist_ok=True)
    avisos, filas = [], []
    for n, item in enumerate(lista, 1):
        item = {**item, "id": f"reel{n:02d}"}
        item.setdefault("semilla", 9)
        for e in validar(item) + avisos_texto(item):
            avisos.append(f"reel {n}: {e}")
        ps = stills(item, [3.0, 12.9], carpeta, OUT / "cache")
        filas.append(np.hstack([cv2.resize(cv2.imread(str(p)), (360, 640)) for p in ps]))
        if video and n <= video:
            render(item, carpeta / f"reel{n:02d}.mp4", OUT / "cache")
    for k in range(0, len(filas), 3):  # hojas de 3 reels (6 fotogramas) para revisar de un vistazo
        grupo = filas[k:k + 3]
        while len(grupo) < 3:
            grupo.append(np.zeros_like(filas[0]))
        cv2.imwrite(str(carpeta / f"hoja-{k // 3 + 1:02d}.png"), np.hstack(grupo))
    return avisos


def publicar(h: int, dry: bool) -> None:
    from .reel import render
    item, archivo = tomar(h)
    if item is None:
        revisar(h); return
    print("Reels en cola:", json.dumps(estado(), ensure_ascii=False), "· tomado:", archivo.name)
    print("Figura:", json.dumps(item["figura"], ensure_ascii=False), "· arriba:", " / ".join(item["arriba"]))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    OUT.mkdir(exist_ok=True)
    mp4 = render(item, OUT / f"reel-{stamp}-h{h}.mp4", OUT / "cache")
    print("Renderizado:", mp4.name, f"({mp4.stat().st_size / 1e6:.1f} MB)")
    print("Caption:", item["caption"]); print("Threads:", item["threads"])
    (OUT / "reel.json").write_text(json.dumps({"mp4": mp4.name, "item": item, "archivo": str(archivo)}, ensure_ascii=False))
    if not dry:
        archivo.unlink()  # se confirma en el repo solo si se publica (paso "Guardar estado")


def publicar_paso() -> None:
    from . import meta
    d = json.loads((OUT / "reel.json").read_text())
    item, mp4 = d["item"], OUT / d["mp4"]
    repo, rama = os.environ.get("GITHUB_REPOSITORY", ""), os.getenv("MEDIA_BRANCH", "media-reels")
    url = f"https://raw.githubusercontent.com/{repo}/{rama}/{mp4.name}" if repo else None
    ig = fb = th = None; errores = []
    try:
        ig = meta.publish_instagram_reel(mp4, url, item["caption"]); print("IG:", ig)
    except Exception as e:
        errores.append(f"Instagram: {e}")
    try:
        fb = meta.publish_facebook_reel(mp4, item["caption"]); print("FB:", fb)
    except Exception as e:
        errores.append(f"Facebook: {e}")
    if meta.threads_activo() and url:
        try:
            th = meta.publish_threads_video(url, item["threads"]); print("Threads:", th)
        except Exception as e:
            errores.append(f"Threads: {e}")
    for err in errores:
        print(f"::warning title=Fallo de publicación del reel::{err}")
    if not (ig or fb or th):
        raise RuntimeError("El reel no se publicó en ninguna red: " + " | ".join(errores))
    p = STATE / "reels_posts.json"
    hechos = json.loads(p.read_text()) if p.exists() else []
    hechos.append({**{k: item.get(k) for k in ("fecha", "horario", "figura", "arriba", "cierre", "musica", "semilla")},
                   "ig_id": ig, "fb_id": fb, "th_id": th, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    p.write_text(json.dumps(hechos[-500:], ensure_ascii=False, indent=1))


def _main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("estado"); sub.add_parser("guia"); sub.add_parser("usados"); sub.add_parser("publicar-paso")
    sa = sub.add_parser("agregar"); sa.add_argument("archivo")
    sr = sub.add_parser("revisar"); sr.add_argument("horario", type=int)
    sp = sub.add_parser("publicar"); sp.add_argument("horario", type=int); sp.add_argument("--dry", action="store_true")
    sv = sub.add_parser("vista"); sv.add_argument("archivo"); sv.add_argument("carpeta"); sv.add_argument("--video", type=int, default=0)
    a = ap.parse_args()
    if a.cmd == "estado":
        print(json.dumps(estado(), ensure_ascii=False))
    elif a.cmd == "guia":
        print(GUIA)
    elif a.cmd == "usados":
        print(json.dumps(usados(), ensure_ascii=False, indent=1))
    elif a.cmd == "agregar":
        ok, err = agregar(json.loads(Path(a.archivo).read_text()))
        print(f"Agregados: {ok}"); [print("ERROR", x) for x in err]
        sys.exit(1 if err else 0)
    elif a.cmd == "revisar":
        revisar(a.horario)
    elif a.cmd == "publicar":
        publicar(a.horario, a.dry)
    elif a.cmd == "publicar-paso":
        publicar_paso()
    elif a.cmd == "vista":
        avisos = vista(json.loads(Path(a.archivo).read_text()), Path(a.carpeta), a.video)
        print("\n".join(f"AVISO {x}" for x in avisos) or "Sin avisos")


if __name__ == "__main__":
    _main()
