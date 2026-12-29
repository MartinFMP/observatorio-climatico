"""Dashboard de anomalías de lluvia PISCO V3.

Ejecutar: python Dashboard.py
La preparación de PISCO permanece en su carpeta: preparar_dashboard.py.
Reutiliza el CSS de 99_Dashboard_template_html.py sin ejecutar la plantilla.
"""
from __future__ import annotations

import argparse
import ast
import base64
import csv
import hashlib
import html as html_module
from datetime import date, datetime, timedelta
import json
import math
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from plotly.offline import get_plotlyjs
from paita_imarpe import load_paita_web
from SST.cargar import load_index
from SST.animacion import load_animation
from Caudales.actualizar import load_caudales
from Caudales.geografia.construir import load_geography
from SST.global_sst import load_global_sst
from SST.costa_imarpe import load_coastal_imarpe
from rain_daily import to_daily_rainfall
from rain_weekly import load_rain_weekly

HERE = Path(__file__).resolve().parent
DATA_PATH = HERE / 'data' / 'pisco_v3' / 'dashboard_pisco_v3_indicadores.json'
OUTPUT_PATH = HERE / 'Dashboard.html'
ATSM_PATH = HERE / 'data' / 'atsm' / 'dashboard_atsm.json'
ATSM_CURRENT_PATH = ATSM_PATH.with_name('dashboard_atsm_actual.json')
RAIN_DIRECTORY = HERE / 'data' / 'lluvias_actuales' / 'senamhi'
REGIONAL_PATH = HERE / 'tests' / 'fixtures' / 'serie_figura_lluvias.csv'
EVENTS = ('1982/83', '1997/98', '2023/24', '2016/17')


def validate_sst(payload: dict) -> None:
    """Keep absolute SST, reference and anomaly publication windows consistent."""
    if 'sst' not in payload:
        return  # Older snapshots remain readable until the NOAA refresh runs.
    levels = payload['sst']
    window = levels['calendar_nino12']
    if len(window['months']) != 21 or len(levels['climatology']) != 21:
        raise ValueError('Ventana TSM incompleta')
    series = [levels['climatology'], *[window['series'][event] for event in EVENTS]]
    if any(len(values) != 21 or any(not math.isfinite(v) for v in values) for values in series):
        raise ValueError('TSM o promedio NOAA inválido')
    for row in payload['rows'] + payload['chart_rows']:
        for key in ('sst_value', 'baseline_value'):
            value = row[key]
            if (value is None) != (row['status'] == 'missing'):
                raise ValueError('Estado TSM inconsistente')
            if value is not None and not math.isfinite(value):
                raise ValueError('TSM no finita')
        if row['value'] is not None and not math.isclose(
                row['sst_value'] - row['baseline_value'], row['value'], abs_tol=0.02):
            raise ValueError('TSM y anomalía NOAA inconsistentes')


def load_current_atsm(source: Path = ATSM_CURRENT_PATH) -> dict:
    """Validate the publication snapshot before embedding the current table."""
    payload = json.loads(source.read_text(encoding='utf-8'))
    try:
        cutoff = date.fromisoformat(payload['as_of'])
        months = [row['month'] for row in payload['rows']]
        if not months or months != sorted(set(months)):
            raise ValueError('Meses vacíos o duplicados')
        chart_months = [row['month'] for row in payload['chart_rows']]
        if not chart_months or chart_months != sorted(set(chart_months)):
            raise ValueError('Meses del gráfico vacíos o duplicados')
        for row in payload['rows'] + payload['chart_rows']:
            month = date.fromisoformat(row['month'] + '-01')
            if month > cutoff or row['status'] not in ('monthly', 'weekly', 'missing'):
                raise ValueError('Fecha o estado inválido')
            if row['value'] is not None and not math.isfinite(row['value']):
                raise ValueError('Anomalía inválida')
            if (row['value'] is None) != (row['status'] == 'missing'):
                raise ValueError('Estado inconsistente')
            if row['status'] != 'missing':
                if date.fromisoformat(row['through']) > cutoff:
                    raise ValueError('Cierre futuro')
                current = month.strftime('%Y-%m') == cutoff.strftime('%Y-%m')
                if row['status'] == 'monthly' and current:
                    raise ValueError('Frecuencia mensual incorrecta')
                if row['status'] == 'weekly' and row['week_count'] < 1:
                    raise ValueError('Semanas vacías')
                if row['status'] == 'weekly' and (
                        date.fromisoformat(row['through']) - timedelta(days=3)).strftime('%Y-%m') != row['month']:
                    raise ValueError('Semana de otro mes NOAA')
        validate_sst(payload)
        other = payload.get('other_indices', {}).get('nino34')
        if other is not None:
            validate_sst(other)
            if other['as_of'] != payload['as_of'] or other['index'] != 'Niño 3.4':
                raise ValueError('Región Niño o corte inconsistente')
            for field in ('rows', 'chart_rows'):
                timing = lambda row: (row['month'], row['status'], row['through'], row['week_count'])
                if list(map(timing, other[field])) != list(map(timing, payload[field])):
                    raise ValueError('Ventana Niño 3.4 inconsistente')
            calendar = other['calendar']
            if len(calendar['months']) != 21 or any(
                    len(calendar['series'][event]) != 21 or
                    any(not math.isfinite(value) for value in calendar['series'][event])
                    for event in EVENTS):
                raise ValueError('Historia Niño 3.4 incompleta')
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError('Monitoreo ATSM inválido. Ejecuta preparar_monitoreo_atsm.py.') from error
    return payload


def load_regional_series(source: Path = REGIONAL_PATH) -> dict:
    """Read the paper's monthly regional series, without reweighting."""
    import math
    with source.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    result = {}
    months = [7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6]
    for region in range(1, 7):
        metric = 'drought_mm' if region == 5 else 'precip_excess_mm'
        series = {}
        for end, event in [(1983, '1982/83'), (1998, '1997/98'), (2024, '2023/24')]:
            selected = [r for r in rows if int(r['region6']) == region
                        and int(r['season_year']) == end]
            if len(selected) != 12 or {int(r['month']) for r in selected} != set(months):
                raise ValueError(f'Serie regional incompleta o duplicada: {region}, {end}')
            lookup = {int(r['month']): float(r[metric]) for r in selected}
            values = [lookup[month] for month in months]
            if any(not math.isfinite(v) or v < 0 for v in values):
                raise ValueError('Valores regionales inválidos')
            series[event] = values
        result[str(region)] = {'metric': metric, 'series': series}
    return result


def template_css() -> str:
    """Read the literal CSS only, avoiding the template's file-system effects."""
    source = (HERE / '99_Dashboard_template_html.py').read_text(encoding='utf-8-sig')
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == 'CSS' for target in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError('La plantilla no contiene la variable CSS.')


def load_atsm(source: Path = ATSM_PATH) -> dict:
    if not source.is_file():
        raise FileNotFoundError('Ejecuta preparar_dashboard_atsm.py en Datos ATSM/ATSM.')
    payload = json.loads(source.read_text(encoding='utf-8'))
    try:
        if {index['id'] for index in payload['indices']} != {'nino12', 'nino34'}:
            raise ValueError('Índices ATSM incompletos')
        for index in ('nino12', 'nino34'):
            for event in EVENTS:
                values = payload['series'][index][event]
                if len(values) != 12 or any(not math.isfinite(value) for value in values):
                    raise ValueError('Serie ATSM inválida')
        window = payload['calendar_nino12']
        if len(window['months']) != 21:
            raise ValueError('Ventana ATSM incompleta')
        for event in EVENTS:
            values = window['series'][event]
            if len(values) != 21 or any(not math.isfinite(value) for value in values):
                raise ValueError('Serie calendario ATSM inválida')
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError('Datos ATSM inválidos. Ejecuta preparar_dashboard_atsm.py.') from error
    return payload


