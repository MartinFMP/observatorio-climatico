"""Rebuild a qualitative sequence exclusively from verified NOAA weekly PPT rasters."""
from __future__ import annotations
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parent / 'animacion'
PPT_URL = 'https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/lanina/enso_evolution-status-fcsts-web.ppt'
ARCHIVE = PPT_URL
MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December']
SHORT = ['Ene','Feb','Mar','Abr','May','Jun','Jul','Ago','Sep','Oct','Nov','Dic']
# Dates read directly from unchanged embedded PNGs, never inferred from issue dates.
# These source hashes bind visual verification to the exact archived bytes.
SOURCES = (
 ('20260216072745','1fdf4e4a1823fd243779b77610d359c95a4cee2bbc0fec4226e1443f1f19b972'),
 ('20260426215506','4cc4828a24ed4aea78fa02b5e8e5d8f39eff2b2a51baeb20a7c90f87674d8fb3'),
 ('20260520131739','64ede0e726123c6cb33f3c1161be188f972ffbcfe4e7ad26e4cb2f716eb02f6b'),
 ('20260716183505','0d7c4ef2b6121b5aee5af2457ff2e17f2e83459c9e687336aa9b0fb58b40665a'),
 ('20260810104655','1c8d65aa20c5ca621df3ceaa507199f07eecce23963cbdcf000ccf826bda4832'),
 ('20260903053800','e06578003ca6a08e6a3d2d22526408fa3cd0f83e2f21399c6332e3c577f5391d'),
 ('20261004123828','66ff2c239e54f1dbeed58bd98eb8bf20a6d6f48730330c70370322ef2b1e38de'),
 ('20261019','497e7acf30502aa4463a23a20b1e9fe25d2f3a76ca551ac0f96b1c5382f9163d'),
 ('20261026','f28a26853c572014e259f40876d7953431ed2d0fcf04d6ef0f69c195c35a6c34'),
 ('20261102','2809b6775a80a4281c00c11f41c8a607cd40315cffd388bc7db3caf03a50c212'),
 ('20261109','70eb673f8b1cbb87e6ad3556b4acc2b9da0962a44aa21e1d3a23ace75f395455'),
 ('20261116','b019b292fe5f53d8d41c6cc15cdf9336d8a974b370eedc9316e637bb367de72d'),
 ('20261123','896fbd58f3eef769bf3e6d756851d613806abe7c11226c54155d31c978bde5b0'),
 ('20261130','80d0aca00dd15157774b04be2ea424f04fca0c30745d13892653fee8ed4d2999'),
 ('20261207','49d4608921674eb8d247b834c856c28ad65c55aca5dd665450f8259020ffba45'),
 ('20261214','c757e243e90b312f43701d32f8cc5764ceee57a61f50b513fe5e0d8ec8f1b744'),
 ('20261221','7d20b0bb500f35683afee47367ae5e5cf5ea9e3ae8960b8ac09233a814d2ba56'),
 ('20261228','b059b11fdbf3e328213db4aa19710e90b6a11eb496191e9778dcc969b2808a5d'),
)
# source index, panel (-1 = latest pentad, 1 = historical panels), row, raster date.
SELECTION = (
 (0,1,2,'2026-01-13'), (0,1,3,'2026-01-28'), (0,-1,None,'2026-02-02'),
 (1,1,1,'2026-03-09'), (1,1,2,'2026-03-24'), (1,-1,None,'2026-04-13'),
 (2,-1,None,'2026-05-13'), (3,1,1,'2026-06-02'), (3,1,2,'2026-06-17'),
 (3,-1,None,'2026-07-07'), (4,-1,None,'2026-07-27'),
 (5,-1,None,'2026-08-26'), (6,-1,None,'2026-09-20'),
 (7,1,3,'2026-10-10'), (7,-1,None,'2026-10-15'),
 (8,-1,None,'2026-10-20'),
 (9,-1,None,'2026-10-25'),
 (10,-1,None,'2026-11-04'),
 (11,-1,None,'2026-11-09'),
 (12,-1,None,'2026-11-19'),
 (13,-1,None,'2026-11-24'),
 (14,-1,None,'2026-11-29'),
 (15,-1,None,'2026-12-09'),
 (16,-1,None,'2026-12-14'),
 (17,-1,None,'2026-12-24'),
)


