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

El lector es homr (https://github.com/liebharc/homr). La primera vez descarga sus
modelos; después funciona sin internet.
"""

import argparse
import base64
import contextlib
import copy
import html
import io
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
            lista = "".join(f"<li>Compás {p['desde'] + i + 1}: {html.escape(m)}</li>" for i, m in sorted(p["dudosos"].items()))
            derecha = dibujar(p["raiz"], p["dudosos"]) + (f"<ul class=mal>{lista}</ul>" if lista else "<p>Todos los compases cuadran.</p>")
            if p["piano"]:
                derecha += f"<p class=piano>Tomado por piano: compases {tramos(p['desde'] + i + 1 for i in p['piano'])}.</p>"
        trozos.append(f"<h2>{html.escape(p['foto'])}</h2><section><img alt='Foto' src='data:image/jpeg;base64,{p['mini']}'>"
                      f"<div>{derecha}</div></section>")
    archivo.write_text(f"""<!DOCTYPE html><html lang="es"><meta charset="utf-8"><title>Revisar {html.escape(nombre)}</title>
<style>body{{font:16px system-ui;margin:20px;color:#222;background:#fff}}section{{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}}
img,svg{{width:100%;height:auto}}.mal,.dudoso{{color:#c00}}.dudoso *{{fill:#c00;stroke:#c00}}.piano{{color:#0067c5}}</style>
<h1>{html.escape(nombre)}</h1><p>A la izquierda, tu página; a la derecha, lo que se ha leído. En rojo, los compases que no cuadran.
En azul, las notas pequeñas que toca el piano: Afina no las pide.
<b>Compara también los negros:</b> si una nota está mal leída pero dura lo mismo, no sale en rojo. Las digitaciones no se leen.
Corrige en MuseScore el archivo «{html.escape(nombre)}.musicxml».</p>{''.join(trozos)}</html>""", encoding="utf-8")


# ---------- Lectura ----------

def leer_pieza(nombre, salida, hojas, registro):
    from homr import main as homr
    from homr.music_xml_generator import XmlGeneratorArguments, last_time_signatures
    from homr.relieur import process_concat

    ajustes = homr.ProcessingConfig(False, False, False, False, -1, False, False, False, False)
    paginas, xmls, tiempos, total = [], [], None, 0
    with tempfile.TemporaryDirectory() as tmp:
        for n, (ruta, numero) in enumerate(hojas, 1):
            etiqueta = ruta.name if numero is None else f"{ruta.name}, página {numero}"
            print(f"  Página {n} de {len(hojas)} ({etiqueta})… ", end="", flush=True)
            pagina = {"foto": etiqueta, "raiz": None, "error": "", "desde": total, "dudosos": {}, "piano": set(), "mini": ""}
            paginas.append(pagina)
            try:
                copia = Path(tmp) / f"p{n:03}.png"
                im = abrir_pagina(ruta, numero)
                im.save(copia, compress_level=1)
                pagina["mini"] = miniatura(copia)
                with contextlib.redirect_stderr(registro), medir_cabezas(homr) as cabezas:
                    xml = homr.process_image(str(copia), ajustes, XmlGeneratorArguments(), tiempos)
                # Los comentarios de homr dicen en qué punto de la foto está cada nota.
                raiz = ET.parse(xml, ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))).getroot()
            except Exception as e:  # una foto mala no debe parar el resto
                pagina["error"] = str(e) or type(e).__name__
                print("NO SE HA PODIDO LEER")
                continue
            tiempos = last_time_signatures(raiz)
            pagina["piano"] = marcar_piano(raiz, cabezas)
            ET.ElementTree(raiz).write(xml, encoding="UTF-8", xml_declaration=True)
            pagina["dudosos"] = compases_dudosos(raiz)
            compases = max((len(p.findall("measure")) for p in raiz.iter("part")), default=0)
            for parte in raiz.iter("part"):
                for i, m in enumerate(parte.findall("measure"), total + 1):
                    m.set("number", str(i))
            pagina["raiz"] = raiz
            total += compases
            xmls.append(xml)
            print(f"{compases} compases, {len(pagina['dudosos'])} dudosos" + (f", piano en {tramos(pagina['desde'] + i + 1 for i in pagina['piano'])}" if pagina["piano"] else "") + (" (foto pequeña: mejor con más resolución)" if max(im.size) < 1800 else ""))

        if xmls:
            with contextlib.redirect_stderr(registro):
                raiz = process_concat(xmls)[0]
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
            elif not leer_pieza(nombre, salida, hojas, registro):
                problemas.append(nombre)
    print(f"\nTerminado. Resultados en: {carpeta}")
    print("Abre cada «… - revisar.html» y compáralo con el libro antes de importar la pieza en Afina.")
    if problemas:
        sys.exit("Con páginas sin leer: " + ", ".join(problemas))


if __name__ == "__main__":
    main()
