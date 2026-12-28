"""Validate PPT color estimates against coincident NOAA equatorial pentads.

Run from project root: python -m SST.calibrar_avance
No fitted correction is applied to the dashboard by this validation script.
"""
from __future__ import annotations
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import numpy as np
from PIL import Image
from netCDF4 import Dataset, num2date
from SST.digitalizar import aggregate_pixels
from SST.indice import depth_weights

ROOT=Path(__file__).resolve().parent
SOURCE='https://ftp.cpc.ncep.noaa.gov/godas/pentad_PacEQ/GODAS_pentad_EQ_anom_2026.nc'


def color_error(reference, lower, upper):
    """Censored color intervals have interval error, never point residuals."""
    distance=max(0., (lower-reference) if lower is not None else 0.,
                 (reference-upper) if upper is not None else 0.)
    midpoint=(lower+upper)/2 if lower is not None and upper is not None else None
    return {'point_error':None if midpoint is None else midpoint-reference,
            'interval_distance':distance}


def numeric_layers(values,depth,latitude,longitude,indices,latitude_band):
    """Fixed 90W-80W centers and linear 50m integration, equal-time mean.

    latitude_band=0 selects the exact equator. Band=5 uses trapezoidal latitude
    support clipped at 5S/5N and cosine-area weighting. No latitude fit.
    """
    values=np.asarray(values,dtype=float)
    depth=np.asarray(depth,dtype=float);latitude=np.asarray(latitude,dtype=float)
    longitude=np.asarray(longitude,dtype=float)
    if values.shape!=(values.shape[0],len(depth),len(latitude),len(longitude)):
        raise ValueError('Incompatible reference grid')
    lon=(longitude>=270)&(longitude<280)
    if lon.sum()!=10 or not np.allclose(longitude[lon],np.arange(270.5,280)):
        raise ValueError('Expected ten one-degree cells covering 90W-80W')
    if latitude_band==0:
        lat=latitude==0;weights=np.ones(1)
    elif latitude_band==5:
        lat=(latitude>=-5)&(latitude<=5)
        lats=latitude[lat]
        if not np.allclose(lats,np.arange(-5,6)):
            raise ValueError('Expected latitude nodes -5 through 5')
        widths=np.ones(len(lats));widths[[0,-1]]=.5
        weights=widths*np.cos(np.deg2rad(lats))
    else:raise ValueError('Unsupported latitude support')
    selected=values[np.asarray(indices)][:,:,lat][:,:,:,lon]
    result=[]
    for top in range(0,300,50):
        w=depth_weights(depth,top,top+50);active=w>0
        complete=np.isfinite(values[:,active][:,:,lat][:,:,:,lon]).all(axis=(0,1))
        if not complete.any():
            raise ValueError('No fixed complete ocean support')
        integrated=np.sum(np.where(np.isfinite(selected[:,active]),selected[:,active],0)*w[active][None,:,None,None],axis=1)
        area=weights[:,None]*np.ones((int(lat.sum()),int(lon.sum())))*complete
        result.append(float(np.sum(integrated*area)/area.sum()/len(indices)))
    return result


def summarize(rows):
    errors=np.array([r['point_error'] for r in rows if r['point_error'] is not None])
    distances=np.array([r['interval_distance'] for r in rows])
    return {'point_count':len(errors),'censored_count':len(rows)-len(errors),
            'mae':float(np.mean(abs(errors))) if len(errors) else None,
            'rmse':float(np.sqrt(np.mean(errors**2))) if len(errors) else None,
            'bias_estimate_minus_reference':float(np.mean(errors)) if len(errors) else None,
            'interval_coverage':float(np.mean(distances<=1e-12)),
            'mean_interval_distance':float(np.mean(distances))}


def raster_layers(image,frame):
    left,top,right,bottom=frame
    boundary=left+(270-130)/150*(right-left)
    # Same original-raster support as the current advance: exclude plot frame,
    # 4px blank right margin, and outer 2px antialiasing. Report this omission.
    xs=np.arange(int(np.floor(boundary)),right-4)
    ys=np.arange(top+2,bottom-1)
    xw=np.maximum(0,np.minimum(xs+1,right)-np.maximum(xs,boundary))
    layers=[]
    for z in range(0,300,50):
        a=top+z/300*(bottom-top);b=top+(z+50)/300*(bottom-top)
        yw=np.maximum(0,np.minimum(ys+1,b)-np.maximum(ys,a))
        weights=yw[:,None]*xw[None,:]
        row=aggregate_pixels(image[np.ix_(ys,xs)],weights)
        layers.append({**row,'coverage_requested':float(weights.sum()/((right-boundary)*(b-a))*row['coverage_classified'])})
    return layers


