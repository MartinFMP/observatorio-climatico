"""Preserve the NOAA weekly presentation and its original subsurface raster.

The image is contextual evidence, never a numeric Niño 1+2 observation.
New raster dates require visual verification rather than guessing from issue dates.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import struct
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

PPT_URL = "https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/lanina/enso_evolution-status-fcsts-web.ppt"
ROOT = Path(__file__).resolve().parent / "ppt"
VERIFIED_IMAGES = {
    # Date read from the original raster in the 28 December 2026 PPT.
    "8c3278d6641c8ec6ced2de45b7f1513462ad49c07790fc8785200d35504c6067": "2026-12-24",
    # Date read from the original raster in the 21 December 2026 PPT.
    "014a00d9ed2379bf1275df24975752d68c5d03e5a18547af1281d55c8fdb2813": "2026-12-14",
    # Date read from the original raster in the 14 December 2026 PPT.
    "6f150a7b15816dda2b75e24d4c90f483e2a701ee6ed45919e20c3ad208dfa245": "2026-12-09",
    # Date read from the original raster in the 7 December 2026 PPT.
    "476085dcdb93eb254124e2a1e39fd56e9708768c49df2697e520562387d84724": "2026-11-29",
    # Date read from the original raster in the 30 November 2026 PPT.
    "39a3bd7cac65208f31d10ee9d2828707db47cb76215e33b7985ee1264d3702da": "2026-11-24",
    # Date read from the original raster in the 23 November 2026 PPT.
    "0a6dfb3ef008394cca240914924761d0a9341b691a01215eaf146a17a56d39a7": "2026-11-19",
    # Date read from the original raster in the 16 November 2026 PPT.
    "7c5dc98208fa896043d1ceaac04225ddc0e730456e4ef9d5612495cb5458821b": "2026-11-09",
    # Date read directly from the original raster in the 9 November 2026 PPT.
    "beb9fca3a6257af868e15595a525a542d1ad2a241044a2b172eb98eb637a4c9f": "2026-11-04",
    # Read directly from the unchanged raster in the 26 October 2026 PPT.
    "0f49d5541bf1f91e4166c68d8f8bf247fedad9d0be3ef4534796c381aa129d68": "2026-10-20",
    # Read directly from the unchanged embedded raster on 21 October 2026.
    "52dfca1c3dbc26f67e14f307b5cb7ecdb76ef5c187a3b3ec6fbc29a9a4cf7400": "2026-10-15",
}
MONTHS = {name: index + 1 for index, name in enumerate((
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December"))}


def _records(data):
    position = 0
    while position + 8 <= len(data):
        version, kind, size = struct.unpack_from("<HHI", data, position)
        end = position + 8 + size
        if end > len(data):
            raise ValueError("Registro PPT incompleto")
        yield version, kind, data[position + 8:end]
        position = end


def _walk(data):
    for version, kind, body in _records(data):
        yield version, kind, body
        if version & 15 == 15:
            yield from _walk(body)


def _texts(data):
    return [body.decode("utf-16le" if kind == 4000 else "cp1252", errors="replace")
            for _, kind, body in _walk(data) if kind in (4000, 4008)]


def _picture_refs(slide):
    refs = []
    for version, kind, body in _walk(slide):
        if kind != 0xF00B:
            continue
        for index in range(version >> 4):
            prop, value = struct.unpack_from("<HI", body, index * 6)
            if prop & 0x3FFF == 260:
                refs.append(value)
    return sorted(set(refs))


def extract_presentation(raw):
    import olefile
    if not raw.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise ValueError("La descarga no es una presentacion PPT binaria")
    with olefile.OleFileIO(io.BytesIO(raw)) as document:
        stream = document.openstream("PowerPoint Document").read()
        pictures = document.openstream("Pictures").read()
    records = list(_walk(stream))
    slides = [body for _, kind, body in records if kind == 1006]
    selected = [(i + 1, slide) for i, slide in enumerate(slides)
                if any("Sub-Surface Temperature Departures" in text for text in _texts(slide))]
    if len(selected) != 1:
        raise ValueError("No se identifica de forma unica la diapositiva subsuperficial")
    number, slide = selected[0]
    refs = _picture_refs(slide)
    # Visually verified layouts: background plus historical panel(s) and the
    # latest pentad last (19 and 26 October 2026). Reject unknown layouts.
    if len(refs) not in (3, 4):
        raise ValueError("Cambio de plantilla PPT: revisar las figuras antes de actualizar")
    store = [body for _, kind, body in records if kind == 0xF007]
    entry = store[refs[-1] - 1]
    if entry[0] != 6:
        raise ValueError("La figura esperada no es PNG")
    offset = struct.unpack_from("<I", entry, 28)[0]
    _, _, size = struct.unpack_from("<HHI", pictures, offset)
    record = pictures[offset + 8:offset + 8 + size]
    start = record.find(b"\x89PNG\r\n\x1a\n")
    if start < 0 or not record.endswith(b"IEND\xaeB`\x82"):
        raise ValueError("Figura PNG incompleta")
    image = record[start:]
    issue = [text.strip() for text in _texts(slides[0])
             if re.fullmatch(r"\d{1,2} [A-Za-z]+ \d{4}", text.strip())]
    if len(issue) != 1:
        raise ValueError("Fecha de edicion PPT no reconocida")
    day, month, year = issue[0].split()
    report_date = datetime(int(year), MONTHS[month], int(day)).date().isoformat()
    return {"image": image, "slide_number": number, "report_date": report_date,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "image_sha256": hashlib.sha256(image).hexdigest(),
            "slide_text": _texts(slide)}


def metadata_for(result, retrieved_at, pentad_center=None):
    verified = pentad_center or VERIFIED_IMAGES.get(result["image_sha256"])
    if verified:
        datetime.strptime(verified, "%Y-%m-%d")
        if verified > result["report_date"]:
            raise ValueError("La pentada no puede ser posterior a la edicion PPT")
    return {key: value for key, value in {
        **result, "image": None, "ppt_url": PPT_URL,
        "image_file": "subsuperficial_pentada.png",
        "report_date": result["report_date"], "pentad_center": verified,
        "retrieved_at": retrieved_at, "spatial_label": "Corte ecuatorial",
        "date_verification_pending": verified is None,
        "numeric_index": False,
        "display_width": 618, "display_height": 250,
    }.items() if key != "image"}


def refresh_presentation(directory=ROOT, pentad_center=None):
    import requests
    response = requests.get(PPT_URL, timeout=(15, 120))
    response.raise_for_status()
    result = extract_presentation(response.content)
    metadata = metadata_for(result, datetime.now(timezone.utc).isoformat(), pentad_center)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    _replace_cache(directory, {
        "enso_evolution-status-fcsts-web.ppt": response.content,
        metadata["image_file"]: result["image"],
        "metadata.json": (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    })
    return metadata


def _stage(directory, raw):
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".ppt-", delete=False) as output:
        path = Path(output.name)
        try:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
        except OSError:
            output.close()
            path.unlink(missing_ok=True)
            raise
    return path


def _replace_cache(directory, files):
    """Stage all content before replacing; restore previous files on failure."""
    temporary, backups, replaced = {}, {}, []
    try:
        for name, raw in files.items():
            target = directory / name
            temporary[name] = _stage(directory, raw)
            backups[name] = _stage(directory, target.read_bytes()) if target.exists() else None
        for name, staged in temporary.items():
            os.replace(staged, directory / name)
            replaced.append(name)
    except OSError:
        for name in reversed(replaced):
            if backups[name] is None:
                (directory / name).unlink(missing_ok=True)
            else:
                os.replace(backups[name], directory / name)
        raise
    finally:
        for path in [*temporary.values(), *backups.values()]:
            if path is not None:
                path.unlink(missing_ok=True)


def load_presentation(root=None, as_of=None):
    """Read verified local assets with only the Python standard library.

    root is the SST directory (or the project directory). No network side effects.
    The original PNG is unchanged; the dashboard may clip its unused lower area.
    """
    base = Path(root) if root is not None else ROOT.parent
    if (base / "SST").is_dir():
        base = base / "SST"
    directory = base / "ppt"
    metadata_path = directory / "metadata.json"
    if not metadata_path.is_file():
        return None
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    report_date = date.fromisoformat(metadata["report_date"])
    retrieved = datetime.fromisoformat(metadata["retrieved_at"])
    if retrieved.utcoffset() is None:
        raise ValueError("La fecha de consulta PPT debe incluir zona horaria")
    center = metadata.get("pentad_center")
    if center is not None and date.fromisoformat(center) > report_date:
        raise ValueError("Fecha de pentada PPT posterior al informe")
    cutoff = _as_of_date(as_of)
    if cutoff and report_date > cutoff:
        return None
    if metadata.get("image_file") != "subsuperficial_pentada.png":
        raise ValueError("Ruta de imagen PPT no reconocida")
    raw = (directory / metadata["image_file"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != metadata["image_sha256"]:
        raise ValueError("La imagen PPT no coincide con su hash de procedencia")
    return {**metadata, "image_data_uri": "data:image/png;base64," + base64.b64encode(raw).decode("ascii")}


def _as_of_date(as_of):
    if as_of is None:
        return None
    if isinstance(as_of, datetime):
        if as_of.utcoffset() is None:
            raise ValueError("El corte datetime debe incluir zona horaria")
        return as_of.date()
    value = str(as_of)
    if len(value) > 10:
        return _as_of_date(datetime.fromisoformat(value))
    return date.fromisoformat(value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pentad-center", help="Fecha YYYY-MM-DD leida y verificada en la figura")
    args = parser.parse_args()
    print(json.dumps(refresh_presentation(pentad_center=args.pentad_center), ensure_ascii=False, indent=2))
