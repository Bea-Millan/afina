# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["homr[cpu]==1.0.0", "verovio>=5", "pillow-heif>=1", "pypdfium2>=4,<6"]
# ///
"""Convierte fotos o PDF de partituras en MusicXML, sin subirlos a ningún sitio.

    uv run fotos_a_musicxml.py "Mis partituras"

Dentro de la carpeta, cada subcarpeta es una pieza y sus fotos son las páginas,
en orden de nombre (1.jpg, 2.jpg…). También vale una carpeta con las fotos sueltas
de una sola pieza. Cada PDF suelto es una pieza; dentro de una subcarpeta, sus páginas
se suman a las demás. También se puede pasar un PDF directamente y elegir páginas:

    uv run fotos_a_musicxml.py "Libro.pdf" --paginas 4-6 --nombre "Mi pieza"

Por cada pieza se guardan, junto a las subcarpetas o al PDF:

    Pieza.musicxml       lo que se corrige en MuseScore y se importa en Afina
    Pieza - revisar.html la foto al lado de lo leído, con los compases dudosos en rojo
                         y las notas del piano en azul

En los tutti, el libro imprime en pequeño lo que toca el piano. Esas notas se marcan
como «notas guía» (<cue/>), y Afina las quita al importar.

Los números de dedo que van encima de las notas se leen, y Afina saca de ellos la posición
(primera, tercera…). También se puede marcar la posición con rotulador, pintando las notas o
con una raya encima, y decir qué es cada color. Hay que escanear en color:

    uv run fotos_a_musicxml.py "Mis partituras" --colores "amarillo=3 azul=4"

o dejarlo escrito en un archivo «colores.json» dentro de la carpeta:

    {"amarillo": 3, "azul": 4}

También se leen los signos de arco que van encima de las notas (abajo y arriba, la «V»).

El lector es homr (https://github.com/liebharc/homr). La primera vez descarga sus
modelos; después funciona sin internet.
"""

import argparse
import base64
import contextlib
import copy
import html
import io
import json
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from fractions import Fraction
from itertools import groupby
from pathlib import Path
from statistics import median

FOTOS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
SEMITONOS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
NOTA_MIN, NOTA_MAX = 55, 100  # del Sol al aire al Mi7
V_PARECIDO = 0.72  # cuánto se tiene que parecer algo a una V para ser el signo de arco arriba
MARCA_PIANO = "afina-piano"  # avisa a Afina de que el piano ya está marcado


def orden_natural(ruta):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", ruta.name)]


def archivos_de(carpeta, tipos):
    return sorted((f for f in carpeta.iterdir() if f.is_file() and f.suffix.lower() in tipos and not f.name.startswith(".")),
                  key=orden_natural)


def paginas_pdf(ruta, elegidas=None):
    """[(ruta, número de página)], contando desde 1."""
    import pypdfium2

    try:
        with pypdfium2.PdfDocument(ruta) as pdf:
            total = len(pdf)
    except pypdfium2.PdfiumError:
        sys.exit(f"No puedo abrir «{ruta.name}»: está dañado o tiene contraseña.")
    if elegidas and elegidas[1] > total:
        sys.exit(f"«{ruta.name}» solo tiene {total} páginas.")
    desde, hasta = elegidas or (1, total)
    return [(ruta, n) for n in range(desde, hasta + 1)]


def paginas_de(archivos):
    """Una foto es una página (ruta, None); un PDF, todas las suyas."""
    return [p for f in archivos for p in (paginas_pdf(f) if f.suffix.lower() == ".pdf" else [(f, None)])]


def abrir_pagina(ruta, numero):
    from PIL import Image, ImageOps

    if numero is None:
        with Image.open(ruta) as im:
            return ImageOps.exif_transpose(im).convert("RGB")
    import pypdfium2

    with pypdfium2.PdfDocument(ruta) as pdf:
        pagina = pdf[numero - 1]
        return pagina.render(scale=3300 / max(pagina.get_size())).to_pil().convert("RGB")


def rango_paginas(texto):
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", texto.replace(" ", ""))
    desde, hasta = (int(m[1]), int(m[2] or m[1])) if m else (0, 0)
    if not 1 <= desde <= hasta:
        raise argparse.ArgumentTypeError("escribe una página (4) o un tramo (4-6)")
    return desde, hasta


def buscar_piezas(carpeta):
    """Devuelve [(nombre, carpeta de salida, páginas)]."""
    piezas = [(pdf.stem, carpeta, paginas_de([pdf])) for pdf in archivos_de(carpeta, {".pdf"})]
    if sueltas := archivos_de(carpeta, FOTOS):
        piezas.append((carpeta.name, carpeta, paginas_de(sueltas)))
    for sub in sorted((d for d in carpeta.iterdir() if d.is_dir()), key=orden_natural):
        if archivos := archivos_de(sub, FOTOS | {".pdf"}):
            piezas.append((sub.name, carpeta, paginas_de(archivos)))
    vistos = set()
    for nombre, _, _ in piezas:
        if nombre.lower() in vistos:
            sys.exit(f"Hay dos piezas que se llaman «{nombre}». Cambia el nombre de una.")
        vistos.add(nombre.lower())
    return piezas


# ---------- Notas del piano ----------

@contextlib.contextmanager
def medir_cabezas(homr):
    """Guarda en la lista (x, y, tamaño) de cada cabeza de nota que homr ve en la foto.

    El tamaño es el área partida por el hueco entre líneas de su pentagrama al cuadrado, para
    que dé igual que una parte de la foto esté más cerca que otra.
    """
    cabezas, simbolos = [], []
    predecir, detectar = homr.predict_symbols, homr.detect_single_staffs

    def predecir_y_guardar(*args):
        simbolos.append(predecir(*args))
        return simbolos[-1]

    def detectar_y_medir(*args):
        hoja = detectar(*args)
        for c in simbolos[-1].noteheads:
            x, y = c.center
            pentagrama = min(hoja.staffs, key=lambda s: max(s.min_y - y, y - s.max_y, 0), default=None)
            if pentagrama:
                cabezas.append((*hoja.to_input_image((x, y)), c.size[0] * c.size[1] / pentagrama.average_unit_size**2))
        # Los trocitos sueltos (puntillos, manchas) no son cabezas.
        minimo = 0.5 * median(c[2] for c in cabezas) if cabezas else 0
        cabezas[:] = [c for c in cabezas if c[2] >= minimo]
        return hoja

    homr.predict_symbols, homr.detect_single_staffs = predecir_y_guardar, detectar_y_medir
    try:
        yield cabezas
    finally:
        homr.predict_symbols, homr.detect_single_staffs = predecir, detectar


def area_de(nota, cabezas):
    """Área de la cabeza más cercana al punto donde homr dice que está la nota."""
    for c in nota:
        if c.tag is ET.Comment and (m := re.search(r"imgpos: (\d+), (\d+)", c.text)):
            x, y = int(m[1]), int(m[2])
            return min(((cx - x) ** 2 + (cy - y) ** 2, area) for cx, cy, area in cabezas)[1] if cabezas else None
    return None


def notas_con_silencio(compas):
    """[(nota, si otra voz del mismo pentagrama calla mientras suena)], sin los adornos."""
    pos, ultimo, notas, silencios = 0, 0, [], []
    for el in compas:
        d = int(el.findtext("duration") or 0) if el.tag in ("note", "backup", "forward") else 0
        if el.tag == "backup":
            pos -= d
        elif el.tag == "forward":
            pos += d
        elif el.tag == "note" and el.find("grace") is None:
            inicio = ultimo if el.find("chord") is not None else pos
            sitio = (el.findtext("staff"), el.findtext("voice"))
            if el.find("rest") is not None:
                silencios.append((inicio, inicio + d, sitio))
            else:
                notas.append((el, inicio, inicio + d, sitio))
            if el.find("chord") is None:
                ultimo, pos = pos, pos + d
    resultado = []
    for nota, inicio, fin, (pentagrama, voz) in notas:
        calla = False
        for otra in {s[2] for s in silencios if s[2][0] == pentagrama and s[2][1] != voz}:
            hasta = inicio
            for a, b, sitio in sorted(silencios):
                if sitio == otra and a <= hasta < b:
                    hasta = b
            calla = calla or hasta >= fin
        resultado.append((nota, calla))
    return resultado


