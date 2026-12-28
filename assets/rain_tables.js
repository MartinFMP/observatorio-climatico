// Net signed anomalies with the original geographic weights before the zero bound.
function rainAnomalySummary(observation,metric){
  const sign=metric==='drought_mm'?-1:1;
  const stations=(observation?.station_values||[]).filter(station=>
    Number.isFinite(station.rain)&&Number.isFinite(station.baseline)&&station.day_count>0)
    .map(station=>({...station,signed_anomaly:sign*(station.rain-station.baseline),
      anomaly:Math.max(sign*(station.rain-station.baseline),0)}));
  const departments=[...new Set(stations.map(station=>station.department))].map(department=>{
    const members=stations.filter(station=>station.department===department);
    const supplied=members[0].department_weight;
    const signed=members.reduce((sum,station)=>sum+station.signed_anomaly,0)/members.length;
    return {anomaly:Math.max(signed,0),signed_anomaly:signed,
      weight:Number.isFinite(supplied)&&supplied>0?supplied:1};
  });
  const weight=departments.reduce((sum,department)=>sum+department.weight,0);
  const sorted=[...stations].sort((a,b)=>a.anomaly-b.anomaly);
  const signedSorted=[...stations].sort((a,b)=>a.signed_anomaly-b.signed_anomaly);
  const signedMean=weight?departments.reduce((sum,department)=>sum+department.signed_anomaly*department.weight,0)/weight:null;
  return {stations,minimum:sorted[0],maximum:sorted.at(-1),
    signed_minimum:signedSorted[0],signed_maximum:signedSorted.at(-1),
    signed_mean:signedMean,
    mean:signedMean===null?null:Math.max(signedMean,0)};
}
// Combine each station using its own observed days, preserving the reporting cohort.
function rainMergedStations(rows){
  const records=rows.flatMap(row=>row?.station_values||[]).filter(station=>
    station.station_id&&Number.isFinite(station.rain)&&station.day_count>0);
  return [...new Set(records.map(station=>station.station_id))].map(id=>{
    const samples=records.filter(station=>station.station_id===id);
    const days=samples.reduce((total,station)=>total+station.day_count,0);
    return {...samples[0],day_count:days,
      rain:samples.reduce((total,station)=>total+station.rain*station.day_count,0)/days,
      baseline:samples.every(station=>Number.isFinite(station.baseline))?
        samples.reduce((total,station)=>total+station.baseline*station.day_count,0)/days:null,
      through:samples.map(station=>station.through).filter(Boolean).sort().at(-1)};
  });
}
// Collapse closed intervals without converting daily rates into accumulated rainfall.
function rainClosedPeriods(periods,values,metric){
  const weeks=periods.filter(item=>item.period.kind==='week');
  if(weeks.length<2)return periods;
  const length=period=>Math.round((Date.parse(period.end)-Date.parse(period.start))/86400000)+1;
  const weight=item=>{
    const cell=values?.[item.index];
    return Number.isFinite(cell?.day_count)?Math.max(0,cell.day_count):length(item.period);
  };
  const weighted=key=>{
    const available=weeks.filter(item=>weight(item)>0&&Number.isFinite(values?.[item.index]?.[key]));
    const days=available.reduce((total,item)=>total+weight(item),0);
    return days?available.reduce((total,item)=>total+values[item.index][key]*weight(item),0)/days:null;
  };
  const observed=weeks.filter(item=>weight(item)>0&&Number.isFinite(values?.[item.index]?.[metric]));
  const stations=observed.map(item=>values[item.index]?.station_count).filter(Number.isFinite);
  const stationValues=rainMergedStations(observed.map(item=>values?.[item.index]));
  const hasStationProof=observed.some(item=>Array.isArray(values?.[item.index]?.station_values));
  const completeStationProof=observed.every(item=>Array.isArray(values?.[item.index]?.station_values));
  const periodMean=hasStationProof?(completeStationProof?
    rainAnomalySummary({station_values:stationValues},metric).mean:null):weighted(metric);
  const observation={
    rain:weighted('rain'),baseline:weighted('baseline'),[metric]:periodMean,
    day_count:observed.reduce((total,item)=>total+weight(item),0),
    missing_intervals:weeks.length-observed.length,
    station_range:stations.length?[Math.min(...stations),Math.max(...stations)]:null,
    combined:true,
    station_values:stationValues
  };
  const combined={period:{kind:'week',start:weeks[0].period.start,end:weeks.at(-1).period.end,combined:true},observation};
  return periods.flatMap(item=>item===weeks[0]?[combined]:item.period.kind==='week'?[]:[item]);
}
// One compact monthly table, with available weekly/daily detail for the current month.
function drawRainTable(container, options){
  const element=(tag,text,className)=>{
    const node=document.createElement(tag);
    if(text!==undefined)node.textContent=text;
    if(className)node.className=className;
    return node;
  };
  const format=value=>{
    if(!Number.isFinite(value))return '-';
    const rounded=Number(value.toFixed(2));
    return (rounded===0?0:rounded).toLocaleString('es-ES',{minimumFractionDigits:2,maximumFractionDigits:2});
  };
  const date=value=>typeof value==='string' && /^\d{4}-\d{2}-\d{2}$/.test(value)?value.split('-').reverse().join('/'):'-';
  const number=value=>value.toLocaleString('es-ES',{minimumFractionDigits:2,maximumFractionDigits:2});
  const valueNote=value=>!Number.isFinite(value)?' Sin datos disponibles.':
    Number(value.toFixed(2))===0?' Valor redondeado: 0,00 mm/día.':'';
  const observationNote=cell=>{
    if(!cell)return 'Sin datos disponibles.';
    const metric=cell[options.metric];
    const observed=Number.isFinite(cell.rain)?'Lluvia observada: '+number(cell.rain)+' mm/día. ':'';
    const reference=Number.isFinite(cell.baseline)?'Referencia diaria: '+number(cell.baseline)+' mm/día. ':'';
    const result=Number.isFinite(metric)?(options.metric==='drought_mm'?'Déficit: ':'Exceso: ')+number(metric)+' mm/día.':'';
    return observed+reference+result+valueNote(metric);
  };
  const weekly=data.rain_weekly||{},details=options.details||{},current=options.currentValues||[];
  const monthKey=weekly.month||data.rain_current?.today?.slice(0,7);
  const monthNumber=Number(monthKey?.slice(5,7));
  const currentIndex=monthNumber>=1 && monthNumber<=12?(monthNumber+5)%12:11;
  const months=(data.months||[]).slice(0,currentIndex+1);
  const availablePeriods=(Array.isArray(weekly.periods)?weekly.periods:[]).map((period,index)=>({period,index})).filter(({period})=>
    date(period.start)!=='-' && date(period.end)!=='-' && period.start.slice(0,7)===monthKey && ['week','day'].includes(period.kind));
  const periods=rainClosedPeriods(availablePeriods,options.periodValues,options.metric);
  const observationAt=item=>item.observation||options.periodValues?.[item.index];
  const latest=['precip_excess_mm','drought_mm'].includes(options.metric)?periods.findLast(item=>
    Number.isFinite(observationAt(item)?.[options.metric])):null;
  const extrema=latest&&Array.isArray(observationAt(latest)?.station_values)?latest:null;
  const numericDates=(Array.isArray(options.weekly)?options.weekly:[]).filter(cell=>cell?.day_count>0 && date(cell.through)!=='-').map(cell=>cell.through).sort();
  const cutoff=numericDates.at(-1)||details.last_dates?.[currentIndex];
  const section=element('section',undefined,'rain-values'),scroll=element('div',undefined,'rain-table-scroll');
  const table=element('table',undefined,'rain-monthly-table rain-unified-table'),head=element('thead');
  const upper=element('tr'),units=element('th','(mm/día)');units.rowSpan=2;upper.append(units);
  months.forEach((month,index)=>{
    const cell=element('th',month+(index===currentIndex?'*':''),index===currentIndex?'rain-current-month':undefined);
    if(index===currentIndex)cell.colSpan=1+periods.length;else cell.rowSpan=2;
    upper.append(cell);
  });
  const lower=element('tr',undefined,'rain-period-headings');lower.append(element('th','Prom*'));
  periods.forEach(item=>{
    const {period}=item,cell=element('th',period.kind==='day'?String(Number(period.start.slice(8))):
      Number(period.start.slice(8))+'-'+Number(period.end.slice(8)));
    if(item===extrema){
      cell.className='rain-period-latest';
      cell.title='\u00daltimo dato disponible '+(period.kind==='day'?'del d\u00eda':period.combined?'de las semanas cerradas':'de la semana cerrada')+
        ': '+date(period.start)+(period.kind==='week'?' - '+date(period.end):'')+'. El cuadro conserva las anomal\u00edas originales con signo del mismo per\u00edodo.';
    }
    lower.append(cell);
  });
  head.append(upper,lower);table.append(head);
  const body=element('tbody');
  const coverage=cell=>{
    if(!cell)return 'Sin datos disponibles.';
    if(cell.combined){
      const stations=cell.station_range?' '+cell.station_range.join('-')+' estaciones por intervalo; no se suman estaciones.':'';
      return cell.day_count+' d\u00edas con datos. '+cell.missing_intervals+' intervalo'+(cell.missing_intervals===1?'':'s')+' sin datos; no se imputan.'+stations;
    }
    const range=Number.isInteger(cell.station_day_min) && Number.isInteger(cell.station_day_max)?
      ' Entre '+cell.station_day_min+' y '+cell.station_day_max+' días por estación.':'';
    const departments=Array.isArray(cell.expected_departments) && Array.isArray(cell.reporting_departments)?
      ' '+cell.reporting_departments.length+' de '+cell.expected_departments.length+' departamentos con datos.':'';
    return (cell.station_count??0)+' estaciones. '+(cell.day_count??0)+' días con datos.'+range+departments;
  };
  const currentLabel=data.rain_current?.label||'2026/27';
  const row=element('tr');row.append(element('th',currentLabel));
  months.forEach((_,index)=>{
    const value=current[index],cell=element('td',format(value));
    if(Number.isFinite(value) && value>0.5)cell.className='rain-above-threshold';
    cell.title=(index===currentIndex?'Promedio disponible hasta el '+date(cutoff)+'.':'Promedio diario mensual.')+valueNote(value);
    row.append(cell);
  });
  periods.forEach(item=>{
    const {period,index,observation:merged}=item;
    const observation=merged||options.periodValues?.[index],cell=element('td',format(observation?.[options.metric]));
    if(Number.isFinite(observation?.[options.metric]) && observation[options.metric]>0.5)cell.className='rain-above-threshold';
    cell.title=(period.combined?'Semanas cerradas - Promedio diario ponderado: ':period.kind==='day'?'Día ':'Semana cerrada ')+date(period.start)+
      (period.kind==='week'?' - '+date(period.end):'')+'. '+coverage(observation)+' '+observationNote(observation);
    const original=rainAnomalySummary(observation,options.metric).signed_mean;
    if(observation?.[options.metric]===0&&Number.isFinite(original)&&original<0)
      cell.title+=' Anomalía original del período: '+format(original)+' mm/día; el indicador muestra 0,00 por definición.';
    row.append(cell);
    if(item===extrema)cell.className=(cell.className||'')+' rain-period-latest';
  });
  body.append(row);
  table.append(body);scroll.append(table);section.append(scroll);
  if(extrema){
    const {period}=extrema,observation=observationAt(extrema);
    const summaryScroll=element('div',undefined,'rain-table-scroll rain-latest-summary-scroll');
    const summary=element('table',undefined,'rain-summary-table rain-latest-summary');
    const periodDate=date(period.start)+(period.kind==='week'?' - '+date(period.end):'');
    summary.append(element('caption','Último Dato Disponible - '+periodDate+' (mm/día)'));
    const summaryHead=element('thead'),headRow=element('tr');
    headRow.append(element('th','Anomalía','rain-latest-value'),
      element('th','Máx','rain-extrema'),element('th','Mín','rain-extrema rain-extrema-end'));
    headRow.children[0].title=Array.from(lower.children).find(cell=>cell.className==='rain-period-latest').title;
    summaryHead.append(headRow);summary.append(summaryHead);
    const summaryBody=element('tbody'),summaryRow=element('tr');
    const observed=rainAnomalySummary(observation,options.metric),stations=observed.stations;
    const metricCell=element('td',format(observed.signed_mean),'rain-latest-value');
    if(observed.signed_mean>0.5)metricCell.className+=' rain-above-threshold';
    metricCell.title='Anomalía original con signo del mismo grupo y período: '+periodDate+
      '. Media de anomalías por estación con pesos regionales originales; sin límite cero.';
    summaryRow.append(metricCell);
    [observed.signed_maximum,observed.signed_minimum].forEach((station,index)=>{
      const value=element('td',format(station?.signed_anomaly),'rain-extrema'+(index===1?' rain-extrema-end':''));
      const tied=station?stations.filter(other=>other.signed_anomaly===station.signed_anomaly).map(other=>other.station_id).join(', '):'';
      value.title=(index===0?'Máxima':'Mínima')+' anomalía por estación, '+periodDate+'. '+
        (station?'Estación: '+tied+'. Anomalía original de sus días disponibles y referencia propia (mm/día), conservando el signo.':'Sin datos disponibles.');
      summaryRow.append(value);
    });
    summaryBody.append(summaryRow);summary.append(summaryBody);summaryScroll.append(summary);section.append(summaryScroll);
  }
  let note='* Sin datos disponibles.';
  if(date(cutoff)!=='-'){
    const shortCutoff=date(cutoff).slice(0,6)+date(cutoff).slice(-2);
    note='* Datos disponibles hasta '+shortCutoff+'. Hora de consulta no disponible.';
    const retrieved=weekly.retrieved_at;
    const sourceDate=typeof retrieved==='string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(retrieved)?new Date(retrieved):null;
    if(sourceDate && Number.isFinite(sourceDate.getTime())){
      const parts=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',year:'2-digit',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:true}).formatToParts(sourceDate);
      const part=type=>parts.find(item=>item.type===type)?.value;
      note='* Datos disponibles hasta '+shortCutoff+'. Consulta realizada el '+part('day')+'/'+part('month')+'/'+part('year')+', '+part('hour')+':'+part('minute')+' '+part('dayPeriod').toLowerCase()+'.';
    }
  }
  const stationCount=options.stationCounts?.[currentIndex]??details.station_count?.[currentIndex];
  note+=Number.isInteger(stationCount) && stationCount>=0?' Estaciones comparables: '+stationCount+' estaciones.':' Estaciones comparables: número no disponible.';
  const footer=element('p',note,'rain-table-note');footer.title='Hora de Nueva York: última consulta a la fuente';section.append(footer);
  if(['precip_excess_mm','drought_mm'].includes(options.metric))footer.textContent+=' El indicador de '+
    (options.metric==='drought_mm'?'déficit':'exceso de lluvia')+' muestra 0,00 cuando el neto del departamento o la región es negativo, por definición.';
  container.append(section);return section;
}
