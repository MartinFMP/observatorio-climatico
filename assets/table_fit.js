// Keep every value visible: wrap wide tables into consecutive horizontal blocks.
function figureTableChunks(widths, available, groups=[]){
  if(available<=0||widths.length<2)return [];
  const result=[];
  let chunk=[],used=widths[0];
  for(let i=1;i<widths.length;i++){
    const group=groups.find(columns=>columns[0]===i)||[i];
    const size=group.reduce((total,column)=>total+widths[column],0);
    if(chunk.length&&used+size>available){result.push(chunk);chunk=[];used=widths[0];}
    chunk.push(...group);used+=size;i=group.at(-1);
  }
  if(chunk.length)result.push(chunk);
  return result;
}
function figureTableHeaders(table){
  const grid=[];
  [...table.tHead.rows].forEach((row,r)=>{
    grid[r]??=[];
    let column=0;
    [...row.cells].forEach(cell=>{
      while(grid[r][column])column++;
      for(let y=r;y<r+cell.rowSpan;y++){
        grid[y]??=[];
        for(let x=column;x<column+cell.colSpan;x++)grid[y][x]=cell;
      }
      column+=cell.colSpan;
    });
  });
  return grid;
}
function figureTableBlock(source,grid,columns){
  const table=source.cloneNode(false),head=document.createElement('thead');
  if(source.caption)table.append(source.caption.cloneNode(true));
  const upper=document.createElement('tr'),lower=document.createElement('tr');
  lower.className='rain-period-headings';
  const hasLower=columns.some(i=>grid[1]?.[i]&&grid[1][i]!==grid[0][i]);
  const unit=grid[0][0].cloneNode(true);unit.colSpan=1;unit.rowSpan=hasLower?2:1;upper.append(unit);
  for(let index=0;index<columns.length;){
    const i=columns[index],original=grid[0][i],cell=original.cloneNode(true);
    let span=1;
    while(index+span<columns.length&&grid[0][columns[index+span]]===original)span++;
    const nested=grid[1]?.[i]&&grid[1][i]!==original;
    cell.colSpan=span;cell.rowSpan=hasLower&&!nested?2:1;upper.append(cell);
    if(nested)for(let n=0;n<span;n++){
      const detail=grid[1][columns[index+n]].cloneNode(true);detail.colSpan=1;detail.rowSpan=1;lower.append(detail);
    }
    index+=span;
  }
  head.append(upper);if(hasLower)head.append(lower);table.append(head);
  [...source.tBodies].forEach(original=>{
    const body=document.createElement('tbody');
    [...original.rows].forEach(row=>{
      const line=row.cloneNode(false);
      [0,...columns].forEach(i=>line.append(row.cells[i].cloneNode(true)));body.append(line);
    });table.append(body);
  });
  return table;
}
function installFigureTableFit(){
  const states=new Map();
  const fit=wrapper=>{
    const state=states.get(wrapper),width=Math.floor(wrapper.clientWidth)-4;
    if(!state||width<=0||state.width===width)return;
    const chunks=figureTableChunks(state.widths,width,state.groups);
    if(!chunks.length)return;
    const blocks=chunks.map((columns,index)=>{
      const block=figureTableBlock(state.source,state.grid,columns);
      if(index)block.className='rain-monthly-table figure-table-part';
      if(state.widths[0]+columns.reduce((total,column)=>total+state.widths[column],0)>width){
        block.style.width=width+'px';block.style.tableLayout='fixed';
        block.querySelectorAll('th,td').forEach(cell=>{
          Object.assign(cell.style,{minWidth:'0',maxWidth:'none',width:'auto',
            paddingLeft:'2px',paddingRight:'2px',whiteSpace:'normal',overflowWrap:'anywhere'});
        });
      }
      block.classList.add('figure-fitted-table');return block;
    });
    // Reuse the first table node so chart controls and accessibility anchors stay stable.
    const first=blocks.shift();
    state.table.replaceChildren(...first.children);
    state.table.style.cssText=first.style.cssText;
    state.table.classList.add('figure-fitted-table');
    wrapper.replaceChildren(state.table,...blocks);
    wrapper.dataset.figureFitted='true';wrapper.dataset.figureColumnCount=state.widths.length-1;
    state.width=width;
  };
  const observer=new ResizeObserver(entries=>entries.forEach(entry=>fit(entry.target)));
  const scan=()=>{
    for(const wrapper of states.keys())if(!wrapper.isConnected){observer.unobserve(wrapper);states.delete(wrapper);}
    document.querySelectorAll('.rain-values .rain-table-scroll').forEach(wrapper=>{
      if(states.has(wrapper))return;
      const table=wrapper.querySelector('table');
      if(!table?.tHead||!table.tBodies[0]?.rows[0])return;
      const grid=figureTableHeaders(table),body=[...table.tBodies[0].rows[0].cells];
      const widths=body.map((cell,i)=>Math.ceil(Math.max(cell.getBoundingClientRect().width,
        ...grid.map(row=>row[i]?.colSpan===1?row[i].getBoundingClientRect().width:0))));
      if(!widths.every(value=>value>0))return;
      const latest=body.findIndex(cell=>cell.classList.contains('rain-latest-value'));
      const groups=latest>=0?[body.map((cell,i)=>i).filter(i=>i>0&&(i===latest||body[i].classList.contains('rain-extrema')))]:[];
      states.set(wrapper,{table,source:table.cloneNode(true),grid:figureTableHeaders(table.cloneNode(true)),widths,groups,width:null});
      observer.observe(wrapper);fit(wrapper);
    });
  };
  new MutationObserver(scan).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['open']});scan();
}
if(typeof document!=='undefined'&&document.addEventListener)
  document.addEventListener('DOMContentLoaded',installFigureTableFit,{once:true});
