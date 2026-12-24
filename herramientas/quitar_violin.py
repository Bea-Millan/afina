# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["audio-separator[cpu]==0.49.2", "torch>=2.6,<3", "imageio-ffmpeg>=0.6"]
#
# [tool.uv]
# # Solo la usan los modelos Demucs, que aquí no hacen falta, y para instalarla hay que tener un compilador.
# override-dependencies = ["diffq; sys_platform == 'ninguna'", "diffq-fixed; sys_platform == 'ninguna'"]
#
# [[tool.uv.index]]
# name = "pytorch-cpu"
# url = "https://download.pytorch.org/whl/cpu"
# explicit = true
#
# [tool.uv.sources]
# torch = [{ index = "pytorch-cpu", marker = "sys_platform != 'darwin'" }]
# ///
"""Quita el violín de una grabación y deja el acompañamiento, sin subirla a ningún sitio.

    uv run quitar_violin.py "Mi grabación.mp3"
    uv run quitar_violin.py "Carpeta con grabaciones"

Al lado de cada grabación guarda:

    Mi grabación - acompañamiento.mp3   para cargarlo en Afina
    Mi grabación - violín.mp3           lo que se ha quitado, para comprobarlo

El modelo es BS-RoFormer Strings, de Jotapemj (licencia MIT). Separa la cuerda frotada
de todo lo demás: si acompaña una orquesta, también quita sus violines, violas y chelos.
La primera vez descarga el modelo (unos 300 MB) y las librerías; después funciona sin internet.

Sin tarjeta gráfica es lento: cada minuto de música puede tardar 10 minutos o más.
Con una tarjeta NVIDIA va mucho más rápido (descarga varios GB más la primera vez):

    uv run --no-sources quitar_violin.py "Mi grabación.mp3"
"""

import argparse
import hashlib
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

AUDIO = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".aac", ".wma", ".mp4"}
ACOMPANAMIENTO, VIOLIN = " - acompañamiento", " - violín"

# Versión fija del modelo, comprobada con su huella.
ORIGEN = "https://huggingface.co/Jotapemj/bs-roformer-strings/resolve/acef3d0b4af442b269bd818c3e311f1833988843/"
MODELO = "bs_roformer_strings_viperx_v1.ckpt"
CONFIG = "bs_roformer_strings_viperx_v1.yaml"
HUELLAS = {
    MODELO: "9a692394a25edfd652f287a614ece5b3452d60956e7634f60664daab4be4da77",
    CONFIG: "7f43e71f06f6035b1bcfebdfbe4b59a437feec8e8c8610f16dff2221092ef500",
}


def huella(ruta):
    with open(ruta, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def descargar_modelo():
    carpeta = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "afina-quitar-violin"
    carpeta.mkdir(parents=True, exist_ok=True)
    for nombre, esperada in HUELLAS.items():
        destino = carpeta / nombre
        if destino.exists() and huella(destino) == esperada:
            continue
        print(f"Descargando {nombre} (solo la primera vez)…", flush=True)
        parcial = destino.with_suffix(".parcial")
        try:
            with urllib.request.urlopen(ORIGEN + nombre) as r, open(parcial, "wb") as f:
                shutil.copyfileobj(r, f)
        except OSError as e:
            sys.exit(f"No se ha podido descargar el modelo: {e}")
        if huella(parcial) != esperada:
            parcial.unlink()
            sys.exit("La descarga del modelo ha llegado mal. Vuelve a intentarlo.")
        parcial.replace(destino)
    return carpeta


def preparar_ffmpeg(tmp):
    """Usa el ffmpeg del ordenador o, si no hay, el que trae imageio-ffmpeg."""
    if shutil.which("ffmpeg"):
        return
    import imageio_ffmpeg

    nombre = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), Path(tmp) / nombre)
    os.environ["PATH"] = str(tmp) + os.pathsep + os.environ["PATH"]


