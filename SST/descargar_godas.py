"""Download only the Niño 1+2 volume from official NOAA GODAS products."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from threading import Lock
from uuid import uuid4
import time

import numpy as np
import requests

ROOT = Path(__file__).resolve().parent
PSL = 'https://psl.noaa.gov/thredds/dodsC/Datasets/godas'
PENTAD = 'https://ftp.cpc.ncep.noaa.gov/godas/pentad'
HEADERS = {'User-Agent': 'ClimateObservatory/1.0 NOAA GODAS research subset'}
NETCDF_LOCK = Lock()


def parse_ascii(text: str) -> dict:
    """Parse DAP2 ASCII grid and reject error pages or incomplete responses."""
    blocks = re.split(r'(?m)^([\w.]+)\[([^\n]+)\]\s*\n', text)
    arrays = {}
    for pos in range(1, len(blocks), 3):
        name, dimensions, content = blocks[pos:pos + 3]
        dims = tuple(map(int, re.findall(r'\d+', dimensions)))
        lines = [re.sub(r'^\s*(?:\[\d+\])+\s*,?\s*', '', line)
                 for line in content.strip().splitlines() if line.strip()]
        try:
            values = np.array([float(x) for line in lines for x in line.split(',') if x.strip()])
        except ValueError as exc:
            raise ValueError('Invalid NOAA ASCII numeric response') from exc
        if values.size != int(np.prod(dims)):
            raise ValueError(f'Incomplete NOAA array {name}: {values.size} != {dims}')
        arrays[name.rsplit('.', 1)[-1]] = values.reshape(dims)
    if not {'pottmp', 'time', 'level', 'lat', 'lon'} <= arrays.keys():
        raise ValueError('NOAA response lacks expected temperature grid')
    temperature = arrays['pottmp']
    if temperature.ndim != 4 or temperature.shape != tuple(len(arrays[k]) for k in ('time', 'level', 'lat', 'lon')):
        raise ValueError('Invalid GODAS grid dimensions')
    if np.any((arrays['lat'] < -10) | (arrays['lat'] > 0)) or np.any((arrays['lon'] < 270) | (arrays['lon'] > 280)):
        raise ValueError('Downloaded grid is outside Niño 1+2')
    temperature = np.where(temperature < -1e20, np.nan, temperature - 273.15).astype('float32')
    if not np.isfinite(temperature).any() or np.nanmin(temperature) < -10 or np.nanmax(temperature) > 45:
        raise ValueError('Invalid GODAS temperature values')
    epoch = datetime(1800, 1, 1)
    months = np.array([(epoch + timedelta(days=float(day))).strftime('%Y-%m') for day in arrays['time']])
    return {'temperature': temperature, 'depth': arrays['level'], 'lat': arrays['lat'],
            'lon': arrays['lon'], 'months': months}


def selected_pot_range(inventory: str) -> tuple[int, int]:
    records = [line.split(':') for line in inventory.splitlines() if line.strip()]
    selected = [i for i, row in enumerate(records)
                if len(row) > 5 and row[3] == 'POT'
                and float(row[4].split()[0]) <= 303]
    if not selected or selected != list(range(selected[0], selected[-1] + 1)):
        raise ValueError('GODAS temperature records are missing or not contiguous')
    if records[selected[-1]][4].split()[0] != '303':
        raise ValueError('GODAS interpolation level 303 m is missing')
    end = selected[-1] + 1
    if end >= len(records):
        raise ValueError('Cannot determine last GRIB record boundary')
    return int(records[selected[0]][1]), int(records[end][1]) - 1


def get(url: str, *, headers=None, retries=4) -> requests.Response:
    for attempt in range(retries):
        try:
            response = requests.get(url, headers={**HEADERS, **(headers or {})}, timeout=(20, 100))
            response.raise_for_status()
            return response
        except requests.RequestException:
            if attempt + 1 == retries:
                raise
            time.sleep(min(2 ** attempt * 2, 20))
    raise RuntimeError('NOAA request did not complete')


def save_cache(path: Path, arrays: dict, metadata: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = BytesIO()
    np.savez_compressed(buffer, **arrays)
    payload = buffer.getvalue()
    token = uuid4().hex
    temp = path.with_name(f'.{path.name}.{token}.tmp')
    temp.write_bytes(payload)
    temp.replace(path)
    provenance = {**metadata, 'retrieved_at': datetime.now(timezone.utc).isoformat(),
                  'sha256': sha256(payload).hexdigest()}
    meta = path.with_suffix('.json')
    tmp_meta = meta.with_name(f'.{meta.name}.{token}.tmp')
    tmp_meta.write_text(json.dumps(provenance, indent=2), encoding='utf-8')
    tmp_meta.replace(meta)


def download_monthly(year: int, directory: Path = ROOT / 'data', refresh=False,
                     transport='ascii') -> Path:
    path = directory / 'monthly' / f'{year}.npz'
    if path.exists() and not refresh:
        metadata = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
        if metadata.get('sha256') != sha256(path.read_bytes()).hexdigest():
            raise ValueError(f'GODAS monthly cache hash mismatch: {year}')
        with np.load(path, allow_pickle=False) as cached:
            expected = (len(cached['months']), len(cached['depth']), len(cached['lat']), len(cached['lon']))
            if expected[1:] != (26, 30, 10) or cached['temperature'].shape != expected or not expected[0]:
                raise ValueError(f'GODAS monthly cache dimensions invalid: {year}')
            if any(not month.startswith(f'{year}-') for month in cached['months']):
                raise ValueError(f'GODAS monthly cache dates invalid: {year}')
            return path
    if transport == 'download':
        return download_monthly_netcdf(year, directory)
    query = 'pottmp[0:1:11][0:1:25][194:1:223][270:1:279]'
    # A partially published current year cannot use an out-of-bounds time slice.
    dds_url = f'{PSL}/pottmp.{year}.nc.dds'
    try:
        dds = get(dds_url).text
    except requests.RequestException:
        print(f'THREDDS no disponible para {year}; se utiliza NetCDF oficial.', flush=True)
        return download_monthly_netcdf(year, directory)
    match = re.search(r'Float64 time\[time = (\d+)\]', dds)
    if not match or int(match.group(1)) < 1:
        raise ValueError(f'NOAA year {year} has no published months')
    query = query.replace('[0:1:11]', f'[0:1:{int(match.group(1)) - 1}]', 1)
    url = f'{PSL}/pottmp.{year}.nc.ascii?{query}'
    try:
        response = get(url)
    except requests.RequestException:
        print(f'THREDDS no disponible para {year}; se utiliza NetCDF oficial.', flush=True)
        return download_monthly_netcdf(year, directory)
    arrays = parse_ascii(response.text)
    if any(not month.startswith(f'{year}-') for month in arrays['months']):
        raise ValueError('NOAA year and downloaded dates disagree')
    save_cache(path, arrays, {'source_url': url, 'source_sha256': sha256(response.content).hexdigest(),
                            'product': 'GODAS monthly potential temperature', 'units': 'degree_Celsius'})
    print(f'Mensual {year}: {len(arrays["months"])} meses', flush=True)
    return path


def download_monthly_netcdf(year: int, directory: Path) -> Path:
    """Fallback during THREDDS outages; keep only the regional array on disk."""
    from netCDF4 import Dataset, num2date
    url = f'https://downloads.psl.noaa.gov/Datasets/godas/pottmp.{year}.nc'
    response = get(url)
    if not response.content.startswith((b'\x89HDF', b'CDF')):
        raise ValueError('NOAA annual download is not a NetCDF file')
    # The HDF5/netCDF C libraries are not thread safe in this installation.
    with NETCDF_LOCK:
        with Dataset(f'godas-{year}.nc', memory=response.content) as ds:
            if getattr(ds['pottmp'], 'units', None) != 'K':
                raise ValueError('NOAA annual temperature unit must be kelvin')
            if getattr(ds['time'], 'avg_period', None) != '0000-01-00 00:00:00':
                raise ValueError('NOAA annual source is not a monthly mean')
            lat = np.asarray(ds['lat'][:])
            lon = np.asarray(ds['lon'][:])
            depth = np.asarray(ds['level'][:])
            iy = np.flatnonzero((lat >= -10) & (lat <= 0))
            ix = np.flatnonzero((lon >= 270) & (lon <= 280))
            iz = np.flatnonzero(depth <= 303)
            values = ds['pottmp'][:, iz, iy, ix]
            temperature = np.ma.filled(values, np.nan).astype('float32') - 273.15
            months = np.array([x.strftime('%Y-%m') for x in
                               num2date(ds['time'][:], ds['time'].units)])
            arrays = {'temperature': temperature, 'depth': depth[iz], 'lat': lat[iy],
                      'lon': lon[ix], 'months': months}
    if temperature.shape != (len(months), 26, 30, 10) or not np.isfinite(temperature).any():
        raise ValueError('Unexpected NOAA annual volume dimensions')
    if any(not month.startswith(f'{year}-') for month in months):
        raise ValueError('NOAA annual filename and time coordinates disagree')
    if np.nanmin(temperature) < -10 or np.nanmax(temperature) > 45:
        raise ValueError('NOAA annual temperature outside physical bounds')
    path = directory / 'monthly' / f'{year}.npz'
    save_cache(path, arrays, {'source_url': url, 'source_sha256': sha256(response.content).hexdigest(),
                            'transport': 'annual NetCDF fallback; only regional volume retained',
                            'product': 'GODAS monthly potential temperature', 'units': 'degree_Celsius'})
    print(f'Mensual {year}: {len(months)} meses (NetCDF)', flush=True)
    return path


def decode_pentad(payload: bytes, expected_date: str | None = None) -> dict:
    import eccodes
    grids = []
    depths = []
    offset = 0
    lat = lon = None
    while offset < len(payload):
        if payload[offset:offset + 4] != b'GRIB':
            raise ValueError('Invalid NOAA GRIB record signature')
        size = int.from_bytes(payload[offset + 4:offset + 7], 'big')
        if size < 12 or offset + size > len(payload) or payload[offset + size - 4:offset + size] != b'7777':
            raise ValueError('Incomplete NOAA GRIB record')
        handle = eccodes.codes_new_from_message(payload[offset:offset + size])
        try:
            internal_date = str(eccodes.codes_get(handle, 'dataDate'))
            if expected_date is not None and internal_date != expected_date:
                raise ValueError('GODAS filename and internal date disagree')
            checks = {'edition': 1, 'indicatorOfParameter': 13, 'dataTime': 0,
                      'timeRangeIndicator': 7, 'P1': 4, 'P2': 0,
                      'unitOfTimeRange': 2, 'numberIncludedInAverage': 5}
            if any(eccodes.codes_get(handle, key) != value for key, value in checks.items()):
                raise ValueError('GODAS GRIB does not represent a five-day temperature mean')
            depth = eccodes.codes_get(handle, 'level')
            values = eccodes.codes_get_values(handle)
            grid_checks = {'Ni': 360, 'Nj': 418, 'iScansNegatively': 0,
                           'jScansPositively': 1, 'jPointsAreConsecutive': 0}
            if any(eccodes.codes_get(handle, key) != value for key, value in grid_checks.items()):
                raise ValueError('Unexpected GODAS pentad horizontal grid')
            first_lat = eccodes.codes_get(handle, 'latitudeOfFirstGridPointInDegrees')
            last_lat = eccodes.codes_get(handle, 'latitudeOfLastGridPointInDegrees')
            first_lon = eccodes.codes_get(handle, 'longitudeOfFirstGridPointInDegrees')
            last_lon = eccodes.codes_get(handle, 'longitudeOfLastGridPointInDegrees')
            if not np.allclose([first_lat, last_lat, first_lon, last_lon],
                               [-74.5, 64.499, 0.5, 359.5], atol=1e-6, rtol=0):
                raise ValueError('Unexpected GODAS pentad grid endpoints')
            # GRIB1 stores j increment rounded to .333 degrees; using it across
            # 418 rows accumulates ~.14 degrees of error. Endpoints + row count
            # reproduce NOAA PSL's published coordinate axis without resampling.
            lats = np.repeat(np.linspace(first_lat, last_lat, 418), 360)
            lons = np.tile(np.linspace(first_lon, last_lon, 360), 418)
            mask = (lats >= -10) & (lats <= 0) & (lons >= 270) & (lons <= 280)
            region_lats, region_lons = np.unique(lats[mask]), np.unique(lons[mask])
            selected = np.full((len(region_lats), len(region_lons)), np.nan)
            iy = np.searchsorted(region_lats, lats[mask])
            ix = np.searchsorted(region_lons, lons[mask])
            missing = eccodes.codes_get(handle, 'missingValue')
            selected[iy, ix] = np.where(values[mask] == missing, np.nan, values[mask] - 273.15)
            if not np.isfinite(selected).any():
                raise ValueError('NOAA pentad has no valid Niño 1+2 temperature')
            if np.nanmin(selected) < -10 or np.nanmax(selected) > 45:
                raise ValueError('NOAA pentad temperatures are outside physical bounds')
            if lat is not None and (not np.array_equal(lat, region_lats) or not np.array_equal(lon, region_lons)):
                raise ValueError('GODAS pentad coordinate grids differ by depth')
            lat, lon = region_lats, region_lons
            grids.append(selected)
            depths.append(depth)
        finally:
            eccodes.codes_release(handle)
        offset += size
    if depths != [5, 15, 25, 35, 45, 55, 65, 75, 85, 95, 105, 115, 125, 135, 145,
                  155, 165, 175, 185, 195, 205, 215, 225, 238, 262, 303]:
        raise ValueError('Unexpected NOAA pentad temperature depth levels')
    return {'temperature': np.array(grids, dtype='float32')[None, ...],
            'depth': np.array(depths), 'lat': lat, 'lon': lon}


def download_pentads(directory: Path = ROOT / 'data', year=None, count=3, refresh=True) -> list[Path]:
    year = year or datetime.now().year
    listing = get(f'{PENTAD}/{year}/').text
    dates = sorted(set(re.findall(r'godas\.P\.(\d{8})\.grb["<]', listing)))
    if not dates:
        raise ValueError('NOAA pentad directory does not contain valid published files')
    cached_dates = sorted(path.stem for path in (directory / 'pentad').glob('*.npz')
                          if re.fullmatch(r'\d{8}', path.stem))
    targets = set(dates[-count:])
    if cached_dates:
        targets.update(date for date in dates if date > cached_dates[-1])
    paths = []
    for date in sorted(targets):
        path = directory / 'pentad' / f'{date}.npz'
        if path.exists() and not refresh:
            paths.append(path)
            continue
        url = f'{PENTAD}/{year}/godas.P.{date}.grb'
        inventory = get(url + '.inv').text
        start, end = selected_pot_range(inventory)
        response = get(url, headers={'Range': f'bytes={start}-{end}'})
        if response.status_code != 206 or len(response.content) != end - start + 1:
            raise ValueError('NOAA did not honor partial GRIB download')
        arrays = decode_pentad(response.content, expected_date=date)
        end_date = datetime.strptime(date, '%Y%m%d')
        start_date = end_date - timedelta(days=4)
        arrays = {**arrays, 'start': np.array([start_date.strftime('%Y-%m-%d')]),
                  'end': np.array([end_date.strftime('%Y-%m-%d')])}
        save_cache(path, arrays, {'source_url': url, 'inventory_url': url + '.inv',
                                'byte_range': [start, end], 'source_sha256': sha256(response.content).hexdigest(),
                                'product': 'GODAS pentad potential temperature', 'units': 'degree_Celsius',
                                'period_start': str(arrays['start'][0]), 'period_end': str(arrays['end'][0])})
        print(f'Pentada {date}', flush=True)
        paths.append(path)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start-year', type=int, default=1980)
    parser.add_argument('--end-year', type=int, default=datetime.now().year)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--monthly-transport', choices=('ascii', 'download'), default='ascii')
    parser.add_argument('--skip-pentads', action='store_true')
    parser.add_argument('--download-only', action='store_true')
    args = parser.parse_args()
    if not 1980 <= args.start_year <= args.end_year <= datetime.now().year:
        parser.error('Years must be ordered between 1980 and the current year')
    years = range(args.start_year, args.end_year + 1)
    with ThreadPoolExecutor(max_workers=max(1, min(args.workers, 4))) as pool:
        list(pool.map(lambda year: download_monthly(year, refresh=year >= datetime.now().year - 1,
                                                   transport=args.monthly_transport), years))
    if not args.skip_pentads:
        download_pentads()
    if not args.download_only:
        from indice import build_database
        build_database(ROOT)


if __name__ == '__main__':
    main()