def matched_reference(values,depth,latitude,longitude,indices,band,image,frame,top):
    """Bilinear numeric field on exactly the classified raster support."""
    from SST.digitalizar import COLORS
    latitude=np.asarray(latitude);depth=np.asarray(depth);longitude=np.asarray(longitude)
    lat=(latitude==0) if band==0 else ((latitude>=-5)&(latitude<=5))
    widths=np.ones(int(lat.sum()))
    if band==5:widths[[0,-1]]=.5
    latweights=widths*np.cos(np.deg2rad(latitude[lat]))
    grid=np.mean(values[np.asarray(indices)][:,:,lat],axis=0)
    fixed=np.isfinite(values[:,:,lat]).all(axis=0)
    weights=latweights[None,:,None]*fixed
    den=weights.sum(axis=1)
    field=np.divide(np.sum(np.where(np.isfinite(grid),grid,0)*weights,axis=1),den,
                    out=np.full_like(den,np.nan),where=den>0)
    left,y0,right,bottom=frame
    boundary=left+140/150*(right-left)
    xs=np.arange(int(np.floor(boundary)),right-4);ys=np.arange(y0+2,bottom-1)
    xcenters=(np.maximum(xs,boundary)+np.minimum(xs+1,right))/2
    pixel_lon=130+(xcenters-left)/(right-left)*150
    a=y0+top/300*(bottom-y0);b=y0+(top+50)/300*(bottom-y0)
    ycenters=(np.maximum(ys,a)+np.minimum(ys+1,b))/2
    pixel_depth=(ycenters-y0)/(bottom-y0)*300
    along=np.array([np.interp(pixel_lon,longitude,row) for row in field])
    sampled=np.array([np.interp(pixel_depth,depth,along[:,i]) for i in range(len(xs))]).T
    pixels=image[np.ix_(ys,xs)]
    classified=np.linalg.norm(pixels[:,:,None,:]-COLORS,axis=-1).min(axis=-1)<=24
    xw=np.maximum(0,np.minimum(xs+1,right)-np.maximum(xs,boundary))
    a=y0+top/300*(bottom-y0);b=y0+(top+50)/300*(bottom-y0)
    yw=np.maximum(0,np.minimum(ys+1,b)-np.maximum(ys,a))
    area=yw[:,None]*xw[None,:]*classified
    if not np.isfinite(sampled[area>0]).all():raise ValueError('Missing matched numeric reference')
    return float(np.sum(np.where(area>0,sampled,0)*area)/area.sum())