def parse_caption(text):
    """Legacy PDF diagnostic helper; PDFs are never animation sources now."""
    clean = ' '.join(text.split())
    found = re.search(r'Figure 4\. Depth-longitude section.*?pentad of (\d{1,2}) ([A-Za-z]+) (\d{4})\.', clean)
    if not found or '1991-2020' not in clean.replace('1991- 2020','1991-2020'):
        raise ValueError('Figura 4 sin fecha o referencia verificable')
    day, month, year = found.groups()
    return f'{year}-{MONTHS.index(month)+1:02}-{int(day):02}'


def extract_rasters(raw):
    """Read original embedded PNGs, accepting the two visually checked layouts."""
    import olefile
    from SST.presentacion import _walk, _texts, _picture_refs, MONTHS as month_numbers
    with olefile.OleFileIO(io.BytesIO(raw)) as document:
        records = list(_walk(document.openstream('PowerPoint Document').read()))
        pictures = document.openstream('Pictures').read()
    slides = [body for _, kind, body in records if kind == 1006]
    chosen = [(i+1, slide) for i, slide in enumerate(slides)
              if any('Sub-Surface Temperature Departures' in text for text in _texts(slide))]
    if len(chosen) != 1:
        raise ValueError('Diapositiva subsuperficial no identificada unicamente')
    number, slide = chosen[0]
    refs = _picture_refs(slide)
    if len(refs) not in (3,4):
        raise ValueError('Plantilla PPT no verificada')
    store = [body for _, kind, body in records if kind == 0xF007]
    rasters = []
    for ref in refs[1:]:
        entry = store[ref-1]
        if entry[0] != 6:
            raise ValueError('El panel PPT no es PNG')
        offset = struct.unpack_from('<I',entry,28)[0]
        _, _, size = struct.unpack_from('<HHI',pictures,offset)
        record = pictures[offset+8:offset+8+size]
        start = record.find(b'\x89PNG\r\n\x1a\n')
        if start < 0 or not record.endswith(b'IEND\xaeB`\x82'):
            raise ValueError('PNG PPT incompleto')
        rasters.append(record[start:])
    issue = [text.strip() for text in _texts(slides[0])
             if re.fullmatch(r'\d{1,2} [A-Za-z]+ \d{4}',text.strip())]
    if len(issue) != 1:
        raise ValueError('Fecha de edicion PPT no reconocida')
    day, month, year = issue[0].split()
    report = f'{year}-{month_numbers[month]:02}-{int(day):02}'
    return rasters, number, report


def capture_panel(raw, row=None, extended_legend=False):
    """Keep original title, date, axes, colors and complete legend, without redraw."""
    from PIL import Image
    image = Image.open(io.BytesIO(raw)).convert('RGB')
    if image.width != 618 or image.height < 730:
        raise ValueError('Dimensiones de raster PPT no verificadas')
    if row is None:
        output = image.crop((0,0,618,250))
        crops = [[0,0,618,250]]
    else:
        # Original four-panel plots have identical data rectangles. Reposition
        # original pixels only: no resizing, recoloring or replacement axes.
        top = (51,219,386,554)[row]
        output = Image.new('RGB',(618,250),'white')
        legend_bounds = [550,350,618,595] if extended_legend else [550,370,618,576]
        crops = [[0,0,550,50],[50,top,550,top+166],legend_bounds]
        output.paste(image.crop(tuple(crops[0])),(0,0))
        output.paste(image.crop(tuple(crops[1])),(50,51))
        legend = image.crop(tuple(crops[2]))
        if extended_legend:
            legend = legend.resize((68,206),Image.Resampling.LANCZOS)
        output.paste(legend,(550,37))
    stream = io.BytesIO()
    output.save(stream,format='PNG',optimize=True)
    return stream.getvalue(), crops