JS = r"""
const $ = id => document.getElementById(id);
const data = window.DATA;
const resourceRequests = new Map();
function loadDashboardResource(name){
  const url=data.dashboard_resources?.[name];
  if(!url) return Promise.resolve();
  if(!resourceRequests.has(name)){
    const request=name==='excel' ? new Promise((resolve,reject)=>{
      const script=document.createElement('script');
      script.src=url;
      script.onload=resolve;
      script.onerror=()=>{script.remove();reject(new Error('No se pudo cargar Excel.'));};
      document.head.append(script);
    }) : fetch(url).then(response=>{
      if(!response.ok) throw new Error('Datos del indicador no disponibles.');
      return response.json();
    }).then(payload=>{
      Object.assign(data,payload);
      if(name==='caudales') initializeCaudalesFilters();
    });
    resourceRequests.set(name,request.catch(error=>{
      resourceRequests.delete(name);
      throw error;
    }));
  }
  return resourceRequests.get(name);
}
let renderRequest=0;
function showIndicatorLoad(message, retry){
  document.querySelectorAll('#regionChart .js-plotly-plot,#charts .js-plotly-plot')
    .forEach(plot=>Plotly.purge(plot));
  $('charts').replaceChildren();
  $('regionTitle').textContent='';
  $('regionHeading').querySelectorAll('.chart-actions').forEach(node=>node.remove());
  const status=document.createElement('p');
  status.role='status';
  status.textContent=message;
  $('regionChart').replaceChildren(status);
  if(retry){
    const button=document.createElement('button');
    button.type='button';
    button.textContent='Reintentar';
    button.addEventListener('click',render);
    const hint=document.createElement('small');
    hint.textContent='Si el problema persiste, vuelve a abrir la pagina.';
    $('regionChart').append(button,hint);
  }
}

const colors = ['#4776d0','#dc2626','#a8afb8','#55a69b'];
const events = ['1982/83','1997/98','2023/24','2016/17'];
const eventControls = ['event82','event97','event23','event17'];
const eventLabel = event => event==='2016/17'?'2017':event;
const eventEnabled = index => $(eventControls[index]).checked;
const total = values => values.reduce((sum,value)=>sum+value,0);
const metricFor = d => $('indicator').value==='drought'?'drought_mm':'precip_excess_mm';
const score = d => Math.max(...events.map(event=>total(data.series[d.name][event][metricFor(d)])));
function cumulative(values){
  return values.map((_,i)=>total(values.slice(0,i+1)));
}
function currentRainTraces(values, details){
  if(!data.rain_current || !values || !details) return [];
  const projected=details.projection;
  const custom=values.map((value,i)=>[projected[i]?'AVANCE':'OBSERVADO',details.last_dates[i]||'Sin dato']);
  const base={x:data.months,type:'scatter',mode:'lines+markers',connectgaps:false,
    cliponaxis:false,
    marker:{color:'#111827',size:5},customdata:custom,
    hovertemplate:'%{x}<br>%{y:.2f} mm/día - %{customdata[0]}<br>Último dato: %{customdata[1]}<extra>%{fullData.name}</extra>'};
  const observed=values.map((value,i)=>projected[i]?null:value);
  const projection=values.map((value,i)=>projected[i] || (projected[i+1] && value!==null)?value:null);
  const lastProjected=values.findLastIndex((value,i)=>projected[i] && value!==null);
  const traces=[{...base,y:observed,name:data.rain_current.label+'<sup>*</sup>',legendgroup:'current-rain',line:{color:'#111827',width:2.3,shape:'linear'}}];
  if(values.some((value,i)=>projected[i] && value!==null)) traces.push(
    {...base,y:projection,name:data.rain_current.label+'<sup>*</sup>',legendgroup:'current-rain',showlegend:false,
      marker:{color:'#111827',symbol:'circle-open',line:{color:'#111827',width:1.7},size:values.map((_,i)=>i===lastProjected?10:0)},
      line:{color:'#111827',width:2.3,dash:'dash',shape:'linear'}});
  return traces;
}
function informationDate(value,openMonth=false){
  if(!value) return 'Información sin fecha disponible.';
  const months=['enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre'];
  const [year,month,day]=value.split('-').map(Number);
  return (openMonth?'La información del mes actual es hasta el ':'Información al ')+day+' de '+months[month-1]+' de '+year+'.';
}
function addInformationNote(chart,value,openMonth=false){
  const panel=chart.parentElement.parentElement;
  panel.querySelectorAll('.chart-information').forEach(item=>item.remove());
  const note=document.createElement('p');note.className='chart-information';
  note.textContent='*'+informationDate(value,openMonth);panel.append(note);
}
function horizontalRange(){
  return {visible:true,thickness:0.04,bgcolor:'rgba(71,118,208,0.045)',bordercolor:'rgba(139,162,187,0.20)',borderwidth:1};
}
function chartConfig(){
  return {responsive:true,displaylogo:false,displayModeBar:false,scrollZoom:false,doubleClick:false};
}
function rainYAxis(traces,label){
  const values=traces.filter(trace=>trace.visible!==false).flatMap(trace=>trace.y).filter(Number.isFinite);
  const maximum=Math.max(0.01,...values);
  return {title:{text:label+' (mm/día)'},range:[-maximum*0.045,maximum*1.1],
    layer:'below traces',zerolinelayer:'below traces',
    zeroline:true,zerolinecolor:'#8395a4',zerolinewidth:1.3,gridcolor:'#edf1f4'};
}
function chartSizing(chart, ocean=false,traces=[]){
  const width=chart.clientWidth || window.innerWidth || 800;
  const compact=width<480;
  const count=Math.max(1,traces.filter(trace=>trace.visible!==false && trace.visible!=='legendonly' && trace.showlegend!==false).length);
  const oceanLegendColumns=Math.max(1,Math.floor((width-56)/126));
  const rows=compact?Math.ceil(count/(ocean?oceanLegendColumns:2)):Math.ceil(count/Math.max(1,Math.floor((width-85)/120)));
  const bottom=(compact?0:12)+rows*29+(ocean?30:0);
  return {height:(ocean?(compact?300:340):260)+bottom,dragmode:false,
    margin:{t:25,b:bottom,l:compact?48:65,r:compact?8:20},
    font:{family:'Segoe UI, Arial',size:compact?10:11,color:'#667889'},
    legend:{orientation:'h',x:0.5,xanchor:'center',y:compact?-0.25:-0.26,yanchor:'top',
      ...(compact?{entrywidth:ocean?126:0.5,entrywidthmode:ocean?'pixels':'fraction',font:{size:10}}:{})}};
}
function addExcelDownload(chart,title,labels,xValues,heading){
  const actions=document.createElement('div');actions.className='chart-actions';
  const button=document.createElement('button');button.type='button';button.className='excel-download';
  const label=document.createElement('strong');label.textContent='Descarga';
  const icon=document.createElement('span');icon.className='excel-icon';
  icon.innerHTML='<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true" focusable="false"><rect x="8" y="2" width="14" height="20" rx="2" fill="#21a366"/><path d="M14 3v18M9 8h12M9 13h12M9 18h12" stroke="#ffffff" stroke-opacity=".55"/><rect x="1" y="6" width="13" height="13" rx="1.5" fill="#107c41"/><path d="m5 9 5 7m0-7-5 7" stroke="#fff" stroke-width="1.8"/></svg>';
  const restore=()=>button.replaceChildren(label,icon);
  restore();button.title='Descargar Excel';button.setAttribute?.('aria-label','Descargar Excel: '+title);
  button.addEventListener('click',async()=>{
    button.disabled=true;button.textContent='…';button.title='Preparando Excel';
    try{
      const options={labels,xValues,as_of:data.generated_on,
        unit:['rain','drought'].includes($('indicator').value)?'mm/día':'°C',
        indicator:$('indicator').value,region:$('indicator').value==='subsurface'?('Niño 1+2 - '+selectedSubsurfaceMonitor().depth+' - '+data.subsurface.latitude+' / '+data.subsurface.longitude):$('region').selectedOptions?.[0]?.textContent,
        source:$('indicator').value==='subsurface'?((selectedSubsurfaceMonitor().source_label||'NOAA GODAS')+' - referencia '+selectedSubsurfaceMonitor().baseline):$('indicator').value==='atsm'?(oceanMonitor().source_label || 'NOAA'):'PISCO V3 - SENAMHI'};
      await loadDashboardResource('excel');
      if(!chart.isConnected) return;
      await window.exportChartExcel(chart,title,options);
      button.title='Descargar Excel';
    }catch(error){
      button.title='Reintentar descarga: '+error.message;
      console.error(error);
    }finally{restore();button.disabled=false;}
  });
  const target=heading || chart.parentElement;
  target.querySelectorAll('.chart-actions').forEach(item=>item.remove());
  actions.append(button);target.append(actions);
}
function updateDroughtSubtitle(heading){
  heading.querySelectorAll('.drought-subtitle').forEach(node=>node.remove());
  if($('indicator').value!=='drought')return;
  const subtitle=document.createElement('p');
  subtitle.className='drought-subtitle';
  subtitle.textContent='(Lluvias Promedio - Lluvias Actuales)';
  heading.append(subtitle);
}
function drawChart(chart, series, metric, department){
  const label=metric==='drought_mm'?'Déficit medio diario de lluvia':'Exceso medio diario de lluvia';
  const traces=events.map((event,index)=>({
    x:data.months,y:series[event][metric],name:eventLabel(event),type:'scatter',visible:eventEnabled(index),
    mode:index===2?'lines':'lines+markers',opacity:index===2?0.65:1,
    line:{color:colors[index],width:index===2?1.5:2.5,shape:'linear',
      dash:index===0?'dash':'solid'},
    marker:{size:5,symbol:index===0?'circle':'square'},
    customdata:series[event].rain,
    hovertemplate:'%{x}<br>'+label+': %{y:.2f} mm/día<br>Lluvia diaria promedio: %{customdata:.2f} mm/día<extra>%{fullData.name}</extra>'
  }));
  const current=data.rain_current?.departments[department];
  traces.push(...currentRainTraces(current?.[metric],current));
  Plotly.react(chart,traces,{
    ...chartSizing(chart,false,traces),
    paper_bgcolor:'transparent',plot_bgcolor:'transparent',
    xaxis:{type:'category',categoryorder:'array',categoryarray:data.months,tickangle:chart.clientWidth<480?-45:0,layer:'below traces',
      showgrid:true,gridcolor:'#f0f2f5',rangeslider:horizontalRange()},
    yaxis:rainYAxis(traces,label),
    hovermode:'x unified'
  },chartConfig());
  addExcelDownload(chart,department+' - '+label,data.months,undefined,chart.parentElement.parentElement.children[0]);
  drawRainTable(chart.parentElement.parentElement,{
    series:Object.fromEntries(events.map(event=>[event,series[event][metric]])),
    currentValues:current?.[metric],details:current,metric,name:department,
    weekly:data.rain_weekly?.departments[department],
    periodValues:data.rain_weekly?.period_departments[department]});
}
function drawRegion(members, name){
  const selected=$('region').value;
  const ids=selected==='all'?data.regions.map(region=>String(region.id)):[selected];
  $('regionTitle').textContent=selected==='all'?'REGIONES 1/':'Región "'+name.toLocaleUpperCase('es-PE')+'" 1/';
  $('regionChart').querySelectorAll('.js-plotly-plot').forEach(el=>Plotly.purge(el));
  $('regionChart').replaceChildren();
  $('regionChart').style.display='grid';
  const columns=Math.max(1,Math.min(ids.length,Math.floor(($('regionChart').clientWidth || window.innerWidth || 800)/320)));
  $('regionChart').style.gridTemplateColumns='repeat('+columns+',minmax(0,1fr))';
  ids.forEach(id=>{
    const metric=metricFor();
    const item={metric,series:data.regional_indicators[$('indicator').value][id]};
    const label=item.metric==='drought_mm'?'Déficit medio diario de lluvia':'Exceso medio diario de lluvia';
    const panel=document.createElement('div');panel.className='region-panel';
    const shell=document.createElement('div');shell.className='chart-shell';panel.append(shell);
    const chart=document.createElement('div');shell.append(chart);
  $('regionChart').append(panel);
    const note=document.createElement('p');note.className='region-footnote rain-departments';
    const names=data.departments.filter(d=>String(d.region)===id).map(d=>d.name);
    note.textContent='1/ Departamentos incluidos: '+names.join(', ')+(names.includes('LIMA')?' (Callao integrado en Lima).':'.');
    const traces=events.map((event,index)=>({x:data.months,y:item.series[event],name:eventLabel(event),visible:eventEnabled(index),
      type:'scatter',mode:index===2?'lines':'lines+markers',opacity:index===2?0.65:1,
      line:{color:colors[index],width:index===2?1.5:2.5,dash:index===0?'dash':'solid'},
      marker:{size:5,symbol:index===0?'circle':'square'},
      hovertemplate:'%{x}<br>'+label+': %{y:.2f} mm/día<extra>%{fullData.name}</extra>'}));
    traces.push(...currentRainTraces(data.rain_current?.regions[$('indicator').value][id],data.rain_current?.region_details[id]));
    Plotly.react(chart,traces,{...chartSizing(chart,false,traces),
      title:{text:selected==='all'?'Región "'+data.regions.find(r=>String(r.id)===id).name.toLocaleUpperCase('es-PE')+'" 1/':'',
        x:0.5,xanchor:'center',font:{size:14}},
      paper_bgcolor:'transparent',plot_bgcolor:'transparent',
      xaxis:{type:'category',categoryorder:'array',categoryarray:data.months,tickangle:chart.clientWidth<480?-45:0,layer:'below traces',rangeslider:horizontalRange()},
      yaxis:rainYAxis(traces,label),
      hovermode:'x unified'},chartConfig());
    addExcelDownload(chart,'Región '+data.regions.find(r=>String(r.id)===id).name+' - '+label,data.months,undefined,$('regionHeading'));
    const currentDetails=data.rain_current?.region_details[id];
    drawRainTable(panel,{series:item.series,
      currentValues:data.rain_current?.regions[$('indicator').value][id],details:currentDetails,
      metric:item.metric,name:data.regions.find(region=>String(region.id)===id).name,
      weekly:data.rain_weekly?.regions[id],periodValues:data.rain_weekly?.period_regions[id],
      stationCounts:data.months.map((_,month)=>{
        const counts=names.map(name=>data.rain_current?.departments[name]?.station_count?.[month]);
        return counts.every(Number.isInteger)?total(counts):null;
      })});
    panel.append(note);
  });
}
function oceanMonitor(){
  if($('oceanIndex').value==='paita')return data.paita;
  return $('oceanIndex').value==='nino34'?data.atsm_current.other_indices.nino34:data.atsm_current;
}
function oceanName(){return $('oceanIndex').value==='paita'?'Paita':($('oceanIndex').value==='nino34'?'Niño 3.4':'Niño 1+2');}
function oceanAdvance(row){return row.status==='weekly' || row.status==='provisional';}
function oceanReference(monitor){
  if(monitor.source_kind==='imarpe')return monitor.sst.reference_method||'Promedio Hist\u00f3rico mensual IMARPE.';
  return monitor.source_kind==='excel'?'Referencia histórica del Excel (TSM - anomalía); período base no indicado.':
    'Promedio Histórico '+monitor.sst.reference_period.replace(/[\u2013\u2014]/g,'-')+'.';
}
function oceanExcelNote(monitor){
  if(monitor.imarpe?.through){
    return '*Avance IMARPE hasta el '+monitor.imarpe.through.split('-').reverse().join('/')+
      ' ('+monitor.imarpe.day_count+' días con datos). Promedio de observaciones diarias disponibles.';
  }
  const latest=monitor.chart_rows.findLast(row=>row.value!==null || row.sst_value!==null);
  const period=latest?.month || monitor.as_of.slice(0,7);
  const labels=['enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre'];
  return '*Información mensual disponible hasta '+labels[Number(period.slice(5))-1]+' de '+period.slice(0,4)+'.'+
    (latest && oceanAdvance(latest)?' Avance según Excel; fecha diaria de corte no indicada.':'');
}
function currentOceanTraces(rows,metric){
  const x=rows.map(row=>{const [year,month]=row.month.split('-').map(Number);return (year-2026)*12+month-1;});
  const values=rows.map(row=>row[metric]??null);
  const projected=rows.map(oceanAdvance);
  const last=values.findLastIndex((value,i)=>projected[i] && value!==null);
  const base={x,name:'2026-2027<sup>*</sup>',legendgroup:'current-ocean',type:'scatter',mode:'lines+markers',
    connectgaps:false,customdata:rows.map(row=>row.month+(oceanAdvance(row)?' - provisional':'')),
    hovertemplate:'%{customdata}<br>%{y:.2f} °C<extra>%{fullData.name}</extra>'};
  const traces=[{...base,y:values.map((value,i)=>projected[i]?null:value),
    line:{color:'#000000',width:2.5,shape:'linear'},marker:{color:'#000000',size:5}}];
  if(last>=0)traces.push({...base,showlegend:false,
    y:values.map((value,i)=>projected[i] || (projected[i+1] && value!==null)?value:null),
    line:{color:'#000000',width:2.5,shape:'linear',dash:'dash'},
    marker:{color:'#000000',symbol:'circle-open',line:{color:'#000000',width:1.5},size:values.map((_,i)=>i===last?9:0)}});
  return traces;
}
function oceanRainRisk(traces,metric){
  if($('oceanIndex').value!=='paita' || metric!=='sst_value')return {};
  const values=traces.filter(trace=>trace.visible!==false && trace.visible!=='legendonly')
    .flatMap(trace=>trace.y).filter(Number.isFinite);
  const lower=Math.min(26,...values)-1,upper=Math.max(28,...values)+1;
  const band=(y0,y1,opacity)=>({type:'rect',xref:'paper',x0:0,x1:1,yref:'y',y0,y1,
    fillcolor:'rgba(220,38,38,'+opacity+')',line:{width:0},layer:'below'});
  const fade=Array.from({length:32},(_,i)=>band(26.5+1.5*i/32,26.5+1.5*(i+1)/32,(0.14*(i+0.5)/32).toFixed(4)));
  return {range:[lower,upper],shapes:[...fade,band(28,upper,0.14)],
    annotations:[{xref:'paper',yref:'paper',x:0.015,y:0.98,xanchor:'left',yanchor:'top',
      text:'Riesgo de lluvias',showarrow:false,font:{size:11,color:'#a33e3e'}}]};
}
function drawOceanChart(window,metric,title,heading,baseline=null){
  const positions=window.months.map((_,i)=>i);
  const panel=document.createElement('div');panel.className='region-panel ocean-panel';
  let localHeading=heading;
  if(!localHeading){
    localHeading=document.createElement('div');localHeading.className='section-heading ocean-heading';
    const label=document.createElement('h3');label.textContent=title;localHeading.append(label);panel.append(localHeading);
  }
  const shell=document.createElement('div');shell.className='chart-shell';
  const chart=document.createElement('div');shell.append(chart);
  const row=pacificChartRow(shell,$('oceanIndex').value,metric==='value'?'atsm':'sst');
  panel.append(row);$('regionChart').append(panel);
  const traces=events.map((event,i)=>({x:positions,y:window.series[event],name:eventLabel(event).replace('/','-'),visible:eventEnabled(i),
    type:'scatter',mode:i===2?'lines':'lines+markers',opacity:i===2?0.65:1,
    line:{color:colors[i],width:i===2?1.5:2.5,shape:'linear',dash:'solid'},
    marker:{size:5,symbol:i===0?'circle':'square'},
    customdata:window.months.map((month,position)=>month+' '+(Number(event.slice(0,4))+(position>=12?1:0))),
    hovertemplate:'%{customdata}<br>%{y:.2f} °C<extra>%{fullData.name}</extra>'}));
  if(baseline)traces.push({x:positions,y:baseline,name:'Promedio Histórico',
    legendgroup:'climatology',type:'scatter',mode:'lines',line:{color:'#16803c',width:2,dash:'solid'},
    customdata:window.months,hovertemplate:'%{customdata}<br>Promedio: %{y:.2f} °C<extra>%{fullData.name}</extra>'});
  const currentRows=oceanMonitor().chart_rows;
  const allTraces=[...traces,...currentOceanTraces(currentRows,metric)];
  const risk=oceanRainRisk(allTraces,metric);
  const sizing=chartSizing(chart,true,allTraces);
  const tickPositions=positions.filter(i=>(chart.clientWidth || globalThis.window.innerWidth || 800)>=480 || i%2===0);
  const plotted=Plotly.react(chart,allTraces,{...sizing,paper_bgcolor:'transparent',plot_bgcolor:'transparent',
    xaxis:{type:'linear',tickmode:'array',tickvals:tickPositions,ticktext:tickPositions.map(i=>window.months[i]),tickangle:-45,
      range:[-0.5,20.5],gridcolor:'#edf1f4',...(baseline?{zeroline:false}:{}),rangeslider:horizontalRange()},
    yaxis:{title:{text:title},zeroline:!baseline,zerolinecolor:'#8395a4',gridcolor:baseline?'#f2f5f8':'#edf1f4',
      ...(baseline?{dtick:2,showline:true,linewidth:0.6,linecolor:'#cbd5e1',ticks:'',tickfont:{size:10,color:'#7b8999'}}:{}),
      ...(risk.range?{range:risk.range}:{})},
    shapes:[{type:'line',xref:'x',yref:'paper',x0:11.5,x1:11.5,y0:0,y1:1,line:{color:'#8f969e',width:1.2,dash:'dot'}},...(risk.shapes || [])],
    ...(risk.annotations?{annotations:risk.annotations}:{}),
    hovermode:'x unified'},chartConfig());
  plotted?.then(()=>centerPacificChartMap(chart,row));
  addExcelDownload(chart,title,window.months,positions,localHeading);
  return panel;
}
function drawATSM(){
  const monitor=oceanMonitor(),name=oceanName();
  $('regionTitle').textContent='ANOMALÍAS MENSUALES DE TSM '+name.toLocaleUpperCase('es-PE');
  $('regionChart').querySelectorAll('.js-plotly-plot').forEach(el=>Plotly.purge(el));
  $('regionChart').replaceChildren();$('regionChart').style.display='';$('regionChart').style.gridTemplateColumns='';
  $('regionChart').classList.toggle('atsm-layout',true);
  const calendar=$('oceanIndex').value==='nino12'?data.atsm.calendar_nino12:monitor.calendar;
  const anomalyPanel=drawOceanChart(calendar,'value','ATSM '+name+' (\u00b0C)',$('regionHeading'));
  const anomalyTable=drawATSMTable(anomalyPanel);
  drawOceanNotes(anomalyTable);
  const levelPanel=monitor.sst?drawOceanChart(monitor.sst.calendar_nino12,'sst_value','TSM '+name+' (\u00b0C)',null,monitor.sst.climatology):null;
  if(levelPanel)drawOceanNotes(drawSSTTable(levelPanel),true);
}
function changeIndicator(){
  if($('indicator').value==='drought') $('region').value='5';
  if($('indicator').value==='rain') $('region').value='1';
  $('department').value='all';
  fillDepartments();
}
let sidebarOpen=false;
function toggleSidebar(force){
  sidebarOpen=typeof force==='boolean'?force:!sidebarOpen;
  $('sidebar').classList.toggle('open',sidebarOpen);
  $('sidebarBackdrop').classList.toggle('show',sidebarOpen);
  document.body?.classList.toggle('filters-open',sidebarOpen);
  $('filterToggle')?.setAttribute('aria-expanded',String(sidebarOpen));
  if(window.innerWidth<=900){
    $('sidebar').inert=!sidebarOpen;
    if(sidebarOpen) $('closeFilters')?.focus();
    else $('filterToggle')?.focus();
  }
}
let chartResizeGeneration=0;
async function resizeExistingCharts(){
  const generation=++chartResizeGeneration;
  const scrollAtStart=window.scrollY;
  const anchors=[...document.querySelectorAll('.region-panel,.subsurface-panel,.subsurface-values,.caudales-dashboard,#charts>.card')]
    .map(node=>({node,top:node.getBoundingClientRect().top,bottom:node.getBoundingClientRect().bottom}))
    .filter(item=>item.bottom>0&&item.top<window.innerHeight).toSorted((a,b)=>Math.abs(a.top)-Math.abs(b.top));
  const anchor=anchors[0];
  const indicator=$('indicator').value,ocean=['atsm','subsurface','caudales'].includes(indicator);
  const plots=[...document.querySelectorAll('.js-plotly-plot')];
  await Promise.all(plots.map(async plot=>{
    if(!plot.isConnected)return;
    try{
      await Plotly.Plots.resize(plot);
      if(!plot.isConnected||generation!==chartResizeGeneration)return;
      const axis=plot._fullLayout?.xaxis;
      const range=Array.isArray(axis?.range)?[...axis.range]:null;
      const autorange=axis?.autorange;
      const sizing=chartSizing(plot,ocean,plot.data);
      const patch={height:sizing.height,margin:sizing.margin,font:sizing.font,legend:sizing.legend};
      if(range&&autorange===false){patch['xaxis.range']=range;patch['xaxis.autorange']=false;}
      if(indicator==='atsm'&&$('oceanIndex').value!=='global'){
        const labels=data.atsm.calendar_nino12.months;
        const ticks=labels.map((_,i)=>i).filter(i=>plot.clientWidth>=480||i%2===0);
        patch['xaxis.tickvals']=ticks;patch['xaxis.ticktext']=ticks.map(i=>labels[i]);
      }else if(indicator==='subsurface'){
        patch.width=Math.max(1,Math.round(plot.getBoundingClientRect().width));
        const trace=plot.data.find(item=>Array.isArray(item.x)&&Array.isArray(item.customdata));
        if(trace){
          const positions=trace.x.map((_,i)=>i).filter(i=>plot.clientWidth>=480||i%2===0);
          patch['xaxis.tickvals']=positions.map(i=>trace.x[i]);
          patch['xaxis.ticktext']=positions.map(i=>trace.customdata[i]);
        }
      }else if(!ocean)patch['xaxis.tickangle']=plot.clientWidth<480?-45:0;
      await Plotly.relayout(plot,patch);
      const row=plot.closest('.pacific-chart-row');
      if(row)centerPacificChartMap(plot,row);
    }catch(error){
      if(plot.isConnected)console.error('No se pudo ajustar el tama\u00f1o del gr\u00e1fico.',error);
    }
  }));
  if(generation===chartResizeGeneration&&Math.abs(window.scrollY-scrollAtStart)<2&&anchor?.node.isConnected)window.scrollBy({top:anchor.node.getBoundingClientRect().top-anchor.top,left:0,behavior:'instant'});
}
let resizeTimer;
let renderedViewportWidth=window.innerWidth;
let pendingViewportWidth=renderedViewportWidth;
window.addEventListener('resize',()=>{
  const width=window.innerWidth;
  // Mobile browser chrome changes height while scrolling. Keep the user's view.
  if(width===pendingViewportWidth)return;
  pendingViewportWidth=width;
  clearTimeout(resizeTimer);
  if(width===renderedViewportWidth)return;
  resizeTimer=setTimeout(()=>{
    renderedViewportWidth=window.innerWidth;
    if(window.innerWidth>900){toggleSidebar(false);$('sidebar').inert=false;}
    else $('sidebar').inert=!sidebarOpen;
    resizeExistingCharts();
  },200);
});
window.addEventListener('keydown',event=>{
  if(event.key==='Escape' && sidebarOpen) toggleSidebar(false);
  if(event.key==='Tab' && sidebarOpen && window.innerWidth<=900){
    const controls=[...$('sidebar').querySelectorAll('button,select:not(:disabled),input,a[href]')];
    const first=controls[0],last=controls[controls.length-1];
    if(event.shiftKey && document.activeElement===first){event.preventDefault();last.focus();}
    else if(!event.shiftKey && document.activeElement===last){event.preventDefault();first.focus();}
  }
});
$('sidebar').inert=window.innerWidth<=900;
function option(value, name){return new Option(name.toLocaleUpperCase('es-PE'),value);}
function fillDepartments(){
  const previous = $('department').value;
  const selected = $('region').value;
  const departments = data.departments.filter(d=>selected==='all'||String(d.region)===selected);
  $('department').replaceChildren(option('all','Todos'),...departments.map(d=>option(d.name,d.name)));
  if(departments.some(d=>d.name===previous)) $('department').value=previous;
  render();
}
function render(){
  const request=++renderRequest;
  stopSubsurfaceAnimation();
  const atsm=$('indicator').value==='atsm';
  const subsurface=$('indicator').value==='subsurface';
  const caudales=$('indicator').value==='caudales';
  const globalOcean=atsm&&$('oceanIndex').value==='global';
  updateDroughtSubtitle($('regionHeading'));
  const ocean=atsm||subsurface, specialized=ocean||caudales;
  if($('caudalesRegionField'))$('caudalesRegionField').style.display=caudales?'':'none';
  if($('caudalesMapRegion'))$('caudalesMapRegion').disabled=!caudales;
  ['riverDepartment','riverRiver','riverStation'].forEach(id=>{if($(id+'Field'))$(id+'Field').style.display='none';if($(id))$(id).disabled=true;});
  if($('historyControls'))$('historyControls').style.display=caudales||globalOcean?'none':'';
  if($('rainInfoTitle'))$('rainInfoTitle').style.display=caudales||globalOcean?'none':'';
  document.querySelectorAll('.station-summary').forEach(node=>node.style.display=caudales||globalOcean?'none':'');
  $('subsurfaceIndexField').style.display=subsurface?'':'none';
  $('subsurfaceIndex').disabled=!subsurface;
  $('subsurfaceDepthField').style.display=subsurface?'':'none';
  $('subsurfaceDepth').disabled=!subsurface;
  eventControls.forEach(id=>$(id).disabled=caudales||globalOcean);
  $('regionChart').classList.toggle('subsurface-layout',subsurface);
  $('oceanIndexField').style.display=atsm?'':'none';
  $('oceanIndex').disabled=!atsm;
  $('footerRainNote').textContent='';
  $('footerSource').parentElement.style.display=specialized?'none':'';
  $('regionChart').classList.toggle('atsm-layout',atsm);
  $('region').disabled=specialized;$('department').disabled=specialized;
  $('regionField').style.display=specialized?'none':'';
  $('departmentField').style.display=specialized?'none':'';
  $('panelGrid').classList.toggle('atsm-view',specialized);
  $('panelGrid').classList.toggle('caudales-view',caudales);
  $('indicatorHeading').textContent=caudales?'Caudales de los Ríos':subsurface?'Temperatura Subsuperficial del Mar':atsm?'TEMPERATURA SUPERFICIAL DEL MAR':
    ($('indicator').value==='drought'?'Sequías - Promedio Diario por Región y Departamento':'Lluvias - Promedio Diario por Región y Departamento');
  const required=caudales ? ['caudales'] : subsurface ? ['subsurface'] :
    globalOcean ? ['global','caudales'] : [];
  const pending=required.filter(name=>data.dashboard_resources?.[name] &&
    !Object.hasOwn(data,name==='global'?'global_sst':name));
  if(pending.length){
    showIndicatorLoad('Cargando indicador...');
    Promise.all(pending.map(loadDashboardResource)).then(()=>{
      if(request===renderRequest) render();
    }).catch(()=>{
      if(request===renderRequest) showIndicatorLoad('No se pudo cargar el indicador.',true);
    });
    return;
  }
  if(caudales){drawCaudales();return;}
  if(subsurface){drawSubsurface();return;}
  if(atsm){
    if(globalOcean){drawGlobalSST();return;}
    document.querySelectorAll('#charts .chart').forEach(el=>Plotly.purge(el));
    $('charts').replaceChildren();drawATSM();return;
  }
  const region = $('region').value, department = $('department').value;
  const members = data.departments.filter(d=>region==='all'||String(d.region)===region);
  const selected = members.filter(d=>department==='all'||d.name===department)
    .toSorted((a,b)=>score(b)-score(a)||a.name.localeCompare(b.name));
  const regionName = region==='all'?'Todas las regiones':data.regions.find(r=>String(r.id)===region).name;
  drawRegion(members,region==='all'?'Perú':regionName);
  document.querySelectorAll('#charts .chart').forEach(el=>Plotly.purge(el));
  $('charts').replaceChildren();
  selected.forEach((d,i)=>{
    const card=document.createElement('article');card.className='card';
    const title=document.createElement('h2');title.textContent=d.name;
    const heading=document.createElement('div');heading.className='chart-heading';heading.append(title);
    updateDroughtSubtitle(heading);
    const chart=document.createElement('div');chart.className='chart';chart.id='chart-'+i;
    const shell=document.createElement('div');shell.className='chart-shell';shell.append(chart);
    card.append(heading,shell);$('charts').append(card);
    drawChart(chart,data.series[d.name],metricFor(d),d.name);
  });
}
$('indicator').replaceChildren(option('rain','Lluvias'),option('drought','Sequías'),option('atsm','ATSM'),option('subsurface','Subsuperficial'),option('caudales','Caudales'));
$('indicator').addEventListener('change',changeIndicator);
initializeCaudalesFilters();
['riverDepartment','riverRiver','riverStation'].forEach(id=>$(id)?.addEventListener('change',()=>{updateCaudalesFilters(id);render();}));
$('subsurfaceIndex').replaceChildren(option('nino12','Niño 1+2'));
$('subsurfaceDepth').replaceChildren(...['0-50','50-100','100-150','150-200','200-250','250-300'].map(depth=>option(depth,depth+' m')));
$('subsurfaceDepth').addEventListener('change',render);
$('subsurfaceIndex').addEventListener('change',render);
$('oceanIndex').replaceChildren(option('nino12','Niño 1+2'),
  ...(data.atsm_current.other_indices?.nino34?[option('nino34','Niño 3.4')]:[]),
  ...(data.paita?[option('paita','Paita')]:[]),option('global','Global'));
$('oceanIndex').addEventListener('change',render);
$('region').replaceChildren(...data.regions.map(r=>option(String(r.id),r.name)));
$('region').value='1';
$('region').addEventListener('change',fillDepartments);
$('department').addEventListener('change',render);
eventControls.forEach(id=>$(id).addEventListener('change',render));
fillDepartments();
"""


