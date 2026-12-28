"""Reproduce El Tigre monthly instantaneous maxima from the preserved PDF.

Run: python -m Caudales.archivo_tumbes
PDF page 171 has a genuine text layer. Coordinate assignment preserves blanks;
no OCR, interpolation, threshold assumptions or annual-to-monthly disaggregation.
"""
from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parent
SOURCE_FILE='fuentes/historicas/tumbes_prado_trujillano.pdf'
SOURCE_URL='https://repositorio.unprg.edu.pe/bitstream/handle/20.500.12893/7998/BC-4373%20PRADO%20TRUJILLANO.pdf?isAllowed=y&sequence=1'
HEADERS=('AÑO','ENE.','FEB.','MAR','ABR','MAY','JUN','JUL','AGO','SET','OCT','NOV','DIC','MAX')
FIELDS=('station_id','station_code','station_name','month','max_flow','units','metric',
        'annual_max_source','year_observed_months','source_name','source_file','source_page','source_url','quality')


def extract_table(words, expected_years=tuple(range(1979,2019))):
    """Map text tokens to fixed header columns and validate annual maxima."""
    candidates=[word for word in words if word[4]=='ENE.']
    if len(candidates)!=1: raise ValueError('Encabezado mensual ambiguo')
    header_y=(candidates[0][1]+candidates[0][3])/2
    header_words=[word for word in words if abs((word[1]+word[3])/2-header_y)<2]
    centers={word[4]:(word[0]+word[2])/2 for word in header_words}
    if any(header not in centers for header in HEADERS): raise ValueError('Encabezados incompletos')
    rows={}
    for year in expected_years:
        tokens=[word for word in words if word[4]==str(year)]
        if len(tokens)!=1: raise ValueError(f'Año ausente o duplicado: {year}')
        y=(tokens[0][1]+tokens[0][3])/2
        row={}
        for word in words:
            if abs((word[1]+word[3])/2-y)>=2: continue
            x=(word[0]+word[2])/2
            column=min(HEADERS,key=lambda header:abs(centers[header]-x))
            if column=='AÑO': continue
            if column in row: raise ValueError(f'Celda duplicada: {year} {column}')
            if not re.fullmatch(r'\d+(?:\.\d+)?',word[4]): raise ValueError('Valor no numérico')
            row={**row,column:word[4]}
        months=[row.get(header) for header in HEADERS[1:13]]
        if not row.get('MAX') or not any(months): raise ValueError('Fila sin máximo anual o meses')
        if max(Decimal(value) for value in months if value is not None)!=Decimal(row['MAX']):
            raise ValueError(f'Inconsistencia con máximo anual: {year}')
        rows={**rows,year:{'months':months,'annual_max':row['MAX']}}
    return rows


def records_from_table(table):
    """Preserve source decimal precision and represent missing cells explicitly."""
    return [{
        'station_id':'tumbes','station_code':'','station_name':'El Tigre',
        'month':f'{year}-{month:02d}','max_flow':value or '',
        'units':'m3/s','metric':'instantaneous_monthly_max',
        'annual_max_source':row['annual_max'],
        'year_observed_months':sum(value is not None for value in row['months']),
        'source_name':'Proyecto Especial Puyango Tumbes, reproducido en Anexo E de Prado Trujillano',
        'source_file':SOURCE_FILE,'source_page':171,'source_url':SOURCE_URL,
        'quality':'transcribed_pdf_text' if value is not None else 'missing_in_source',
    } for year,row in sorted(table.items()) for month,value in enumerate(row['months'],1)]


def main():
    import pymupdf
    with pymupdf.open(ROOT/SOURCE_FILE) as document:
        rows=records_from_table(extract_table(document[170].get_text('words')))
    output=ROOT/'historia/tumbes_maximos_mensuales.csv'
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('w',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f'{output}: {len(rows)} meses, {sum(bool(row["max_flow"]) for row in rows)} observados')

if __name__=='__main__': main()