def build_archive(directory=ROOT):
    from SST.presentacion import _replace_cache
    directory=Path(directory)
    sources=[]
    decoded=[]
    for stamp, expected in SOURCES:
        path=directory/f'enso_{stamp}.ppt'
        raw=path.read_bytes()
        digest=hashlib.sha256(raw).hexdigest()
        if digest != expected:
            raise ValueError(f'PPT sin verificacion visual de fecha: {path.name}')
        archive = None if len(stamp)==8 else f'https://web.archive.org/web/{stamp}id_/{PPT_URL}'
        sources.append({'file':path.name,'url':archive or PPT_URL,'original_url':PPT_URL,
                        'archive_timestamp':None if archive is None else stamp,'sha256':digest})
        decoded.append(extract_rasters(raw))
    frames=[]
    for source_index, panel, row, date in SELECTION:
        rasters, slide, report=decoded[source_index]
        raster=rasters[-1] if panel==-1 else rasters[0]
        extended = source_index == 7 and row is not None
        image,crops=capture_panel(raster,row,extended)
        aggregation='pentad' if row is None else 'three_pentad_mean'
        text='Pentada' if row is None else 'Promedio de Tres Pentadas'
        frames.append({'image_data_url':'data:image/png;base64,'+base64.b64encode(image).decode('ascii'),
            'duration_ms':1000,'date':date,'date_precision':'day',
            'label':f'{int(date[8:])} {SHORT[int(date[5:7])-1]} {date[:4]} - {text} NOAA',
            'aggregation':aggregation,'latitude':'Corte ecuatorial','reference_period':None,
            'reference_note':'Referencia climatologica no certificada en el raster PPT.',
            'source_kind':'noaa_weekly_ppt','source_url':sources[source_index]['url'],
            'source_file':sources[source_index]['file'],'source_page':slide,'report_date':report,
            'source_image_sha256':hashlib.sha256(raster).hexdigest(),'source_crop_bounds':crops,
            'legend_resized':extended,
            'capture_method':'original_pixel_rectangles_no_redrawn_axes'})
    from PIL import Image
    images=[Image.open(io.BytesIO(base64.b64decode(frame['image_data_url'].split(',',1)[1]))).convert('RGB')
            for frame in frames]
    gif=io.BytesIO()
    images[0].save(gif,format='GIF',save_all=True,append_images=images[1:],
                   duration=[frame['duration_ms'] for frame in frames],disposal=2)
    gif_bytes=gif.getvalue()
    gif_name='subsuperficial_noaa_2026.gif'
    result={'schema_version':2,'frames':frames,'sources':sources,'source_url':PPT_URL,
        'download_file':gif_name,'download_sha256':hashlib.sha256(gif_bytes).hexdigest(),
        'download_data_url':'data:image/gif;base64,'+base64.b64encode(gif_bytes).decode('ascii'),
        'source_label':'Presentaciones Semanales NOAA','start_date':frames[0]['date'],
        'end_date':frames[-1]['date'],'width':618,'height':250,'january_available':True,
        'date_verification_pending':False,'numeric_index':False,
        'retrieved_at':datetime.now(timezone.utc).isoformat(),
        'coverage_note':'Seleccion de imagenes originales de los PPT semanales NOAA desde enero; no es una historia semanal continua. Pentadas y promedios de tres pentadas identificados en cada cuadro. Sin interpolacion, avance numerico ni promedio mensual de enero. Se conservan colores, ejes y leyendas originales; la escala de color cambia en los PPT recientes y la referencia climatologica no esta certificada en los rasters.'}
    _replace_cache(directory,{gif_name:gif_bytes,
        'animation.json':(json.dumps(result,ensure_ascii=False)+'\n').encode('utf-8')})
    return result