def run(directory=ROOT/'calibracion'):
    directory=Path(directory)
    source=directory/'fuentes/GODAS_pentad_EQ_anom_2026.nc'
    raster=directory/'fuentes/ppt_subsurface_17.png'
    if sha256(raster.read_bytes()).hexdigest()!='d86bb66c7388a08f077371d810a25a10cbcef228ba575ec95a8061d4048460c5':
        raise ValueError('New companion image requires verified axes and dates')
    with Dataset(source) as d:
        dates=[str(t)[:10] for t in num2date(d['time'][:],d['time'].units,calendar=d['time'].calendar)]
        values=np.asarray(d['tempanom'][:],dtype=float)
        values=np.where((values<-100)|(values>100),np.nan,values)
        depth=np.array(d['lev'][:]);lat=np.array(d['lat'][:]);lon=np.array(d['lon'][:])
        attributes={key:{a:str(v.getncattr(a)) for a in v.ncattrs()} for key,v in d.variables.items()}
    image=np.array(Image.open(raster).convert('RGB'))
    if image.shape!=(800,618,3):raise ValueError('Unexpected companion raster dimensions')
    rows=[]
    for center,frame,split in [('2026-08-26',(72,72,545,203),'training'),('2026-09-10',(72,240,545,371),'held_out')]:
        index=dates.index(center);indices=[index-1,index,index+1]
        estimates=raster_layers(image,frame)
        for band,label in [(0,'equator_0deg_conditional'),(5,'5S_5N_sensitivity')]:
            reference=numeric_layers(values,depth,lat,lon,indices,band)
            for i,(estimate,truth) in enumerate(zip(estimates,reference)):
                row={'center':center,'split':split,'latitude_support':label,
                     'depth_from_m':i*50,'depth_to_m':(i+1)*50,
                     'reference':truth,'estimate':estimate['value'],
                     'estimate_kind':estimate['estimate_kind'],
                     'lower':estimate['lower_bound'],'upper':estimate['upper_bound'],
                     'coverage_requested':estimate['coverage_requested'],
                     'source_dates':','.join(dates[k] for k in indices),
                     **color_error(truth,estimate['lower_bound'],estimate['upper_bound'])}
                matched=matched_reference(values,depth,lat,lon,indices,band,image,frame,i*50)
                row['matched_reference']=matched
                row.update({'matched_'+k:v for k,v in color_error(matched,estimate['lower_bound'],estimate['upper_bound']).items()})
                rows.append(row)
    metrics={}
    for label in ('equator_0deg_conditional','5S_5N_sensitivity'):
        for split in ('training','held_out'):
            selected=[r for r in rows if r['latitude_support']==label and r['split']==split]
            metrics[label+'_'+split]=summarize(selected)
        training=metrics[label+'_training']
        bias=training['bias_estimate_minus_reference']
        held=[r for r in rows if r['latitude_support']==label and r['split']=='held_out' and r['point_error'] is not None]
        corrected=[r['point_error']-bias for r in held]
        metrics[label+'_offset_candidate']={'offset_to_add':-bias,'held_out_mae':float(np.mean(np.abs(corrected))),
                    'held_out_rmse':float(np.sqrt(np.mean(np.array(corrected)**2))),
                    'adopted':False,'reason':'Latitude and anomaly-reference metadata of numeric file do not independently establish identity with PPT. Two dates are insufficient for robust calibration; retain unadjusted color intervals and saturation bounds.'}
    for label in ('equator_0deg_conditional','5S_5N_sensitivity'):
        for split in ('training','held_out'):
            chosen=[{'point_error':r['matched_point_error'],'interval_distance':r['matched_interval_distance']}
                    for r in rows if r['latitude_support']==label and r['split']==split]
            metrics[label+'_matched_'+split]=summarize(chosen)
        bias=metrics[label+'_matched_training']['bias_estimate_minus_reference']
        errors=np.array([r['matched_point_error']-bias for r in rows if r['latitude_support']==label and r['split']=='held_out' and r['matched_point_error'] is not None])
        metrics[label+'_matched_offset_candidate']={'offset_to_add':-bias,'held_out_mae':float(np.mean(abs(errors))),'held_out_rmse':float(np.sqrt(np.mean(errors**2))),'adopted':False,'reason':'Conditional metadata and only two dates; no production correction.'}
    report={'created_at':datetime.now(timezone.utc).isoformat(),'source_url':SOURCE,
            'reference_ppt_sha256':'497e7acf30502aa4463a23a20b1e9fe25d2f3a76ca551ac0f96b1c5382f9163d',
            'source_sha256':sha256(source.read_bytes()).hexdigest(),
            'raster_sha256':sha256(raster.read_bytes()).hexdigest(),
            'numeric_first_date':dates[0],'numeric_last_date':dates[-1],
            'source_attributes':attributes,'metrics':metrics,
            'correction_applied':False,
            'limitations':['PPT is a section, not regional Nino1+2.',
             'Numeric file has no anomaly units or climatology attribute. Level says millibar although nodes match GODAS depth grid; treated as depth meters conditionally.',
             'ENSO diagnostic figure4 documents 1991-2020 pentad reference; this does not independently certify the unlabelled NetCDF.',
             'Equator and 5S-5N compared separately, never selected by goodness of fit.',
             'Colors give interval bounds of classified support, not full-region confidence intervals.',
             'Saturated colors excluded from bias/MAE/RMSE; interval coverage is diagnostic only.',
             'Triple-pentad means are not monthly means. No October numeric value inferred from September data.']}
    (directory/'validacion.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    with (directory/'comparacion.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    return report

if __name__=='__main__':print(json.dumps(run()['metrics'],indent=2))
