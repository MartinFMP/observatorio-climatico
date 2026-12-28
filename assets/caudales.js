// Last observations are kept separate from monthly precipitation and ocean series.
function caudalesNumber(value){return Number.isFinite(value)?(Number(value.toFixed(2))===0?'0':value.toLocaleString('es-ES',{minimumFractionDigits:2,maximumFractionDigits:2})):'-';}
function caudalesWhole(value){return Number.isFinite(value)?Math.round(value).toLocaleString('es-ES',{maximumFractionDigits:0}):'-';}
function caudalesPercentNumber(value){return Number.isFinite(value)?value.toLocaleString('es-ES',{minimumFractionDigits:1,maximumFractionDigits:1}):'-';}
function caudalesLevel(station){
 const level=station.level;
 return !Number.isFinite(station.flow)&&level?.unit==='m'&&Number.isFinite(level.value)&&level.value>=0?level:null;
}
function caudalesCurrentPercent(station){
 const level=caudalesLevel(station);
 return level?(Number.isFinite(level.red_threshold)&&level.red_threshold>0?100*level.value/level.red_threshold:null):caudalesPercent(station);
}
function caudalesFlowLabel(station){
 const level=caudalesLevel(station);
 if(level){const hour=new Intl.DateTimeFormat('es-PE',{timeZone:'America/Lima',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(level.observed_at));return 'Nivel a las '+hour+' hrs.';}
 if(station.aggregation==='daily_mean'||['date','day','daily'].includes(station.time_precision))return 'Promedio Diario';
 if(!station.observed_at||!Number.isFinite(Date.parse(station.observed_at)))return 'Caudal Horario';
 const hour=new Intl.DateTimeFormat('es-PE',{timeZone:'America/Lima',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(station.observed_at));
 return 'Caudal a las '+hour+' hrs.';
}
function caudalesPercent(station){const ratio=Number.isFinite(station.flow)&&station.flow>=0&&Number.isFinite(station.red_threshold)&&station.red_threshold>0?station.flow/station.red_threshold*100:null;return Number.isFinite(ratio)?ratio:null;}
function caudalesRatioLabel(station){const ratio=caudalesCurrentPercent(station);return ratio!==null?caudalesPercentNumber(ratio)+' %':caudalesLevel(station)||Number.isFinite(station.flow)&&station.flow>=0?'Sin Umbral Disponible':'Sin Caudal Disponible';}
function caudalesStations(){return Array.isArray(data.caudales?.stations)?data.caudales.stations:[];}
function caudalesElement(tag,text,className){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(className)node.className=className;return node;}
function caudalesOptions(id,values,selected,allLabel){
 const options=[...(allLabel?[{value:'all',label:allLabel}]:[]),...values.map(value=>typeof value==='string'?{value,label:value}:value)];
 $(id).replaceChildren(...options.map(item=>{const option=caudalesElement('option',item.label);option.value=item.value;return option;}));
 $(id).value=options.some(item=>item.value===selected)?selected:(options[0]?.value||'');
}
function initializeCaudalesFilters(){
 if(!$('riverDepartment')||!$('riverRiver')||!$('riverStation'))return;
 caudalesOptions('riverDepartment',[...new Set(caudalesStations().map(item=>item.department).filter(Boolean))].sort(),'all','Todos');
 updateCaudalesFilters('department');
}
function updateCaudalesFilters(changedField){
 changedField=({riverDepartment:'department',riverRiver:'river',riverStation:'station'})[changedField]||changedField;
 const department=$('riverDepartment').value;
 const stations=caudalesStations().filter(item=>department==='all'||item.department===department);
 if(changedField==='department')caudalesOptions('riverRiver',[...new Set(stations.map(item=>item.river))].sort(),'all','Todos');
 const river=$('riverRiver').value;
 caudalesOptions('riverStation',stations.filter(item=>river==='all'||item.river===river).map(item=>({value:item.id,label:item.name})),changedField==='station'?$('riverStation').value:null);
}
function caudalesDate(value,dateOnly=false){
 const calendarDate=typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value);
 const date=new Date(calendarDate?value+'T12:00:00-05:00':value);
 const timeOptions=dateOnly||calendarDate?{}:{hour:'2-digit',minute:'2-digit',hour12:true};
 return value&&Number.isFinite(date.getTime())?new Intl.DateTimeFormat('es-PE',{timeZone:'America/Lima',day:'2-digit',month:'2-digit',year:'2-digit',...timeOptions}).format(date):'Fecha no disponible';
}
function caudalesObservedDate(station){return caudalesDate(caudalesLevel(station)?.observed_at||station.observed_at,['date','day','daily'].includes(station.time_precision));}
function caudalesStatus(station){
 const value=String(station.alert_level||'').toLowerCase();
 if(value==='sin aviso por umbral')return ['Por Debajo del Umbral Amarillo','neutral'];
 return ({rojo:['Umbral Rojo Alcanzado','red'],red:['Umbral Rojo Alcanzado','red'],naranja:['Umbral Naranja Alcanzado','orange'],orange:['Umbral Naranja Alcanzado','orange'],amarillo:['Umbral Amarillo Alcanzado','yellow'],yellow:['Umbral Amarillo Alcanzado','yellow'],verde:['Por Debajo del Umbral Amarillo','green'],green:['Por Debajo del Umbral Amarillo','green'],normal:['Por Debajo del Umbral Amarillo','neutral']})[value]||['Sin Clasificación Disponible','neutral'];
}
function caudalesStale(station){const stamp=caudalesLevel(station)?.observed_at||station.observed_at;const age=Date.now()-new Date(stamp).getTime();return Boolean(stamp)&&Number.isFinite(age)&&age>48*3600000;}
function caudalesLink(label,url){
 try{const parsed=new URL(url);if(parsed.protocol!=='https:'&&parsed.protocol!=='http:')return null;const link=caudalesElement('a',label);link.href=parsed.href;link.target='_blank';link.rel='noopener noreferrer';return link;}catch{return null;}
}
function caudalesSources(station){
 const paragraph=caudalesElement('p',undefined,'caudales-sources');
 const links=[caudalesLink('Datos: '+(data.caudales.source_label||'Fuente Oficial'),station.source_url),caudalesLink('Umbral Oficial',station.threshold_source_url)].filter(Boolean);
 links.forEach((link,index)=>{if(index)paragraph.append(caudalesElement('span',', '));paragraph.append(link);});return paragraph;
}
function caudalesDonut(station){
 const ratio=caudalesCurrentPercent(station),progress=ratio===null?0:Math.min(100,Math.max(0,ratio));
 const wrapper=caudalesElement('div',undefined,'caudales-donut');
 const svg=caudalesSvg('svg',{viewBox:'0 0 110 110','aria-hidden':'true'});
 svg.append(caudalesSvg('circle',{cx:55,cy:55,r:46,fill:'none',stroke:'#f7e9e9','stroke-width':8}),caudalesSvg('circle',{cx:55,cy:55,r:46,fill:'none',stroke:ratio===null?'#d4dde3':'#d78686','stroke-width':8,'stroke-linecap':progress>0?'round':'butt',pathLength:100,'stroke-dasharray':progress+' 100',transform:'rotate(-90 55 55)',class:'caudales-donut-fill','data-progress':progress}));
 const label=caudalesElement('strong',ratio===null?'Sin Dato':caudalesPercentNumber(ratio)+' %','caudales-ratio');
 wrapper.append(svg,label);if(ratio===null)wrapper.append(caudalesElement('span',caudalesRatioLabel(station),'caudales-empty-label'));
 if(caudalesLevel(station))wrapper.append(caudalesElement('span','% del Umbral de Nivel','caudales-empty-label'));
 wrapper.setAttribute('aria-label',caudalesRatioLabel(station)+(caudalesLevel(station)?' del Umbral de Nivel':' de la Capacidad de Referencia'));return wrapper;
}
function caudalesCard(station,index=1){
 const card=caudalesElement('section',undefined,'caudales-card');card.id='caudal-card-'+station.id;card.setAttribute('data-station-id',station.id);card.setAttribute('tabindex','-1');
 const info=caudalesElement('div',undefined,'caudales-card-info'),heading=caudalesElement('h3');
 heading.append(caudalesElement('span',String(index),'caudales-number'),caudalesElement('span','Río '+station.river));
 info.append(heading,caudalesElement('p',station.department+' - '+station.name,'caudales-location'));
 const metrics=caudalesElement('div',undefined,'caudales-metrics');
 const level=caudalesLevel(station);
 const flow=level?caudalesNumber(level.value)+' m':Number.isFinite(station.flow)&&station.flow>=0?caudalesWhole(station.flow)+' m³/s':'Sin Caudal Disponible';
 const threshold=level?(Number.isFinite(level.red_threshold)&&level.red_threshold>0?caudalesNumber(level.red_threshold)+' m':'Sin Umbral Disponible'):Number.isFinite(station.red_threshold)&&station.red_threshold>0?caudalesWhole(station.red_threshold)+' m³/s':'Sin Umbral Disponible';
 [[caudalesFlowLabel(station),flow],['Capacidad (Nivel de Desborde)',threshold]].forEach(([label,value])=>{const item=caudalesElement('div');item.append(caudalesElement('span',label),caudalesElement('strong',value,value==='Sin Caudal Disponible'?'caudales-no-information':undefined));metrics.append(item);});
 info.append(metrics,caudalesElement('p',caudalesObservedDate(station)+' (Perú)'+(caudalesStale(station)?' - Dato de más de 48 horas':''),'caudales-time'));
 const ratio=caudalesCurrentPercent(station);if(ratio!==null&&ratio>=100)info.append(caudalesElement('span','Umbral Rojo Alcanzado','caudales-over-limit'));
 if(station.note)info.append(caudalesElement('p',station.note,'caudales-note caudales-station-note'));
 const source=caudalesElement('div',undefined,'caudales-card-source');const link=caudalesLink('SENAMHI',level?.source_url||station.source_url||station.threshold_source_url);if(link)source.append(link);
 if(station.overflow_history_status==='documented'){const history=caudalesLink('Antecedente de Desborde',station.overflow_source_url);if(history){history.className='caudales-overflow-source';source.append(history);}}
 info.append(source);card.append(caudalesDonut(station),info);return card;
}
function caudalesSvg(tag,attributes){const node=document.createElementNS('http://www.w3.org/2000/svg',tag);Object.entries(attributes).forEach(([key,value])=>node.setAttribute(key,String(value)));return node;}
function caudalesGeometryPath(geometry,project){
 if(!geometry)return '';
 const line=points=>points.filter(p=>Array.isArray(p)&&p.length>=2&&p.slice(0,2).every(Number.isFinite)).map((p,index)=>(index?'L':'M')+project(p[0],p[1]).map(v=>v.toFixed(2)).join(' ')).join(' ');
 if(geometry.type==='LineString')return line(geometry.coordinates);
 if(geometry.type==='MultiLineString')return geometry.coordinates.map(line).join(' ');
 if(geometry.type==='Polygon')return geometry.coordinates.map(points=>line(points)+'Z').join(' ');
 if(geometry.type==='MultiPolygon')return geometry.coordinates.flatMap(polygon=>polygon.map(points=>line(points)+'Z')).join(' ');
 if(geometry.type==='GeometryCollection')return geometry.geometries.map(part=>caudalesGeometryPath(part,project)).join(' ');
 return '';
}
function caudalesLocation(station){
 const source=data.caudales?.geography?.station_locations?.[station.id];
 const fallback=source?.code&&station.code===source.code?source:null;
 const latitude=Number.isFinite(station.latitude)?station.latitude:fallback?.latitude;
 const longitude=Number.isFinite(station.longitude)?station.longitude:fallback?.longitude;
 return Number.isFinite(latitude)&&Number.isFinite(longitude)?{latitude,longitude}:null;
}
function caudalesRegions(){return {norte:{label:'COSTA NORTE',departments:['Tumbes','Piura','Lambayeque','La Libertad'],bounds:[-81.7,-8.5,-77.1,-3.1]},centro:{label:'COSTA CENTRO',departments:['Áncash','Lima','Callao','Ica'],bounds:[-79,-14.55,-74.7,-8.25]},sur:{label:'COSTA SUR',departments:['Arequipa','Moquegua','Tacna'],bounds:[-74,-18.3,-69.5,-15.2]}};}
function caudalesDepartmentKey(name){return String(name||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\s+/g,' ').trim();}
function caudalesStationRegion(station){const key=caudalesDepartmentKey(station.department);return Object.entries(caudalesRegions()).find(([,region])=>region.departments.some(name=>caudalesDepartmentKey(name)===key))?.[0]||'norte';}
function caudalesRegionalRivers(view,stations=caudalesStations(),geography=data.caudales?.geography){
 const ids=new Set(stations.filter(station=>caudalesStationRegion(station)===view).map(station=>station.id));
 return (geography?.rivers?.features||[]).filter(feature=>ids.has(feature.properties?.station_id));
}
function caudalesRegionalContinuations(view,stations=caudalesStations(),geography=data.caudales?.geography){
 const ids=new Set(stations.filter(station=>caudalesStationRegion(station)===view).map(station=>station.id));
 return (geography?.continuations?.features||[]).filter(feature=>ids.has(feature.properties?.station_id));
}
function caudalesGeometryPoints(geometry){
 if(!geometry)return [];
 if(geometry.type==='GeometryCollection')return (geometry.geometries||[]).flatMap(caudalesGeometryPoints);
 const flatten=value=>Array.isArray(value)&&value.length>=2&&Number.isFinite(value[0])&&Number.isFinite(value[1])?[[value[0],value[1]]]:Array.isArray(value)?value.flatMap(flatten):[];
 return flatten(geometry.coordinates);
}
function caudalesMapBounds(view,stations=caudalesStations(),geography=data.caudales?.geography){
 const courses=[...caudalesRegionalRivers(view,stations,geography),...caudalesRegionalContinuations(view,stations,geography)].flatMap(feature=>caudalesGeometryPoints(feature.geometry));
 if(!courses.length)return (caudalesRegions()[view]||caudalesRegions().norte).bounds;
 const points=[...courses,...stations.filter(station=>caudalesStationRegion(station)===view).flatMap(station=>{const point=caudalesLocation(station);return point?[[point.longitude,point.latitude]]:[];})];
 const xs=points.map(point=>point[0]),ys=points.map(point=>point[1]),west=Math.min(...xs),east=Math.max(...xs),south=Math.min(...ys),north=Math.max(...ys),padX=Math.max(.12,(east-west)*.07),padY=Math.max(.12,(north-south)*.07);
 const full=[west-padX,south-padY,east+padX,north+padY];
 if(view!=='centro')return full;
 const localStations=stations.filter(station=>caudalesStationRegion(station)===view).flatMap(station=>{const point=caudalesLocation(station);return point?[[point.longitude,point.latitude]]:[];});
 if(!localStations.length)return full;
 const trim=(full[3]-full[1])*.09,stationMargin=.16;
 const cropSouth=Math.min(full[1]+trim,Math.min(...localStations.map(point=>point[1]))-stationMargin),cropNorth=Math.max(full[3]-trim,Math.max(...localStations.map(point=>point[1]))+stationMargin);
 const regionalFeatures=[...caudalesRegionalRivers(view,stations,geography),...caudalesRegionalContinuations(view,stations,geography)];
 const clipped=regionalFeatures.flatMap(feature=>{const lines=feature.geometry?.type==='LineString'?[feature.geometry.coordinates]:feature.geometry?.type==='MultiLineString'?feature.geometry.coordinates:[];return lines.flatMap(line=>line.flatMap((point,index)=>{
  const inside=point[1]>=cropSouth&&point[1]<=cropNorth?[point]:[],previous=line[index-1];if(!previous||previous[1]===point[1])return inside;
  return [...inside,...[cropSouth,cropNorth].flatMap(latitude=>{const t=(latitude-previous[1])/(point[1]-previous[1]);return t>0&&t<1?[[previous[0]+(point[0]-previous[0])*t,latitude]]:[];})];
 }));});
 const localX=[...clipped,...localStations].map(point=>point[0]),cropWest=Math.min(...localX),cropEast=Math.max(...localX),cropPadX=Math.max(.12,(cropEast-cropWest)*.07);
 return [cropWest-cropPadX,cropSouth,cropEast+cropPadX,cropNorth];
}
function caudalesMapProject(bounds){
 const [west,south,east,north]=bounds,scale=Math.min(576/(east-west),466/(north-south));
 const left=(620-(east-west)*scale)/2,top=(510-(north-south)*scale)/2;
 return (lon,lat)=>[left+(lon-west)*scale,top+(north-lat)*scale];
}
function caudalesInBounds(position,bounds){const [west,south,east,north]=bounds;return Boolean(position)&&position.longitude>=west&&position.longitude<=east&&position.latitude>=south&&position.latitude<=north;}
function caudalesLabelPosition(point,name,markers,labels){
 const width=name.length*10+12,height=24;
 const offsets=name==='Callao'?[[-95,0],[-110,-25],[-110,25]]:[[0,0],[75,0],[0,-35],[-75,0],[0,35],[95,-35],[-95,-35],[95,35],[-95,35],[130,0],[-130,0]];
 const positions=offsets.map(([dx,dy])=>[Math.max(width/2+8,Math.min(612-width/2,point[0]+dx)),Math.max(20,Math.min(490,point[1]+dy))]);
 const clear=([x,y])=>markers.every(([mx,my])=>Math.abs(mx-x)>width/2+19||Math.abs(my-y)>height/2+19)&&labels.every(label=>Math.abs(label.x-x)>(label.width+width)/2+5||Math.abs(label.y-y)>height+5);
 const [x,y]=positions.find(clear)||positions.at(-1);return {x,y,width,height};
}
function caudalesMap(stations,onSelect,onRegion=()=>{}){
 const geography=data.caudales?.geography||{},figure=caudalesElement('figure',undefined,'caudales-map');
 figure.append(caudalesElement('figcaption','R\u00edos y Estaciones del Per\u00fa'));
 const dropdown=$('caudalesMapRegion');
 const initialRegion=Object.hasOwn(caudalesRegions(),dropdown?.value)?dropdown.value:'norte';
 const canvas=caudalesElement('div',undefined,'caudales-map-canvas'),included=caudalesElement('p',undefined,'caudales-note caudales-map-departments');let selected=stations[0]?.id;
 figure.setSelection=id=>{selected=id;};figure.setRegion=view=>render(view,true);
 if(dropdown)dropdown.onchange=()=>render(dropdown.value,true);
 const render=(view,notify=false)=>{
  const region=caudalesRegions()[view]||caudalesRegions().norte,bounds=caudalesMapBounds(view,stations,geography),project=caudalesMapProject(bounds);if(dropdown)dropdown.value=view;
  included.textContent='Departamentos: '+region.departments.join(', ')+'.';
  const svg=caudalesSvg('svg',{viewBox:'0 0 620 510',role:'group','aria-label':'Mapa geográfico del Perú, ríos y estaciones de aforo','data-view':view});
  const defs=caudalesSvg('defs',{}),clip=caudalesSvg('clipPath',{id:'caudales-map-clip'});clip.append(caudalesSvg('rect',{x:0,y:0,width:620,height:510,rx:14}));defs.append(clip);svg.append(defs);
  const base=caudalesSvg('g',{'clip-path':'url(#caudales-map-clip)'});base.append(caudalesSvg('rect',{x:0,y:0,width:620,height:510,fill:'#eaf3f7'}));
  (geography.countries?.features||[]).forEach(feature=>base.append(caudalesSvg('path',{d:caudalesGeometryPath(feature.geometry,project),fill:feature.properties?.name==='Peru'?'#e2e9dd':'#f0f2eb',stroke:'#a8b7ab','stroke-width':1.1,'fill-rule':'evenodd',class:'caudales-country'})));
  const departmentLabels=[];
  (geography.departments?.features||[]).filter(feature=>region.departments.some(name=>caudalesDepartmentKey(name)===caudalesDepartmentKey(feature.properties?.name))).forEach(feature=>{
   base.append(caudalesSvg('path',{d:caudalesGeometryPath(feature.geometry,project),fill:'#dde8da',stroke:'#a9baaa','stroke-width':1.2,'fill-rule':'evenodd',class:'caudales-department','data-department':feature.properties?.name||''}));
   const point=feature.properties?.label_point;if(Array.isArray(point)&&point.length===2)departmentLabels.push({name:feature.properties.name,point:project(...point)});
  });
  caudalesRegionalContinuations(view,stations,geography).forEach(feature=>{const path=caudalesSvg('path',{d:caudalesGeometryPath(feature.geometry,project),fill:'none',stroke:'#88b5c9','stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round',class:'caudales-river-continuation','data-station-id':feature.properties?.station_id||''}),title=caudalesSvg('title',{});title.textContent=feature.properties?.name||'';path.append(title);base.append(path);});
  caudalesRegionalRivers(view,stations,geography).forEach(feature=>base.append(caudalesSvg('path',{d:caudalesGeometryPath(feature.geometry,project),fill:'none',stroke:'#529fc0','stroke-width':2.6,'stroke-linecap':'round','stroke-linejoin':'round',class:'caudales-river-path','data-selected':String(feature.properties?.station_id===selected),'data-station-id':feature.properties?.station_id||''})));
  const sea=caudalesSvg('text',{x:45,y:250,fill:'#829eac','font-size':12,transform:'rotate(-62 45 250)'});sea.textContent='Oc\u00e9ano Pac\u00edfico';base.append(sea);svg.append(base);
  const placed=[];
  stations.forEach((station,index)=>{
   const position=caudalesLocation(station);if(caudalesStationRegion(station)!==view||!caudalesInBounds(position,bounds))return;
   const [x,y]=project(position.longitude,position.latitude),candidates=Array.from({length:32},(_,i)=>{const angle=i*Math.PI/4,radius=16+Math.floor(i/8)*23;return [Math.max(18,Math.min(602,x+Math.cos(angle)*radius)),Math.max(18,Math.min(492,y+Math.sin(angle)*radius))];});
   const [cx,cy]=candidates.find(([px,py])=>placed.every(([qx,qy])=>Math.hypot(px-qx,py-qy)>=34))||candidates.at(-1);placed.push([cx,cy]);
   const mark=caudalesSvg('g',{tabindex:0,role:'button','aria-label':(index+1)+'. R\u00edo '+station.river+' - '+station.name,'aria-pressed':String(station.id===selected),'data-station-id':station.id});
   const title=caudalesSvg('title',{});title.textContent=station.river+' - '+station.name;
   const number=caudalesSvg('text',{x:cx,y:cy+4.5,'text-anchor':'middle','font-size':12,'font-weight':700,fill:'#fff'});number.textContent=String(index+1);
   mark.append(title,caudalesSvg('circle',{cx:x,cy:y,r:3,fill:'#467c96',class:'caudales-station-point','data-longitude':position.longitude,'data-latitude':position.latitude}),caudalesSvg('circle',{cx,cy,r:15,fill:'#c98989',stroke:'#fff','stroke-width':2,class:'caudales-station-label'}),number);
   const choose=()=>{selected=station.id;onSelect(station.id);};mark.addEventListener('click',choose);mark.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();choose();}});svg.append(mark);
  });
  const labelBoxes=[];departmentLabels.sort((left,right)=>Number(right.name==='Callao')-Number(left.name==='Callao')).forEach(({name,point})=>{
   const box=caudalesLabelPosition(point,name,placed,labelBoxes);labelBoxes.push(box);
   const group=caudalesSvg('g',{'pointer-events':'none'});
   const text=caudalesSvg('text',{x:box.x,y:box.y+4,'text-anchor':'middle',fill:'#667d6d','font-size':14,'font-weight':650,class:'caudales-department-name','paint-order':'stroke',stroke:'#f0f5ed','stroke-width':4});text.textContent=name;group.append(text);svg.append(group);
  });
  caudalesRegionalContinuations(view,stations,geography).forEach(feature=>{const points=caudalesGeometryPoints(feature.geometry);if(!points.length)return;const [x,y]=project(...points[Math.floor(points.length/2)]),label=caudalesSvg('text',{x:x-5,y:y-7,'text-anchor':'end',fill:'#789ead','font-size':11,'font-style':'italic','paint-order':'stroke',stroke:'#eff5f0','stroke-width':3,class:'caudales-continuation-name'});label.textContent=feature.properties?.name||'';svg.append(label);});
  const inset=caudalesSvg('g',{class:'caudales-peru-inset','aria-label':'Ubicación de la región en el Perú'}),insetBounds=[-82.2,-18.8,-68.5,0],insetScale=Math.min(102/(insetBounds[2]-insetBounds[0]),134/(insetBounds[3]-insetBounds[1]));
  const insetProject=(lon,lat)=>[24+(lon-insetBounds[0])*insetScale,351+(insetBounds[3]-lat)*insetScale];
  inset.append(caudalesSvg('rect',{x:15,y:330,width:126,height:170,rx:12,fill:'#ffffffeb',stroke:'#cedddf','stroke-width':1}));
  const insetTitle=caudalesSvg('text',{x:78,y:347,'text-anchor':'middle',fill:'#78909a','font-size':11,'font-weight':600});insetTitle.textContent='Perú';inset.append(insetTitle);
  (geography.countries?.features||[]).filter(feature=>feature.properties?.name==='Peru').forEach(feature=>inset.append(caudalesSvg('path',{d:caudalesGeometryPath(feature.geometry,insetProject),fill:'#e0e9db',stroke:'#a7b8a5','stroke-width':.8,class:'caudales-inset-country'})));
  const [ix,iy]=insetProject(bounds[0],bounds[3]),[ex,ey]=insetProject(bounds[2],bounds[1]);inset.append(caudalesSvg('rect',{x:ix,y:iy,width:ex-ix,height:ey-iy,fill:'#cc858531',stroke:'#bd7676','stroke-width':1.3,class:'caudales-inset-region'}));svg.append(inset);
  const unlocated=caudalesElement('div',undefined,'caudales-unlocated-stations');
  stations.forEach((station,index)=>{if(caudalesStationRegion(station)!==view||caudalesLocation(station))return;const button=caudalesElement('button',undefined,'caudales-unlocated-choice');button.setAttribute('type','button');button.setAttribute('data-station-id',station.id);button.setAttribute('aria-pressed',String(station.id===selected));button.append(caudalesElement('strong',(index+1)+'. Río '+station.river),caudalesElement('span',Number.isFinite(station.flow)&&station.flow>=0||caudalesLevel(station)?'Ubicación No Disponible':'Sin Caudal Disponible'));button.addEventListener('click',()=>{selected=station.id;onSelect(station.id);});unlocated.append(button);});
  canvas.replaceChildren(svg,...(unlocated.children.length?[unlocated]:[]));if(notify)onRegion(view);
 };
 figure.append(canvas,included,caudalesElement('p','Límites: Natural Earth y Departamentos Oficiales - Ríos: ANA.','caudales-note'));
 if(!(geography.countries?.features||[]).length)figure.append(caudalesElement('p','Geograf\u00eda no disponible.','caudales-note'));
 render(initialRegion);return figure;
}
function caudalesSeries(station){
 const rows=Array.isArray(station.series)?station.series:[];
 return rows.filter(item=>typeof item.observed_at==='string'&&/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(item.observed_at)&&Number.isFinite(Date.parse(item.observed_at))).map(item=>{
  const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Lima',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).formatToParts(new Date(item.observed_at));
  const part=type=>parts.find(entry=>entry.type===type).value;
  return {...item,percent:caudalesPercent(item),local_time:part('year')+'-'+part('month')+'-'+part('day')+'T'+part('hour')+':'+part('minute')+':'+part('second')};
 }).sort((left,right)=>Date.parse(left.observed_at)-Date.parse(right.observed_at));
}
function caudalesSeriesModel(station){
 const rows=caudalesSeries(station),valid=rows.filter(item=>Number.isFinite(item.percent));
 // A null display point breaks outages without inventing an observation.
 const points=rows.flatMap((item,index)=>{
  const previous=rows[index-1];
  if(!previous||Date.parse(item.observed_at)-Date.parse(previous.observed_at)<=90*60000)return [item];
  const gap=caudalesSeries({series:[{observed_at:new Date(Date.parse(previous.observed_at)+3600000).toISOString(),flow:null,red_threshold:null}]})[0];
  return [{...gap,synthetic_gap:true},item];
 });
 return {rows,validCount:valid.length,maximum:Math.max(100,...valid.map(item=>item.percent)),trace:{
  x:points.map(item=>item.local_time),y:points.map(item=>item.percent),type:'scatter',mode:'lines+markers',name:'% del Umbral Rojo',
  line:{color:'#34768e',width:2},marker:{color:'#34768e',size:points.map((item,index)=>Number.isFinite(item.percent)&&!Number.isFinite(points[index-1]?.percent)&&!Number.isFinite(points[index+1]?.percent)?4:0)},connectgaps:false,showlegend:false,
  customdata:points.map(item=>[item.synthetic_gap?'Sin Observación':caudalesDate(item.observed_at),caudalesNumber(item.flow),caudalesNumber(item.red_threshold),item.synthetic_gap?null:item.observed_at]),
  hovertemplate:'%{customdata[0]} (Perú)<br>%{y:.2f} % del Umbral Rojo<br>Caudal: %{customdata[1]} m³/s<br>Umbral Rojo: %{customdata[2]} m³/s<extra></extra>'
 }};
}
function caudalesMonthlySource(station){
 const monthly=data.caudales?.monthly,stations=monthly?.stations;
 return Array.isArray(stations)?stations.find(item=>item.id===station.id):stations?.[station.id];
}
function caudalesMonthLabel(month){const names=['Ene','Feb','Mar','Abr','May','Jun','Jul','Ago','Sep','Oct','Nov','Dic'];return names[Number(month.slice(5,7))-1]+'-'+month.slice(2,4);}
function caudalesMonthlyModel(station){
 const source=caudalesMonthlySource(station)||{},reference=source.reference||{};
 const input=[...(source.archive_rows||[]),...(source.monthly_rows||source.rows||[])];
 const validMonth=value=>typeof value==='string'&&/^\d{4}-(0[1-9]|1[0-2])$/.test(value);
 const rows=input.filter(item=>validMonth(item.month)).map(item=>({...item,percent:caudalesPercent({flow:item.max_flow,red_threshold:reference.red_threshold})})).sort((a,b)=>a.month.localeCompare(b.month));
 const start=rows[0]?.month,end=rows.at(-1)?.month,months=[];
 if(start&&end){let cursor=start;while(cursor<=end&&months.length<2400){months.push(cursor);const year=Number(cursor.slice(0,4)),month=Number(cursor.slice(5));cursor=(month===12?year+1:year)+'-'+String(month===12?1:month+1).padStart(2,'0');}}
 const metricLabels={instantaneous_monthly_max:'Máximo Instantáneo Mensual',hourly_observed_max:'Máximo de Observaciones Horarias'};
 const metrics=[...new Set(rows.map(item=>item.metric).filter(metric=>metricLabels[metric]))];
 const traces=metrics.flatMap((metric,metricIndex)=>{
  const metricRows=new Map(rows.filter(item=>item.metric===metric).map(item=>[item.month,item]));
  const provisional=item=>item&&['partial','provisional'].includes(item.status);
  const hasPartial=[...metricRows.values()].some(item=>provisional(item)&&Number.isFinite(item.percent));
  return [false,true].map(partial=>{
   const points=months.map(month=>{const item=metricRows.get(month);return item&&provisional(item)===partial?item:null;});
   const y=points.map(item=>item?.percent??null),lastValid=y.findLastIndex(Number.isFinite);
   const color=metricIndex===0?'#34768e':'#578c76';
   return {x:months.map(month=>month+'-01'),y,type:'scatter',mode:'lines+markers',connectgaps:false,
    name:metricLabels[metric]+(hasPartial?' *':''),legendgroup:metric,showlegend:partial?!rows.some(item=>item.metric===metric&&['complete','published'].includes(item.status)&&Number.isFinite(item.percent)):true,
    line:{color,width:2,dash:partial?'dash':'solid'},marker:{color,size:y.map((value,index)=>Number.isFinite(value)&&((!Number.isFinite(y[index-1])&&!Number.isFinite(y[index+1]))||(partial&&index===lastValid))?5:0)},
    customdata:points.map((item,index)=>[caudalesMonthLabel(months[index])+(item&&provisional(item)?'*':''),caudalesNumber(item?.max_flow),metricLabels[metric],item?String(item.status==='published'?'Máximo Instantáneo Mensual Publicado':item.status==='complete'?'Mes Cerrado':item.status==='provisional'?'Mes en Curso - Datos Parciales':'Cobertura Incompleta'):'Sin Datos',Number.isFinite(item?.coverage)?caudalesNumber(item.coverage*100)+' %':'No Documentada',item?.through?caudalesDate(item.through):'No Disponible',Number.isFinite(item?.observations)?String(item.observations):'-']),
    hovertemplate:'%{customdata[0]}<br>%{y:.2f} % del Umbral Rojo de Referencia<br>Q Máximo: %{customdata[1]} m³/s<br>%{customdata[2]}<br>%{customdata[3]}<br>Cobertura: %{customdata[4]} (%{customdata[6]} observaciones)<br>Hasta: %{customdata[5]}<extra></extra>'};
  }).filter(trace=>trace.y.some(Number.isFinite));
 });
 return {rows,months,traces,reference,source,validCount:traces.reduce((sum,trace)=>sum+trace.y.filter(Number.isFinite).length,0),maximum:Math.max(100,...rows.map(item=>item.percent).filter(Number.isFinite))};
}
function caudalesMonthlyTable(model){
 const section=caudalesElement('section',undefined,'caudales-monthly-table');
 const available=model.months.slice(-12).map(month=>model.rows.findLast(row=>row.month===month&&Number.isFinite(row.percent))||{month,percent:null,status:'missing'});
 // Small blocks preserve legibility without horizontal scrolling on phones.
 for(let offset=0;offset<available.length;offset+=4){
  const rows=available.slice(offset,offset+4),table=caudalesElement('table',undefined,'caudales-monthly-values');
  const head=caudalesElement('thead'),titles=caudalesElement('tr'),body=caudalesElement('tbody'),values=caudalesElement('tr');
  titles.append(caudalesElement('th','Mes'));values.append(caudalesElement('th','%'));
  rows.forEach(row=>{titles.append(caudalesElement('th',caudalesMonthLabel(row.month)+(['partial','provisional'].includes(row.status)?'*':'')));values.append(caudalesElement('td',caudalesNumber(row.percent)));});
  head.append(titles);body.append(values);table.append(head,body);section.append(table);
 }
 return section;
}
function drawCaudalesMonthlySeries(section,station){
 section.append(caudalesElement('h3','Máximo Mensual como % del Umbral Rojo'));
 const model=caudalesMonthlyModel(station);
 if(!model.validCount){section.append(caudalesElement('p','Sin Máximos Mensuales Disponibles','caudales-note'));return;}
 const chart=caudalesElement('div',undefined,'chart caudales-series-chart');section.append(chart,caudalesMonthlyTable(model));
 const reference='Umbral Rojo de Referencia: '+caudalesNumber(model.reference.red_threshold)+' m³/s, documentado al '+caudalesDate(model.reference.observed_at)+'. Se aplica como referencia común a toda la historia; no representa el umbral vigente de cada año.';
 section.append(caudalesElement('p',reference,'caudales-note'),caudalesElement('p','* Máximo de las observaciones disponibles: no equivale necesariamente al máximo instantáneo del mes. Los meses sin datos quedan vacíos; las líneas discontinuas identifican cobertura parcial.','caudales-note'));
 if(model.source.archive_rows?.length)section.append(caudalesElement('p','El archivo histórico coincide por río y nombre de estación; no se ha verificado la continuidad de instrumentos ni de la curva de gasto.','caudales-note'));
 const sources=caudalesElement('p',undefined,'caudales-sources');
 const refs=[{url:station.source_url,label:'Datos Horarios: SENAMHI'},...(model.source.archive_source?[model.source.archive_source]:[]),...(model.source.archive_rows?.length?(data.caudales.monthly?.sources||[]).filter(item=>/\.pdf(?:[?#]|$)/i.test(item.url||item.source_url||'')):[])];
 const seen=new Set();refs.forEach(item=>{const url=typeof item==='string'?item:(item.url||item.source_url);if(!url||seen.has(url))return;const link=caudalesLink(typeof item==='string'?'Historia Mensual':(item.label||item.title||'Historia Mensual'),url);if(link){if(seen.size)sources.append(caudalesElement('span',', '));sources.append(link);seen.add(url);}});if(seen.size)section.append(sources);
 if(typeof Plotly==='undefined')return;
 const latest=model.months.at(-1),end=new Date(latest+'-01T00:00:00Z');end.setUTCMonth(end.getUTCMonth()+1);
 Plotly.react(chart,model.traces,{...chartSizing(chart,true,model.traces),paper_bgcolor:'transparent',plot_bgcolor:'transparent',uirevision:'caudales-monthly-'+station.id,
  hovermode:'closest',showlegend:true,legend:{orientation:'h',x:.5,xanchor:'center',y:1.18},
  xaxis:{type:'date',title:{text:'Mes'},range:[model.months[0]+'-01',end.toISOString().slice(0,10)],rangeselector:{buttons:[{count:12,label:'12 meses',step:'month',stepmode:'backward'},{count:5,label:'5 años',step:'year',stepmode:'backward'},{label:'Todo',step:'all'}],font:{size:10},bgcolor:'#f1f6f8',activecolor:'#dcebf1'},tickformat:'%b-%y',nticks:6,gridcolor:'#edf1f4',rangeslider:horizontalRange()},
  yaxis:{title:{text:'% del Umbral Rojo de Referencia'},range:[0,model.maximum*1.12],ticksuffix:' %',showline:false,gridcolor:'#edf1f4',zerolinewidth:1},
  shapes:[{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:100,y1:100,line:{color:'#d98b8b',width:1,dash:'dash'},layer:'below'}],
  annotations:[{xref:'paper',x:.01,xanchor:'left',yref:'y',y:100,yanchor:'bottom',showarrow:false,text:'Umbral Rojo de Referencia - 100 %',font:{color:'#b46d6d',size:10}}]
 },chartConfig());
}
function drawCaudalesSeries(section,station){
 const controls=caudalesElement('div',undefined,'caudales-frequency'),label=caudalesElement('label','Frecuencia'),select=caudalesElement('select');select.id='caudalesFrequency';label.htmlFor=select.id;
 [['monthly','Mensual'],['hourly','Horario']].forEach(([value,text])=>{const option=caudalesElement('option',text);option.value=value;select.append(option);});select.value='monthly';
 const content=caudalesElement('div',undefined,'caudales-temporal-content');controls.append(label,select);section.append(controls,content);
 const render=()=>{if(typeof Plotly!=='undefined')content.querySelectorAll?.('.js-plotly-plot').forEach(plot=>Plotly.purge(plot));content.replaceChildren();(select.value==='hourly'?drawCaudalesHourlySeries:drawCaudalesMonthlySeries)(content,station);};
 select.addEventListener('change',render);render();
}
function drawCaudalesHourlySeries(section,station){
 section.append(caudalesElement('h3','% del Umbral Rojo - Serie Horaria'));
 const model=caudalesSeriesModel(station);
 if(!model.validCount){section.append(caudalesElement('p','Sin Serie Horaria Disponible','caudales-note'));return;}
 const chart=caudalesElement('div',undefined,'chart caudales-series-chart');section.append(chart);
 const first=model.rows[0],last=model.rows.at(-1);
 section.append(caudalesElement('p',caudalesDate(first.observed_at)+' - '+caudalesDate(last.observed_at)+' (Perú). '+model.validCount+' observaciones válidas. Datos horarios; los vacíos no se interpolan.','caudales-note'),caudalesSources(station));
 if(typeof Plotly==='undefined')return;
 Plotly.react(chart,[model.trace],{...chartSizing(chart,true,[model.trace]),paper_bgcolor:'transparent',plot_bgcolor:'transparent',
  uirevision:'caudales-'+station.id,showlegend:false,hovermode:'closest',
  xaxis:{type:'date',title:{text:'Fecha y Hora (Perú)'},tickformat:'%d/%m<br>%H:%M',nticks:5,gridcolor:'#edf1f4',rangeslider:horizontalRange()},
  yaxis:{title:{text:'% del Umbral Rojo'},range:[0,model.maximum*1.12],ticksuffix:' %',showline:false,zeroline:true,zerolinewidth:1,zerolinecolor:'#a5b5bf',gridcolor:'#edf1f4'},
  shapes:[{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:100,y1:100,line:{color:'#d98b8b',width:1,dash:'dash'},layer:'below'}],
  annotations:[{xref:'paper',x:0.01,xanchor:'left',yref:'y',y:100,yanchor:'bottom',showarrow:false,text:'Umbral Rojo - 100 %',font:{color:'#b46d6d',size:10}}]
 },chartConfig());
}
function drawCaudales(){
 const stations=caudalesStations();
 if(typeof Plotly!=='undefined')document.querySelectorAll?.('#regionChart .js-plotly-plot, #regionChart.js-plotly-plot, #charts .js-plotly-plot').forEach(plot=>Plotly.purge(plot));
 $('regionHeading')?.querySelectorAll?.('.chart-actions').forEach(actions=>actions.remove());
 $('regionChart').replaceChildren();$('charts').replaceChildren();$('regionTitle').textContent='Caudales - Situación Actual';
 if(!stations.length){$('charts').append(caudalesElement('p','Sin observaciones oficiales disponibles.','caudales-note'));return;}
 const wrapper=caudalesElement('div',undefined,'caudales-dashboard'),sheet=caudalesElement('div',undefined,'caudales-sheet'),detail=caudalesElement('div',undefined,'caudales-detail');
 detail.setAttribute('aria-live','polite');detail.setAttribute('aria-label','Información de la estación seleccionada');
 const choices=caudalesElement('nav',undefined,'caudales-station-list');choices.setAttribute('aria-label','Seleccionar Río');
 const buttons=stations.map((station,index)=>{const button=caudalesElement('button',(index+1)+'. '+station.river,'caudales-station-choice');button.setAttribute('type','button');button.setAttribute('data-station-id',station.id);button.addEventListener('click',()=>select(station.id));return button;});choices.append(...buttons);
 let selectedId=null;
 const select=id=>{selectedId=id;const index=stations.findIndex(station=>station.id===id);if(index<0)return;map.setSelection?.(id);detail.replaceChildren(caudalesCard(stations[index],index+1));buttons.forEach((button,i)=>button.setAttribute('aria-pressed',String(index===i)));wrapper.querySelectorAll?.('.caudales-river-path').forEach(path=>path.setAttribute('data-selected',String(path.getAttribute('data-station-id')===id)));wrapper.querySelectorAll?.('.caudales-map [role="button"], .caudales-unlocated-choice').forEach(mark=>mark.setAttribute('aria-pressed',String(mark.getAttribute('data-station-id')===id)));};
 const filterRegion=view=>{buttons.forEach((button,index)=>{button.hidden=caudalesStationRegion(stations[index])!==view;});const current=stations.find(station=>station.id===selectedId);if(!current||caudalesStationRegion(current)!==view){const first=stations.find(station=>caudalesStationRegion(station)===view);if(first)select(first.id);else detail.replaceChildren(caudalesElement('p','Sin Estaciones Disponibles','caudales-note'));}};
 const map=caudalesMap(stations,select,filterRegion),panel=caudalesElement('div',undefined,'caudales-selection-panel');panel.append(caudalesElement('p','Selecciona una estación en el mapa','caudales-select-hint'),detail,choices);sheet.append(map,panel);
 const footer=caudalesElement('footer',undefined,'caudales-footer');footer.append(caudalesElement('p','Capacidad: umbral rojo oficial usado como referencia de peligro de la estación; no representa la capacidad física del río. Porcentaje = medición observada / umbral rojo de la misma variable × 100. Caudal en m³/s; nivel en m.','caudales-note'));
 if(data.caudales.retrieved_at)footer.append(caudalesElement('p','Última consulta: '+caudalesDate(data.caudales.retrieved_at)+' (Perú). La tarjeta indica la fecha y hora del dato.','caudales-note'));
 wrapper.append(sheet,footer);$('charts').append(wrapper);map.setRegion($('caudalesMapRegion')?.value||'norte');
}
