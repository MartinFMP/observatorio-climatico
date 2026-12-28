function selectedSubsurfaceMonitor(){
  const source=data.subsurface;
  const selected=source.layers?.[$('subsurfaceDepth').value];
  if(!selected)return null;
  return {...selected,region:source.region,latitude:source.latitude,longitude:source.longitude,
    baseline:selected.baseline||source.baseline,animation:source.animation,consultation_at:source.consultation_at};
}
function subsurfacePacificLocator(zone='subsurface',context='main',monitor=null){
  return createOceanGlobe(zone,monitor);
}
function pacificChartRow(shell,zone,context,monitor=null){
  const row=document.createElement('div');
  row.className='pacific-chart-row'+(zone==='subsurface'?' subsurface-chart-row':'');
  const map=subsurfacePacificLocator(zone,context,monitor);
  map.className='pacific-locator chart-locator '+(zone==='subsurface'?'subsurface-chart-locator subsurface-globe':'ocean-locator subsurface-globe');
  if(zone==='subsurface'){
    const visual=document.createElement('aside');visual.className='subsurface-visual-column';
    const animation=createSubsurfaceAnimation(monitor?.animation);
    if(animation)visual.append(animation);visual.append(map);row.append(shell,visual);
  }else row.append(shell,map);return row;
}
function centerPacificChartMap(chart,row){
  const layout=chart._fullLayout;
  if(layout?._size){
    row.style.setProperty?.('--pacific-center-offset',(layout._size.t+layout._size.h/2-layout.height/2)+'px');
    row.style.setProperty?.('--subsurface-plot-top',layout._size.t+'px');
  }
}
function subsurfaceConsultation(monitor){
  const timestamp=monitor.consultation_at||monitor.retrieved_at;
  const queried=typeof timestamp==='string'&&/(?:Z|[+-]\d{2}:\d{2})$/.test(timestamp)?new Date(timestamp):null;
  if(!queried||!Number.isFinite(queried.getTime()))return ' \u00daltima consulta: no disponible.';
  const parts=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',year:'2-digit',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:true}).formatToParts(queried);
  const part=type=>parts.find(item=>item.type===type)?.value;
  return (monitor.consultation_at?' \u00daltima consulta conjunta: ':' \u00daltima consulta: ')+part('day')+'/'+part('month')+'/'+part('year')+' a las '+part('hour')+':'+part('minute')+' '+part('dayPeriod').toLowerCase()+'.';
}
function subsurfaceSource(container,monitor){
  const note=document.createElement('p');note.className='subsurface-note';
  note.textContent='Anomalía térmica mensual de '+monitor.depth+', en '+monitor.region+' ('+monitor.latitude+' / '+monitor.longitude+'). Período de referencia: '+monitor.baseline+'. Último mes publicado: '+(monitor.latest_month||'sin datos')+'.'+subsurfaceConsultation(monitor);
  const link=document.createElement('a');link.href=monitor.monthly_visual_url||'https://www.cpc.ncep.noaa.gov/products/GODAS/ocean_briefing.shtml';
  link.target='_blank';link.rel='noopener noreferrer';link.textContent='Datos Mensuales: NOAA GODAS';
  container.append(note);
  const links=document.createElement('p');links.className='subsurface-note subsurface-links';
  links.append(link);
  const animation=monitor.animation;
  if(animation?.frames?.length){
    const source=document.createElement('a');source.href=animation.source_url||'https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso_update/wkxzteq.shtml';
    source.target='_blank';source.rel='noopener noreferrer';source.textContent='Animaci\u00f3n: NOAA CPC';
    links.append(document.createTextNode(', '),source);
  }
  container.append(links);
}

