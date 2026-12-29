"""Select observed station rain before sending bounded factual context to the model."""
import calendar
from collections import defaultdict
from datetime import date, timedelta
import math
import re
import unicodedata

MONTHS=('enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre').split()

def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(value).lower()) if not unicodedata.combining(c))

def numeric(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)

def mentioned(text,name):
    return bool(name) and bool(re.search(r'(?<!\w)'+re.escape(norm(name))+r'(?!\w)',text))

def _named_period(text, latest, publication):
    span=re.search(r'(\d{1,2})\s+(?:al|hasta(?:\s+el)?)\s+(\d{1,2})\s+(?:de\s+)?('+'|'.join(MONTHS)+r')(?:\s+(?:de\s+)?(\d{4}))?',text)
    if span:
        year=int(span[4]) if span[4] else latest.year
        return date(year,MONTHS.index(span[3])+1,int(span[1])),date(year,MONTHS.index(span[3])+1,int(span[2])),'explicit_range'
    if 'este ano' in text or 'ano actual' in text:
        start=publication.replace(month=1,day=1)
        return start,max(start,publication-timedelta(days=1)),'publication_current_year'
    if 'ano pasado' in text:
        return date(publication.year-1,1,1),date(publication.year-1,12,31),'publication_previous_year'
    if 'mes pasado' in text:
        end=publication.replace(day=1)-timedelta(days=1)
        return end.replace(day=1),end,'publication_previous_month'
    if 'semana pasada' in text:
        end=publication-timedelta(days=publication.weekday()+1)
        return end-timedelta(days=6),end,'publication_previous_monday_sunday'
    if 'ultima semana' in text:
        return latest-timedelta(days=6),latest,'latest_observation_relative_seven_days'
    plain_span=re.search(r'(?:del?|desde(?:\s+el)?)\s+(\d{1,2})\s+(?:al|hasta(?:\s+el)?)\s+(\d{1,2})\b',text)
    if plain_span:
        return latest.replace(day=int(plain_span[1])),latest.replace(day=int(plain_span[2])),'explicit_days_of_latest_available_month'
    if 'este mes' in text or 'mes actual' in text:
        start=publication.replace(day=1)
        return start,max(start,publication-timedelta(days=1)),'publication_current_month'
    return None