def marcar_piano(raiz, cabezas):
    """Marca con <cue/> las notas pequeñas del piano y devuelve en qué compases están.

    Una cabeza suelta no se mide con bastante precisión, así que se compara la mediana de
    cada grupo. Con el silencio del violín al lado basta con que sean algo más pequeñas; sin
    él, tiene que ser un compás entero de notas claramente pequeñas.
    """
    compases = set()
    for parte in raiz.iter("part"):
        notas = []  # [nota, compás, con silencio, área]
        for i, compas in enumerate(parte.findall("measure")):
            notas += [[n, i, calla, area_de(n, cabezas)] for n, calla in notas_con_silencio(compas)]
        normales = [n[3] for n in notas if n[3] and not n[2]]
        if not normales:
            continue
        normal = median(normales)

        def tamano(grupo):
            areas = [n[3] for n in grupo if n[3]]
            return median(areas) / normal if areas else None

        piano = []
        for calla, grupo in groupby(notas, key=lambda n: n[2]):
            grupo = list(grupo)
            if calla:
                if (t := tamano(grupo)) is None or t < 0.85:
                    piano += grupo
            else:
                for _, del_compas in groupby(grupo, key=lambda n: n[1]):
                    del_compas = list(del_compas)
                    if len(del_compas) >= 3 and (t := tamano(del_compas)) and t < 0.78:
                        piano += del_compas
        for nota, i, _, _ in piano:
            nota.insert(0, ET.Element("cue"))
            compases.add(i)
    return compases


# ---------- Dedos y posiciones ----------

LINEAS_AL_AIRE = (25, 29, 33, 37)  # Sol3, Re4, La4 y Mi5, contando notas desde el Do0
# Tono (en grados) en el que empieza cada color de rotulador.
COLORES = ((0, "rojo"), (12, "naranja"), (42, "amarillo"), (72, "verde"), (165, "azul"), (250, "morado"), (299, "rosa"), (345, "rojo"))


def leer_colores(texto):
    """«amarillo=3 azul=4», o un archivo json con {"amarillo": 3, "azul": 4}, en {color: posición}."""
    try:
        if texto.lower().endswith(".json"):
            pares = json.loads(Path(texto).expanduser().read_text(encoding="utf-8-sig")).items()
        else:
            pares = [p.split("=") for p in re.sub(r"\s*[=:]\s*", "=", texto).replace(",", " ").split()]
        colores = {c.strip().lower(): int(re.match(r"\s*(\d+)", str(p))[1]) for c, p in pares}
    except (OSError, ValueError, TypeError, AttributeError):
        raise argparse.ArgumentTypeError('escríbelo así: "amarillo=3 azul=4"') from None
    validos = {n for _, n in COLORES}
    if malos := [c for c in colores if c not in validos]:
        raise argparse.ArgumentTypeError(f"no conozco el color «{malos[0]}». Valen: {', '.join(sorted(validos))}")
    if any(not 1 <= p <= 7 for p in colores.values()):
        raise argparse.ArgumentTypeError("las posiciones van de 1 a 7")
    return colores


@contextlib.contextmanager
def medir_pentagramas(homr):
    """Guarda en la lista (izquierda, derecha, arriba, abajo) de cada pentagrama, en puntos de la foto."""
    lista, detectar = [], homr.detect_single_staffs

    def detectar_y_guardar(*args):
        hoja = detectar(*args)
        for s in hoja.staffs:
            (x1, y1), (x2, y2) = hoja.to_input_image((s.min_x, s.min_y)), hoja.to_input_image((s.max_x, s.max_y))
            lista.append(tuple(float(v) for v in (x1, x2, y1, y2)))
        return hoja

    homr.detect_single_staffs = detectar_y_guardar
    try:
        yield lista
    finally:
        homr.detect_single_staffs = detectar


def sitio_de(nota):
    for c in nota:
        if c.tag is ET.Comment and (m := re.search(r"imgpos: (\d+), (\d+)", c.text)):
            return int(m[1]), int(m[2])
    return None


def quitar_octavas_de_clave(raiz):
    """homr toma a veces por un 8 el número de compás que hay sobre la clave, y sube la línea entera una octava.

    El violín no usa claves con 8: se quita y las notas vuelven a su sitio.
    """
    for parte in raiz.iter("part"):
        octavas = {}
        for compas in parte.findall("measure"):
            for el in compas:
                if el.tag == "attributes":
                    for clave in el.findall("clef"):
                        cambio = clave.find("clef-octave-change")
                        octavas[clave.get("number", "1")] = 0 if cambio is None else int(cambio.text)
                        if cambio is not None:
                            clave.remove(cambio)
                elif el.tag == "note" and el.find("pitch") is not None:
                    octava = el.find("pitch/octave")
                    octava.text = str(int(octava.text) - octavas.get(el.findtext("staff", "1"), 0))


def linea_de(nota):
    return int(nota.findtext("pitch/octave")) * 7 + "CDEFGAB".index(nota.findtext("pitch/step"))


def notas_de(raiz, cabezas, pentagramas):
    """[(notas que suenan a la vez, de aguda a grave, x, y de la más aguda, compás)], sin las del piano.

    El punto que da homr puede irse a la nota de al lado, así que en cada pentagrama se casan en orden
    las notas leídas con las cabezas que se ven en la foto, por su sitio y por su altura.
    """
    grupos = []
    for compas in raiz.iter("measure"):
        tiempo, este = 0, []
        for nota in compas:
            dura = int(nota.findtext("duration") or 0) if nota.tag in ("note", "backup", "forward") and nota.find("chord") is None else 0
            empieza, tiempo = tiempo, tiempo + (-dura if nota.tag == "backup" else dura)
            if nota.tag != "note" or nota.find("pitch") is None or not (sitio := sitio_de(nota)):
                continue
            if nota.find("chord") is not None and este:
                este[-1][1].append((nota, sitio))
            else:
                este.append((empieza, [(nota, sitio)]))
        # Si hay varias voces vienen una detrás de otra: se ponen por orden de tiempo, que es como se ven.
        grupos += [(g, compas, cuando) for cuando, g in sorted(este, key=lambda g: g[0])]
    grupos = [[sorted((n for n, _ in g), key=linea_de, reverse=True), median(x for _, (x, _) in g), min(y for _, (_, y) in g), c, t] for g, c, t in grupos]
    espacio = espacio_de(pentagramas)
    for p in pentagramas:
        suyas = [g for g in grupos if pentagrama_de(g[1], g[2], pentagramas) == p]
        # Las cabezas que están una encima de otra son un acorde: cuenta la de arriba.
        vistas = []
        for x, y, _ in sorted(c for c in cabezas if pentagrama_de(c[0], c[1], pentagramas) == p):
            if vistas and x - vistas[-1][0] < 0.6 * espacio:
                vistas[-1][1] = min(vistas[-1][1], y)
            else:
                vistas.append([x, y])
        # Dos voces que suenan a la vez se ven como un acorde: cuenta la más aguda, y la otra va en el mismo sitio.
        a_la_vez = {}
        for g in suyas:
            clave = id(g) if g[0][0].find("grace") is not None else (id(g[3]), g[4])
            a_la_vez.setdefault(clave, []).append(g)
        juntas = [sorted(gs, key=lambda g: linea_de(g[0][0]), reverse=True) for gs in a_la_vez.values()]
        otras = {id(gs[0]): gs[1:] for gs in juntas}
        for g, (x, y) in casar([gs[0] for gs in juntas], vistas, espacio):
            g[1], g[2] = x, y
            for otra in otras[id(g)]:
                otra[1] = x
    # Las del piano hacían falta para casar: sus cabezas también se ven.
    return [g[:4] for g in grupos if g[0][0].find("cue") is None]


