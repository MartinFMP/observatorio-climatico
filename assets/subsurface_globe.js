/* Offline Natural Earth globe. Geographic coordinates are degrees east/north. */
function globeNormalizeLongitude(value){return ((value+180)%360+360)%360-180;}
function globeProject(longitude,latitude,rotation){
  const radians=Math.PI/180,delta=(longitude-rotation.longitude)*radians;
  const phi=latitude*radians,center=rotation.latitude*radians;
  return {x:Math.cos(phi)*Math.sin(delta),
    y:Math.cos(center)*Math.sin(phi)-Math.sin(center)*Math.cos(phi)*Math.cos(delta),
    z:Math.sin(center)*Math.sin(phi)+Math.cos(center)*Math.cos(phi)*Math.cos(delta)};
}
function globeInverse(x,y,rotation){
  const rho=Math.hypot(x,y);if(rho>1)return null;
  const center=rotation.latitude*Math.PI/180;
  if(rho<1e-10)return {...rotation};
  const angle=Math.asin(rho),sin=Math.sin(angle),cos=Math.cos(angle);
  return {latitude:Math.asin(cos*Math.sin(center)+y*sin*Math.cos(center)/rho)*180/Math.PI,
    longitude:globeNormalizeLongitude(rotation.longitude+Math.atan2(x*sin,rho*Math.cos(center)*cos-y*Math.sin(center)*sin)*180/Math.PI)};
}
function globeRotationFromDrag(rotation,dx,dy){
  return {longitude:globeNormalizeLongitude(rotation.longitude-dx*.55),
    latitude:Math.max(-85,Math.min(85,rotation.latitude+dy*.55))};
}
function globeLandMask(geography){
  const canvas=document.createElement('canvas');canvas.width=1024;canvas.height=512;
  const context=canvas.getContext('2d',{willReadFrequently:true});
  context.fillStyle='#fff';context.fillRect(0,0,1024,512);context.fillStyle='#000';
  for(const feature of geography?.features||[]){
    const geometry=feature.geometry;if(!geometry)continue;
    const polygons=geometry.type==='Polygon'?[geometry.coordinates]:geometry.type==='MultiPolygon'?geometry.coordinates:[];
    for(const polygon of polygons){
      context.beginPath();
      for(const ring of polygon){
        ring.forEach(([lon,lat],index)=>{
          const x=(lon+180)/360*1024,y=(90-lat)/180*512;
          if(index===0)context.moveTo(x,y);else context.lineTo(x,y);
        });context.closePath();
      }context.fill('evenodd');
    }
  }
  return context.getImageData(0,0,1024,512).data;
}
var subsurfaceGlobeLandMask;
function oceanGlobeRegion(zone='subsurface',monitor=null){
  const regions={
    subsurface:{label:'Niño 1+2',bounds:[-90,-80,-10,0],description:'0°-10°S / 90°-80°O',rotation:{longitude:-88,latitude:-5},depth:monitor?.depth||'0-50 m'},
    nino12:{label:'Niño 1+2',bounds:[-90,-80,-10,0],description:'0°-10°S / 90°-80°O',rotation:{longitude:-88,latitude:-5},depth:'Superficie'},
    nino34:{label:'Niño 3.4',bounds:[-170,-120,-5,5],description:'5°N-5°S / 170°-120°O',rotation:{longitude:-145,latitude:0},depth:'Superficie'},
    paita:{label:'Paita',kind:'point',longitude:-81.1,latitude:-5.1,description:'5.1°S / 81.1°O aprox.',rotation:{longitude:-88,latitude:-5},depth:'Superficie'}
  };
  return regions[zone]||regions.nino12;
}
function oceanGlobeBoundary(region){
  if(!region.bounds)return [];
  const [west,east,south,north]=region.bounds;
  return [...Array.from({length:11},(_,i)=>[west+(east-west)*i/10,north]),
    ...Array.from({length:11},(_,i)=>[east,north-(north-south)*i/10]),
    ...Array.from({length:11},(_,i)=>[east-(east-west)*i/10,south]),
    ...Array.from({length:11},(_,i)=>[west,south+(north-south)*i/10])];
}
function oceanGlobeLabel(region,rotation){
  const [west,east,south,north]=region.bounds||[region.longitude,region.longitude,region.latitude,region.latitude];
  const point=globeProject((west+east)/2,(south+north)/2,rotation);
  return {...point,visible:point.z>0.02,
    lines:region.kind==='point'?['Paita']:region.label==='Niño 1+2'?['Niño','1+2']:['Niño 3.4']};
}
function drawOceanCoastlines(drawLine,context,size){
  context.lineWidth=Math.max(1.8,size/165);
  for(const feature of data.globe_geography?.features||[]){
    const geometry=feature.geometry;
    const polygons=geometry?.type==='Polygon'?[geometry.coordinates]:geometry?.type==='MultiPolygon'?geometry.coordinates:[];
    for(const polygon of polygons)for(const ring of polygon)drawLine(ring,'#477b69');
  }
}
function drawSubsurfaceGlobe(canvas,rotation,mask,region=oceanGlobeRegion()){
  const context=canvas.getContext('2d'),size=canvas.width,radius=size*.455,center=size/2;
  const image=context.createImageData(size,size),pixels=image.data;
  const phi=rotation.latitude*Math.PI/180,sinPhi=Math.sin(phi),cosPhi=Math.cos(phi);
  for(let py=0;py<size;py++)for(let px=0;px<size;px++){
    const x=(px-center)/radius,y=(center-py)/radius,square=x*x+y*y;
    if(square>1)continue;
    const z=Math.sqrt(1-square),latitude=Math.asin(y*cosPhi+z*sinPhi);
    const longitude=globeNormalizeLongitude(rotation.longitude+Math.atan2(x,z*cosPhi-y*sinPhi)*180/Math.PI);
    const mx=Math.min(1023,Math.max(0,Math.floor((longitude+180)/360*1024)));
    const my=Math.min(511,Math.max(0,Math.floor((90-latitude*180/Math.PI)/180*512)));
    const land=mask[(my*1024+mx)*4]<128;
    const light=.80+.20*Math.max(0,-x*.36+y*.35+z*.86);
    const color=land?[178,211,163]:[147,210,222];
    const offset=(py*size+px)*4;
    pixels[offset]=color[0]*light;pixels[offset+1]=color[1]*light;pixels[offset+2]=color[2]*light;
    pixels[offset+3]=Math.min(255,Math.max(0,(1-Math.sqrt(square))*radius*255));
  }
  context.putImageData(image,0,0);
  const project=([lon,lat])=>{const p=globeProject(lon,lat,rotation);return {...p,x:center+p.x*radius,y:center-p.y*radius};};
  // Front-side meridians/parallels: omitted back-facing segments never appear through land.
  context.lineWidth=size/600;context.strokeStyle='#ffffff36';
  function drawLine(coordinates,style){
    context.beginPath();let visible=false;
    for(const coordinate of coordinates){const point=project(coordinate);
      if(point.z<0){visible=false;continue;}
      if(visible)context.lineTo(point.x,point.y);else context.moveTo(point.x,point.y);visible=true;
    }context.strokeStyle=style;context.stroke();
  }
  for(let lat=-60;lat<=60;lat+=30)drawLine(Array.from({length:361},(_,i)=>[i-180,lat]),'#ffffff32');
  for(let lon=-180;lon<180;lon+=30)drawLine(Array.from({length:181},(_,i)=>[lon,i-90]),'#ffffff32');
  drawOceanCoastlines(drawLine,context,size);
  // Monitoring regions follow their geographic coordinates as the Earth rotates.
  const boundary=oceanGlobeBoundary(region);
  const front=boundary.map(project);
  if(front.length&&front.every(point=>point.z>=0)){
    context.beginPath();front.forEach((point,index)=>index?context.lineTo(point.x,point.y):context.moveTo(point.x,point.y));
    context.closePath();context.fillStyle='#fff7bf88';context.fill();
  }
  context.lineWidth=Math.max(1.5,size/125);drawLine(boundary,'#9d5d19');
  if(region.kind==='point'){
    const point=project([region.longitude,region.latitude]);
    if(point.z>=0){context.beginPath();context.arc(point.x,point.y,size*.014,0,Math.PI*2);
      context.fillStyle='#d75837';context.fill();context.lineWidth=size*.004;context.strokeStyle='#fff';context.stroke();}
  }
  const label=oceanGlobeLabel(region,rotation);canvas.dataset.labelVisible=String(label.visible);
  if(label.visible){
    const fontSize=region.label==='Niño 1+2'?size*.030:size*.038;
    const labelX=center+label.x*radius+(region.kind==='point'?size*.045:0);
    const labelY=center-label.y*radius;
    context.font='700 '+fontSize+'px Arial,sans-serif';context.textAlign='center';context.textBaseline='middle';
    context.lineWidth=size*.007;context.strokeStyle='#ffffffee';context.fillStyle='#594621';
    label.lines.forEach((line,index)=>{const y=labelY+(index-(label.lines.length-1)/2)*fontSize;
      context.strokeText(line,labelX,y);context.fillText(line,labelX,y);});
  }
  context.beginPath();context.arc(center,center,radius,0,Math.PI*2);context.lineWidth=size/180;context.strokeStyle='#b5d4df';context.stroke();
  canvas.dataset.longitude=rotation.longitude.toFixed(2);canvas.dataset.latitude=rotation.latitude.toFixed(2);
}
function createOceanGlobe(zone='subsurface',monitor=null){
  const region=oceanGlobeRegion(zone,monitor);
  const figure=document.createElement('figure');figure.className='pacific-locator subsurface-globe';
  const scene=document.createElement('div');scene.className='subsurface-globe-scene';
  const canvas=document.createElement('canvas');canvas.className='subsurface-globe-canvas';canvas.width=400;canvas.height=400;
  canvas.tabIndex=0;canvas.setAttribute('role','img');canvas.setAttribute('aria-label','Globo terrestre interactivo: '+region.label+'. Arrastra para girar o usa las flechas.');
  canvas.dataset.zone=zone;
  const caption=document.createElement('figcaption');caption.textContent=region.label+' ';
  const depth=document.createElement('span');depth.className='locator-depth';depth.textContent=region.depth;caption.append(depth);
  const details=document.createElement('div');details.className='subsurface-globe-details';
  const bounds=document.createElement('p');bounds.className='locator-caption';bounds.textContent=region.description;
  const hint=document.createElement('p');hint.className='subsurface-globe-hint';hint.textContent='Arrastra para girar';
  const reset=document.createElement('button');reset.type='button';reset.className='subsurface-globe-reset';reset.textContent='Volver a '+region.label;
  details.append(caption,bounds,hint,reset);scene.append(canvas);figure.append(scene,details);
  if(!subsurfaceGlobeLandMask)subsurfaceGlobeLandMask=globeLandMask(data.globe_geography);
  const initial={...region.rotation};let rotation={...initial},drag=null,pending=false;
  const draw=()=>drawSubsurfaceGlobe(canvas,rotation,subsurfaceGlobeLandMask,region);
  const queueDraw=()=>{if(pending)return;pending=true;requestAnimationFrame(()=>{pending=false;if(canvas.isConnected)draw();});};
  canvas.addEventListener('pointerdown',event=>{
    if(event.button!==0)return;
    drag={x:event.clientX,y:event.clientY,rotation:{...rotation}};canvas.setPointerCapture(event.pointerId);canvas.classList.add('is-dragging');
  });
  canvas.addEventListener('pointermove',event=>{
    if(!drag)return;
    rotation=globeRotationFromDrag(drag.rotation,event.clientX-drag.x,event.clientY-drag.y);queueDraw();
  });
  const release=()=>{drag=null;canvas.classList.remove('is-dragging');};
  canvas.addEventListener('pointerup',release);canvas.addEventListener('pointercancel',release);canvas.addEventListener('lostpointercapture',release);
  canvas.addEventListener('keydown',event=>{
    const steps={ArrowLeft:[-12,0],ArrowRight:[12,0],ArrowUp:[0,-12],ArrowDown:[0,12]};
    if(!steps[event.key])return;event.preventDefault();rotation=globeRotationFromDrag(rotation,...steps[event.key]);queueDraw();
  });
  reset.addEventListener('click',()=>{rotation={...initial};draw();});draw();return figure;
}
function createSubsurfaceGlobe(monitor=null){return createOceanGlobe('subsurface',monitor);}