function subsurfaceAdvance(monitor){
  const source=monitor.presentation,month=source?.pentad_center?.slice(0,7);
  const estimate=source?.estimate?.layers?.[monitor.depth.replace(/ m$/,'')];
  if(!estimate||!Number.isFinite(estimate.value)||source.date_verification_pending||
    !/^\d{4}-\d{2}-\d{2}$/.test(source.pentad_center||'')||source.pentad_center>monitor.as_of||
    month<=monitor.latest_month||month>monitor.as_of.slice(0,7))return null;
  return {month,estimate,value:estimate.value};
}
function subsurfaceEstimateText(estimate){
  const lower=estimate.estimate_kind==='lower_bound',upper=estimate.estimate_kind==='upper_bound';
  const value=lower?Math.floor(estimate.value*100)/100:upper?Math.ceil(estimate.value*100)/100:estimate.value;
  return (lower?'\u2265':upper?'\u2264':'~')+oceanTableValue(value,true);
}
function subsurfaceAdvanceNote(monitor){
  const source=monitor.presentation,advance=subsurfaceAdvance(monitor);
  if(!advance)return '';
  const date=source.pentad_center;
  return '* Avance aproximado del corte ecuatorial 90\u00b0O-80\u00b0O, pentada centrada en '+date.slice(8)+'/'+date.slice(5,7)+'/'+date.slice(2,4)+
    '; no es un promedio mensual cerrado de Ni\u00f1o 1+2. '+
    '\u2265/\u2264 indica una cota por colores fuera de escala. Solo se usan los p\u00edxeles clasificados ('+Math.round(advance.estimate.coverage_requested*100)+
    '% del recorte); no es un intervalo de confianza. La referencia clim\u00e1tica del PPT no est\u00e1 homologada a 1991-2020.';
}
function subsurfaceImageLink(container,monitor){
  const source=monitor.presentation;
  if(!source?.image_data_uri)return null;
  const dialog=document.createElement('dialog');dialog.className='subsurface-image-dialog';
  const heading=document.createElement('h3');heading.textContent='Avance Subsuperficial - PPT NOAA';
  const close=document.createElement('button');close.type='button';close.textContent='Cerrar';
  close.onclick=()=>dialog.close();
  const frame=document.createElement('div');frame.className='subsurface-ppt-frame';
  frame.style.aspectRatio=source.display_width+' / '+source.display_height;
  const image=document.createElement('img');image.src=source.image_data_uri;
  image.alt='Corte ecuatorial - pentada centrada en '+source.pentad_center;
  frame.append(image);
  const caption=document.createElement('p');caption.className='subsurface-note';
  caption.textContent=subsurfaceAdvanceNote(monitor);
  dialog.append(close,heading,frame,caption);
  drawSubsurfaceValidation(dialog,source.validation);container.append(dialog);
  const link=document.createElement('a');link.href='#imagen-subsuperficial';link.textContent='Ver Imagen';
  link.onclick=event=>{event.preventDefault();dialog.showModal();};
  return link;
}
function drawSubsurfaceValidation(container,report){
  const metrics=report?.metrics?.equator_0deg_conditional_matched_held_out;
  const candidate=report?.metrics?.equator_0deg_conditional_matched_offset_candidate;
  if(!metrics||!candidate||!Array.isArray(report.comparison))return;
  const details=document.createElement('details');details.className='subsurface-validation';
  const summary=document.createElement('summary');summary.textContent='Ver Contraste con Datos Numéricos';
  const text=document.createElement('p');text.className='subsurface-note';
  text.textContent='Contraste exploratorio con latitud 0° (hipótesis). Error medio absoluto: '+oceanTableValue(metrics.mae)+' °C en '+metrics.point_count+' capas no saturadas de la fecha reservada para validación. '+
    'Un ajuste de '+oceanTableValue(candidate.offset_to_add,true)+' °C lo redujo a '+oceanTableValue(candidate.held_out_mae)+' °C, pero no se aplica: solo hay dos fechas y la geometría y climatología del archivo no están certificadas.';
  const scroll=document.createElement('div');scroll.className='rain-table-scroll';
  const table=document.createElement('table');table.className='rain-monthly-table subsurface-validation-table';
  const head=document.createElement('thead'),header=document.createElement('tr');
  for(const title of ['Profundidad','PPT*','Numérico*','Error*']){
    const cell=document.createElement('th');cell.textContent=title;header.append(cell);
  }
  head.append(header);table.append(head);
  const body=document.createElement('tbody');
  for(const row of report.comparison){
    const line=document.createElement('tr');
    const lower=row.estimate_kind==='lower_bound',upper=row.estimate_kind==='upper_bound';
    const value=lower?Math.floor(row.estimate*100)/100:upper?Math.ceil(row.estimate*100)/100:row.estimate;
    const columns=[row.depth_from_m+'-'+row.depth_to_m+' m',(lower?'≥':upper?'≤':'~')+oceanTableValue(value,true),
      oceanTableValue(row.matched_reference,true),oceanTableValue(row.matched_point_error,true)];
    columns.forEach((value,i)=>{const cell=document.createElement(i===0?'th':'td');cell.textContent=value;line.append(cell);});
    body.append(line);
  }
  table.append(body);scroll.append(table);
  const foot=document.createElement('p');foot.className='subsurface-note';
  const date=report.comparison[0]?.center||'';
  foot.textContent='* '+date.slice(8,10)+'/'+date.slice(5,7)+'/'+date.slice(2,4)+': tres pentadas y los mismos píxeles interpretables. Las cotas no generan un error puntual. El ajuste se propuso con otra fecha, el 26/08/26.';
  const source=document.createElement('a');source.href=report.source_url;source.target='_blank';source.rel='noopener noreferrer';
  source.textContent='Datos Numéricos del Contraste: NOAA';
  details.append(summary,text,scroll,foot,source);container.append(details);
}
function drawSubsurfaceTable(container,monitor){
  const section=document.createElement('section');section.className='rain-values subsurface-values';
  const rows=subsurfaceClosedRows(monitor);
  const end=rows.at(-1)?.month;
  const periods=end?oceanTablePeriods({...monitor,chart_rows:rows,as_of:end+'-01'}):[];
  const months=['Ene','Feb','Mar','Abr','May','Jun','Jul','Ago','Sep','Oct','Nov','Dic'];
  const scroll=document.createElement('div');scroll.className='rain-table-scroll';
  const table=document.createElement('table');table.className='rain-monthly-table subsurface-table';
  const head=document.createElement('thead'),header=document.createElement('tr');
  const unit=document.createElement('th');unit.textContent='(\u00b0C)';header.append(unit);
  periods.forEach(period=>{
    const cell=document.createElement('th');
    cell.textContent=months[Number(period.month.slice(5))-1];
    header.append(cell);
  });
  head.append(header);table.append(head);
  const body=document.createElement('tbody'),row=document.createElement('tr'),label=document.createElement('th');
  label.textContent='2026/27';row.append(label);
  periods.forEach(period=>{
    const cell=document.createElement('td');cell.textContent=oceanTableValue(period.value,true);
    if(Number.isFinite(period.value)&&period.value>0)cell.className='above-average';
    cell.title=Number.isFinite(period.value)?period.month+' - promedio mensual publicado':period.month+' - sin dato mensual publicado';
    row.append(cell);
  });
  body.append(row);table.append(body);scroll.append(table);
  section.append(scroll);
  subsurfaceSource(section,monitor);container.append(section);

}
function drawSubsurfaceSeries(container){
  const monitor=selectedSubsurfaceMonitor();
  $('regionTitle').textContent='Anomalía Subsuperficial de Niño 1+2 ('+(monitor?.latitude||data.subsurface.latitude)+' / '+(monitor?.longitude||data.subsurface.longitude)+', '+(monitor?.depth||$('subsurfaceDepth').value+' m')+')';
  if(!monitor||!monitor.chart_rows?.length){
    const message=document.createElement('p');message.className='subsurface-unavailable';
    message.textContent='No hay datos disponibles para esta profundidad.';container.append(message);return;
  }
  const panel=document.createElement('div');panel.className='subsurface-panel';
  const chart=document.createElement('div');chart.className='subsurface-chart';
  const shell=document.createElement('div');shell.className='subsurface-chart-shell';
  shell.append(chart);
  const row=pacificChartRow(shell,'subsurface','main',monitor);
  panel.append(row);container.append(panel);
  const x=Array.from({length:21},(_,i)=>i);
  const months=['Ene','Feb','Mar','Abr','May','Jun','Jul','Ago','Sep','Oct','Nov','Dic'];
  const labels=x.map(i=>months[i%12]+'-'+(i<12?'26':'27'));
  const base={x,type:'scatter',mode:'lines+markers',connectgaps:false,marker:{size:5},
    customdata:labels,hovertemplate:'%{customdata}<br>%{y:.2f} °C<extra>%{fullData.name}</extra>'};
  const traces=events.map((event,i)=>({...base,y:monitor.calendar[event]||Array(21).fill(null),name:eventLabel(event),
    visible:eventEnabled(i),line:{color:colors[i],width:2.2}}));
  const current=new Map(subsurfaceClosedRows(monitor).map(row=>[row.month,row.value]));
  const observed=x.map(i=>current.get((i<12?'2026':'2027')+'-'+String(i%12+1).padStart(2,'0'))??null);
  const name='2026/27';
  traces.push({...base,y:observed,name,legendgroup:'current-subsurface',line:{color:'#111827',width:2.5}});
  const thermal=subsurfaceThermalBackground(traces);
  const tickIndexes=x.filter(i=>chart.clientWidth>=480||i%2===0);
  const plotted=Plotly.react(chart,traces,{...chartSizing(chart,true,traces),paper_bgcolor:'transparent',plot_bgcolor:'transparent',
    xaxis:{tickvals:tickIndexes,ticktext:tickIndexes.map(i=>labels[i]),range:[-0.25,20.25],tickangle:-45,gridcolor:'#edf1f4',rangeslider:horizontalRange()},
    yaxis:{title:{text:'Anomalía Subsuperficial (°C)'},range:thermal.range,showline:false,
      zeroline:true,zerolinecolor:'#9aa9b7',zerolinewidth:1,gridcolor:'#edf1f4',layer:'below traces'},
    shapes:thermal.shapes,annotations:thermal.annotations,
    hovermode:'x unified'},chartConfig());
  plotted?.then(()=>centerPacificChartMap(chart,row));
  addExcelDownload(chart,'Subsuperficial de Ni\u00f1o 1+2 ('+monitor.depth+')',labels,x,$('regionHeading'));
  drawSubsurfaceTable(shell,monitor);
}
function subsurfaceThermalBackground(traces){
  const values=traces.filter(trace=>trace.visible!==false&&trace.visible!=='legendonly').flatMap(trace=>trace.y).filter(Number.isFinite);
  const low=Math.min(-0.5,...values),high=Math.max(0.5,...values),padding=(high-low)*0.08;
  const range=[low-padding,high+padding];
  const rectangle={type:'rect',xref:'paper',x0:0,x1:1,yref:'y',layer:'below',line:{width:0}};
  const label={xref:'paper',x:0.02,xanchor:'left',yref:'y',showarrow:false};
  return {range,shapes:[
    {...rectangle,y0:0,y1:range[1],fillcolor:'rgba(239,68,68,0.06)'},
    {...rectangle,y0:range[0],y1:0,fillcolor:'rgba(59,130,246,0.06)'}],
    annotations:[{...label,y:range[1]*0.9,text:'<b>Caliente</b>',font:{size:12,color:'#b85c5c'}},
      {...label,x:0.98,xanchor:'right',y:range[0]*0.9,text:'<b>Frío</b>',font:{size:12,color:'#547eb3'}}]};
}
function drawSubsurface(){
  stopSubsurfaceAnimation();
  document.querySelectorAll('#regionChart .js-plotly-plot, #charts .js-plotly-plot').forEach(el=>Plotly.purge(el));
  const container=$('regionChart');container.replaceChildren();$('charts').replaceChildren();
  $('regionHeading').querySelectorAll('.chart-actions').forEach(el=>el.remove());
  container.style.display='block';container.style.gridTemplateColumns='';
  container.classList.toggle('subsurface-layout',true);
  drawSubsurfaceSeries(container);
}