def a_wav(origen, destino):
    """Pasa cualquier formato a WAV para que el separador lo lea siempre igual."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(origen), "-map", "0:a:0", "-ac", "2",
                        "-ar", "44100", "-c:a", "pcm_f32le", str(destino)], capture_output=True)
    if r.returncode:
        raise ValueError("el archivo no tiene audio que se pueda leer")


def crear_separador(modelos, salida, formato):
    from audio_separator.separator import Separator

    class SeparadorDeCuerda(Separator):
        # El modelo no está en la lista de audio-separator: se le dice dónde está.
        def download_model_files(self, nombre):
            return nombre, "MDXC", "BS-RoFormer Strings", str(modelos / nombre), str(modelos / CONFIG)

    s = SeparadorDeCuerda(
        log_level=logging.ERROR, model_file_dir=str(modelos), output_dir=str(salida),
        output_format=formato, output_bitrate="256k" if formato == "MP3" else None,
        mdxc_params={"segment_size": 256, "override_model_segment_size": False, "batch_size": 1,
                     "overlap": 2, "pitch_shift": 0},
    )
    s.load_model(MODELO)
    return s


def buscar(rutas):
    archivos = []
    for texto in rutas:
        ruta = Path(texto.strip().strip("'\"")).expanduser().resolve()
        if ruta.is_dir():
            archivos += sorted(f for f in ruta.iterdir() if f.suffix.lower() in AUDIO and not f.name.startswith(".")
                               and not f.stem.endswith((ACOMPANAMIENTO, VIOLIN)))
        elif ruta.is_file():
            archivos.append(ruta)
        else:
            sys.exit(f"No encuentro: {ruta}")
    return archivos


def main():
    ap = argparse.ArgumentParser(description="Quita el violín de una grabación y deja el acompañamiento.")
    ap.add_argument("grabaciones", nargs="*", help="archivos de audio o carpetas")
    ap.add_argument("--wav", action="store_true", help="guarda en WAV en vez de MP3 (sin pérdida, ocupa mucho más)")
    ap.add_argument("--repetir", action="store_true", help="vuelve a hacer las que ya estaban hechas")
    args = ap.parse_args()
    archivos = buscar(args.grabaciones or [input("Arrastra aquí la grabación o la carpeta y pulsa Intro: ")])
    if not archivos:
        sys.exit("No hay grabaciones (mp3, m4a, wav, flac, ogg…) en esa carpeta.")

    formato = "WAV" if args.wav else "MP3"
    ext = "." + formato.lower()
    pendientes = []
    for f in archivos:
        if f.with_name(f.stem + ACOMPANAMIENTO + ext).exists() and not args.repetir:
            print(f"{f.name}: ya estaba hecha (para repetirla: --repetir).")
        else:
            pendientes.append(f)
    if not pendientes:
        return

    modelos = descargar_modelo()
    fallos = []
    with tempfile.TemporaryDirectory() as tmp:
        preparar_ffmpeg(tmp)
        print("Preparando el separador…", flush=True)
        import torch

        if not torch.cuda.is_available() and not torch.backends.mps.is_available():
            print("Sin tarjeta gráfica es lento: 10 minutos o más por cada minuto de música.")
        separador = crear_separador(modelos, tmp, formato)
        for f in pendientes:
            print(f"\n{f.name}: separando…", flush=True)
            try:
                entrada = Path(tmp) / "entrada.wav"
                a_wav(f, entrada)
                separador.separate(str(entrada), {"strings": "violin", "other": "acompanamiento"})
                for pista, sufijo in (("acompanamiento", ACOMPANAMIENTO), ("violin", VIOLIN)):
                    destino = f.with_name(f.stem + sufijo + ext)
                    shutil.move(Path(tmp) / (pista + ext), destino)
                    print(f"  {destino.name}")
            except Exception as e:  # una grabación mala no debe parar el resto
                print(f"  NO SE HA PODIDO: {e or type(e).__name__}")
                fallos.append(f.name)
    if fallos:
        sys.exit("\nSin separar: " + ", ".join(fallos))


if __name__ == "__main__":
    main()