def _exact_period(text, latest):
    exact=[]
    for value in re.findall(r'\b\d{4}-\d{2}-\d{2}\b',text):
        exact.append(date.fromisoformat(value))
    for day,month,year in re.findall(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b',text):
        exact.append(date(int(year),int(month),int(day)))
    for day,month,year in re.findall(r'\b(\d{1,2})\s+(?:de\s+)?('+'|'.join(MONTHS)+r')(?:\s+(?:de\s+)?(\d{4}))?',text):
        exact.append(date(int(year) if year else latest.year,MONTHS.index(month)+1,int(day)))
    if exact:
        comparison='compar' in text or bool(re.search(r'\b(vs|versus)\b',text))
        if comparison and len(set(exact))>2:
            raise ValueError('Compara dos fechas por consulta para conservar su detalle.')
        return min(exact),max(exact),'explicit_date_comparison' if comparison and len(set(exact))==2 else 'explicit_date'
    return None

def _remaining_period(text, latest, publication):
    if 'anteayer' in text:
        target=publication-timedelta(days=2)
        return target,target,'publication_relative'
    if re.search(r'\bayer\b',text):
        target=publication-timedelta(days=1)
        return target,target,'publication_relative'
    last=re.search(r'ultimos?\s+(\d+)\s+dias?',text)
    if last:
        count=int(last[1])
        if not 1<=count<=366:
            raise ValueError('Solicita entre 1 y 366 dias.')
        return latest-timedelta(days=count-1),latest,'latest_observation_relative'
    month=next((m for m in MONTHS if mentioned(text,m)),None)
    if month:
        year=re.search(r'\b(20\d{2}|19\d{2})\b',text)
        year=int(year[1]) if year else latest.year-(MONTHS.index(month)+1>latest.month)
        number=MONTHS.index(month)+1
        start=date(year,number,1)
        end=date(year,number,calendar.monthrange(year,number)[1])
        return start,min(end,latest) if start<=latest else end,'calendar_month'
    year=re.search(r'\b(?:ano\s+|en\s+)(20\d{2}|19\d{2})\b',text)
    if year:
        start=date(int(year[1]),1,1)
        end=date(int(year[1]),12,31)
        return start,min(end,latest) if start<=latest else end,'calendar_year'
    day=re.search(r'\b(?:dia|el)\s+(\d{1,2})\b',text)
    if day:
        target=latest.replace(day=int(day[1]))
        return target,target,'explicit_day_of_latest_month'
    return latest,latest,'latest_available_observation'

def requested_period(text, latest, publication):
    text=text.split('pregunta de seguimiento:')[-1]
    return (_named_period(text,latest,publication) or _exact_period(text,latest)
            or _remaining_period(text,latest,publication))

def day_summary(stations,records,details):
    values={sid:(value,quality) for sid,value,quality in records if sid in stations}
    valid={sid:value for sid,(value,_) in values.items() if numeric(value)}
    traces=sum(value is None and quality=='trace' for value,quality in values.values())
    def extreme(function):
        if not valid: return None
        sid=function(valid,key=valid.get)
        return {'station_id':sid,'station_name':stations[sid]['name'],'value_mm':valid[sid]}
    result={'mean_mm':sum(valid.values())/len(valid) if valid else None,
            'numeric_station_count':len(valid),'inventory_station_count':len(stations),
            'trace_station_count':traces,'missing_numeric_station_count':len(stations)-len(valid),
            'minimum':extreme(min),'maximum':extreme(max)}
    if details:
        result['stations']=[{'station_id':sid,'name':info['name'],'precipitation_mm':values.get(sid,(None,None))[0],
                              'quality':values.get(sid,(None,None))[1]} for sid,info in stations.items()]
    return result

def interval_summary(stations,by_day,days,details=False):
    values=defaultdict(list)
    for rows in by_day.values():
        for sid,value,quality in rows:
            if sid in stations and numeric(value): values[sid].append(value)
    complete=[sum(rows) for rows in values.values() if len(rows)==days]
    observations=[(day,sid,value) for day,rows in by_day.items() for sid,value,_ in rows if sid in stations and numeric(value)]
    def extreme(function):
        if not observations: return None
        day,sid,value=function(observations,key=lambda item:item[2])
        return {'date':day,'station_id':sid,'station_name':stations[sid]['name'],'value_mm':value}
    totals=[{'station_id':sid,'station_name':info['name'],
             'observed_accumulated_mm':sum(values[sid]) if values[sid] else None,
             'numeric_days':len(values[sid]),'expected_days':days,
             'coverage_ratio':len(values[sid])/days,'complete':len(values[sid])==days}
            for sid,info in stations.items()]
    available=[row for row in totals if row['observed_accumulated_mm'] is not None]
    complete_totals=[row for row in available if row['complete']]
    def accumulated(function,rows):
        return function(rows,key=lambda row:row['observed_accumulated_mm']) if rows else None
    return {'station_accumulations':totals if details else None,
            'maximum_observed_accumulation':accumulated(max,available),
            'minimum_observed_accumulation':accumulated(min,available),
            'maximum_complete_accumulation':accumulated(max,complete_totals),
            'minimum_complete_accumulation':accumulated(min,complete_totals),
            'maximum_observation':extreme(max),'minimum_observation':extreme(min),'complete_station_count':len(complete),'inventory_station_count':len(stations),
            'mean_complete_station_accumulated_mm':sum(complete)/len(complete) if complete else None,
            'partial_station_count':sum(len(rows)<days for rows in values.values()),
            'method':'Acumulado solo para estaciones con cantidad numerica todos los dias; no total geografico.'}

def _select_stations(source,text,names,region_ids):
    all_stations=source.get('stations',{})
    # A department name does not imply its namesake city or station.
    departments={s['department'] for s in all_stations.values()}
    selected_ids={sid for sid,s in all_stations.items()
                  if mentioned(text,sid) or (mentioned(text,s['name']) and
                  (norm(s['name']) not in {norm(d) for d in departments} or 'estacion' in text))}
    candidates=set(selected_ids)
    if names:
        selected_ids={sid for sid in selected_ids if all_stations[sid]['department'] in names}
    elif region_ids:
        selected_ids={sid for sid in selected_ids if all_stations[sid]['region'] in region_ids}
    if candidates and not selected_ids:
        return None,selected_ids
    stations={sid:s for sid,s in all_stations.items() if
              (sid in selected_ids if selected_ids else
               s['department'] in names if names else s['region'] in region_ids if region_ids else True)}
    return stations,selected_ids

def _selected_days(data,source,stations,first,last,anchor):
    all_stations=source.get('stations',{})
    by_day=defaultdict(list)
    for sid,day,value,quality in source.get('rows',[]):
        if sid in stations and first.isoformat()<=day<=last.isoformat():
            by_day[day].append((sid,value,quality))
    groups={name:{sid:s for sid,s in stations.items() if s['department']==name}
            for name in sorted({s['department'] for s in stations.values()})}
    weights=data.get('metadata',{}).get('spatial_weights',{})
    days=[]
    offsets=[0,(last-first).days] if anchor=='explicit_date_comparison' else range((last-first).days+1)
    for offset in offsets:
        day=(first+timedelta(days=offset)).isoformat()
        summaries={name:day_summary(members,by_day[day],len(groups)==1 and first==last)
                   for name,members in groups.items()}
        regions={}
        for region in {s['region'] for s in stations.values()}:
            members={s['department'] for s in all_stations.values() if s['region']==region}
            complete=all(name in summaries and summaries[name]['mean_mm'] is not None and numeric(weights.get(name)) for name in members)
            regions[region]={'mean_mm':sum(summaries[n]['mean_mm']*weights[n] for n in members) if complete else None,
                             'method':'Pesos originales; sin renormalizar departamentos faltantes.'}
        days.append({'date':day,'departments':summaries,'regions':regions})
    return days,groups,by_day

def _daily_result(source,selected_ids,latest,first,last,anchor,days,groups,by_day):
    compact={}
    if len(days)>31:
        columns=['date','mean_mm','numeric_station_count','inventory_station_count','trace_station_count']
        compact={name:{'columns':columns,'rows':[[day['date'],*[day['departments'][name][key] for key in columns[1:]]] for day in days]} for name in groups}
    return {'department_series':compact,'available':True,'source':source.get('source','SENAMHI'),'source_url':source.get('source_url'),
            'unit':'mm','measurement':'Precipitacion diaria observada por estacion, no anomalia.',
            'start':first.isoformat(),'end':last.isoformat(),'latest_available_date':latest.isoformat(),
            'time_selection':anchor,'selected_station_ids':sorted(selected_ids),'days':days if not compact else [],
            'interval_departments':{} if anchor=='explicit_date_comparison' else {name:interval_summary(members,by_day,len(days),len(groups)==1 and first!=last) for name,members in groups.items()},
            'interpretation':'Media aritmetica de estaciones con cantidad numerica; no es total de una ciudad o departamento. Faltantes y trazas no equivalen a cero. No sumar estaciones ni multiplicar medias de cobertura variable para inventar acumulados.'}

def daily_rain_context(data,text,filters,names,region_ids):
    source=data.get('rain_daily_observations')
    if not source: return None
    text=norm(text)
    stations,selected_ids=_select_stations(source,text,names,region_ids)
    if stations is None:
        return {'available':False,'reason':'La estacion solicitada no coincide con la geografia indicada.','unit':'mm'}
    reported=[row[1] for row in source.get('rows',[]) if row[0] in stations and
              (numeric(row[2]) or row[3]=='trace')]
    if not reported:
        return {'available':False,'reason':'No hay observaciones diarias para la seleccion.','unit':'mm'}
    latest=date.fromisoformat(max(reported))
    publication=date.fromisoformat(data['generated_on'])
    first,last,anchor=requested_period(text,latest,publication)
    if first>last:
        raise ValueError('El inicio debe ser anterior al fin.')
    if (last-first).days>366:
        raise ValueError('Solicita un intervalo de hasta 366 dias para el detalle diario.')
    days,groups,by_day=_selected_days(data,source,stations,first,last,anchor)
    return _daily_result(source,selected_ids,latest,first,last,anchor,days,groups,by_day)