// Published monthly observations only; a cached PPT approximation never enters this series.
function subsurfaceClosedRows(monitor){
  const current=monitor.as_of?.slice(0,7),published=monitor.latest_month;
  return (monitor.chart_rows||[]).filter(row=>/^\d{4}-\d{2}$/.test(row.month)&&
    Number.isFinite(row.value)&&row.month<current&&(!published||row.month<=published))
    .toSorted((a,b)=>a.month.localeCompare(b.month));
}
// The main application can call the hoisted stop function before this asset executes.
var subsurfaceAnimationController;
function stopSubsurfaceAnimation(){
  subsurfaceAnimationController?.dispose();subsurfaceAnimationController=null;
}
function createSubsurfaceAnimation(animation){
  stopSubsurfaceAnimation();
  const frames=(animation?.frames||[]).filter(frame=>/^data:image\/(?:png|jpeg|webp);base64,/.test(frame.image_data_url||''));
  if(!frames.length)return null;
  const figure=document.createElement('figure');figure.className='subsurface-animation';
  const heading=document.createElement('figcaption');heading.textContent=animation.source_label||'Evoluci\u00f3n Subsuperficial Ecuatorial';
  const image=document.createElement('img');image.className='subsurface-animation-frame';image.alt='Corte ecuatorial NOAA de anomal\u00eda t\u00e9rmica subsuperficial';
  const controls=document.createElement('div');controls.className='subsurface-animation-controls';
  const button=document.createElement('button');button.type='button';button.className='subsurface-play';button.setAttribute('aria-label','Reproducir animaci\u00f3n NOAA');
  const status=document.createElement('span');status.className='subsurface-animation-status';status.setAttribute('aria-live','polite');
  const progress=document.createElement('progress');progress.className='subsurface-animation-progress';progress.max=frames.length;
  progress.setAttribute('aria-label','Progreso de la animaci\u00f3n');progress.setAttribute('aria-valuemin','1');progress.setAttribute('aria-valuemax',String(frames.length));
  controls.append(button,status,progress);figure.append(heading,image,controls);
  if(/^data:image\/gif;base64,/.test(animation.download_data_url||'')){
    const download=document.createElement('a');download.className='subsurface-gif-download';
    download.href=animation.download_data_url;download.download='Subsuperficial_NOAA_2026.gif';
    download.innerHTML='<svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m-4-4 4 4 4-4M4 15v5h16v-5"/></svg>';download.title='Descargar GIF';download.setAttribute('aria-label','Descargar animaci\u00f3n GIF');
    figure.append(download);
  }
  let index=0,timer=null,playing=false,disposed=false;
  const show=()=>{image.src=frames[index].image_data_url;status.textContent=frames[index].label||('Cuadro '+(index+1)+' de '+frames.length);progress.value=index+1;progress.setAttribute('aria-valuenow',String(index+1));};
  const pause=()=>{if(timer!==null)clearTimeout(timer);timer=null;playing=false;button.hidden=false;figure.setAttribute('data-playing','false');button.textContent='\u25b6 Play';button.setAttribute('aria-label','Reproducir animaci\u00f3n NOAA');};
  const tick=()=>{
    if(disposed||!playing)return;
    if(index>=frames.length-1){pause();status.textContent+=' - Fin';return;}
    timer=setTimeout(()=>{index++;show();tick();},Math.max(100,Math.min(3000,Number(frames[index].duration_ms)||500)));
  };
  const play=()=>{if(disposed)return;pause();index=0;show();playing=true;button.hidden=true;figure.setAttribute('data-playing','true');button.textContent='\u23f8 Pausa';button.setAttribute('aria-label','Pausar animaci\u00f3n NOAA');tick();};
  const hidden=()=>{if(document.hidden)pause();};
  button.addEventListener('click',()=>playing?pause():play());
  document.addEventListener('visibilitychange',hidden);
  const controller={dispose:()=>{disposed=true;pause();document.removeEventListener('visibilitychange',hidden);}};
  subsurfaceAnimationController=controller;show();pause();
  if(!document.hidden&&!globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches)play();
  return figure;
}
