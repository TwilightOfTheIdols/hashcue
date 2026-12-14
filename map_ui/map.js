"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("data").textContent);
const icons = {
  search:'M20 20l-5-5 M17 10.5a6.5 6.5 0 1 1-13 0a6.5 6.5 0 1 1 13 0',
  db:'M4 6a8 3 0 1 0 16 0a8 3 0 1 0-16 0v12a8 3 0 1 0 16 0V6 M4 12a8 3 0 1 0 16 0',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 4.4 2.6Q12 12 12 14 M12 17h.01',
  graph:'M12 3a3 3 0 1 0 .01 0 M5 15a3 3 0 1 0 .01 0 M19 15a3 3 0 1 0 .01 0 M10 9l-4 6M14 9l4 6M8 18h8',
  list:'M4 6h.5M4 12h.5M4 18h.5 M9 6h11M9 12h11M9 18h11',
  filter:'M3 7h4m4 0h10M3 17h10m4 0h4 M7 7a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M13 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
  x:'M6 6l12 12M6 18L18 6',minus:'M5 12h14',plus:'M5 12h14M12 5v14',
  fit:'M9 4H4v5M15 4h5v5M4 15v5h5M20 15v5h-5',
  focus:'M9 4H6Q4 4 4 6v3M15 4h3q2 0 2 2v3M4 15v3q0 2 2 2h3M20 15v3q0 2-2 2h-3M15 12a3 3 0 1 1-6 0a3 3 0 1 1 6 0',
  collection:'M3 8l9-5 9 5-9 5z M3 12l9 5 9-5 M3 16l9 5 9-5',
  memory:'M6 3h8l5 5v13H5V3z M14 4v5h5 M9 13h6 M9 17h4',
  fact:'M12 2l9 10-9 10-9-10z M9 12l2 2 4-4',
  person:'M16 8a4 4 0 1 1-8 0a4 4 0 1 1 8 0 M5 21v-2a7 5 0 0 1 14 0v2',
  pending:'M21 12a9 9 0 1 1-18 0a9 9 0 1 1 18 0 M12 7v6l4 2',
  next:'M10 6l6 6-6 6',copy:'M8 8h12v13H8zM15 5V3H4v13h1',
};
const types = {
  collection:["Collection","Collections","#50745d"], memory:["Memory","Memories","#697f92"],
  person:["Person","People","#b66e4f"], fact:["Fact","Facts","#b18a3f"], pending:["Pending","Pending","#92667b"]
};
const relations = {
  part_of:["Part of","Contains"],references:["References","Referenced by"],
  derived_from:["Derived from","Source for"],supersedes:["Supersedes","Superseded by"],property:["Has fact","About"]
};
function el(tag,cls,text){
  const a=document.createElement(tag);
  if(cls) a.className=cls;
  if(text!=null) a.textContent=text;
  return a;
}
function svg(tag,attrs={}){
  const a=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [key,v] of Object.entries(attrs)) a.setAttribute(key,v);
  return a;
}
function icon(name,size=17){
  const a=svg("svg",{viewBox:"0 0 24 24",class:"i","aria-hidden":true,width:size,height:size});
  a.append(svg("path",{d:icons[name]}));
  return a;
}
function btn(cls,text,fn,glyph){
  const b=el("button",cls,text);
  b.onclick=fn;
  if(glyph)b.prepend(icon(glyph));
  return b;
}
document.querySelectorAll("[data-icon]").forEach(b=>b.prepend(icon(b.dataset.icon)));
$("db").append(document.createTextNode(data.name));
$("db").title="Read-only · "+data.name;
const nodes=new Map(data.nodes.map(n=>[n.id,{...n,links:[]}]));
for(const edge of data.edges){
  const a=nodes.get(edge.source),b=nodes.get(edge.target);
  a.links.push({to:b,edge,relation:relations[edge.relation][0]});
  if(a!==b)b.links.push({to:a,edge,relation:relations[edge.relation][1]});
}
const all=[...nodes.values()].sort((a,b)=>b.links.length-a.links.length);
const kinds=Object.keys(types).filter(k=>all.some(n=>n.kind===k));
const enabled=new Set(kinds), canvas=$("canvas"), query=$("query");
const compact=matchMedia("(max-width:840px)");
const MAX=120;
let selected=null,focus=null,listing=false,shown=[],visible=[],cursor=0,results=[],listMax=80;
const tone=n=>types[n.kind][2];
const idText=n=>n.memory_id?"M-"+String(n.memory_id).padStart(3,"0"):n.id[0].toUpperCase()+"-"+n.id.slice(1).padStart(3,"0");
const flavor=n=>[types[n.kind][0],n.kind==="fact"?n.description:n.kind==="person"?n.description:"",idText(n)].filter(Boolean).join(" · ");
const clip=(text,max)=>text.length<=max?text:text.slice(0,max-1)+"…";
function describeEdge(e){
  let a=nodes.get(e.source), b=nodes.get(e.target);
  const label=(n,s)=>n.label+(s?" §"+s:"");
  return label(a,e.sourceSection)+" "+relations[e.relation][0].toLowerCase()+" "+label(b,e.targetSection)
    +(e.evidence?"\n"+e.evidence:"");
}
function dateText(stamp){
  return stamp?.replace(/T00:00:00(?:\.0+)?Z$/,"").replace("T"," ").replace(/\.\d+Z$/," UTC");
}
function row(n,subtitle=flavor(n),fn=()=>choose(n)){
  const b=btn("row",null,fn), badge=el("span","badge"), text=el("span","text");
  badge.style.setProperty("--tone",tone(n)); badge.append(icon(n.kind));
  text.append(el("b",null,n.label),el("small",null,subtitle));
  b.append(badge,text,icon("next"));
  b.title=n.label+" · "+subtitle;
  return b;
}
function section(title,count){
  const s=el("div","sectionHead",title);
  if(count!=null)s.append(el("span","count",count));
  return s;
}
function details(n){
  const panel=$("details");
  panel.replaceChildren(); panel.hidden=!n;
  if(!n)return;
  const bar=el("div","detailHead","Node details"), close=btn("icon",null,()=>choose(null),"x");
  close.setAttribute("aria-label","Close details"); bar.append(close);
  const body=el("div","detailBody"),identity=el("div","identity"),tag=el("span","tag",types[n.kind][0]);
  tag.style.setProperty("--tone",tone(n)); tag.prepend(icon(n.kind));
  const ref=btn("ref",idText(n),async()=>{
    try{await navigator.clipboard.writeText(idText(n));ref.textContent="Copied";}
    catch{ref.textContent="Select "+idText(n);ref.style.userSelect="text";}
    setTimeout(()=>ref.replaceChildren(document.createTextNode(idText(n)),icon("copy")),1500);
  });
  ref.title="Copy map ID";ref.append(icon("copy"));identity.append(tag,ref);
  body.append(identity,el("h2",null,n.label));
  if(n.description)body.append(el("p",null,n.description));
  if(n.body)body.append(el("p",null,n.body));
  if(n.aliases?.length){
    const aliases=el("div","badges","Also known as");
    for(const [i,a] of n.aliases.entries()){
      const chip=el("span","chip",a.text+(i<n.aliases.length-1?",":""));chip.title=a.source;aliases.append(chip);
    }
    body.append(aliases);
  }
  function expand(label,content,small,open=false){
    const d=el("details");d.open=open;d.append(el("summary",null,label));
    if(small)d.append(el("small",null,small));
    d.append(el("p",null,content));body.append(d);
  }
  if(n.sections?.length){
    body.append(section("Sections",n.sections.length));
    for(const s of n.sections)expand(s.label,s.body,"Section #"+s.id);
  }
  if(n.revisions){
    body.append(section("History",n.revisions.length));
    if(!n.key.startsWith("@memory/"))body.append(el("small",null,n.key));
    if(!n.current)body.append(el("p",null,"No value is currently in effect."));
    const replaced=new Set(n.revisions.map(r=>r.corrects_id));
    for(const r of n.revisions){
      const status=r.revision_id===n.current?"Current · ":replaced.has(r.revision_id)?"Corrected · ":"";
      const end=r.valid_until?" until "+dateText(r.valid_until):"";
      expand(status+r.value,r.evidence,"Effective "+dateText(r.valid_from)+end+"\nRecorded "+dateText(r.recorded_at)+
        "\nRevision #"+r.revision_id+(r.corrects_id?" corrects #"+r.corrects_id:""),r.revision_id===n.current);
    }
  }
  if(n.candidates)body.append(section("Unconfirmed candidates"),el("p",null,n.candidates.map(c=>c.name+" · "+c.role).join("\n")||"No candidate yet."));
  const contents=n.links.length&&n.links.every(l=>l.relation==="Contains");
  body.append(section(contents?"Contents":"Connections",n.links.length));
  if(!n.links.length) body.append(el("p",null,"No saved links."));
  for(const link of n.links){
    const suffix=link.edge.relation==="property"?" · "+link.edge.evidence:"";
    const b=row(link.to,contents?"":link.relation+suffix,()=>{enabled.add(link.to.kind);if(focus)focus=link.to;choose(link.to,true);});
    b.title=describeEdge(link.edge); body.append(b);
  }
  const actions=el("div","actions");
  actions.append(btn("",focus===n?"Exit focus":"Focus on node",()=>{focus=focus===n?null:n;listing=false;refresh(true);},"focus"));
  panel.append(bar,body,actions);
}
function choose(n,reframe=false){
  selected=n;
  if(n)enabled.add(n.kind);
  if(n&&focus&&!shown.includes(n))focus=n;
  if(n&&!shown.includes(n))reframe=true;
  if(reframe||listing){refresh(reframe);return;}
  details(n);
  paintSelection();
}
function filters(){
  $("legend").replaceChildren(); $("filters").replaceChildren();
  for(const k of kinds){
    const toggle=()=>{if(enabled.has(k))enabled.delete(k);else enabled.add(k);
      if(focus?.kind===k)focus=null;
      if(selected?.kind===k)selected=null;
      refresh(false);};
    const b=btn("",types[k][1],toggle), dot=el("span","dot");
    dot.style.setProperty("--tone",types[k][2]); b.prepend(dot); b.setAttribute("aria-pressed",enabled.has(k));
    $("legend").append(b);
    const label=el("label"),input=el("input");input.type="checkbox";input.checked=enabled.has(k);input.onchange=toggle;
    label.append(input,dot.cloneNode(),document.createTextNode(types[k][1]),el("small",null,all.filter(n=>n.kind===k).length));
    $("filters").append(label);
  }
  $("filters").append(btn("","Show all",()=>{kinds.forEach(k=>enabled.add(k));refresh(true);}));
  $("filter").classList.toggle("on",enabled.size!==kinds.length);
}
function populateList(){
  const box=$("list");box.replaceChildren();
  for(const n of visible.slice(0,listMax)){
    const item=row(n,flavor(n)+" · "+n.links.length+(n.links.length===1?" link":" links"));
    item.classList.toggle("chosen",selected===n);box.append(item);
  }
  if(visible.length>listMax)box.append(btn("more","Show more",()=>{listMax+=80;populateList();}));
}
function refresh(reframe){
  const near=focus&&new Set([focus,...focus.links.map(l=>l.to)]);
  visible=all.filter(n=>enabled.has(n.kind)&&(!near||near.has(n)));
  const membership=new Set(visible);
  const center=focus||selected;
  const ordered=center?[...new Set([center,...center.links.map(l=>l.to),...visible])]:visible;
  shown=ordered.filter(n=>membership.has(n)).slice(0,MAX);
  $("empty").hidden=visible.length>0;
  $("empty").textContent=all.length?"No matches. Try another filter.":"This database has no memories yet.";
  $("list").hidden=!listing;canvas.style.visibility=listing?"hidden":"visible";
  $("zoom").hidden=listing;
  $("graphBtn").setAttribute("aria-pressed",!listing);$("listBtn").setAttribute("aria-pressed",listing);
  $("unfocus").hidden=!focus;
  $("summary").textContent=data.name+" · "+all.length+" nodes · "+data.edges.length+" connections";
  $("limit").textContent=visible.length>MAX?"The graph shows up to "+MAX+" nodes. Search and List include the entire database.":"";
  $("graphBtn").textContent=visible.length>MAX?"Graph ("+shown.length+"/"+visible.length+")":"Graph";
  $("graphBtn").prepend(icon("graph"));
  filters();details(selected);
  if(listing)populateList();
  else draw(reframe);
}

