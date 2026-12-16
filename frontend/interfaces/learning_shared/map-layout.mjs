// Pure graph layout shared by both apps; map links are teaching suggestions, not access gates.
export const NODE_WIDTH=184, NODE_HEIGHT=100;
const TRACK_ORDER=['math','ela','science','social-studies','statistics','cfa','cqf','options'];
export function layoutGraph(nodes,edges) {
  const ids=new Set(nodes.map(n=>n.id));
  const tracks=[...new Set(nodes.map(n=>n.track||'Learning'))].sort((a,b)=>TRACK_ORDER.indexOf(a)-TRACK_ORDER.indexOf(b)||a.localeCompare(b));
  const positions=new Map(), lanes=[];
  let columns=1;
  for(const [lane,track] of tracks.entries()) {
    const members=nodes.filter(n=>(n.track||'Learning')===track).sort((a,b)=>(a.grade??a.order??0)-(b.grade??b.order??0)||a.id.localeCompare(b.id));
    columns=Math.max(columns,members.length);
    lanes.push({track,y:lane*170+28});
    members.forEach((n,column)=>positions.set(n.id,{x:column*238+32,y:lane*170+62,node:n}));
  }
  const links=edges.filter(e=>ids.has(e.source)&&ids.has(e.target)&&e.source!==e.target).map(e=>{
    const from=positions.get(e.source),to=positions.get(e.target);
    const x1=from.x+NODE_WIDTH,y1=from.y+NODE_HEIGHT/2,x2=to.x,y2=to.y+NODE_HEIGHT/2;
    const bend=Math.max(28,Math.abs(x2-x1)/2);
    return {...e,path:`M ${x1} ${y1} C ${x1+bend} ${y1}, ${x2-bend} ${y2}, ${x2} ${y2}`};
  });
  return {positions,lanes,links,width:Math.max(600,columns*238+20),height:Math.max(240,tracks.length*170+30)};
}
export function connectedPath(nodes,edges,selectedId) {
  const ids=new Set(nodes.map(n=>n.id)), seen=new Set(), stack=[selectedId];
  while(stack.length && seen.size<=ids.size) {
    const id=stack.pop();if(!ids.has(id)||seen.has(id))continue;seen.add(id);
    for(const edge of edges)if(edge.target===id&&ids.has(edge.source))stack.push(edge.source);
  }
  return seen;
}

export function mapLabelLines(title, width=22, limit=3) {
  const words=String(title).trim().split(/\s+/), lines=[];
  let line='';
  for(const word of words){
    const part=word.length>width?word.slice(0,width-1)+'…':word;
    if(line && (line+' '+part).length>width){lines.push(line);line=part;}else line=(line+' '+part).trim();
  }
  if(line)lines.push(line);
  if(lines.length>limit){lines.length=limit;lines[limit-1]=lines[limit-1].slice(0,width-1)+'…';}
  return lines;
}