BODY = """
<div class="app">
 <div class="sidebar-backdrop" id="sidebarBackdrop" onclick="toggleSidebar()"></div>
 <aside class="sidebar" id="sidebar" aria-label="Filtros del observatorio">
  <button id="closeFilters" class="close-filters" onclick="toggleSidebar(false)" aria-label="Cerrar filtros">&times;</button>
  <div class="logo"><div class="amazon">Monitoreo<br>El Niño 26-27</div></div>
  <div class="section-title">Selección geográfica</div>
  <div class="field"><label for="indicator">Indicador</label><select id="indicator"></select></div>
  <div class="field" id="caudalesRegionField" style="display:none"><label for="caudalesMapRegion">Región</label><select id="caudalesMapRegion"><option value="norte">COSTA NORTE</option><option value="centro">COSTA CENTRO</option><option value="sur">COSTA SUR</option></select></div>
  <div class="field" id="oceanIndexField" style="display:none"><label for="oceanIndex">Zona de monitoreo</label><select id="oceanIndex"></select></div>
  <div class="field" id="subsurfaceIndexField" style="display:none"><label for="subsurfaceIndex">Región</label><select id="subsurfaceIndex"></select></div>
  <div class="field" id="subsurfaceDepthField" style="display:none"><label for="subsurfaceDepth">Profundidad</label><select id="subsurfaceDepth"></select></div>
  <div class="field" id="riverDepartmentField" style="display:none"><label for="riverDepartment">Departamento</label><select id="riverDepartment"></select></div>
  <div class="field" id="riverRiverField" style="display:none"><label for="riverRiver">Río</label><select id="riverRiver"></select></div>
  <div class="field" id="riverStationField" style="display:none"><label for="riverStation">Estación</label><select id="riverStation"></select></div>
  <div class="field" id="regionField"><label for="region">Región</label><select id="region"></select></div>
  <div class="field" id="departmentField"><label for="department">Departamento</label><select id="department"></select></div>
  <div class="nav-block" id="historyControls"><div class="nav-title">Comparación histórica</div>
   <ul class="event-options">
    <li><label><input type="checkbox" id="event82" checked> <strong>FEN 82-83</strong></label></li>
    <li><label><input type="checkbox" id="event97" checked> <strong>FEN 97-98</strong></label></li>
    <li><label><input type="checkbox" id="event23"> <strong>FEN 23-24</strong></label></li>
    <li><label><input type="checkbox" id="event17"> <strong>2016-2017</strong></label></li>
   </ul>
  </div>
  <div class="section-title" id="rainInfoTitle">LLUVIAS ACTUALES</div>
  <ul class="sidebar-note station-summary">
   <li><strong>PISCO V3:</strong> BASE COMPLETA: <strong>__PISCO_CELLS__ CELDAS</strong>.</li>
   <li><strong>SENAMHI ACTUAL:</strong> <strong>__SENAMHI_STATIONS__ ESTACIONES</strong> SELECCIONADAS; __REPORTING_STATIONS__ CON DATOS.</li>
   <li>PARA COMPARABILIDAD, SE USAN SOLO LAS ESTACIONES ACTUALES CON REFERENCIA PISCO VÁLIDA, CON EL MISMO CONJUNTO PARA EL HISTÓRICO Y EL ACTUAL DE CADA MES.</li>
  </ul>
 </aside>
 <main class="main">
  <header class="topbar">
   <div class="header-title" style="display:flex;align-items:center;gap:12px;min-width:0">
    <button id="filterToggle" class="menu-toggle" aria-controls="sidebar" aria-expanded="false" onclick="toggleSidebar()" aria-label="Abrir filtros" title="Cambiar indicador, zona y variables"><span class="filter-toggle-icon" aria-hidden="true">☰</span><span class="filter-toggle-label">Filtros</span></button>
    <a class="video-link" href="https://www.martin-martinez.com/observatorio-climatico/video-short.html" target="_blank" rel="noopener noreferrer"><svg aria-hidden="true" width="11" height="12" viewBox="0 0 11 12"><path d="M2 1.5L10 6L2 10.5Z" fill="currentColor"/></svg>Ver video El Niño</a>
    <div class="title"><h1>OBSERVATORIO CLIMÁTICO</h1><p class="update-stamp">Última actualización: __UPDATED_DATE__</p></div>
   </div>
   <div class="institution"><div class="institution-logo"><span class="bcrp-emblem" role="img" aria-label="BCRP" style="--emblem:url('__BCRP_LOGO__')"></span></div>
    <div class="institution-unit">Gerencia de Información<br>y Análisis Económico</div></div>
  </header>
  <section class="content">
   <div class="section-heading"><div><div class="eyebrow">INDICADORES CLIMÁTICOS</div><h2 id="indicatorHeading"></h2></div>
    </div>
   <div id="panelGrid">
   <article class="card regional">
    <div class="chart-heading" id="regionHeading"><h2 id="regionTitle"></h2></div>
    <div class="chart" id="regionChart"><p role="status">Cargando indicadores climaticos...</p></div>
   </article>
   <div id="charts" aria-live="polite"></div>
   </div>
   <div class="footer"><span id="footerSource">Fuente: <a href="https://www.gob.pe/institucion/senamhi/noticias/1398654-piscop-v3-0-la-nueva-referencia-de-datos-de-precipitacion-para-la-gestion-hidrica-y-el-monitoreo-climatico-en-el-peru" target="_blank" rel="noopener noreferrer">PISCO V3</a> y <a href="https://www.senamhi.gob.pe/mapas/mapa-estaciones-2/" target="_blank" rel="noopener noreferrer">SENAMHI</a></span>
    <p id="footerRainNote" class="footer-rain-note"></p>
    <p id="footerMethod" class="footer-rain-note">Valores en mm/día. Anomalía = promedio diario de lluvia - promedio diario histórico del mismo mes (1981-2025), en las mismas estaciones. Primero se netean los días del período y se promedian las diferencias de las estaciones con su referencia local. LLUVIAS = max(anomalía neta departamental, 0); SEQUÍAS = max(-anomalía neta departamental, 0). El límite de cero se aplica después de ese promedio. Cero en Lluvias significa sin exceso sobre la referencia, no ausencia de precipitación. Meses completos: acumulado / días calendario, incluidos años bisiestos. Mes actual: promedio de los días numéricos disponibles por estación; avance, sin estimar días futuros. Referencia diaria: promedio histórico mensual / días del mes completo. Promedio departamental: estaciones comparables con igual peso (peso 1/N). Agregado regional: departamentos ponderados por número de celdas PISCO × precipitación media anual.</p>
   </div>
  </section>
 </main>
</div>
"""