// Only the visible neighborhood enters the layout. Reuse stable positions across filter changes.
function layout(){
  const fresh=shown.filter(n=>n.x==null);
  if(!fresh.length)return;
  if(data.positions){
    for(const n of fresh)[n.x,n.y]=data.positions[n.id];
    return;
  }
  const set=new Set(shown);
  for(const [i,n] of shown.entries()){
    const t=2.4*i,r=54*Math.sqrt(i);
    if(n.x==null){n.x=500+1.3*r*Math.cos(t);n.y=350+r*Math.sin(t);}
    n.vx=n.vy=0;
  }
  for(let step=0;step<180;step++){
    for(const [i,n] of shown.entries()){
      n.vx+=(500-n.x)*.0035;n.vy+=(350-n.y)*.006;
      for(let j=0;j<i;j++){
        const b=shown[j],x=n.x-b.x,y=n.y-b.y,d=Math.hypot(x,y)||1;
        const k=Math.min(14,46000/(d*d))/d;
        n.vx+=x*k;n.vy+=y*k;b.vx-=x*k;b.vy-=y*k;
      }
      for(const {to:b,edge} of n.links){
        if(edge.source!==n.id||!set.has(b))continue;
        const x=b.x-n.x,y=b.y-n.y,d=Math.hypot(x,y)||1,k=(d-128)*.035/d;
        n.vx+=x*k;n.vy+=y*k;b.vx-=x*k;b.vy-=y*k;
      }
    }
    for(const n of shown){
      if(!n.pinned){n.x+=n.vx;n.y+=n.vy;}
      n.vx*=.55;n.vy*=.55;
    }
  }
}
let zoom=1,base=1,tx=0,ty=0,paths=[];
function transform(){
  $("world").setAttribute("transform","translate("+tx+" "+ty+") scale("+zoom+")");
  $("scale").textContent=Math.round(zoom/base*100)+"%";
  canvas.classList.toggle("dense",zoom<.58);
}
function fit(){
  if(!shown.length||listing)return;
  const w=canvas.clientWidth,h=canvas.clientHeight;
  if(data.positions){
    const stretch=Math.max(.92,Math.min(1.4,(h-130)*1.42/w));
    for(const n of shown)if(!n.pinned)n.y=data.positions[n.id][1]*stretch;
    position();
  }
  const x=shown.map(n=>n.x),y=shown.map(n=>n.y);
  let left=Math.min(...x)-86,right=Math.max(...x)+86,top=Math.min(...y)-40,bottom=Math.max(...y)+62;
  const reserve=w<570?95:65;
  base=zoom=Math.max(.06,Math.min(1.5,w/(right-left),(h-reserve-70)/(bottom-top)));
  tx=w/2-(left+right)*zoom/2;ty=(h+70-reserve)/2-(top+bottom)*zoom/2;
  transform();
}
function zoomAt(factor,x=canvas.clientWidth/2,y=canvas.clientHeight/2){
  const next=Math.min(base*6,Math.max(base*.24,zoom*factor));
  tx=x-(x-tx)*next/zoom;ty=y-(y-ty)*next/zoom;zoom=next;transform();
}
function tip(event,text){
  const box=$("tip"),rect=canvas.getBoundingClientRect();
  box.textContent=clip(text,320);box.hidden=false;
  box.style.left=Math.max(4,Math.min(rect.width-box.offsetWidth-8,event.clientX-rect.left+14))+"px";
  box.style.top=Math.max(4,Math.min(rect.height-box.offsetHeight-8,event.clientY-rect.top+15))+"px";
}
function hideTip(){$("tip").hidden=true;}
function position(){
  for(const n of shown)n.g.setAttribute("transform","translate("+n.x+" "+n.y+")");
  for(const {a,b,line,hit,i} of paths){
    const bend=(i%2?1:-1)*.055;
    const qx=(a.x+b.x)/2+(a.y-b.y)*bend,qy=(a.y+b.y)/2+(b.x-a.x)*bend;
    const d="M"+a.x+" "+a.y+(a===b?"c58 -60 58 60 0 0":" Q"+qx+" "+qy+" "+b.x+" "+b.y);
    line.setAttribute("d",d);hit.setAttribute("d",d);
  }
}
function paintSelection(){
  for(const n of shown)n.g?.classList.toggle("active",n===selected);
  for(const {a,b,line} of paths)line.classList.toggle("hot",a===selected||b===selected);
}
function draw(reframe){
  layout();hideTip();paths=[];
  $("edges").replaceChildren();$("nodes").replaceChildren();
  const set=new Set(shown);
  for(const [i,e] of data.edges.entries()){
    const a=nodes.get(e.source),b=nodes.get(e.target);
    if(!set.has(a)||!set.has(b))continue;
    const group=svg("g",{class:"connection"}),line=svg("path",{class:"path"}),hit=svg("path",{class:"hit"});
    hit.onpointermove=ev=>{if(!ev.buttons)tip(ev,describeEdge(e));};hit.onpointerleave=hideTip;
    group.append(line,hit);$("edges").append(group); paths.push({a,b,line,hit,i});
  }
  for(const n of shown){
    const main=n.kind==="collection", big=main&&n.links.length>=6;
    const r=big?33:main?22:n.kind==="person"?17:n.kind==="fact"?10:n.links.length>=3?15:9;
    const color=tone(n),g=svg("g",{class:"node"+(main?" major":""),tabindex:"0",role:"button",
      "aria-label":n.label+" · "+flavor(n),"data-id":n.id});
    n.g=g;
    const circle=(rad,attrs)=>svg("circle",{r:rad,...attrs});
    g.append(circle(r+6,{fill:"none",stroke:color,"stroke-width":1.5,class:"ring"}),
      circle(r,{fill:color,class:"disc"}));
    if(r>=15){
      const size=r*.99+2, symbol=icon(n.kind,size);
      symbol.style.cssText="color:#fffef6;width:"+size+"px;height:"+size+"px;stroke-width:1.8";
      symbol.setAttribute("x",-size/2);symbol.setAttribute("y",-size/2);g.append(symbol);
    }
    const label=svg("text",{"text-anchor":"middle",y:r+(big?32:24),"font-size":big?24:main?19:16});
    label.textContent=clip(n.label,20);g.append(label);
    g.onpointerenter=ev=>{if(!ev.buttons&&ev.pointerType==="mouse"){
      for(const {a,b,line} of paths)if(a===n||b===n)line.classList.add("hot");
      if(n!==selected&&(n.label.length>20||n.kind==="fact"||zoom<.58))tip(ev,n.label+"\n"+flavor(n));
    }};
    g.onpointerleave=()=>{paintSelection();hideTip();};
    g.onkeydown=ev=>{if(["Enter"," "].includes(ev.key)){ev.preventDefault();choose(n);}};
    $("nodes").append(g);
  }
  position();paintSelection();if(reframe)fit();
}
const touches=new Map();
let drag=null;
function point(e){const r=canvas.getBoundingClientRect();return [e.clientX-r.left,e.clientY-r.top];}
function pinch(){
  const [[a,b],[c,d]]=[...touches.values()];
  return [Math.hypot(c-a,d-b)||1,(a+c)/2,(b+d)/2];
}
canvas.onpointerdown=e=>{
  if(e.button!==0)return;
  hideTip();canvas.setPointerCapture(e.pointerId);canvas.classList.add("moving");
  const [x,y]=point(e);touches.set(e.pointerId,[x,y]);
  const n=nodes.get(e.target.closest(".node")?.dataset.id);
  drag=touches.size===1?{x,y,n,tx,ty,nx:n?.x,ny:n?.y}:null;
};
canvas.onpointermove=e=>{
  if(!touches.has(e.pointerId))return;
  const [x,y]=point(e);
  if(touches.size===2){
    const [d,u,v]=pinch();touches.set(e.pointerId,[x,y]);const [next,c,h]=pinch();
    tx+=c-u;ty+=h-v;zoomAt(next/d,c,h);return;
  }
  touches.set(e.pointerId,[x,y]);
  if(!drag)return;
  const dx=x-drag.x,dy=y-drag.y;
  if(!drag.moved&&Math.hypot(dx,dy)<4)return;
  drag.moved=true;
  if(drag.n){
    drag.n.x=drag.nx+dx/zoom;drag.n.y=drag.ny+dy/zoom;drag.n.pinned=true;position();
  }else{tx=drag.tx+dx;ty=drag.ty+dy;transform();}
};
canvas.onpointerup=canvas.onpointercancel=e=>{
  touches.delete(e.pointerId);
  if(!touches.size)canvas.classList.remove("moving");
  if(drag&&!drag.moved&&e.type==="pointerup"){
    if(drag.n)choose(drag.n);
    else if(selected)choose(null);
  }
  drag=null;
};
canvas.addEventListener("wheel",e=>{
  e.preventDefault();hideTip();zoomAt(Math.exp(-e.deltaY*.0016),...point(e));
},{passive:false});
$("in").onclick=()=>zoomAt(1.24);$("out").onclick=()=>zoomAt(1/1.24);
$("scale").onclick=$("fit").onclick=fit;
$("graphBtn").onclick=()=>{listing=false;refresh(true);};
$("listBtn").onclick=()=>{listing=true;refresh(false);};
$("unfocus").onclick=()=>{focus=null;refresh(true);};
function showFilters(show){$("filters").hidden=!show;$("filter").setAttribute("aria-expanded",show);}
$("filter").onclick=()=>showFilters($("filters").hidden);
$("help").onclick=()=>$("guide").showModal();
$("dismiss").onclick=()=>$("guide").close();
function openResult(n){
  query.value="";query.blur();$("suggest").hidden=true;
  listing=false;focus=null;choose(n,true);
  if(!compact.matches){
    zoom=Math.max(zoom,.9);
    tx=canvas.clientWidth/2-zoom*n.x;
    ty=canvas.clientHeight/2-zoom*n.y;
    transform();
  }
}
function search(){
  const text=query.value.trim().toLowerCase();
  const output=$("suggest");output.replaceChildren();cursor=0;output.hidden=!text;
  if(!text)return;
  const matches=n=>[n.label,n.id,idText(n),n.key,n.description,n.body,...(n.aliases||[]).map(a=>a.text),
    ...(n.sections||[]).map(s=>s.label+" "+s.body),...(n.revisions||[]).map(r=>r.value+" "+r.evidence)]
    .some(s=>s?.toLowerCase().includes(text));
  results=all.filter(matches).sort((a,b)=>Number(b.label.toLowerCase().includes(text))-Number(a.label.toLowerCase().includes(text))).slice(0,40);
  for(const n of results)output.append(row(n,flavor(n),()=>openResult(n)));
  if(!results.length)output.append(el("p",null,"No matching memories"));
  else output.firstChild.classList.add("chosen");
}
query.oninput=query.onfocus=search;
query.onkeydown=e=>{
  if(!results.length||$("suggest").hidden)return;
  if(e.key==="Enter")openResult(results[cursor]);
  if(e.key==="ArrowDown"||e.key==="ArrowUp"){
    e.preventDefault();const items=$("suggest").children;
    items[cursor].classList.remove("chosen");
    cursor=(cursor+(e.key==="ArrowDown"?1:-1)+results.length)%results.length;
    items[cursor].classList.add("chosen");items[cursor].scrollIntoView({block:"nearest"});
  }
};
document.addEventListener("pointerdown",e=>{
  if(!e.target.closest("#finder"))$("suggest").hidden=true;
  if(!e.target.closest("#filter,#filters"))showFilters(false);
});
document.onkeydown=e=>{
  if(e.ctrlKey||e.altKey||e.metaKey||$("guide").open)return;
  if(e.key==="Escape"){
    if(!$("filters").hidden)showFilters(false);
    else if(!$("suggest").hidden||document.activeElement===query){$("suggest").hidden=true;query.blur();}
    else if(selected)choose(null);
    else if(focus){focus=null;refresh(true);}
  }else if(document.activeElement!==query){
    if(e.key==="/"){e.preventDefault();query.focus();query.select();}
    if(e.key.toLowerCase()==="f")fit();
  }
};
selected=compact.matches?null:all[0];
refresh(true);
new ResizeObserver(fit).observe($("space"));