def casar(grupos, vistas, espacio):
    """[(nota, cabeza)] en el mismo orden, con el menor desajuste posible. Puede sobrar alguna de los dos lados."""
    if not grupos or not vistas:
        return []
    # Cuánto se aparta cada cabeza de la altura de la nota, quitando lo que se aparte el pentagrama entero.
    alturas = [-linea_de(g[0][0]) * espacio / 2 for g in grupos]
    cero = median(min(vistas, key=lambda v: abs(v[0] - g[1]))[1] - a for g, a in zip(grupos, alturas))
    SOBRA = 2.5
    n, m = len(grupos), len(vistas)
    coste = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(m + 1):
            if i and j:
                (x, y), g = vistas[j - 1], grupos[i - 1]
                par = min(abs(x - g[1]) / espacio * 0.4, 6) + min(abs(y - cero - alturas[i - 1]) / espacio * 1.5, 4)
                coste[i][j] = min(coste[i - 1][j - 1] + par, coste[i - 1][j] + SOBRA, coste[i][j - 1] + SOBRA)
            else:
                coste[i][j] = (i + j) * SOBRA
    pares, i, j = [], n, m
    while i and j:
        if coste[i][j] == coste[i - 1][j] + SOBRA:
            i -= 1
        elif coste[i][j] == coste[i][j - 1] + SOBRA:
            j -= 1
        else:
            i, j = i - 1, j - 1
            pares.append((grupos[i], vistas[j]))
    return pares


def espacio_de(pentagramas):
    """Puntos de la foto que hay entre dos líneas del pentagrama."""
    return median((abajo - arriba) / 4 for _, _, arriba, abajo in pentagramas)


def pentagrama_de(x, y, pentagramas):
    return min(pentagramas, key=lambda p: max(p[2] - y, y - p[3], 0) + max(p[0] - x, x - p[1], 0) * 3)


def sin_lineas(tinta, espacio):
    """Quita las líneas del pentagrama, para separar los números que las tocan."""
    import cv2
    import numpy as np

    lineas = cv2.morphologyEx(tinta, cv2.MORPH_OPEN, np.ones((1, round(3 * espacio)), np.uint8))
    lineas = cv2.dilate(lineas, np.ones((3, 1), np.uint8)) & tinta
    # Donde el trazo sigue hacia arriba o hacia abajo hay algo más que la línea: se deja.
    gordo = cv2.morphologyEx(tinta, cv2.MORPH_OPEN, np.ones((max(3, round(0.32 * espacio)), 1), np.uint8))
    return tinta & ~(lineas & ~gordo)


_lector = None


def leer_letras(trozos):
    """[(texto, seguridad)] de cada trocito de imagen, con el mismo lector de textos que trae homr."""
    global _lector
    from rapidocr import RapidOCR
    from rapidocr.ch_ppocr_rec import TextRecInput

    if _lector is None:
        _lector = RapidOCR(params={"Global.log_level": "critical"})._load_rec_model()
    salida = _lector(TextRecInput(img=trozos))
    return list(zip(salida.txts or [""] * len(trozos), salida.scores))


