// Official global rasters and independent coastal station observations.
function globalSSTElement(tag,text,className){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(className)node.className=className;return node;}
function globalSSTSvg(tag,attributes={}){const node=document.createElementNS('http://www.w3.org/2000/svg',tag);Object.entries(attributes).forEach(([key,value])=>node.setAttribute(key,String(value)));return node;}
function globalSSTNumber(value){return Number.isFinite(value)?(Math.abs(value)<0.005?0:value).toLocaleString('es-ES',{minimumFractionDigits:2,maximumFractionDigits:2}):'-';}
function globalSSTDate(value){return typeof value==='string'&&/^\d{4}-\d{2}-\d{2}/.test(value)?value.slice(0,10).split('-').reverse().join('/'):'Fecha No Disponible';}
function globalSSTLink(label,url,className){try{if(new URL(url).protocol!=='https:')return null;const link=globalSSTElement('a',label,className);link.href=url;link.target='_blank';link.rel='noopener noreferrer';return link;}catch{return null;}}
function globalSSTFrame(frame,historical=false){
 const figure=globalSSTElement('figure',undefined,'global-sst-frame'),head=globalSSTElement('figcaption',undefined,'global-sst-caption');
 head.append(globalSSTElement('h3',frame.season||'','global-sst-season'));
 if(!historical)head.append(globalSSTElement('span','Última Imagen NOAA','global-sst-frame-kind'));
 if(frame.period_start&&frame.period_end)head.append(globalSSTElement('span',globalSSTDate(frame.period_start)+' - '+globalSSTDate(frame.period_end),'global-sst-period'));
 figure.append(head);
 if(/^data:image\/(png|jpeg|webp);base64,/.test(frame.image_data_url||'')){
  const image=globalSSTElement('img');image.src=frame.image_data_url;image.alt='Anomalía Global de Temperatura del Mar - '+frame.season+' - '+globalSSTDate(frame.period_end);image.loading='lazy';figure.append(image);
  const actions=globalSSTElement('div',undefined,'global-sst-image-actions'),download=globalSSTElement('a','↓ Descargar Imagen','global-sst-download');download.href=frame.image_data_url;download.download='ATSM-global-'+String(frame.season).replaceAll('/','-')+'.png';actions.append(download);
  const source=globalSSTLink('NOAA',frame.source_url);if(source)actions.append(source);figure.append(actions);
 }else figure.append(globalSSTElement('p','Imagen Histórica No Disponible','global-sst-unavailable'));
 const method=historical?(frame.method_note||(frame.method==='noaa_oisst_daily_mean'?'NOAA OISST - Promedio del Período Indicado'+(frame.reference_period?' - Referencia '+frame.reference_period:''):'')):'';
 if(method)figure.append(globalSSTElement('p',method,'global-sst-note'));
 return figure;
}
function globalSSTSparkline(series){
 const records=(series||[]).filter(row=>Number.isFinite(Date.parse(row.date))).slice(-90),values=records.map(row=>row.anomaly).filter(Number.isFinite);
 const svg=globalSSTSvg('svg',{viewBox:'0 0 300 90',role:'img','aria-label':'Evolución Diaria de la Anomalía de Temperatura del Mar',class:'global-coast-sparkline'});
 if(!values.length){svg.append(globalSSTSvg('title'));return svg;}
 const min=Math.min(0,...values)-.15,max=Math.max(0,...values)+.15,times=records.map(row=>Date.parse(row.date)),start=Math.min(...times),span=Math.max(86400000,Math.max(...times)-start),x=date=>8+(Date.parse(date)-start)/span*284,y=value=>75-(value-min)/(max-min)*63;
 svg.append(globalSSTSvg('path',{d:'M8 '+y(0)+'H292',stroke:'#ccdbe3','stroke-width':1,'stroke-dasharray':'3 4',fill:'none'}));
 let move=true,previous=null;
 const d=records.map(row=>{const time=Date.parse(row.date);if(!Number.isFinite(row.anomaly)){move=true;previous=time;return '';}
  const command=move||previous!==null&&time-previous>86400000*1.5?'M':'L';move=false;previous=time;return command+x(row.date).toFixed(2)+' '+y(row.anomaly).toFixed(2);}).join(' ');
 const latest=values.at(-1),color=latest>=0?'#dc645b':'#4a9bc5';svg.append(globalSSTSvg('path',{d,stroke:color,'stroke-width':2.6,fill:'none','stroke-linecap':'round','stroke-linejoin':'round',class:'global-coast-spark-path'}));
 return svg;
}
function globalSSTLatest(station,variable){
 const cutoff=data.coastal_imarpe?.as_of||data.atsm_current?.as_of;
 return [...(station.series||[]),station.latest,station.latest_sst].filter(row=>row&&Number.isFinite(row[variable])&&Number.isFinite(Date.parse(row.date))&&(!cutoff||row.date<=cutoff&&row.date.slice(0,4)===cutoff.slice(0,4)))
  .sort((a,b)=>a.date.localeCompare(b.date)).at(-1)||{};
}
function globalSSTStationCard(station){
 const card=globalSSTElement('section',undefined,'global-coast-card'),latest=globalSSTLatest(station,'anomaly'),temperature=globalSSTLatest(station,'sst'),value=latest.anomaly;
 const sst=temperature.sst,sstDate=temperature.date,date=latest.date||temperature.date;
 if(date)card.append(globalSSTElement('p','Último Dato Disponible','global-coast-latest-label'));
 card.append(globalSSTElement('h4',station.name),globalSSTElement('p',Number.isFinite(value)?(value>0?'+':'')+globalSSTNumber(value)+' °C':'Sin Información Disponible','global-coast-anomaly '+(Number.isFinite(value)?value>=0?'warm':'cold':'unavailable')),globalSSTElement('p',globalSSTDate(date),'global-coast-date'));
 if(Number.isFinite(sst))card.append(globalSSTElement('p','TSM: '+globalSSTNumber(sst)+' °C','global-coast-tsm'));
 if(Number.isFinite(sst)&&sstDate&&sstDate!==date)card.append(globalSSTElement('p','TSM del '+globalSSTDate(sstDate),'global-sst-note'));
 const available=(station.series||[]).filter(row=>Number.isFinite(row.anomaly));
 if(available.length)card.append(globalSSTSparkline(station.series),globalSSTElement('p','Evolución Diaria de la ATSM','global-sst-note'),globalSSTElement('p',globalSSTDate(available[0].date)+' - '+globalSSTDate(available.at(-1).date),'global-sst-note'));
 const source=globalSSTLink('IMARPE',station.anomaly_url||data.coastal_imarpe?.source_url);if(source)card.append(source);
 if(!Number.isFinite(value))card.append(globalSSTElement('p',Number.isFinite(sst)?'Solo temperatura publicada; sin anomalía disponible.':'Sin serie diaria de anomalía disponible.','global-sst-note'));
 if(station.status==='cached')card.append(globalSSTElement('p','Último registro conservado de IMARPE.','global-sst-note'));
 return card;
}
function globalSSTCountryPath(geometry,project){
 const line=points=>points.map((point,index)=>(index?'L':'M')+project(...point).map(value=>value.toFixed(2)).join(' ')).join(' ')+'Z';
 if(geometry?.type==='Polygon')return geometry.coordinates.map(line).join(' ');
 if(geometry?.type==='MultiPolygon')return geometry.coordinates.flatMap(polygon=>polygon.map(line)).join(' ');
 return '';
}
function globalSSTCoastPanel(){
 const panel=globalSSTElement('aside',undefined,'global-coast-panel'),head=globalSSTElement('div',undefined,'global-coast-heading');
 head.append(globalSSTElement('h3','Estaciones IMARPE'));panel.append(head);
 const cutoff=data.coastal_imarpe?.as_of||data.atsm_current?.as_of;
 const year=cutoff?.slice(0,4);
 const stations=(data.coastal_imarpe?.stations||[]).filter(station=>!year||['anomaly','sst'].some(variable=>{
  const record=globalSSTLatest(station,variable);return record.date?.slice(0,4)===year&&record.date<=cutoff;
 })),map=globalSSTSvg('svg',{viewBox:'0 0 250 360',role:'group','aria-label':'Estaciones Costeras del Perú',class:'global-coast-map'}),project=(lon,lat)=>[14+(lon+83)/16*235,12+(1-lat)/21*335];
 map.append(globalSSTSvg('rect',{x:0,y:0,width:250,height:360,rx:15,fill:'#e7f4fb'}));
 const countries=data.caudales?.geography?.countries?.features||[];
 countries.forEach(feature=>{const path=globalSSTCountryPath(feature.geometry,project);if(path)map.append(globalSSTSvg('path',{d:path,fill:feature.properties?.name==='Peru'?'#f1ecd9':'#f7f4e9',stroke:'#becdbb','stroke-width':.7,'fill-rule':'evenodd'}));});
 if(!countries.length){const title=globalSSTSvg('text',{x:125,y:165,'text-anchor':'middle',fill:'#69849a','font-size':13});title.textContent='Costa Peruana';map.append(title);}
 const ocean=globalSSTSvg('text',{x:20,y:320,fill:'#70a1b9','font-size':11,'letter-spacing':1,class:'global-coast-ocean'});
 ['OCÉANO','PACÍFICO'].forEach((text,index)=>{const line=globalSSTSvg('tspan',{x:20,y:320+index*15});line.textContent=text;ocean.append(line);});map.append(ocean);
 const detail=globalSSTElement('div',undefined,'global-coast-detail');detail.setAttribute('aria-live','polite');
 const choices=globalSSTElement('nav',undefined,'global-coast-choices');choices.setAttribute('aria-label','Seleccionar Estación IMARPE');
 const markers=[],buttons=[];let previousLabelY=-Infinity;
 const select=id=>{const station=stations.find(item=>item.id===id);if(!station)return;detail.replaceChildren(globalSSTStationCard(station));markers.forEach(({node,id:markId})=>node.setAttribute('aria-pressed',String(markId===id)));buttons.forEach(({node,id:buttonId})=>node.setAttribute('aria-pressed',String(buttonId===id)));};
 stations.forEach((station,index)=>{
  const button=globalSSTElement('button',station.name,'global-coast-choice');button.type='button';button.addEventListener('click',()=>select(station.id));buttons.push({node:button,id:station.id});choices.append(button);
  if(!Number.isFinite(station.latitude)||!Number.isFinite(station.longitude))return;
  const [x,y]=project(station.longitude,station.latitude),marker=globalSSTSvg('g',{role:'button',tabindex:0,class:'global-coast-marker','data-station-id':station.id,'aria-label':station.name+' - '+globalSSTNumber(globalSSTLatest(station,'anomaly').anomaly)+' °C'}),value=globalSSTLatest(station,'anomaly').anomaly;
  marker.append(globalSSTSvg('circle',{cx:x,cy:y,r:4.5,fill:Number.isFinite(value)?value>=0?'#df6c60':'#53a6d2':'#aab6be',stroke:'#fff','stroke-width':1.3}));
  const labelY=Math.max(y+3.5,previousLabelY+14);previousLabelY=labelY;
  const label=globalSSTSvg('text',{x:x+9,y:labelY,fill:'#476170','font-size':11.5,'paint-order':'stroke',stroke:'#f7f4e9','stroke-width':2});label.textContent=station.name;marker.append(label);
  marker.addEventListener('click',()=>select(station.id));marker.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();select(station.id);}});markers.push({node:marker,id:station.id});map.append(marker);
 });
 const body=globalSSTElement('div',undefined,'global-coast-body');body.append(map,detail);panel.append(body,choices);
 if(stations.length)select(stations.find(station=>station.id==='paita'&&Number.isFinite(globalSSTLatest(station,'anomaly').anomaly))?.id||stations.find(station=>Number.isFinite(globalSSTLatest(station,'anomaly').anomaly))?.id||stations[0].id);else detail.append(globalSSTElement('p','Sin Información Disponible','global-sst-note'));
 panel.append(globalSSTElement('p','ATSM Observada en Estación Costera (°C)','global-sst-note'));
 const available=stations.filter(station=>Number.isFinite(globalSSTLatest(station,'anomaly').anomaly));
 panel.append(globalSSTElement('p',available.length+' de '+stations.length+' Estaciones con ATSM Disponible','global-sst-note'));
 const latestDate=available.map(station=>globalSSTLatest(station,'anomaly').date).filter(Boolean).sort().at(-1);if(latestDate)panel.append(globalSSTElement('p','Última Observación: '+globalSSTDate(latestDate),'global-sst-note'));
 if(data.coastal_imarpe?.status==='partial_cache')panel.append(globalSSTElement('p','La fuente diaria no pudo actualizarse. Se muestran los registros conservados con su fecha de observación.','global-sst-note'));
 return panel;
}
function drawGlobalSST(){
 if(typeof Plotly!=='undefined')document.querySelectorAll?.('#regionChart .js-plotly-plot, #regionChart.js-plotly-plot, #charts .js-plotly-plot').forEach(plot=>Plotly.purge(plot));
 $('regionHeading')?.querySelectorAll?.('.chart-actions').forEach(actions=>actions.remove());$('regionChart').replaceChildren();$('charts').replaceChildren();$('regionTitle').textContent='Temperatura del Mar - Global';
 const source=data.global_sst||{},wrapper=globalSSTElement('div',undefined,'global-sst-dashboard'),current=globalSSTElement('div',undefined,'global-sst-current');
 current.append(globalSSTFrame(source.current||{season:'2026/27'}),globalSSTCoastPanel());wrapper.append(current);
 const history=globalSSTElement('div',undefined,'global-sst-history');(source.historical||[]).forEach(frame=>history.append(globalSSTFrame(frame,true)));wrapper.append(history);
 if(source.comparability_note)wrapper.append(globalSSTElement('p',source.comparability_note,'global-sst-note'));
 const consulted=source.retrieved_at||source.consulted_at;if(consulted&&Number.isFinite(Date.parse(consulted)))wrapper.append(globalSSTElement('p','Última Consulta: '+new Intl.DateTimeFormat('es-PE',{timeZone:'America/Lima',day:'2-digit',month:'2-digit',year:'2-digit',hour:'2-digit',minute:'2-digit',hour12:true}).format(new Date(consulted))+' (Perú)','global-sst-note'));
 $('charts').append(wrapper);
}
