// Horizontal ocean tables use the rainfall presentation.
function oceanTableElement(tag,text,className){
  const node=document.createElement(tag);
  if(text!==undefined)node.textContent=text;
  if(className)node.className=className;
  return node;
}
function oceanTablePeriods(monitor=oceanMonitor()){
  const current=new Map(monitor.chart_rows.map(row=>[row.month,row]));
  const ordinal=month=>Number(month.slice(0,4))*12+Number(month.slice(5))-1;
  const end=ordinal(monitor.as_of.slice(0,7));
  const first=Math.max(Math.min(...monitor.chart_rows.map(row=>ordinal(row.month))),end-11);
  return Array.from({length:Math.max(0,end-first+1)},(_,index)=>{
    const value=first+index,month=Math.floor(value/12)+'-'+String(value%12+1).padStart(2,'0');
    return current.get(month)||{month};
  });
}
function oceanTableWeeks(){
  const monitor=oceanMonitor(),daily=Array.isArray(monitor.period_rows);
  const rows=(daily?monitor.period_rows:(monitor.weekly_rows||[]))
    .filter(row=>(daily?row.start:row.center)?.slice(0,7)===monitor.as_of.slice(0,7)&&row.end<=monitor.as_of)
    .map(row=>daily&&row.through&&row.through<row.end?{...row,calendar_end:row.end,end:row.through}:row)
    .toSorted((a,b)=>(a.start||a.center).localeCompare(b.start||b.center));
  const weeks=rows.filter(row=>row.kind!=='day');
  if(weeks.length<2)return rows;
  const weight=row=>Number.isFinite(row.day_count)?Math.max(0,row.day_count):
    Math.round((Date.parse(row.end)-Date.parse(row.start))/86400000)+1;
  const weighted=key=>{
    const valid=weeks.filter(row=>Number.isFinite(row[key])&&weight(row)>0);
    const days=valid.reduce((sum,row)=>sum+weight(row),0);
    return days?valid.reduce((sum,row)=>sum+row[key]*weight(row),0)/days:null;
  };
  const merged={start:weeks[0].start,end:weeks.at(-1).end,kind:daily?'week':undefined,
    combined:true,value:weighted('value'),sst_value:weighted('sst_value'),baseline_value:weighted('baseline_value'),
    source_periods:weeks.map(row=>({...row}))};
  return rows.flatMap(row=>row===weeks[0]?[merged]:row.kind==='day'?[row]:[]);
}
function oceanDetailTitle(period){
  const source=period.kind?'IMARPE':'NOAA';
  const label=period.combined?'Semanas '+source+': '+period.start+' - '+period.end+'; Promedio ponderado por d\u00edas disponibles, sin imputar faltantes':period.kind==='day'?'D\u00eda '+source+': '+period.start:
    'Semana '+source+': '+period.start+' - '+period.end;
  const coverage=Number.isInteger(period.day_count)?'; '+period.day_count+(period.day_count===1?' d\u00eda con datos':' d\u00edas con datos'):'';
  return label+(period.center?' (centrada en '+period.center+')':'')+coverage;
}
function oceanTableValue(value,signed=false){
  if(!Number.isFinite(value))return '-';
  if(Number(value.toFixed(2))===0)return '0';
  return (signed&&value>0?'+':'')+value.toLocaleString('es-ES',{minimumFractionDigits:2,maximumFractionDigits:2});
}
function oceanHorizontalTable(container,level){
  const monitor=oceanMonitor(),periods=oceanTablePeriods(),weeks=oceanTableWeeks();
  const daily=Array.isArray(monitor.period_rows)||['excel','imarpe'].includes(monitor.source_kind);
  const displayed=periods.filter(period=>daily||!weeks.length||period.month!==monitor.as_of.slice(0,7));
  const section=oceanTableElement('section',undefined,'rain-values ocean-values'+(level?' sst-comparison':''));
  const title=oceanTableElement('h3',(level?'TSM ':'ATSM ')+oceanName().toLocaleUpperCase('es-PE')+' (\u00b0C)');
  const scroll=oceanTableElement('div',undefined,'rain-table-scroll');
  const table=oceanTableElement('table',undefined,'rain-monthly-table ocean-monthly-table');
  const head=oceanTableElement('thead'),header=oceanTableElement('tr'),lower=oceanTableElement('tr',undefined,'rain-period-headings');
  const unit=oceanTableElement('th','(\u00b0C)');unit.rowSpan=2;header.append(unit);
  const months=['Ene','Feb','Mar','Abr','May','Jun','Jul','Ago','Sep','Oct','Nov','Dic'];
  periods.forEach(period=>{
    const current=period.month===monitor.as_of.slice(0,7);
    const provisional=oceanAdvance(period)&&Number.isFinite(level?period.sst_value:period.value);
    const cell=oceanTableElement('th',months[Number(period.month.slice(5))-1]+(current||provisional?'*':''),current?'rain-current-month':undefined);
    if(current)cell.colSpan=(daily?1:0)+weeks.length||1;else cell.rowSpan=2;
    header.append(cell);
  });
  if(daily)lower.append(oceanTableElement('th','Prom*'));
  else if(!weeks.length){
    const current=periods.find(period=>period.month===monitor.as_of.slice(0,7));
    lower.append(oceanTableElement('th',current?.through?'Al '+Number(current.through.slice(8)):'Sin Dato'));
  }
  weeks.forEach(week=>{
    const label=!daily?'Al '+Number(week.end.slice(8)):week.kind==='day'?String(Number(week.start.slice(8))):week.start.slice(0,7)===week.end.slice(0,7)?Number(week.start.slice(8))+'-'+Number(week.end.slice(8)):
      week.start.slice(8)+'/'+week.start.slice(5,7)+'-'+week.end.slice(8)+'/'+week.end.slice(5,7);
    const cell=oceanTableElement('th',label);cell.title=oceanDetailTitle(week);lower.append(cell);
  });
  head.append(header,lower);table.append(head);
  const body=oceanTableElement('tbody');
  const position=period=>(Number(period.month.slice(0,4))-2026)*12+Number(period.month.slice(5))-1;
  if(level){
    const historical=oceanTableElement('tr');historical.append(oceanTableElement('th','Promedio Hist\u00f3rico'));
    displayed.forEach(period=>historical.append(oceanTableElement('td',oceanTableValue(monitor.sst.climatology[position(period)]))));
    weeks.forEach(week=>{
      const cell=oceanTableElement('td',oceanTableValue(week.baseline_value));
      cell.title=(week.combined?oceanDetailTitle(week)+'. ':'')+(week.kind?'Referencia IMARPE: TSM menos anomal\u00eda de los mismos d\u00edas.':'Referencia semanal NOAA: SST menos anomal\u00eda de la misma semana.');historical.append(cell);
    });body.append(historical);
  }
  const current=oceanTableElement('tr');current.append(oceanTableElement('th','2026/27'));
  const observation=(period,weekly=false)=>{
    const value=level?period.sst_value:period.value;
    const reference=level?(weekly?period.baseline_value:monitor.sst.climatology[position(period)]):0;
    const provisional=!weekly&&Number.isFinite(value)&&oceanAdvance(period);
    const cell=oceanTableElement('td',oceanTableValue(value,!level));
    if(Number.isFinite(value)&&Number.isFinite(reference)&&value>reference)cell.className='above-average';
    cell.title=weekly?oceanDetailTitle(period):
      period.month+(provisional?' - avance provisional':'')+(period.through?' - hasta '+period.through.split('-').reverse().join('/'):'');
    return cell;
  };
  displayed.forEach(period=>current.append(observation(period)));
  weeks.forEach(week=>current.append(observation(week,true)));
  body.append(current);
  table.append(body);scroll.append(table);
  section.append(title,scroll);
  container.append(section);return section;
}
function drawATSMTable(container){
  return oceanHorizontalTable(container,false);
}
function drawSSTTable(container){return oceanHorizontalTable(container,true);}
function drawOceanNotes(container,level=false){
  const monitor=oceanMonitor();
  const notes=oceanTableElement('div',undefined,'ocean-notes');
  const reference=level?oceanTableElement('p',oceanReference(monitor),'atsm-table-note'):null;
  const current=monitor.rows[monitor.rows.length-1];
  const pending=monitor.chart_rows.filter(period=>period.month<monitor.as_of.slice(0,7)&&oceanAdvance(period)&&
    (Number.isFinite(period.value)||Number.isFinite(period.sst_value))).toSorted((a,b)=>a.month.localeCompare(b.month)).at(-1);
  const months=['Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre'];
  const pendingNote=pending?' '+months[Number(pending.month.slice(5))-1]+' de '+pending.month.slice(0,4)+
    ': avance provisional de semanas cerradas, pendiente de la publicaci\u00f3n mensual NOAA.':'';
  const close=monitor.last_week_close||pending?.through;
  const information=['excel','imarpe'].includes(monitor.source_kind)?oceanExcelNote(monitor):
    (current.status==='missing'?'* Sin dato publicado para el mes actual.':
      '* Avance mensual provisional: promedio de semanas cerradas con fecha NOAA en el mes.')+
      pendingNote+(close?' \u00daltimo cierre: '+close.split('-').reverse().join('/')+
      (monitor.last_week_center?' (fecha NOAA: '+monitor.last_week_center.split('-').reverse().join('/')+')':'')+'.':'');
  const note=oceanTableElement('p',information,'atsm-table-note');
  const source=oceanTableElement('p',undefined,'atsm-table-note ocean-source');
  if(['excel','imarpe'].includes(monitor.source_kind)){
    source.textContent='Fuente: '+monitor.source_label+(monitor.source_kind==='excel'?' ('+monitor.source_file+')':'')+'.';
    if(monitor.imarpe){
      const link=oceanTableElement('a',' Datos diarios IMARPE');link.href=level?monitor.imarpe.temperature_url:monitor.imarpe.anomaly_url;
      link.target='_blank';link.rel='noopener noreferrer';source.append(link);
    }
  }else{
    source.append(oceanTableElement('span','Fuente: NOAA CPC - '));
    [['Mensual','https://www.cpc.ncep.noaa.gov/data/indices/sstoi.indices'],
     ['Semanal','https://www.cpc.ncep.noaa.gov/data/indices/wksst9120.for']].forEach(([label,url],index)=>{
       if(index)source.append(oceanTableElement('span',' - '));
       const link=oceanTableElement('a',label);link.href=url;link.target='_blank';link.rel='noopener noreferrer';source.append(link);
     });
  }
  if(level&&monitor.source_kind==='imarpe'&&Array.isArray(monitor.monthly_reference?.sources)){
    monitor.monthly_reference.sources.forEach(item=>{
      const url=item.url;
      if(typeof url!=='string'||!url.startsWith('https://siofen-admin.imarpe.gob.pe/'))return;
      source.append(oceanTableElement('span',', '));
      const link=oceanTableElement('a',item.kind==='anomaly'?'ATSM Mensual IMARPE':'TSM Mensual IMARPE');
      link.href=url;link.target='_blank';link.rel='noopener noreferrer';source.append(link);
    });
  }
  const frequency=oceanTableElement('p',['excel','imarpe'].includes(monitor.source_kind)?
    (monitor.period_rows?.length?'Promedios de los d\u00edas disponibles. Semanas de lunes a domingo; la semana en curso se muestra por d\u00eda.':'Sin detalle diario disponible para el mes actual.'):
    'Semanas NOAA de domingo a s\u00e1bado, seg\u00fan su fecha central. El detalle semanal corresponde a 2026/27.'+
    (level?' Referencia semanal: SST menos anomal\u00eda de esa semana.':''),'atsm-table-note');
  if(reference)notes.append(reference);
  notes.append(note,frequency,source);
  if(monitor.historical_source?.note)notes.append(oceanTableElement('p',monitor.historical_source.note,'atsm-table-note paita-history-note'));
  if(!level&&monitor.anomaly_method_note)notes.append(oceanTableElement('p',monitor.anomaly_method_note,'atsm-table-note paita-anomaly-method'));
  container.append(notes);
}