def buscar_numeros(imagen, pentagramas):
    """[(x, y, dedo, suelto, grande)] de los números del 0 al 4 de la foto. Suelto es que no tiene nada justo debajo."""
    import cv2
    import numpy as np

    espacio = espacio_de(pentagramas)
    gris = cv2.cvtColor(np.asarray(imagen), cv2.COLOR_RGB2GRAY)
    gris = np.clip(gris / np.maximum(color_del_papel(gris), 40) * 255, 0, 255).astype(np.uint8)
    tinta = np.where(gris < 140, 255, 0).astype(np.uint8)
    limpia = sin_lineas(tinta, espacio)
    n, etiquetas, cajas, _ = cv2.connectedComponentsWithStats(limpia, connectivity=8)
    # A un 2 mal impreso se le separa la base: se vuelve a juntar con lo de encima.
    for i in range(1, n):
        x, y, ancho, alto, area = (int(v) for v in cajas[i])
        if not (0.65 * espacio < alto < 1.15 * espacio and 0.4 * espacio < ancho < espacio):
            continue
        for j in set(np.unique(etiquetas[y + alto:y + alto + round(0.25 * espacio), x:x + ancho])) - {0, i}:
            x2, y2, ancho2, alto2, area2 = (int(v) for v in cajas[j])
            if 0.3 * espacio < ancho2 < 1.1 * espacio and alto2 < 0.45 * espacio and y2 >= y + alto - 2:
                etiquetas[etiquetas == j] = i
                cajas[j] = 0
                izquierda, derecha = min(x, x2), max(x + ancho, x2 + ancho2)
                cajas[i] = izquierda, y, derecha - izquierda, y2 + alto2 - y, area + area2
                break
    letras = []
    for i in range(1, n):
        x, y, ancho, alto, area = (int(v) for v in cajas[i])
        if 0.7 * espacio < alto < 1.7 * espacio and 0.22 * espacio < ancho < 1.4 * espacio and area > 0.12 * ancho * alto:
            letras.append((i, x, y, ancho, alto))

    def junto(a, b):
        """Si b va justo a la derecha de a, en el mismo renglón: son letras de una palabra."""
        (_, xa, ya, wa, ha), (_, xb, yb, _, hb) = a, b
        hueco = xb - (xa + wa)
        return -0.2 * espacio < hueco < 0.45 * espacio and xb > xa and min(ya + ha, yb + hb) - max(ya, yb) > 0.5 * min(ha, hb)

    buenas, sueltas = [], set()
    for a in letras:
        cerca = [b for b in letras if b is not a and abs(b[1] - a[1]) < 4 * espacio and abs(b[2] - a[2]) < 2 * espacio]
        antes = [b for b in cerca if junto(b, a)]
        # Delante puede haber una alteración («♯3»), pero no dos letras.
        if any(junto(a, b) for b in cerca) or any(junto(c, b) for b in antes for c in letras if c is not b):
            continue
        # Un número de dedo está pegado a algo: la nota, la barra, un acento… Uno con un hueco debajo es del
        # título, o la digitación de abajo del pentagrama anterior.
        _, x, y, ancho, alto = a
        centro, base = x + ancho // 2, y + alto + round(0.15 * espacio)
        debajo = tinta[base:base + round(1.6 * espacio), max(0, centro - round(0.45 * espacio)):centro + round(0.45 * espacio)]
        if np.count_nonzero(debajo) < 0.05 * espacio**2:
            sueltas.add(a[0])
        buenas.append(a)
    if not buenas:
        return []
    trozos = []
    for i, x, y, ancho, alto in buenas:
        suyo = cv2.dilate((etiquetas[y:y + alto, x:x + ancho] == i).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        t = np.where(suyo, gris[y:y + alto, x:x + ancho], 255).astype(np.uint8)
        t = cv2.copyMakeBorder(t, *[alto // 2] * 4, cv2.BORDER_CONSTANT, value=255)
        trozos.append(cv2.cvtColor(t, cv2.COLOR_GRAY2BGR))
    numeros = []
    for (i, x, y, ancho, alto), (texto, seguro) in zip(buenas, leer_letras(trozos)):
        # El 4 de imprenta antigua le cuesta más al lector, pero casi nunca es otra cosa.
        if texto not in ("0", "1", "2", "3", "4") or seguro < (0.4 if texto == "4" else 0.7):
            continue
        # Un trozo de ligadura o un silencio se parecen a un 1, pero no tienen el palo recto.
        if texto == "1" and (etiquetas[y:y + alto, x:x + ancho] == i).mean(axis=0).max() < 0.75:
            continue
        numeros.append((x + ancho / 2, y + alto / 2, int(texto), i in sueltas, alto))
    # El 3 de los tresillos suele ser más alto que los números de dedo.
    normal = median([n[4] for n in numeros if n[2] != 3] or [n[4] for n in numeros] or [1])
    return [(x, y, dedo, suelto, alto > 1.15 * normal) for x, y, dedo, suelto, alto in numeros]


def buscar_cuerdas(imagen, pentagramas):
    """[(pentagrama, x inicial, x final, cuerda)] de lo que va en una sola cuerda: «sul G» y su raya discontinua.

    Si la raya llega al final del pentagrama, vale también para la del siguiente.
    """
    import cv2
    import numpy as np

    espacio = espacio_de(pentagramas)
    foto = np.asarray(imagen)
    gris = cv2.cvtColor(foto, cv2.COLOR_RGB2GRAY)
    tinta = np.where(gris < 0.55 * np.maximum(color_del_papel(gris), 40), 255, 0).astype(np.uint8)
    _, _, cajas, _ = cv2.connectedComponentsWithStats(tinta, connectivity=8)
    guiones = [(x, y, a, h) for x, y, a, h, area in cajas[1:].tolist() if 0.7 * espacio < a < 4 * espacio and h < 0.45 * espacio and area > 0.5 * a * h]
    tramos, sigue = [], None
    for p in sorted(pentagramas, key=lambda p: (p[2], p[0])):
        izquierda, derecha, arriba, _ = p
        techo = max((b for _, _, _, b in pentagramas if b < arriba), default=0)
        techo = max(arriba - 8 * espacio, techo + 0.4 * (arriba - techo))
        mejor = []
        for _, y0, _, _ in (zona := [g for g in guiones if techo < g[1] < arriba - 0.5 * espacio and izquierda - espacio < g[0] < derecha + espacio]):
            fila = sorted(g for g in zona if abs(g[1] - y0) < 0.35 * espacio)
            # Los guiones van seguidos, con huecos parecidos.
            raya = fila[:1]
            for g in fila[1:]:
                if g[0] - (raya[-1][0] + raya[-1][2]) < 3.5 * espacio:
                    raya.append(g)
                elif len(raya) >= 3:
                    break
                else:
                    raya = [g]
            if len(raya) >= 3 and len(raya) > len(mejor):
                mejor = raya
        if not mejor:
            sigue = None
            continue
        x, y, _, alto = mejor[0]
        x1, x2 = max(0, round(x - 6 * espacio)), max(1, round(x - 0.2 * espacio))
        letrero = foto[max(0, round(y - 1.2 * espacio)):round(y + alto + 1.2 * espacio), x1:x2]
        texto = leer_letras([cv2.cvtColor(letrero, cv2.COLOR_RGB2BGR)])[0][0] if min(letrero.shape[:2]) > 8 else ""
        if marca := re.search(r"s[uo][l1I]\s*([GDAE])", texto):
            sigue = 4 - "GDAE".index(marca[1])
        elif x > izquierda + 9 * espacio or re.search(r"8|va", texto):
            sigue = None
        final = mejor[-1][0] + mejor[-1][2]
        if sigue:
            tramos.append((p, x1 if marca else izquierda, final + espacio, sigue))
        if final < derecha - 4 * espacio:
            sigue = None
    return tramos


def notas_bajo(x, y, grupos, pentagramas):
    """[(distancia de lado, número de la nota)] de las notas a las que puede referirse un signo que está encima, en (x, y)."""
    espacio, cerca = espacio_de(pentagramas), []
    # Si está mucho más cerca del pentagrama de arriba que de la nota, es la digitación de abajo de aquel.
    encima = max((abajo for p1, p2, _, abajo in pentagramas if p1 <= x <= p2 and abajo < y + 0.5 * espacio), default=float("-inf"))
    for i, (notas, nx, ny, _) in enumerate(grupos):
        izquierda, derecha, arriba, abajo = pentagrama_de(nx, ny, pentagramas)
        if notas[0].find("grace") is not None:
            # Las notitas son tan pequeñas que su punto suele caer en el palo: la altura sale de la nota (Mi4, abajo).
            ny = abajo - (linea_de(notas[0]) - 30) * (abajo - arriba) / 8
            # Pegado a una notita solo está su palo tachado, que parece un 1.
            if ny - y < 2.2 * espacio:
                continue
        # Encima de la nota y del pentagrama (o casi), sin otro pentagrama en medio.
        if abs(nx - x) < 0.9 * espacio and 0.8 * espacio < ny - y < 10 * espacio and y < arriba + 0.6 * espacio \
                and y - encima > 0.6 * (min(ny, arriba) - y) \
                and not any(a <= ny and b > y and (a, b) != (arriba, abajo) and p1 <= x <= p2 for p1, p2, a, b in pentagramas):
            cerca.append((abs(nx - x), i))
    return cerca


def poner_dedos(grupos, imagen, pentagramas, tresillos=()):
    """Escribe en cada nota el número de dedo que tiene encima. Devuelve cuántos ha puesto.

    Los que van por debajo se dejan, porque suelen ser otra digitación, para elegir. Menos en un «sul G», donde la
    raya ocupa el sitio de arriba: ahí valen si la nota no tiene otro encima.
    """
    if not pentagramas:
        return 0
    espacio, suyos, debajo, cuerdas, grandes = espacio_de(pentagramas), {}, {}, {}, set()
    tramos = buscar_cuerdas(imagen, pentagramas)
    for i, (_, nx, ny, _) in enumerate(grupos):
        suyo = pentagrama_de(nx, ny, pentagramas)
        cuerdas[i] = next((cuerda for p, x1, x2, cuerda in tramos if p == suyo and x1 <= nx <= x2), None)
    for x, y, dedo, suelto, grande in buscar_numeros(imagen, pentagramas):
        cerca = [(abs(nx - x), -ny, i) for i, (_, nx, ny, _) in enumerate(grupos) if cuerdas[i] and abs(nx - x) < 0.9 * espacio
                 and 0.8 * espacio < y - ny < 6 * espacio and y > pentagrama_de(nx, ny, pentagramas)[3]]
        if cerca:
            debajo.setdefault(min(cerca)[2], []).append((-y, dedo))
            continue
        if suelto:
            continue
        cerca = notas_bajo(x, y, grupos, pentagramas)
        if cerca:
            lejos, i = min(cerca)
            # En un grupito de adorno, el número es de la primera.
            if grupos[i][0][0].find("grace") is not None:
                i = min(j for d, j in cerca if d < lejos + 0.5 * espacio and grupos[j][0][0].find("grace") is not None)
            suyos.setdefault(i, []).append((y, dedo))
            if grande:
                grandes.add((i, y))
    for i, dedos in debajo.items():
        suyos.setdefault(i, dedos)
    puestos, sin_su_3 = 0, {n for compas in tresillos for n in compas}
    for i, dedos in suyos.items():
        notas, compas = grupos[i][0], grupos[i][3]
        es_grande = (i, max(dedos)[0]) in grandes
        dedos = [d for _, d in sorted(dedos)]
        # El 3 de un tresillo va sobre la nota del medio. Si homr no lo ha visto, solo lo es si es más grande que los de dedo.
        if dedos[-1] == 3 and (es_grande or notas[0] not in sin_su_3) and es_centro_de_tresillo(notas[0], compas):
            continue
        # Un 0 en una nota que no es cuerda al aire es un armónico: el dedo es el otro número.
        if len(notas) == 1 and len(dedos) > 1 and dedos[-1] == 0 and linea_de(notas[0]) not in LINEAS_AL_AIRE:
            dedos.pop()
        # En un acorde, de arriba abajo; en una nota sola, el más cercano.
        pares = zip(notas, dedos) if len(notas) > 1 and len(dedos) == len(notas) else [(notas[0], dedos[-1])] if len(notas) == 1 else []
        for nota, dedo in pares:
            tecnica = hijo(hijo(nota, "notations", antes=("lyric",)), "technical")
            ET.SubElement(tecnica, "fingering").text = str(dedo)
            if cuerdas[i]:
                ET.SubElement(tecnica, "string").text = str(cuerdas[i])
            puestos += 1
    return puestos


def buscar_arcos(imagen, pentagramas):
    """[(x, y, "up-bow" o "down-bow")] de los signos de arco de la foto: la V y la puerta."""
    import cv2
    import numpy as np

    espacio = espacio_de(pentagramas)
    gris = cv2.cvtColor(np.asarray(imagen), cv2.COLOR_RGB2GRAY)
    tinta = gris < 0.62 * np.maximum(color_del_papel(gris), 40)
    limpia = sin_lineas(np.where(tinta, 255, 0).astype(np.uint8), espacio) > 0
    alto_foto, ancho_foto = tinta.shape
    e = lambda n: max(1, round(n * espacio))  # noqa: E731

    def hay(y1, y2, x1, x2):
        """Qué parte de ese recuadro tiene tinta."""
        trozo = limpia[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
        return trozo.mean() if trozo.size else 0

    signos = []
    # La puerta: una barra gorda y corta con dos patas finas. Una barra de notitas también lo parece, pero
    # sus palos son más largos.
    barras = cv2.morphologyEx(limpia.astype(np.uint8), cv2.MORPH_OPEN, np.ones((e(0.22), e(0.8)), np.uint8))
    _, _, cajas, _ = cv2.connectedComponentsWithStats(barras, connectivity=8)
    for x, y, ancho, alto, _ in cajas[1:].tolist():
        if not (0.85 * espacio < ancho < 2.1 * espacio and 0.2 * espacio < alto < 0.85 * espacio):
            continue
        patas = []
        for borde in (range(x - e(0.1), x + e(0.35)), range(x + ancho - e(0.35), x + ancho + e(0.1))):
            columnas = [c for c in borde if 0 <= c < ancho_foto]
            # Hasta dónde baja la pata, en línea recta.
            largo = 0
            for c in columnas:
                fila = y + alto - 1
                while fila + 1 < alto_foto and limpia[fila + 1, max(0, c - 1):c + 2].any():
                    fila += 1
                largo = max(largo, fila + 1 - y)
            patas.append(largo / espacio)
        # Una de las dos puede parecer más larga, si toca lo que tiene debajo.
        # Una cabeza de nota también parece una barra gorda, pero sin patas; y entre las patas solo cabe un número.
        dentro = hay(y + alto + 2, y + alto + e(0.35), x + e(0.3), x + ancho - e(0.3))
        if not 0.85 < min(patas) < 1.75 or min(patas) - alto / espacio < 0.45 or dentro > 0.5:
            continue
        fondo = y + round(min(patas) * espacio)
        # A los lados de la barra, nada: si no, es un trozo de otra cosa. Más abajo puede empezar una ligadura.
        if hay(y, y + alto, x - e(0.4), x - e(0.12)) > 0.12 or hay(y, y + alto, x + ancho + e(0.12), x + ancho + e(0.4)) > 0.12:
            continue
        signos.append((x + ancho / 2, (y + fondo) / 2, "down-bow"))

    # La V: se compara con una dibujada, de varios tamaños, para verla aunque la toque una ligadura.
    borrosa = cv2.GaussianBlur(limpia.astype(np.float32), (0, 0), espacio * 0.05)
    mejores, medidas = np.full(tinta.shape, -1, np.float32), np.zeros((*tinta.shape, 2), np.int16)
    for alto in (1.15, 1.35, 1.55):
        for ancho in (0.65, 0.8, 0.95):
            w, h, m = e(ancho), e(alto), e(0.25)
            v = np.zeros((h + 2 * m, w + 2 * m), np.uint8)
            for lado in (m, m + w):
                cv2.line(v, (lado, m), (m + w // 2, m + h), 1, max(2, e(0.13)))
            v = cv2.GaussianBlur(v.astype(np.float32), (0, 0), espacio * 0.05)
            parecido = cv2.matchTemplate(borrosa, v, cv2.TM_CCOEFF_NORMED)
            sitio = mejores[v.shape[0] // 2:, v.shape[1] // 2:][:parecido.shape[0], :parecido.shape[1]]
            # En una zona casi vacía o casi llena, el parecido no significa nada.
            llena = cv2.boxFilter(limpia.astype(np.float32), -1, (v.shape[1], v.shape[0]))[v.shape[0] // 2:, v.shape[1] // 2:][:parecido.shape[0], :parecido.shape[1]]
            parecido[(llena < 0.08) | (llena > 0.45) | ~np.isfinite(parecido)] = -1
            gana = parecido[:sitio.shape[0], :sitio.shape[1]] > sitio
            sitio[gana] = parecido[:sitio.shape[0], :sitio.shape[1]][gana]
            medidas[v.shape[0] // 2:, v.shape[1] // 2:][:sitio.shape[0], :sitio.shape[1]][gana] = w, h
    _, manchas, cajas, _ = cv2.connectedComponentsWithStats((mejores > V_PARECIDO).astype(np.uint8), connectivity=8)
    for i, (x, y, ancho, alto, _) in enumerate(cajas[1:].tolist(), 1):
        zona = np.where(manchas[y:y + alto, x:x + ancho] == i, mejores[y:y + alto, x:x + ancho], -1)
        fila, columna = np.unravel_index(zona.argmax(), zona.shape)
        cx, cy = x + int(columna), y + int(fila)
        w, h = (int(n) for n in medidas[cy, cx])
        if not es_v(limpia, cx - w / 2, cy - h / 2, w, h):  # un 3, un silencio de corchea…
            continue
        # Una letra tiene otras al lado. Una ligadura que pasa cerca mancha menos.
        a, b, izquierda, derecha = round(cy - 0.5 * espacio), round(cy + 0.75 * espacio), round(cx - 0.75 * espacio), round(cx + 0.75 * espacio)
        if hay(a, b, izquierda - e(0.4), izquierda) > 0.28 or hay(a, b, derecha, derecha + e(0.4)) > 0.28:
            continue
        signos.append((cx, cy, "up-bow"))
    return signos


def es_v(tinta, x, y, ancho, alto):
    """Si en ese recuadro hay dos trazos que se juntan abajo, y nada más."""
    def hay(a, b, margen=1):
        fila, columna = round(y + a * alto), round(x + b * ancho)
        return tinta[max(0, fila - margen):fila + margen + 1, max(0, columna - margen):columna + margen + 1].any()

    pasos = [k / 10 for k in range(1, 10)]
    izquierda, derecha = (sum(hay(k, b) for k, b in lado) for lado in ([(k, k / 2) for k in pasos], [(k, 1 - k / 2) for k in pasos]))
    dentro = sum(hay(a, b, 0) for a in (0, 0.1, 0.2, 0.3) for b in (0.4, 0.5, 0.6))
    fuera = [sum(hay(a, b, 0) for a in (0.6, 0.7, 0.8, 0.9)) for b in (0, 1)]  # a un lado puede pasar una ligadura
    return min(izquierda, derecha) >= 8 and dentro <= 2 and min(fuera) <= 1 and sum(fuera) <= 4


def poner_arcos(grupos, imagen, pentagramas):
    """Escribe en cada nota el signo de arco que tiene encima. Devuelve cuántos ha puesto."""
    if not pentagramas:
        return 0
    suyos = {}
    for x, y, arco in buscar_arcos(imagen, pentagramas):
        if cerca := notas_bajo(x, y, grupos, pentagramas):
            suyos.setdefault(min(cerca)[1], []).append((y, arco))
    for i, arcos in suyos.items():
        tecnica = hijo(hijo(grupos[i][0][0], "notations", antes=("lyric",)), "technical")
        tecnica.insert(0, ET.Element(max(arcos)[1]))
    return len(suyos)


def poner_tresillos(raiz):
    """Muchos libros solo escriben el «3» en los primeros tresillos. En los compases a los que les sobra tiempo,
    cada grupo de tres corcheas unidas por su barra pasa a ser un tresillo. Devuelve las notas cambiadas, compás por compás.
    """
    divisiones, esperado, cambiadas = 1, None, []
    for parte in raiz.iter("part"):
        # En un tresillo, la negra tiene que poder partirse en tres.
        if any(int(d.text) % 3 for d in parte.iter("divisions")):
            for el in [*parte.iter("divisions"), *parte.iter("duration")]:
                el.text = str(int(el.text) * 3)
        for compas in parte.findall("measure"):
            for at in compas.findall("attributes"):
                divisiones = int(at.findtext("divisions") or divisiones)
                if (t := at.find("time")) is not None and t.find("beats") is not None:
                    esperado = Fraction(int(t.findtext("beats")) * 4, int(t.findtext("beat-type"))) if t.findtext("beat-type") in ("2", "4") else None
            if esperado is None or compas.find("backup") is not None:
                continue
            grupos, este, suelta = [], [], None
            for nota in compas.findall("note"):
                if nota.find("grace") is not None:
                    continue
                barra = nota.findtext("beam[@number='1']")
                if barra == "begin":
                    este = [suelta] if suelta is not None else []
                # A veces homr deja sin barra la primera del grupo.
                if nota.find("chord") is None:
                    suelta = nota if not barra and nota.findtext("type") == "eighth" and nota.find("rest") is None else None
                if nota.find("chord") is not None or barra:
                    este.append(nota)
                if barra == "end":
                    solas = [n for n in este if n.find("chord") is None]
                    if len(solas) == 3 and all(n.findtext("type") == "eighth" and n.find("dot") is None and n.find("time-modification") is None for n in solas):
                        grupos.append(este)
                    este = []
            # Cada tresillo quita media negra. Solo se cambian si el compás cuadra mejor así.
            sobra = duracion(compas, divisiones) - esperado
            if not grupos or abs(sobra - Fraction(len(grupos), 2)) >= sobra:
                continue
            cambiadas.append([n for grupo in grupos for n in grupo])
            for grupo in grupos:
                for nota in grupo:
                    nota.find("duration").text = str(divisiones // 3)
                    cambio = ET.Element("time-modification")
                    ET.SubElement(cambio, "actual-notes").text = "3"
                    ET.SubElement(cambio, "normal-notes").text = "2"
                    nota.insert(list(nota).index(nota.find("type")) + 1, cambio)
    return cambiadas


def es_centro_de_tresillo(nota, compas):
    if nota.findtext("time-modification/actual-notes") != "3":
        return False
    seguidas = []
    for otra in compas.findall("note"):
        if otra.find("chord") is not None or otra.find("grace") is not None:
            continue
        if otra.findtext("time-modification/actual-notes") != "3":
            seguidas = []
            continue
        seguidas.append(otra)
        if otra is nota:
            return len(seguidas) % 3 == 2
    return False


def hijo(el, nombre, antes=()):
    """El hijo con ese nombre; si no está, lo crea."""
    if (h := el.find(nombre)) is None:
        h = ET.Element(nombre)
        sitio = next((k for k, x in enumerate(el) if x.tag in antes), len(el))
        el.insert(sitio, h)
    return h


def color_del_papel(foto):
    """El color del papel en cada zona, para que no cuenten las sombras ni el papel amarillento."""
    import cv2

    alto, ancho = foto.shape[:2]
    peque = cv2.resize(foto, (max(1, ancho // 24), max(1, alto // 24)), interpolation=cv2.INTER_AREA)
    # Primero lo más claro de cada zona (sin la tinta) y luego lo más corriente alrededor (sin el rotulador).
    peque = cv2.dilate(peque, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
    lado = min(51, (min(peque.shape[:2]) - 1) | 1)
    return cv2.resize(cv2.medianBlur(peque, lado) if lado > 1 else peque, (ancho, alto), interpolation=cv2.INTER_LINEAR).astype("float32")


def separar_colores(imagen):
    """Devuelve la foto sin rotulador (para homr) y dónde hay color: tono en grados, o -1."""
    import cv2
    import numpy as np
    from PIL import Image

    rgb = np.asarray(imagen).astype(np.float32)
    limpio = np.clip(rgb / np.maximum(color_del_papel(np.asarray(imagen)), 60), 0, 1)
    # El color de cada punto es la media de lo claro que tiene cerca: así no cuenta la tinta, y un rotulador
    # muy suave (un rosa casi blanco) se distingue del ruido del papel.
    ancho = max(1.5, limpio.shape[1] / 400)
    claro = (limpio.max(axis=2) > 0.9).astype(np.float32)
    suave = cv2.GaussianBlur(limpio * claro[..., None], (0, 0), ancho)
    peso = cv2.GaussianBlur(claro, (0, 0), ancho)
    hsv = cv2.cvtColor(suave / np.maximum(peso, 1e-3)[..., None], cv2.COLOR_RGB2HSV)
    papel = float(np.median(hsv[..., 1]))
    tono = np.where((hsv[..., 1] > max(0.035, 3 * papel)) & (peso > 0.4), hsv[..., 0], -1)
    pintado = cv2.dilate((tono >= 0).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    # Donde hay rotulador, el canal más claro: la tinta negra sigue negra y el color desaparece.
    claro = np.where(pintado[..., None], np.clip(limpio.max(axis=2, keepdims=True) * 255, 0, 255), rgb)
    return Image.fromarray(claro.astype(np.uint8)), tono


def color_de(tonos, minimo, colores):
    """El color que más hay en ese trozo, si es uno de los elegidos y va de lado a lado (con al menos «minimo» de alto).

    Lo que solo asoma por un lado es el rotulador de la nota vecina.
    """
    import numpy as np

    if not tonos.size or ((tonos >= 0).sum(axis=0) >= minimo).mean() < 0.65:
        return None
    nombres = np.searchsorted([d for d, _ in COLORES], tonos[tonos >= 0], side="right") - 1
    cuenta = {}
    for k, n in zip(*np.unique(nombres, return_counts=True)):
        nombre = COLORES[k][1]
        cuenta[nombre] = cuenta.get(nombre, 0) + int(n)
    cuenta = {c: n for c, n in cuenta.items() if c in colores and n >= minimo * tonos.shape[1] / 2}
    return max(cuenta, key=cuenta.get) if cuenta else None


def poner_posiciones(grupos, tono, pentagramas, colores, posicion):
    """Escribe «3ª pos.» donde cambia el color de las notas y «1ª pos.» donde deja de haberlo.

    Vale la nota pintada o una raya por encima. posicion es la que venía de la página anterior.
    Devuelve (posición con la que acaba, cuántas notas tienen color).
    """
    if not pentagramas:
        return posicion, 0
    espacio = espacio_de(pentagramas)
    pintadas, lejos = [], set()
    for _, x, y, _ in grupos:
        izquierda, derecha, arriba, _ = pentagrama_de(x, y, pentagramas)
        encima = [abajo for p1, p2, _, abajo in pentagramas if abajo < arriba and p1 <= x <= p2]
        techo = arriba - min(8 * espacio, 0.6 * (arriba - max(encima)) if encima else 8 * espacio)
        x1, x2 = max(0, round(x - 0.6 * espacio)), round(x + 0.6 * espacio)
        cabeza = tono[max(0, round(y - espacio)):round(y + espacio), x1:x2]
        color = color_de(cabeza, 0.4 * espacio, colores)
        if not color:
            columna = tono[max(0, round(min(techo, y - espacio))):round(y), x1:x2]
            color = color_de(columna, 0.25 * espacio, colores)
            lejos.add(len(pintadas))
        pintadas.append(color)
    # Una nota suelta sin color entre dos del mismo es un descuido.
    for i in range(1, len(pintadas) - 1):
        if not pintadas[i] and pintadas[i - 1] and pintadas[i - 1] == pintadas[i + 1]:
            pintadas[i] = pintadas[i - 1]
        # Y una sola con color por encima, sin tocar la nota, es una mancha del rotulador.
        elif i in lejos and not pintadas[i - 1] and not pintadas[i + 1]:
            pintadas[i] = None
    for (notas, _, _, compas), color in zip(grupos, pintadas):
        ahora = colores[color] if color else 1
        if ahora != posicion:
            primera = min((list(compas).index(n), n) for n in notas)[0]
            texto = ET.Element("direction", placement="above")
            ET.SubElement(ET.SubElement(texto, "direction-type"), "words").text = f"{ahora}ª pos."
            if pentagrama := notas[0].findtext("staff"):
                ET.SubElement(texto, "staff").text = pentagrama
            compas.insert(primera, texto)
            posicion = ahora
        if color:  # si un número de dedo no puede ser de esa posición, manda el color
            for nota in notas:
                tecnica = nota.find("notations/technical")
                dedo = tecnica.find("fingering") if tecnica is not None else None
                if dedo is not None and int(dedo.text) and not any(linea_de(nota) - aire == int(dedo.text) + ahora - 1 for aire in LINEAS_AL_AIRE):
                    tecnica.remove(dedo)
    return posicion, sum(map(bool, pintadas))


# ---------- Revisión de lo leído ----------

def duracion(compas, divisiones):
    """Duración del compás en negras, contando varias voces a la vez."""
    pos = fin = 0
    for el in compas:
        d = int(el.findtext("duration") or 0)
        if el.tag == "backup":
            pos -= d
        elif el.tag == "forward" or (el.tag == "note" and el.find("chord") is None and el.find("grace") is None):
            pos += d
        fin = max(fin, pos)
    return Fraction(fin, divisiones)


def fuera_de_rango(compas):
    for p in compas.iter("pitch"):
        midi = (int(p.findtext("octave")) + 1) * 12 + SEMITONOS[p.findtext("step")] + int(float(p.findtext("alter") or 0))
        if not NOTA_MIN <= midi <= NOTA_MAX:
            return True
    return False


def compases_dudosos(raiz):
    """{posición del compás: motivo}. No detecta una nota mal leída si el compás cuadra."""
    dudosos = {}
    for parte in raiz.iter("part"):
        divisiones, esperado, cuentas = 1, None, []
        for compas in parte.findall("measure"):
            for at in compas.findall("attributes"):
                divisiones = int(at.findtext("divisions") or divisiones)
                if (t := at.find("time")) is not None and t.find("beats") is not None:
                    esperado = Fraction(int(t.findtext("beats")) * 4, int(t.findtext("beat-type")))
            cuentas.append((duracion(compas, divisiones), esperado))
            if fuera_de_rango(compas):
                dudosos[len(cuentas) - 1] = "hay una nota que no existe en el violín"
        ultimo = len(cuentas) - 1
        for i, (tiene, debe) in enumerate(cuentas):
            if debe is None or tiene == debe:
                continue
            if tiene < debe:
                # Anacrusa, compás final o compás partido por una repetición: es normal que falte.
                if i in (0, ultimo):
                    continue
                vecinos = [cuentas[j] for j in (i - 1, i + 1) if 0 < j < ultimo]
                if any(d == debe and t + tiene == debe for t, d in vecinos):
                    continue
            dudosos.setdefault(i, f"{'faltan' if tiene < debe else 'sobran'} tiempos "
                                  f"(suma {float(tiene):g} negras y deberían ser {float(debe):g})")
    return dudosos


def numeros_de_libro(raices):
    """Los números de los compases, seguidos de una página a otra y como en los libros: la anacrusa no cuenta (0) y
    un compás partido por una repetición cuenta una sola vez (20 y 20b). Devuelve la lista de cada raíz."""
    listas, esperado, cuenta, antes, partido = [], None, 0, None, False
    for raiz in raices:
        divisiones, lista = 1, []
        for compas in next(raiz.iter("part")).findall("measure"):
            for at in compas.findall("attributes"):
                divisiones = int(at.findtext("divisions") or divisiones)
                if (t := at.find("time")) is not None and t.find("beats") is not None:
                    esperado = Fraction(int(t.findtext("beats")) * 4, int(t.findtext("beat-type")))
            tiene = duracion(compas, divisiones)
            corto = esperado is not None and tiene < esperado
            casilla = compas.find("barline/ending[@type='start']") is not None
            partido = corto and (antes is None or (not partido and not casilla and antes < esperado and antes + tiene == esperado))
            if not partido:
                cuenta += 1
            lista.append(("0" if antes is None else f"{cuenta}b") if partido else str(cuenta))
            antes = tiene
        listas.append(lista)
        for parte in raiz.iter("part"):
            for compas, n in zip(parte.findall("measure"), lista):
                compas.set("number", n)
                if n == "0" or n.endswith("b"):
                    compas.set("implicit", "yes")
    return listas


def quitar_ligaduras_sueltas(raiz):
    """Una ligadura sin su final se dibuja hasta el final de la pieza. Se quitan las que no tienen pareja."""
    for parte in raiz.iter("part"):
        abiertas, sueltas = {}, []
        for nota in parte.iter("note"):
            ligaduras = [(marca, el) for marca in nota.findall("notations") for el in marca.findall("slur")]
            for marca, el in sorted(ligaduras, key=lambda x: x[1].get("type") == "start"):
                clave = el.get("number", "1")
                if el.get("type") == "start":
                    if clave in abiertas:
                        sueltas.append(abiertas[clave])
                    abiertas[clave] = marca, el
                elif el.get("type") == "stop" and not abiertas.pop(clave, None):
                    sueltas.append((marca, el))
        for marca, el in [*sueltas, *abiertas.values()]:
            marca.remove(el)
        for nota in parte.iter("note"):
            for marca in nota.findall("notations"):
                if not len(marca):
                    nota.remove(marca)


def tramos(numeros):
    """[1, 2, 3, 7] -> «1-3, 7»"""
    grupos = []
    for n in sorted(numeros):
        if grupos and grupos[-1][1] == n - 1:
            grupos[-1][1] = n
        else:
            grupos.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in grupos)


def dibujar(raiz, dudosos):
    import verovio

    raiz = copy.deepcopy(raiz)
    for nota in raiz.iter("note"):
        if nota.find("cue") is not None:
            nota.set("color", "#0067c5")

    verovio.enableLog(verovio.LOG_OFF)
    tk = verovio.toolkit()
    tk.setOptions({"pageWidth": 2100, "adjustPageHeight": True, "pageHeight": 60000, "scale": 40, "header": "none",
                   "footer": "none", "breaks": "line", "svgViewBox": True})
    if not tk.loadData(ET.tostring(raiz, encoding="unicode")):
        return "<p>No se ha podido dibujar esta página. Ábrela en MuseScore.</p>"
    svg = "".join(tk.renderToSVG(i) for i in range(1, tk.getPageCount() + 1))
    n = iter(range(10**6))
    return re.sub(r'class="measure"', lambda _: 'class="measure dudoso"' if next(n) in dudosos else 'class="measure"', svg)


def miniatura(foto):
    from PIL import Image

    with Image.open(foto) as im:
        im.thumbnail((1500, 1500))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=75)
    return base64.b64encode(b.getvalue()).decode()


def informe(nombre, paginas, archivo):
    trozos = []
    for p in paginas:
        if p["raiz"] is None:
            derecha = f"<p class=mal>Esta página no se ha podido leer y falta en el resultado. {html.escape(p['error'])}</p>"
        else:
            lista = "".join(f"<li>Compás {p['numeros'][i]}: {html.escape(m)}</li>" for i, m in sorted(p["dudosos"].items()))
            derecha = dibujar(p["raiz"], p["dudosos"]) + (f"<ul class=mal>{lista}</ul>" if lista else "<p>Todos los compases cuadran.</p>")
            if p["piano"]:
                derecha += f"<p class=piano>Tomado por piano: compases {tramos(int(p['numeros'][i].rstrip('b')) for i in p['piano'])}.</p>"
        trozos.append(f"<h2>{html.escape(p['foto'])}</h2><section><img alt='Foto' src='data:image/jpeg;base64,{p['mini']}'>"
                      f"<div>{derecha}</div></section>")
    archivo.write_text(f"""<!DOCTYPE html><html lang="es"><meta charset="utf-8"><title>Revisar {html.escape(nombre)}</title>
<style>body{{font:16px system-ui;margin:20px;color:#222;background:#fff}}section{{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}}
img,svg{{width:100%;height:auto}}.mal,.dudoso{{color:#c00}}.dudoso *{{fill:#c00;stroke:#c00}}.piano{{color:#0067c5}}</style>
<h1>{html.escape(nombre)}</h1><p>A la izquierda, tu página; a la derecha, lo que se ha leído. En rojo, los compases que no cuadran.
En azul, las notas pequeñas que toca el piano: Afina no las pide.
<b>Compara también los negros:</b> si una nota está mal leída pero dura lo mismo, no sale en rojo. Los números
de dedo, la posición («3ª pos.») y los signos de arco también pueden fallar.
Corrige en MuseScore el archivo «{html.escape(nombre)}.musicxml».</p>{''.join(trozos)}</html>""", encoding="utf-8")


# ---------- Lectura ----------

def leer_pieza(nombre, salida, hojas, registro, colores=None):
    from homr import main as homr
    from homr.music_xml_generator import XmlGeneratorArguments, last_time_signatures
    from homr.relieur import process_concat

    ajustes = homr.ProcessingConfig(False, False, False, False, -1, False, False, False, False)
    paginas, xmls, tiempos, posicion = [], [], None, 1
    with tempfile.TemporaryDirectory() as tmp:
        for n, (ruta, numero) in enumerate(hojas, 1):
            etiqueta = ruta.name if numero is None else f"{ruta.name}, página {numero}"
            print(f"  Página {n} de {len(hojas)} ({etiqueta})… ", end="", flush=True)
            pagina = {"foto": etiqueta, "raiz": None, "error": "", "numeros": [], "dudosos": {}, "piano": set(), "mini": ""}
            paginas.append(pagina)
            try:
                copia = Path(tmp) / f"p{n:03}.png"
                im = abrir_pagina(ruta, numero)
                im.save(copia, compress_level=1)
                pagina["mini"] = miniatura(copia)
                tono = None
                if colores:
                    im, tono = separar_colores(im)
                    im.save(copia, compress_level=1)
                with contextlib.redirect_stderr(registro), medir_cabezas(homr) as cabezas, medir_pentagramas(homr) as pentagramas:
                    xml = homr.process_image(str(copia), ajustes, XmlGeneratorArguments(), tiempos)
                # Los comentarios de homr dicen en qué punto de la foto está cada nota.
                raiz = ET.parse(xml, ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))).getroot()
            except Exception as e:  # una foto mala no debe parar el resto
                pagina["error"] = str(e) or type(e).__name__
                print("NO SE HA PODIDO LEER")
                continue
            tiempos = last_time_signatures(raiz)
            quitar_octavas_de_clave(raiz)
            tresillos = poner_tresillos(raiz)
            pagina["piano"] = marcar_piano(raiz, cabezas)
            with contextlib.redirect_stderr(registro):
                grupos = notas_de(raiz, cabezas, pentagramas) if pentagramas else []
                dedos = poner_dedos(grupos, im, pentagramas, tresillos)
                arcos = poner_arcos(grupos, im, pentagramas)
            pintadas = 0
            if colores:
                posicion, pintadas = poner_posiciones(grupos, tono, pentagramas, colores, posicion)
            ET.ElementTree(raiz).write(xml, encoding="UTF-8", xml_declaration=True)
            pagina["dudosos"] = compases_dudosos(raiz)
            compases = max((len(p.findall("measure")) for p in raiz.iter("part")), default=0)
            pagina["raiz"] = raiz
            leidas = [p for p in paginas if p["raiz"] is not None]
            for p, numeros in zip(leidas, numeros_de_libro([p["raiz"] for p in leidas])):
                p["numeros"] = numeros
            xmls.append(xml)
            if colores and not pintadas:
                print("no veo ninguno de los colores (¿está escaneada en color?), ", end="")
            print(f"{compases} compases, {len(pagina['dudosos'])} dudosos, {dedos} números de dedo, {arcos} signos de arco" + (f", tresillos sin su «3» en {len(tresillos)} compases" if tresillos else "") + (f", {pintadas} notas con color" if colores else "") + (f", piano en {tramos(int(pagina['numeros'][i].rstrip('b')) for i in pagina['piano'])}" if pagina["piano"] else "") + (" (foto pequeña: mejor con más resolución)" if max(im.size) < 1800 else ""))

        if xmls:
            with contextlib.redirect_stderr(registro):
                raiz = process_concat(xmls)[0]
            quitar_ligaduras_sueltas(raiz)
            numeros_de_libro([raiz])
            raiz.find("work/work-title").text = nombre
            varios = ET.SubElement(raiz.find("identification"), "miscellaneous")
            ET.SubElement(varios, "miscellaneous-field", name=MARCA_PIANO).text = "marcado"
            for p in raiz.iter("part-name"):
                p.text = "Violín"
            ET.indent(raiz)
            ET.ElementTree(raiz).write(salida / f"{nombre}.musicxml", encoding="UTF-8", xml_declaration=True)
    informe(nombre, paginas, salida / f"{nombre} - revisar.html")
    return bool(xmls) and all(p["raiz"] is not None for p in paginas)


def main():
    ap = argparse.ArgumentParser(description="Convierte fotos o PDF de partituras en MusicXML.")
    ap.add_argument("carpeta", nargs="?", help="carpeta con una subcarpeta de fotos o un PDF por pieza, o un solo PDF")
    ap.add_argument("--paginas", type=rango_paginas, metavar="4-6", help="solo estas páginas del PDF")
    ap.add_argument("--nombre", help="nombre de la pieza, al leer un solo PDF")
    ap.add_argument("--colores", type=leer_colores, metavar='"amarillo=3 azul=4"',
                    help="qué posición es cada color de rotulador, o un archivo .json con lo mismo (si no, vale el colores.json de la carpeta)")
    ap.add_argument("--repetir", action="store_true", help="vuelve a leer las piezas ya hechas y borra tus correcciones")
    args = ap.parse_args()
    texto = args.carpeta or input("Arrastra aquí la carpeta o el PDF y pulsa Intro: ")
    carpeta = Path(texto.strip().strip("'\"")).expanduser().resolve()
    if carpeta.is_file() and carpeta.suffix.lower() == ".pdf":
        pdf, carpeta = carpeta, carpeta.parent
        tramo = f" (pág. {args.paginas[0]}-{args.paginas[1]})" if args.paginas else ""
        nombre = re.sub(r'[\\/:*?"<>|]', "-", args.nombre or pdf.stem + tramo)
        piezas = [(nombre, carpeta, paginas_pdf(pdf, args.paginas))]
    elif args.paginas or args.nombre:
        sys.exit("--paginas y --nombre solo valen al pasar un PDF.")
    elif carpeta.is_dir():
        piezas = buscar_piezas(carpeta)
    else:
        sys.exit(f"No encuentro ni una carpeta ni un PDF en: {carpeta}")
    if args.colores is None and (carpeta / "colores.json").is_file():
        try:
            args.colores = leer_colores(str(carpeta / "colores.json"))
        except argparse.ArgumentTypeError as e:
            sys.exit(f"No entiendo «colores.json»: {e}.")
    if not piezas:
        sys.exit(f"No hay fotos (jpg, png, webp o heic) ni PDF en {carpeta} ni en sus subcarpetas.")

    print("Preparando el lector (la primera vez descarga unos 200 MB)…", flush=True)
    from homr.main import download_weights
    from pillow_heif import register_heif_opener

    register_heif_opener()
    problemas = []
    with tempfile.TemporaryFile("w+", encoding="utf-8") as registro:
        with contextlib.redirect_stderr(registro):
            download_weights(False, False, False)
        for nombre, salida, hojas in piezas:
            print(f"\n{nombre}")
            if (salida / f"{nombre}.musicxml").exists() and not args.repetir:
                print("  Ya estaba hecha, no la toco (para volver a leerla: --repetir).")
            elif not leer_pieza(nombre, salida, hojas, registro, args.colores):
                problemas.append(nombre)
    print(f"\nTerminado. Resultados en: {carpeta}")
    print("Abre cada «… - revisar.html» y compáralo con el libro antes de importar la pieza en Afina.")
    if problemas:
        sys.exit("Con páginas sin leer: " + ", ".join(problemas))


if __name__ == "__main__":
    main()