def publication_timestamp(value=None):
    """Return the publication instant and visible time in an explicit zone."""
    zone = ZoneInfo('America/New_York')
    moment = datetime.fromisoformat(value) if value else datetime.now(zone)
    if moment.utcoffset() is None:
        raise ValueError('La fecha de publicacion debe incluir zona horaria.')
    local = moment.astimezone(zone)
    period = 'a. m.' if local.hour < 12 else 'p. m.'
    label = local.strftime('%d/%m/%Y, %I:%M') + ' ' + period + ' (Nueva York)'
    return {'generated_at': local.isoformat(timespec='seconds'),
            'generated_on': local.date().isoformat()}, label


def render_html(payload: dict) -> str:
    generated, update_label = publication_timestamp(payload.get('generated_at'))
    payload = {**payload, **generated}
    display_payload = ({key: value for key, value in payload.items() if key != 'rain_daily_observations'}
                       if os.environ.get('DASHBOARD_CHAT_ENDPOINT', '').strip() else payload)
    serialized = json.dumps(display_payload, ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<', '\\u003c')
    # Official emblem: https://estadisticas.bcrp.gob.pe/estadisticas/series/images/logo-70-espacio.png
    logo = base64.b64encode((HERE / 'assets' / 'bcrp-logo.png').read_bytes()).decode('ascii')
    body = BODY.replace('__BCRP_LOGO__', 'data:image/png;base64,' + logo)
    body = body.replace('__UPDATED_DATE__', update_label)
    total_cells = sum(int(item.get('n_grid_cells', 0)) for item in payload['departments'])
    body = body.replace('__PISCO_CELLS__', f'{total_cells:,}'.replace(',', '.'))
    station_metadata = (payload.get('rain_current') or {}).get('metadata', {})
    for marker, field in [('__SENAMHI_STATIONS__', 'selected_station_count'),
                          ('__REPORTING_STATIONS__', 'reporting_station_count')]:
        count = station_metadata.get(field)
        body = body.replace(marker, str(int(count)) if count is not None else '-')
    css = template_css() + """
    :root{--bg:#f7f9fc;--ink:#24364b;--muted:#687b91;--blue:#4776d0;
      --line:#e1e8f1;--shadow:0 8px 30px rgba(45,65,100,.04)}
    html,body{height:auto;min-height:100%;overflow-x:clip}
    .main{min-width:0}.content{max-width:1600px;padding-top:26px}
    .sidebar{background:linear-gradient(165deg,#fff,#f0f5fc);border-right:1px solid #e1e8f1;color:#24364b}
    .logo .amazon{color:#355579;font-size:27px;letter-spacing:-.04em;text-align:center}
    .logo .internal,.sidebar-note,.field label{color:#637992}
    .section-title{color:#7188a3;border-color:#dde6f1;margin-top:24px}
    .field select{border:1px solid #d7e1ee;background:#fff;color:#24364b;height:43px}
    .field select option{color:#24364b;background:#fff}
    .nav-block{background:#eaf1fc;border-color:#dbe6f5;margin-top:28px}
    .nav-title{color:#577cae}.topbar{background:#ffffffed;border-color:#e1e8f1}
    .topbar{height:auto;min-height:80px;gap:16px}
    .header-title{flex:1;justify-content:flex-start;position:relative;padding:0}
    .header-title .title{flex:1;min-width:0}
    .header-title .title,.header-title h1{text-align:center}
    .update-stamp{margin-top:5px;font-size:10px;color:#687b91;font-weight:500;line-height:1.5}
    .header-title .menu-toggle{position:absolute;left:0}
    .institution{flex-shrink:0;text-align:center;color:#355579}
    .institution-logo{display:flex;align-items:center;justify-content:center;background:#fff}
    .bcrp-emblem{display:block;width:48px;height:48px;background:#002665;
      -webkit-mask:var(--emblem) center/contain no-repeat;mask:var(--emblem) center/contain no-repeat}
    .institution-unit{font-size:9px;font-weight:800;line-height:1.4;margin-top:4px;max-width:260px;text-align:center}
    .region-panel{min-width:0}.region-footnote{font-size:10px;color:#687b91;line-height:1.5;margin:0;padding:6px 8px;border-top:1px solid #edf1f7}
    .chart-information{font-size:10px;color:#687b91;line-height:1.5;margin:0;padding:6px 8px;border-top:1px solid #edf1f7}
    .region-footnote+.chart-information{border-top:0;padding-top:0}
    .rangeslider-rangeplot{display:none}
    .rangeslider-bg,.rangeslider-slidebox{rx:6px;ry:6px}
    .rangeslider-slidebox{fill:rgba(71,118,208,.075);stroke:rgba(139,162,187,.16);stroke-width:.6px;transition:fill .15s}
    .rangeslider-slidebox:hover{fill:rgba(71,118,208,.12)}
    .rangeslider-mask-min,.rangeslider-mask-max{fill:#fff!important;fill-opacity:.72!important}
    .rangeslider-handle-min,.rangeslider-handle-max{width:6px;height:12px;y:-1px;rx:3px;ry:3px;stroke:#9aadc2;stroke-opacity:.65;fill:#fff;filter:drop-shadow(0 1px 2px #3555791f)}
    .rangeslider-grabarea-min,.rangeslider-grabarea-max{height:24px;y:-7px}
    .classification-note{font-size:10px;color:#637992;line-height:1.5;margin-top:12px}.classification-note a{color:#4776d0}
    .top-pill{color:#577cae;background:#edf3fd;border-color:#dce7f8}
    .hero{padding:28px 32px;border-radius:22px;background:radial-gradient(ellipse at 95% 0%,#e7efff,transparent 60%),linear-gradient(120deg,#eff5ff,#f9fbff);color:#355579;margin-bottom:22px;border:1px solid #e0e9f7;box-shadow:0 10px 30px #4776d009}
    .eyebrow{font-size:10px;letter-spacing:.16em;font-weight:800;color:#608d94;margin-bottom:9px}
    .hero .eyebrow{color:#718eae}.hero h2{font-size:clamp(23px,3vw,32px);letter-spacing:-.045em;font-weight:700}
    .card{border-radius:18px;border-color:#e0e9ea;padding:23px;box-shadow:var(--shadow)}
    .card h2{text-align:left;font-size:15px;color:#355579}.card .sub{text-align:left;font-weight:400;font-size:11px;margin-top:7px}
    .regional{margin:0;border-top:3px solid #b9ccef;background:linear-gradient(180deg,#f7faff,#fff 35%)}
    .regional h2{font-size:15px;text-align:center}.regional .eyebrow{margin-bottom:6px;text-align:center}
    .section-heading{display:flex;justify-content:space-between;align-items:end;gap:15px;margin-bottom:17px}
    .section-heading h2{font-size:20px;letter-spacing:-.03em}.section-heading span{font-size:11px;color:#7d9399}
    #panelGrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;align-items:stretch}
    #panelGrid .card{min-width:0}#charts{display:contents}
    #panelGrid.atsm-view .regional{grid-column:1/-1}.field select:disabled{background:#eef2f6;color:#96a3b4;cursor:not-allowed}
    #regionChart.atsm-layout{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:20px;align-items:start}
    .ocean-panel{min-width:0;grid-column:1}.ocean-heading{margin:4px 0 0;gap:8px}.ocean-heading h3{font-size:16px;color:#24364b}.atsm-monitor{grid-column:2;grid-row:1;margin-top:20px;padding:18px;background:linear-gradient(160deg,#fff,#f8faff);border:1px solid #e1e8f1;border-radius:18px;min-width:0;box-shadow:0 8px 26px #24364b08}
    .atsm-monitor h3{font-size:14px;font-weight:800;color:#24364b;text-align:center;letter-spacing:-.02em}.atsm-monitor>p{font-size:11px;color:#687b91;line-height:1.6;margin-top:8px}
    .atsm-monitor table{width:180px;max-width:100%;table-layout:fixed;border-collapse:collapse;margin:16px auto;font-size:12px}
    .atsm-monitor th{font-size:10px;letter-spacing:.06em;color:#687b91;text-align:left;padding:9px 5px;border-bottom:1px solid #dce5ef}.atsm-monitor th:last-child{text-align:center}
    .atsm-monitor td{padding:12px 5px;border-bottom:1px solid #edf1f7}.atsm-monitor td:first-child{font-weight:600}.atsm-monitor td:nth-child(2){font-size:13px;font-weight:700;font-variant-numeric:tabular-nums;color:#24364b;text-align:center;white-space:nowrap;letter-spacing:-.02em}
    .atsm-monitor .provisional{background:#f1f6fc}.atsm-table-note a{color:#4776d0;text-decoration:underline}
    .sst-comparison{grid-row:2;margin-top:0;padding:14px}.sst-comparison table{width:100%;font-size:11px;margin:12px auto}.sst-comparison th{font-size:10px;letter-spacing:0;text-align:center;padding:8px 3px;overflow-wrap:anywhere}.sst-comparison th:first-child{width:17%}.sst-comparison th:nth-child(2){width:25%;color:#16803c}.sst-comparison td,.sst-comparison td:nth-child(2){font-size:11px;text-align:center;padding:7px 3px;white-space:nowrap;font-variant-numeric:tabular-nums;color:#24364b}.sst-comparison td:nth-child(2){color:#16803c}.sst-comparison td.above-average{color:#c62828;font-weight:800}
    @media(max-width:1100px){#regionChart.atsm-layout{grid-template-columns:minmax(0,1fr) 330px;gap:10px}}
    @media(max-width:900px){#regionChart.atsm-layout{grid-template-columns:1fr}.atsm-monitor{grid-column:1;grid-row:auto;margin-top:0}}
    #charts .card{transition:transform .2s,box-shadow .2s}#charts .card:hover{transform:translateY(-2px);box-shadow:0 12px 32px #17465312}
    .method{margin-top:24px;background:#f0f4fa;box-shadow:none}
    .method p{font-size:12px;color:var(--muted);line-height:1.7;margin-top:6px}
    .sidebar-note{font-size:12px;line-height:1.8;color:var(--muted)}
    .sidebar .sidebar-note{color:#637992}
    .sidebar ul{list-style:none;padding-left:0}
    .station-summary{padding-left:18px;margin:10px 0}.station-summary li{margin-bottom:10px}.station-summary strong{font-weight:800}
    .footer{gap:12px;flex-wrap:wrap;align-items:baseline}
    .footer-rain-note{flex-basis:100%;margin:0;line-height:1.6;color:#687b91;font-size:11px}
    .nav-block .sidebar-note strong{font-weight:800}
    .event-options{list-style:disc;padding-left:18px;margin:12px 0 0;color:#637992;font-size:12px}
    .event-options li{margin:10px 0}.event-options label{display:inline-flex;align-items:center;gap:8px;cursor:pointer}
    .event-options input{width:14px;height:14px;accent-color:#4776d0;cursor:pointer}.event-options strong{font-weight:800}
    .chart-shell{position:relative;min-width:0}
    .chart-heading{display:flex;align-items:center;gap:8px;min-width:0}
    .chart-heading h2{flex:1;min-width:0;margin:0}
    .regional .chart-heading::before{content:"";width:60px;flex-shrink:0}
    .chart-actions{flex-shrink:0;line-height:0}
    .excel-download{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:29px;padding:4px 9px;
      border:1px solid #9bb7ce;border-radius:7px;background:#dceaf5;
      color:#345776;font:700 11px 'Segoe UI',Arial,sans-serif;cursor:pointer;transition:background .2s,color .2s}
    .excel-download strong{font-weight:800}.excel-icon{display:inline-flex;align-items:center}
    .excel-download:hover{background:#c9deee;color:#234964;border-color:#769dbb}
    .excel-download:focus-visible{outline:2px solid #4776d0;outline-offset:3px}
    .excel-download:disabled{opacity:.65;cursor:wait}
    .app{grid-template-columns:270px minmax(0,1fr)}
    .content{width:100%}.region-panel,.chart{min-width:0}
    .title h1{overflow-wrap:anywhere}.footer a,.atsm-table-note{overflow-wrap:anywhere}
    .video-link{display:inline-flex;align-items:center;justify-content:center;gap:6px;flex-shrink:0;padding:9px 12px;
      border:1px solid #e5b1b1;border-radius:9px;background:#fff1f1;color:#a33434;text-decoration:none;
      font:600 11px 'Segoe UI',Arial,sans-serif;white-space:nowrap;animation:video-glow 3.2s ease-in-out infinite}
    .video-link:hover{background:#ffe1e1;color:#8c2525;animation-play-state:paused}
    .video-link:focus-visible{outline:2px solid #ba4545;outline-offset:3px;animation:none}
    @keyframes video-glow{0%,100%{opacity:1;box-shadow:0 0 0 0 #ba454500}50%{opacity:.82;box-shadow:0 0 0 3px #ba454518}}
    .close-filters{display:none}.menu-toggle{width:44px;height:44px;touch-action:manipulation;flex-direction:column;align-items:center;justify-content:center;padding:0;gap:0}
    .filter-toggle-icon{display:block;font-size:17px;line-height:20px}
    .filter-toggle-label{display:block;font-size:10px;font-weight:600;line-height:13px;letter-spacing:0}
    .menu-toggle:focus-visible{outline:2px solid #4776d0;outline-offset:3px}
    .event-options label{min-height:36px}.event-options input{width:18px;height:18px}
    @media(max-width:1200px){.app{grid-template-columns:240px minmax(0,1fr)}}
    @media(min-width:901px) and (max-width:1100px){#panelGrid{grid-template-columns:1fr}}
    @media(max-width:900px){
      .app{grid-template-columns:minmax(0,1fr)}
      .header-title{padding-left:44px}
      .sidebar{height:100dvh;max-width:90vw;padding-top:54px;overscroll-behavior:contain;visibility:hidden}
      .sidebar.open{visibility:visible}.filters-open{overflow:hidden}
      .close-filters{display:flex;position:absolute;right:12px;top:10px;width:36px;height:36px;
        align-items:center;justify-content:center;border:1px solid #d7e1ee;border-radius:10px;background:white;color:#355579}
      .field select{font-size:16px;min-height:44px}.event-options label{min-height:44px}
    }
    @media(max-width:760px){#panelGrid{grid-template-columns:1fr}}
    @media(max-width:600px){
      .topbar{display:grid;grid-template-columns:minmax(0,1fr);gap:10px;position:relative}
      .header-title{width:100%;min-height:44px;padding:0 0 0 44px;gap:8px!important}
      .video-link{padding:8px;font-size:10px;gap:4px}
      .institution{margin:0 auto!important}.institution-unit{max-width:100%}
      .content{padding:16px 10px 24px}.card{padding:12px!important;border-radius:14px}
      .section-heading h2{font-size:18px}.atsm-monitor{padding:14px;max-width:320px;width:100%;justify-self:center}
      .regional h2{font-size:13px}.region-footnote{padding:6px 0}
    }
    @media(prefers-reduced-motion:reduce){.sidebar,#charts .card{transition:none}.video-link{animation:none}}

    @media(max-width:650px){.hero{padding:25px}.section-heading{align-items:start;flex-direction:column}.card{padding:16px}}
    @media(max-width:560px){.topbar{align-items:flex-start;flex-wrap:wrap}.institution{margin-left:auto}.institution-unit{max-width:210px}.bcrp-emblem{width:40px;height:40px}}
    """
    css += '.pacific-locator{margin:0 0 18px;padding:14px;border:1px solid #e0e9ef;border-radius:14px;background:linear-gradient(145deg,#f7fbfd,#eef5fa);color:#42617a}.pacific-locator figcaption{display:flex;justify-content:space-between;gap:8px;align-items:center;font-size:12px;font-weight:600}.pacific-locator .locator-depth{font-size:11px;color:#658095;font-weight:400;white-space:nowrap}.pacific-locator svg{display:block;width:100%;height:auto;margin:8px 0 4px}.pacific-locator .locator-caption{margin:0;font-size:11px;line-height:1.5;color:#607b90}.pacific-locator .locator-caption strong{color:#277e94;font-weight:600}'
    css += '.subsurface-panel{min-width:0}.subsurface-note,.subsurface-unavailable{font-size:13px;line-height:1.6;color:#52677e}.subsurface-layout{grid-template-columns:minmax(0,1fr) 290px;gap:20px;align-items:start}.subsurface-chart{width:100%;min-width:0}.subsurface-monitor{overflow-x:auto;min-width:0}.subsurface-table{width:100%}.subsurface-unavailable{padding:24px}.subsurface-unavailable a,.subsurface-panel>a{color:#386da6}@media(max-width:1100px){.subsurface-layout{grid-template-columns:minmax(0,1fr)}.subsurface-monitor{justify-self:center;max-width:360px;width:100%}}'
    ocean_tables = (HERE / 'assets' / 'ocean_tables.js').read_text(encoding='utf-8')
    css += '.subsurface-image-dialog{width:min(760px,calc(100% - 24px));max-height:90dvh;box-sizing:border-box;border:1px solid #e3eaf1;border-radius:14px;padding:18px;overflow:auto;color:#344b63}.subsurface-image-dialog::backdrop{background:rgba(24,40,59,.35)}.subsurface-image-dialog h3{font-size:15px;margin:10px 0}.subsurface-image-dialog>button{display:block;margin-left:auto;min-height:44px;padding:8px 16px;border:1px solid #d7e1ec;border-radius:8px;background:#fff;color:#4776d0;cursor:pointer}.subsurface-ppt-frame{width:100%;overflow:hidden;margin:12px auto;max-width:700px;background:#fff}.subsurface-ppt-frame img{display:block;width:100%;height:auto}.subsurface-links{line-height:1.9}.subsurface-links a{display:inline-block}.subsurface-image-dialog .subsurface-note{font-size:11px;line-height:1.6}'

    css += '.subsurface-reference>a,.subsurface-validation>a{font-size:11px;color:#4776d0}.subsurface-validation{margin:12px 0 0;padding-top:8px;border-top:1px solid #edf1f4}.subsurface-validation>summary{font-size:12px;color:#4776d0;cursor:pointer;padding:7px 0}.subsurface-validation-table{margin:12px auto;font-size:11px}.subsurface-validation-table th,.subsurface-validation-table td{padding:7px 12px;text-align:center;white-space:nowrap}.subsurface-validation .rain-table-scroll{max-width:100%;overflow-x:auto}'
    subsurface = (HERE / 'assets' / 'subsurface.js').read_text(encoding='utf-8')
    subsurface_globe = (HERE / 'assets' / 'subsurface_globe.js').read_text(encoding='utf-8')
    global_sst_js = (HERE / 'assets' / 'global_sst.js').read_text(encoding='utf-8')
    css += (HERE / 'assets' / 'global_sst.css').read_text(encoding='utf-8')
    rain_tables = (HERE / 'assets' / 'rain_tables.js').read_text(encoding='utf-8')
    table_fit = (HERE / 'assets' / 'table_fit.js').read_text(encoding='utf-8')
    caudales_js = (HERE / 'assets' / 'caudales.js').read_text(encoding='utf-8')
    css += (HERE / 'assets' / 'caudales.css').read_text(encoding='utf-8')
    css += (HERE / 'assets' / 'subsurface_animation.css').read_text(encoding='utf-8')
    css += '.rain-table-note{font-size:10px;line-height:1.5;color:#52677e;margin:6px 0 0}.rain-departments{border-top:0;padding-top:4px}'
    css += '.rain-values{width:100%;max-width:100%;min-width:0;margin-top:12px;color:#24364b}.rain-table-scroll{max-width:100%;min-width:0;overflow-x:auto;overscroll-behavior-x:contain}.rain-values table{width:100%;border-collapse:collapse;border-top:1px solid #24364b;background:#fff;font-size:11px;font-variant-numeric:tabular-nums}.rain-values th,.rain-values td{padding:5px 6px;border:0;text-align:center;white-space:nowrap;background:#fff;font-weight:400}.rain-values td{min-width:40px}.rain-values th:first-child{width:68px;min-width:68px;text-align:center;padding-left:0}.rain-values thead th{font-weight:600}.rain-values th.rain-current-month{text-align:center;border-bottom:1px solid #24364b}.rain-values thead{border-bottom:1px solid #24364b}.rain-values tbody tr:last-child th,.rain-values tbody tr:last-child td{border-bottom:1px solid #24364b}.region-panel{min-width:0}'
    css += '.subsurface-monitor td.above-average{color:#dc2626;font-weight:700}'
    css += '.rain-values thead th{font-size:13px;font-weight:700}.rain-values td.rain-above-threshold{color:#dc2626;font-weight:700}'
    css += '#regionChart.atsm-layout{display:block}.atsm-layout .ocean-panel{margin-bottom:26px}.ocean-summary{display:grid;grid-template-columns:minmax(0,1fr) 220px;gap:22px;align-items:start}.ocean-values{margin-top:12px;min-width:0;max-width:100%}.ocean-values h3{font-size:13px;color:#42617a;margin:0 0 10px;font-weight:600}.ocean-values table{table-layout:auto;width:100%;margin:0}.ocean-values th:first-child{width:122px;min-width:122px}.ocean-values th,.ocean-values td{padding:8px 7px;text-align:center}.ocean-values tbody th{font-weight:600}.ocean-values td.above-average{color:#dc2626;font-weight:700}.ocean-notes{margin-top:12px;color:#687b91;font-size:11px;line-height:1.65}.ocean-notes p{margin:4px 0}.ocean-notes a{color:#4776d0;text-decoration:underline}.ocean-locator{margin:12px 0 0}.ocean-values.sst-comparison{padding:0;grid-row:auto;margin-top:12px}.ocean-values.sst-comparison th:nth-child(2),.ocean-values.sst-comparison td:nth-child(2){color:inherit}.ocean-values.sst-comparison td.above-average{color:#dc2626}.ocean-values.sst-comparison th,.ocean-values.sst-comparison td{font-size:inherit;padding:8px 7px}.ocean-values.sst-comparison thead th{font-size:13px}.ocean-values.sst-comparison tbody tr:first-child td{color:#16803c}@media(max-width:1100px){.ocean-summary{grid-template-columns:minmax(0,1fr)}.ocean-locator{width:220px;max-width:100%;justify-self:end;margin-top:0}}'

    css += '.ocean-chart-row{display:grid;grid-template-columns:minmax(0,1fr) 200px;gap:18px;align-items:center;min-width:0}.ocean-chart-row .ocean-locator{width:100%;max-width:200px;margin:0}.ocean-values th,.ocean-values td,.ocean-values.sst-comparison th,.ocean-values.sst-comparison td{padding:7px 4px}.ocean-values td{min-width:38px}.ocean-values th:first-child{min-width:118px}.ocean-values tbody tr:not(:first-child) th{font-weight:500}@media(max-width:900px){.ocean-chart-row{grid-template-columns:minmax(0,1fr)}.ocean-chart-row .ocean-locator{justify-self:end}}'
    css += '@media(min-width:901px){.ocean-chart-row .ocean-locator{transform:translateY(var(--ocean-map-offset,-24px))}}'
    css += '.ocean-locator-inset{position:absolute;right:28px;top:33px;width:128px;max-width:24%;margin:0;padding:7px;border-radius:9px;z-index:2;pointer-events:none;background:rgba(244,250,253,.92)}.ocean-locator-inset figcaption{font-size:10px}.ocean-locator-inset .locator-depth{display:none}.ocean-locator-inset svg{margin:4px 0}.ocean-locator-inset .locator-caption{font-size:8px;white-space:nowrap}.subsurface-layout .subsurface-panel{width:100%}#regionChart.subsurface-layout{display:block}.subsurface-chart-shell{position:relative;min-width:0}.subsurface-locator-inset{position:absolute;left:73px;bottom:100px;width:148px;max-width:28%;margin:0;padding:8px;z-index:2;pointer-events:none;background:rgba(244,250,253,.92)}.subsurface-locator-inset figcaption{font-size:10px}.subsurface-locator-inset .locator-depth{font-size:9px}.subsurface-locator-inset .locator-caption{font-size:9px}.subsurface-values td.above-average{color:#dc2626;font-weight:700}.subsurface-values .subsurface-note{font-size:11px;margin:5px 0;color:#687b91}.subsurface-values>a{font-size:11px;color:#4776d0}.subsurface-values .atsm-table-note{font-size:11px;color:#687b91;line-height:1.6;margin:6px 0}@media(max-width:600px){.ocean-locator-inset{width:98px;max-width:29%;right:12px}.ocean-locator-inset .locator-caption{font-size:6px}.subsurface-locator-inset{left:55px;width:115px;max-width:32%}}'
    css += '.rain-values table th,.rain-values table td{text-align:center;vertical-align:middle}.ocean-locator-inset{left:73px;right:auto;top:33px;width:110px}.ocean-locator-inset .locator-caption{display:none}@media(max-width:600px){.ocean-locator-inset{left:56px;right:auto;width:56px;padding:4px}.ocean-locator-inset figcaption{font-size:7px}}'
    css += '.rain-values table{width:max-content;min-width:0;max-width:none;table-layout:auto;margin-left:auto;margin-right:auto}.rain-values.sst-comparison table th,.rain-values.sst-comparison table td,.rain-values table th,.rain-values table td{width:auto;min-width:46px;text-align:center;vertical-align:middle}.rain-values table th:first-child,.rain-values.sst-comparison table th:first-child{width:auto;min-width:82px;padding-left:8px;padding-right:8px}.rain-values.sst-comparison table th:first-child{min-width:118px}'
    css += '.ocean-table-row{display:grid;grid-template-columns:minmax(0,max-content) 180px;gap:18px;align-items:center;justify-content:center;max-width:100%;min-width:0}.ocean-table-row>.rain-table-scroll{min-width:0;max-width:100%}.ocean-table-row>.table-locator{position:static;transform:none;pointer-events:auto;width:180px;max-width:100%;margin:0;padding:12px;justify-self:center}.ocean-table-row>.table-locator svg{width:100%;height:auto;margin:8px 0 4px}.ocean-table-row>.table-locator figcaption{font-size:11px}.ocean-table-row>.table-locator .locator-depth{display:inline;font-size:10px}.ocean-table-row>.table-locator .locator-caption{display:block;font-size:10px;white-space:normal}@media(max-width:900px){.ocean-table-row{grid-template-columns:minmax(0,1fr);gap:12px}.ocean-table-row>.rain-table-scroll{width:100%}}'
    css += '.ocean-table-row{--pacific-map-size:clamp(210px,17vw,280px);grid-template-columns:minmax(0,max-content) var(--pacific-map-size)}.subsurface-table-row{--pacific-map-size:clamp(260px,22vw,320px)}.ocean-table-row>.table-locator{width:var(--pacific-map-size);padding:14px;border-radius:14px}.ocean-table-row>.table-locator figcaption{font-size:12px}.ocean-table-row>.table-locator .locator-caption{font-size:11px}@media(max-width:900px){.ocean-table-row{grid-template-columns:minmax(0,1fr)}}'
    css += '.rain-values table thead tr.rain-period-headings th,.rain-values.sst-comparison table thead tr.rain-period-headings th{box-sizing:border-box;width:60px;min-width:60px;max-width:60px;padding-left:6px;padding-right:6px}'
    css += '@media(max-width:1100px){#panelGrid{grid-template-columns:minmax(0,1fr)}}@media(max-width:900px){.close-filters{width:44px;height:44px;right:8px;top:6px}}'
    css += '.ocean-panel>.chart-shell,.subsurface-chart-shell{width:100%;max-width:780px;margin-left:auto;margin-right:auto}'
    css += '.pacific-chart-row{--pacific-map-size:clamp(210px,17vw,280px);display:grid;grid-template-columns:minmax(0,780px) var(--pacific-map-size);gap:20px;align-items:center;justify-content:center;max-width:1120px;margin:0 auto;min-width:0}.pacific-chart-row>.chart-shell,.pacific-chart-row>.subsurface-chart-shell{width:100%;max-width:780px;min-width:0;margin:0 auto}.subsurface-chart-row{--pacific-map-size:clamp(260px,22vw,320px)}.pacific-chart-row>.chart-locator{width:var(--pacific-map-size);max-width:100%;margin:0;padding:14px;border-radius:14px;justify-self:center;position:static;pointer-events:auto}.chart-locator figcaption{font-size:12px}.chart-locator .locator-caption{font-size:11px}@media(min-width:1101px){.pacific-chart-row>.chart-locator{transform:translateY(var(--pacific-center-offset,0px))}}@media(max-width:1100px){.pacific-chart-row{grid-template-columns:minmax(0,780px);gap:14px}.pacific-chart-row>.chart-locator{transform:none}}'
    css += '.rain-values .rain-table-scroll[data-figure-fitted=true]{overflow:visible}.rain-values .figure-table-part{margin-top:10px}.rain-values .figure-fitted-table{max-width:100%}.rain-values .figure-fitted-table th,.rain-values .figure-fitted-table td{box-sizing:border-box}.rain-values .figure-fitted-table tbody th{white-space:normal}.rain-values .figure-table-part thead th{font-size:13px;font-weight:700}'
    css += '.rain-values table .rain-latest-value,.rain-values table .rain-extrema,.rain-values table .rain-observed-mean{background:#f4f9fc}.rain-values table .rain-latest-value{border-left:1px solid #b6cbd7}.rain-values table .rain-extrema-end{border-right:1px solid #b6cbd7}.rain-values table thead .rain-latest-value,.rain-values table thead .rain-extrema,.rain-values table thead .rain-observed-mean{border-top:1px solid #b6cbd7}.rain-values table tbody tr:last-child .rain-latest-value,.rain-values table tbody tr:last-child .rain-extrema,.rain-values table tbody tr:last-child .rain-observed-mean{border-bottom:1px solid #b6cbd7}.rain-values table td.rain-extrema,.rain-values table td.rain-observed-mean{color:#426278;font-weight:500}'
    css += '.chart-heading:has(.drought-subtitle){flex-wrap:wrap}.drought-subtitle{flex:0 0 100%;order:3;margin:0;color:#607991;font-size:12px;line-height:1.5;text-align:center}.rain-latest-summary-scroll{margin-top:12px}.rain-values table.rain-latest-summary{max-width:100%;min-width:0;border-top-color:#b6cbd7}.rain-latest-summary caption{padding:0 0 6px;text-align:center;color:#526f82;font-size:11px;font-weight:600}.rain-latest-summary tbody tr:last-child th{border-bottom-color:#b6cbd7}'
    css += '.subsurface-figure{margin:0;min-width:0;font-size:13px;line-height:1.6;color:#52677e}.subsurface-image{display:block;width:100%;max-width:1000px;height:auto;margin:12px auto}.subsurface-image[hidden]{display:none}.subsurface-error{padding:18px;background:#fff1f2;border-radius:8px}.subsurface-figure a{color:#386da6}'
    # Use the requested ASCII hyphen for Plotly negative tick labels too.
    css += (HERE / 'assets' / 'climate_chat.css').read_text(encoding='utf-8')
    chat_markup = (HERE / 'assets' / 'climate_chat.html').read_text(encoding='utf-8')
    avatar = (HERE / 'assets' / 'mm_bot_avatar.svg').read_text(encoding='utf-8')
    body += chat_markup.replace('__MM_BOT_AVATAR_TOGGLE__', avatar)
    chat_js = (HERE / 'assets' / 'climate_chat.js').read_text(encoding='utf-8')
    chat_endpoint = html_module.escape(os.environ.get('DASHBOARD_CHAT_ENDPOINT', ''), quote=True)
    split_resources = bool(payload.get('dashboard_resources'))
    if split_resources:
        plotly_url = html_module.escape(payload['dashboard_resources']['plotly'], quote=True)
        plotly_preload = f'<link rel="preload" as="script" href="{plotly_url}">'
        plotly_script = f'<script src="{plotly_url}"></script>'
        excel_scripts = ''
    else:
        plotly_preload = ''
        plotly_js = get_plotlyjs().replace(r'MINUS_SIGN:"\u2212"', 'MINUS_SIGN:"-"')
        plotly_script = f'<script>{plotly_js}</script>'
        excel_scripts = ''.join(f'<script>{(HERE / "assets" / name).read_text(encoding="utf-8")}</script>'
                                for name in ('jszip.min.js', 'export_excel.js'))
    return (f'<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="dashboard-chat-endpoint" content="{chat_endpoint}">'
            f'<title>Dashboard de lluvias Perú</title><style>{css}</style>'
            f'{plotly_preload}</head><body>{body}{plotly_script}{excel_scripts}'
            f'<script>window.DATA={serialized};\n{JS}\n{ocean_tables}\n{subsurface_globe}\n{subsurface}\n{rain_tables}\n{table_fit}\n{caudales_js}\n{global_sst_js}</script><script>{chat_js}</script></body></html>')


def validate_indicators(payload: dict) -> None:
    """Fail before writing a page if its departmental inputs are obsolete."""
    try:
        if not payload['departments'] or len(payload['months']) != 12:
            raise ValueError('Cobertura vacía o meses incompletos')
        for department in payload['departments']:
            for event in EVENTS:
                series = payload['series'][department['name']][event]
                for metric in ('rain', 'anomaly', 'precip_excess_mm', 'drought_mm'):
                    values = series[metric]
                    if len(values) != 12 or any(not math.isfinite(value) for value in values):
                        raise ValueError('Serie mensual inválida')
                    if metric != 'anomaly' and any(value < 0 for value in values):
                        raise ValueError('Indicador negativo')
        for field in ('regional_rain_series', 'regional_drought_series'):
            for region in range(1, 7):
                for event in EVENTS:
                    values = payload[field][str(region)][event]
                    if len(values) != 12 or any(not math.isfinite(value) or value < 0 for value in values):
                        raise ValueError('Indicador regional inválido')
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError('Datos departamentales inválidos. Ejecuta preparar_indicadores_dashboard.py.') from error


def integrate_station_comparison(raw: dict, monitoring: dict | None) -> dict:
    """Use matching station footprints without rewriting original PISCO exports."""
    if monitoring is None:
        return {**raw, 'rain_current': None}
    regional = monitoring['historical_regional_indicators']
    return {**raw, 'series': monitoring['historical_series'],
            'regional_rain_series': regional['rain'], 'regional_drought_series': regional['drought'],
            'metadata': {**raw['metadata'],
                         'spatial_calculation': 'PISCO en ubicaciones de estaciones; conjunto mensual igual al actual cuando hay datos.',
                         'current_senamhi': 'Conectado; comparación espacial por estaciones.',
                         'station_comparison': monitoring['metadata']},
            'rain_current': monitoring}


def load_paita_input(as_of=None):
    cutoff = as_of or datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    return load_paita_web(cutoff)


def load_coastal_input(as_of=None):
    cutoff = as_of or datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    return load_coastal_imarpe(as_of=cutoff)


def load_globe_geography():
    original = (HERE / 'assets' / 'world_land.json').read_bytes()
    source = json.loads((HERE / 'assets' / 'world_land.source.json').read_text(encoding='utf-8'))
    if hashlib.sha256(original).hexdigest() != source.get('sha256'):
        raise ValueError('La geografía del globo no coincide con la fuente verificada')
    geography = json.loads(original)
    if geography.get('type') != 'FeatureCollection' or not geography.get('features'):
        raise ValueError('La geografía del globo está vacía o no es válida')
    return geography


def load_caudales_input():
    snapshot = load_caudales(HERE / 'Caudales' / 'datos.json')
    # The current sheet needs observations only; archives remain reproducible on disk.
    return {**snapshot, 'geography': load_geography(), 'stations': [
        {key: value for key, value in station.items()
         if key not in ('series', 'series_sources')}
        for station in snapshot.get('stations', [])]}


def load_subsurface_input(as_of=None):
    cutoff = as_of or datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    snapshot = load_index(HERE / 'SST' / 'indice_subsuperficial.json', cutoff)
    return {**{key: value for key, value in snapshot.items() if key != 'presentation'},
            'animation': load_animation(),
            'layers': {key: {field: value for field, value in layer.items()
                             if field not in ('presentation', 'pentads')}
                       for key, layer in snapshot['layers'].items()}}


def write_publication(html: str, output: Path, snapshot_data: dict | None = None) -> Path:
    """Publish display data and the complete chat snapshot with matching generation."""
    from Chatbot.context import clean
    from tempfile import NamedTemporaryFile

    parts = html.rsplit('<script>window.DATA=', 1)
    if len(parts) != 2:
        raise ValueError('El HTML no contiene datos para publicar.')
    data, _ = json.JSONDecoder().raw_decode(parts[1])
    if not isinstance(data, dict) or not data.get('generated_at'):
        raise ValueError('La publicacion debe incluir su fecha de generacion.')
    if snapshot_data is not None:
        if not isinstance(snapshot_data, dict) or any(
                snapshot_data.get(key) != data.get(key) for key in ('generated_at', 'generated_on')):
            raise ValueError('La pagina y los datos completos deben tener la misma generacion.')
        data = snapshot_data
    snapshot = json.dumps(clean(data), ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    for path, content in ((output.with_name('chat-data.json'), snapshot), (output, html)):
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                suffix='.tmp', delete=False) as handle:
            temporary = Path(handle.name)
            try:
                handle.write(content)
            except Exception:
                handle.close()
                temporary.unlink(missing_ok=True)
                raise
        try:
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return output

DEFERRED_DASHBOARD_DATA = {
    'subsurface': ('subsurface', 'globe_geography'),
    'caudales': ('caudales',),
    'global': ('global_sst', 'coastal_imarpe'),
}


def write_dashboard_resource(output: Path, name: str, extension: str, content: bytes) -> str:
    """Give each immutable resource its own URL for browser caching."""
    fingerprint = hashlib.sha256(content).hexdigest()[:16]
    relative = f'dashboard-assets/{name}-{fingerprint}.{extension}'
    resource = output.parent / relative
    resource.parent.mkdir(parents=True, exist_ok=True)
    if not resource.is_file() or resource.read_bytes() != content:
        resource.write_bytes(content)
    return relative


def publish_dashboard(payload: dict, output: Path) -> Path:
    generated, _ = publication_timestamp(payload.get('generated_at'))
    full = {**payload, **generated}
    if not os.environ.get('DASHBOARD_CHAT_ENDPOINT', '').strip():
        return write_publication(render_html(full), output, snapshot_data=full)
    paths = {}
    for name, keys in DEFERRED_DASHBOARD_DATA.items():
        section = {key: full.get(key) for key in keys}
        encoded = json.dumps(section, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
        paths[name] = write_dashboard_resource(output, name, 'json', encoded)
    excel = b'\n;\n'.join((HERE / 'assets' / name).read_bytes()
                           for name in ('jszip.min.js', 'export_excel.js'))
    paths['excel'] = write_dashboard_resource(output, 'excel', 'js', excel)
    plotly = (HERE / 'assets' / 'plotly-basic-3.5.0.min.js').read_bytes()
    plotly = plotly.replace(rb'MINUS_SIGN:"\u2212"', b'MINUS_SIGN:"-"')
    paths['plotly'] = write_dashboard_resource(output, 'plotly-basic', 'js', plotly)
    deferred = {key for keys in DEFERRED_DASHBOARD_DATA.values() for key in keys}
    display = {key: value for key, value in full.items() if key not in deferred}
    display['dashboard_resources'] = paths
    return write_publication(render_html(display), output, snapshot_data=full)


def build_dashboard(source: Path = DATA_PATH, output: Path = OUTPUT_PATH, as_of=None) -> Path:
    if not source.is_file():
        raise FileNotFoundError(f'Falta {source}. Ejecuta preparar_dashboard.py y preparar_indicadores_dashboard.py en la carpeta PISCO V3.')
    raw = json.loads(source.read_text(encoding='utf-8'))
    validate_indicators(raw)
    paita = load_paita_input(as_of)
    from fuentes_lluvias.monitoreo import load_monitoring
    from Chatbot.rain_snapshot import load_daily_observations
    rain_current = load_monitoring(RAIN_DIRECTORY / 'observaciones_diarias.csv',
                                  RAIN_DIRECTORY / 'estaciones.json', source)
    rain_weekly = load_rain_weekly(RAIN_DIRECTORY / 'observaciones_diarias.csv',
                                  RAIN_DIRECTORY / 'estaciones.json',
                                  source.with_name('pisco_referencia_estaciones.json'), rain_current,
                                  raw['metadata']['spatial_weights'],
                                  {item['name']: str(item['region']) for item in raw['departments']}) if rain_current is not None else None
    daily_observations = load_daily_observations(
        RAIN_DIRECTORY / 'observaciones_diarias.csv', RAIN_DIRECTORY / 'estaciones.json',
        {item['name']: str(item['region']) for item in raw['departments']}, as_of=as_of)
    display = integrate_station_comparison(raw, rain_current)
    payload = {**display, 'regional_indicators': {
        'rain': display['regional_rain_series'], 'drought': display['regional_drought_series']},
        'atsm': load_atsm(), 'atsm_current': load_current_atsm(), 'rain_current': rain_current, 'paita': paita,
        'subsurface': load_subsurface_input(as_of), 'rain_weekly': rain_weekly,
        'caudales': load_caudales_input(),
        'rain_daily_observations': daily_observations,
        'globe_geography': load_globe_geography(),
        'global_sst': load_global_sst(as_of=as_of),
        'coastal_imarpe': load_coastal_input(as_of)}
    return publish_dashboard(to_daily_rainfall(payload), Path(output))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=DATA_PATH)
    parser.add_argument('--output', type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()
    print(f'Dashboard generado: {build_dashboard(args.data, args.output)}')


if __name__ == '__main__':
    main()
