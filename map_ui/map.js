"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("data").textContent);
const icons = {
  clock:'M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0 M12 6v6l4 2',
  search:'M20 20l-5-5 M17 10.5a6.5 6.5 0 1 1-13 0a6.5 6.5 0 1 1 13 0',
  db:'M4 6a8 3 0 1 0 16 0a8 3 0 1 0-16 0v12a8 3 0 1 0 16 0V6 M4 12a8 3 0 1 0 16 0',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 4.4 2.6Q12 12 12 14 M12 17h.01',
  graph:'M12 3a3 3 0 1 0 .01 0 M5 15a3 3 0 1 0 .01 0 M19 15a3 3 0 1 0 .01 0 M10 9l-4 6M14 9l4 6M8 18h8',
  list:'M4 6h.5M4 12h.5M4 18h.5 M9 6h11M9 12h11M9 18h11',
  filter:'M3 7h4m4 0h10M3 17h10m4 0h4 M7 7a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M13 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
  x:'M6 6l12 12M6 18L18 6',minus:'M5 12h14',plus:'M5 12h14M12 5v14',
  fit:'M9 4H4v5M15 4h5v5M4 15v5h5M20 15v5h-5',
  focus:'M9 4H6Q4 4 4 6v3M15 4h3q2 0 2 2v3M4 15v3q0 2 2 2h3M20 15v3q0 2-2 2h-3M15 12a3 3 0 1 1-6 0a3 3 0 1 1 6 0',
  next:'M10 6l6 6-6 6',copy:'M8 8h12v13H8zM15 5V3H4v13h1',
};
const types = {
  active:["Current","Current memories","#b6c8bb"], pending:["Pending","Pending reports","#d8a66c"],
  scheduled:["Scheduled","Outside effective dates","#9198ad"]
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
// The snapshot is immutable. Rebuild the visible graph for the two cutoffs.
let nodes, all, kinds, enabled, edges;
let when=data.snapshot, known=data.snapshot, preview=null;
const earlier=(a,b)=>!a||a.replace(" ","T").replace(/(\d\d:\d\d:\d\d)$/,"$1.000000Z")<=b;
function project(){
  nodes=new Map();edges=[];
  const dated=when!==data.snapshot||known!==data.snapshot;
  for(const item of data.nodes){
    let n={...item,links:[],kind:item.status||"active"};
    const states=item.states||item.revisions?.map(r=>({...r,title:item.key.startsWith("@memory/")?item.subject:r.value,body:r.value}));
    if(states){
      n.states=states.filter(v=>earlier(v.recorded_at,known)).sort((a,b)=>
        (a.valid_from||"").localeCompare(b.valid_from||"")||a.revision_id-b.revision_id);
      const corrected=new Set(n.states.map(v=>v.corrects_id));
      for(const v of n.states)v.replaced=corrected.has(v.revision_id);
      const active=n.states.filter(v=>!v.replaced&&earlier(v.valid_from,when)).at(-1);
      const live=active&&(!active.valid_until||when<active.valid_until)?active:null;
      n.current=live?.revision_id;
      const state=preview?.id===n.id?n.states.find(v=>v.revision_id===preview.rev):live;
      if(!state&&(!n.states.length||dated))continue;
      if(!state)n.kind="scheduled";
      else {
        n.label=state.title;n.body=state.body;n.revision=state.revision_id;
        n.description=state.description??(item.revisions?item.description:null);
        n.sections=state.sections||[];
      }
    }else{
      if(dated&&(!item.created||!earlier(item.created,known)||!earlier(item.created,when)))continue;
      n.revision=n.memory_id;
    }
    if(dated)n.aliases=[];
    nodes.set(n.id,n);
  }
  for(const e of data.edges){
    const a=nodes.get(e.source),b=nodes.get(e.target);
    if(!a||!b||!earlier(e.recorded_at,known)||!earlier(e.valid_from||e.recorded_at,when)
       ||(e.valid_until&&when>=e.valid_until)||(e.sourceRevision&&e.sourceRevision!==a.revision))continue;
    if(e.targetRevision&&b.revision!==e.targetRevision&&!b.states?.some(v=>v.revision_id===e.targetRevision))continue;
    edges.push(e);
    a.links.push({to:b,edge:e,relation:relations[e.relation][0],pin:e.targetRevision});
    if(a!==b)b.links.push({to:a,edge:e,relation:relations[e.relation][1],pin:e.sourceRevision});
  }
  for(const n of nodes.values()){
    n.live=n.links;
    n.versions=n.states||[];
  }
  all=[...nodes.values()].sort((a,b)=>b.live.length-a.live.length || b.versions.length-a.versions.length);
  kinds=Object.keys(types).filter(k=>all.some(n=>n.kind===k));
  enabled=new Set(kinds);
}
project();
const canvas=$("canvas"),query=$("query");
const compact=matchMedia("(max-width:840px)");
const MAX=600;
let selected=null,focus=null,listing=false,shown=[],visible=[],cursor=0,results=[],listMax=80;
const tone=n=>types[n.kind][2];
const idText=n=>n.memory_id?"M-"+String(n.memory_id).padStart(3,"0"):n.id[0].toUpperCase()+"-"+n.id.slice(1).padStart(3,"0");
const flavor=n=>[types[n.kind][0],idText(n)].join(" · ");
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
  badge.style.setProperty("--tone",tone(n)); badge.append(el("span","dot"));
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
  const bar=el("div","detailHead","Memory"), close=btn("icon",null,()=>choose(null),"x");
  close.setAttribute("aria-label","Close");bar.append(close);
  const body=el("div","detailBody"),identity=el("div","identity"),tag=el("span","tag",types[n.kind][0]);
  tag.style.setProperty("--tone",tone(n));tag.prepend(el("span","dot"));
  const ref=btn("ref",idText(n),async()=>{
    try{await navigator.clipboard.writeText(idText(n));ref.textContent="Copied";}
    catch{ref.textContent="Select "+idText(n);ref.style.userSelect="text";}
    setTimeout(()=>ref.replaceChildren(document.createTextNode(idText(n)),icon("copy")),1500);
  });
  ref.title="Copy map ID";ref.append(icon("copy"));identity.append(tag,ref);
  if(preview?.id===n.id)tag.lastChild.textContent="Revision "+n.revision;
  body.append(identity,el("h2",null,n.label));
  if(n.description&&n.description!==n.body)body.append(el("p",null,n.description));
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
  if(n.states?.length){
    const states=[...n.states].reverse();
    body.append(section("Version history",states.length));
    for(const v of states){
      const state=v.replaced?"Corrected":v.revision_id===n.current?"Current":v.valid_from>when?"Scheduled":"Earlier";
      const b=row(n,state+" · R-"+v.revision_id,()=>inspect(n.id,v.revision_id));
      b.querySelector("b").textContent=v.body||v.title;
      const dates=el("small",null,"Effective "+(dateText(v.valid_from)||"unknown"));
      b.querySelector(".text").append(dates);
      b.title="Recorded "+(dateText(v.recorded_at)||"unknown")+(v.estimated?" (estimated)":"")+
        (v.corrects_id?" · corrects R-"+v.corrects_id:"")+(v.evidence?"\n"+v.evidence:"");
      b.classList.add("revision");
      if(n.revision===v.revision_id){b.disabled=true;b.classList.add("chosen");}
      body.append(b);
    }
  }
  if(n.candidates)body.append(section("Unconfirmed candidates"),el("p",null,n.candidates.map(c=>c.name+" · "+c.role).join("\n")||"No candidate yet."));
  const openLink=link=>{
    const pin=link.pin?" · R-"+link.pin:"";
    const b=row(link.to,link.relation+" · "+idText(link.to)+pin,()=>{
      if(link.pin&&link.to.states)return inspect(link.to.id,link.pin);
      enabled.add(link.to.kind);if(focus)focus=link.to;choose(link.to,true);
    });
    b.title=describeEdge(link.edge); body.append(b);
  };
  body.append(section("Connections",n.live.length));
  if(!n.live.length) body.append(el("p",null,"No saved connections."));
  for(const link of n.live)openLink(link);
  const actions=el("div","actions");
  actions.append(btn("",focus===n?"Exit focus":"Focus on memory",()=>{focus=focus===n?null:n;listing=false;refresh(true);},"focus"));
  panel.append(bar,body,actions);
}
function inspect(id,rev){
  preview=nodes.get(id)?.current===rev?null:{id,rev};
  const wasFocused=!!focus;
  project();selected=nodes.get(id);focus=wasFocused?selected:null;
  refresh(true);
}
function choose(n,reframe=false){
  if(preview&&n?.id!==preview.id){
    const focusId=focus?.id;
    preview=null;project();n=nodes.get(n?.id);focus=nodes.get(focusId);reframe=true;
  }
  if(n&&!enabled.has(n.kind))reframe=true;
  selected=n;
  if(n)enabled.add(n.kind);
  if(n&&focus&&!shown.includes(n))focus=n;
  if(n&&!shown.includes(n))reframe=true;
  if(reframe||listing){refresh(reframe);return;}
  details(n);
  paintSelection();
}
function filters(){
  $("legend").replaceChildren();$("filters").replaceChildren();
  for(const k of kinds){
    const toggle=()=>{
      if(enabled.has(k))enabled.delete(k);else enabled.add(k);
      if(focus?.kind===k)focus=null;
      if(selected?.kind===k)selected=null;
      refresh(true);
    };
    const dot=el("span","dot"); dot.style.setProperty("--tone",types[k][2]);
    const total=all.filter(n=>n.kind===k).length;
    const b=btn("",types[k][0],toggle);
    b.prepend(dot);b.append(el("span","num",total));b.setAttribute("aria-pressed",enabled.has(k));
    $("legend").append(b);
    const label=el("label"),input=el("input");input.type="checkbox";input.checked=enabled.has(k);input.onchange=toggle;
    label.append(input,document.createTextNode(types[k][1]),el("small",null,total));
    $("filters").append(label);
  }
  $("filters").append(btn("","Show all memories",()=>{kinds.forEach(k=>enabled.add(k));refresh(true);}));
  $("stats").textContent=focus?focus.label:(!listing&&visible.length>MAX?shown.length+" of ":"")+visible.length+(visible.length===1?" memory":" memories");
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
  $("empty").textContent=all.length?"No matches. Try another filter.":
    data.nodes.length?"No memories at these dates. Change the time view or reset to now.":"This database has no memories yet.";
  $("list").hidden=!listing;canvas.style.visibility=listing?"hidden":"visible";
  $("zoom").hidden=listing;
  $("graphBtn").setAttribute("aria-pressed",!listing);$("listBtn").setAttribute("aria-pressed",listing);
  $("unfocus").hidden=!focus;
  $("summary").textContent=data.name+" · "+all.length+" nodes · "+edges.length+" connections";
  $("limit").textContent=visible.length>MAX?"The graph shows up to "+MAX+" nodes. Search and List include the entire database.":"";
  filters();details(selected);
  if(listing)populateList();
  else draw(reframe);
}

// Only the visible neighborhood enters the layout. Reuse stable positions across filter changes.
// Place distinct components in their own part of the canvas. Use a soft
// collision pass to separate their leaves without inventing extra edges.
function overview(){
  for(const n of shown)n.drawnSmall=false;
  const set=new Set(shown), visited=new Set(), groups=[], single=[];
  for(const root of all){
    if(!set.has(root))continue;
    if(visited.has(root))continue;
    const group=[root]; visited.add(root);
    for(const n of group)for(const {to} of n.links){
      if(set.has(to)&&!visited.has(to)){visited.add(to);group.push(to);}
    }
    if(group.length>1)groups.push(group);else single.push(root);
  }
  groups.sort((a,b)=>b.length-a.length);
  const columns=Math.max(1,Math.ceil(Math.sqrt(groups.length*1.4)));
  const rows=Math.ceil(groups.length/columns);
  const gap=245;
  const large=groups.filter(group=>group.length>=14).length;
  const ring=large>=5&&large<=12&&groups.length-large<=5&&single.length<12;
  for(const [j,group] of groups.entries()){
    const row=Math.floor(j/columns),len=Math.min(columns,groups.length-row*columns);
    let cx=gap*((j%columns)-(len-1)/2+.13*Math.sin(4*j));
    let cy=gap*.90*(row-(rows-1)/2+.11*Math.cos(3.7*j));
    if(ring){
      const k=j-large, t=2*Math.PI*(j+.34)/large;
      cx=k<0?large*49*Math.cos(t):(k-(groups.length-large-1)/2)*165;
      cy=k<0?large*34*Math.sin(t):45*Math.sin(k*3.8);
    }
    for(const [i,n] of group.entries()){
      const t=2.4*i+j*2.15+.18*Math.sin(i*13);
      const r=i?(group.length<14?60:Math.min(112,27+81*Math.sqrt(i/group.length)))*(1+.15*Math.cos(i*6.8)):0;
      if(!n.pinned){n.x=cx+r*Math.cos(t); n.y=cy+r*.92*Math.sin(t);}
    }
  }
  for(const [i,n] of single.entries()){
    if(n.pinned)continue;
    const t=2.4*i+.47,r=24*Math.sqrt(i+1);
    n.x=ring?(i-(single.length-1)/2)*141:r*1.5*Math.cos(t);
    n.y=ring?(i%2?116:-116):r*Math.sin(t);
  }
  for(let step=0;step<12;step++){
    for(let i=0;i<shown.length;i++){
      const a=shown[i];
      for(let j=0;j<i;j++){
        const b=shown[j], x=a.x-b.x,y=a.y-b.y,min=12+Math.min(15,Math.sqrt(a.live.length+b.live.length)*2);
        if(Math.abs(x)>min||Math.abs(y)>min)continue;
        const d=Math.hypot(x,y)||1, push=Math.max(0,(min-d)*.5/d);
        if(!a.pinned){a.x+=push*x;a.y+=push*y;}
        if(!b.pinned){b.x-=push*x;b.y-=push*y;}
      }
    }
  }
}
function layout(){
  if(!data.positions&&shown.length>75){overview();return;}
  const fresh=shown.filter(n=>n.x==null);
  if(!fresh.length&&shown.every(n=>n.drawnSmall))return;
  for(const n of shown)n.drawnSmall=shown.length<=75;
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
function labels(){
  if(!zoom)return;
  const boxes=[];
  const ordered=[...shown].sort((a,b)=>Number(b===selected)-Number(a===selected)||b.live.length-a.live.length);
  for(const n of ordered){
    if(!n.g)continue;
    const text=n.g.lastChild,main=n.live.length>=3||n===selected;
    const size=n===selected?16:main?14:12.5;
    const x=n.x*zoom+tx,y=(n.y+n.r)*zoom+ty+size+5,w=text.textContent.length*size*.265+7;
    const area=[x-w,y-size-2,x+w,y+6];
    const hide=n!==selected&&(
      (shown.length>75&&zoom<1.55&&!main&&n.live.length===1&&n.kind==="active")||
      (n.live.length===1&&zoom<.55)||
      boxes.some(([a,b,c,d])=>area[0]<c&&area[2]>a&&area[1]<d&&area[3]>b)
    );
    text.style.visibility=hide?"hidden":"visible";
    text.setAttribute("font-size",size/zoom);
    text.setAttribute("y",n.r+(size+5)/zoom);
    if(!hide&&x>=0&&x<canvas.clientWidth&&y>=0&&y<canvas.clientHeight)boxes.push(area);
  }
}
function transform(){
  $("world").setAttribute("transform","translate("+tx+" "+ty+") scale("+zoom+")");
  $("scale").textContent=Math.round(zoom/base*100)+"%";
  labels();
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
    const bend=(i%2?1:-1)*.075;
    const qx=(a.x+b.x)/2+(a.y-b.y)*bend,qy=(a.y+b.y)/2+(b.x-a.x)*bend;
    const d="M"+a.x+" "+a.y+(a===b?"c58 -60 58 60 0 0":" Q"+qx+" "+qy+" "+b.x+" "+b.y);
    line.setAttribute("d",d);hit.setAttribute("d",d);
  }
}
function paintSelection(){
  for(const n of shown)n.g?.classList.toggle("active",n===selected);
  labels();
  for(const {a,b,line} of paths)line.classList.toggle("hot",a===selected||b===selected);
}
function draw(reframe){
  layout();hideTip();paths=[];
  $("edges").replaceChildren();$("nodes").replaceChildren();
  const set=new Set(shown);
  for(const [i,e] of edges.entries()){
    const a=nodes.get(e.source),b=nodes.get(e.target);
    if(!set.has(a)||!set.has(b))continue;
    const group=svg("g",{class:"connection"}),line=svg("path",{class:"path"}),hit=svg("path",{class:"hit"});
    if(e.relation==="supersedes")line.classList.add("past");
    hit.onpointermove=ev=>{if(!ev.buttons)tip(ev,describeEdge(e));};hit.onpointerleave=hideTip;
    group.append(line,hit);$("edges").append(group); paths.push({a,b,line,hit,i});
  }
  for(const n of shown){
    const main=n.live.length>=3, large=shown.length>75;
    const r=n.r=Math.min(large?14:19,(large?3.2:4.5)+Math.sqrt(n.live.length)*(large?1.8:3.7)
      +(n.live.length===0?3:0));
    const color=tone(n),g=svg("g",{class:"node"+(main?" major":""),tabindex:"0",role:"button",
      "aria-label":n.label+" · "+flavor(n),"data-id":n.id});
    n.g=g;
    const circle=(rad,attrs)=>svg("circle",{r:rad,...attrs});
    g.append(circle(Math.max(12,r+6),{fill:"transparent"}),
      circle(r+5,{fill:"none",stroke:color,"stroke-width":1.3,class:"ring"}),
      circle(r,{fill:color,class:"disc"}));
    const label=svg("text",{"text-anchor":"middle"});
    label.textContent=clip(n.label,shown.length<18?40:26);g.append(label);
    g.onpointerenter=ev=>{if(!ev.buttons&&ev.pointerType==="mouse"){
      for(const {a,b,line} of paths)if(a===n||b===n)line.classList.add("hot");
      if(n!==selected&&(n.label.length>26||label.style.visibility==="hidden"))tip(ev,n.label+"\n"+flavor(n));
    }};
    g.onpointerleave=()=>{paintSelection();hideTip();};
    g.onkeydown=ev=>{if(["Enter"," "].includes(ev.key)){ev.preventDefault();choose(n);}};
    if(main||n===selected)$("nodes").append(g);
    else $("nodes").prepend(g);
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
    drag.n.x=drag.nx+dx/zoom;drag.n.y=drag.ny+dy/zoom;drag.n.pinned=true;position();labels();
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
const cutoff=input=>input.value?input.value+"T00:00:00.000000Z":data.snapshot;
$("timeBtn").onclick=()=>{
  $("effective").value=when===data.snapshot?"":when.slice(0,10);
  $("knowledge").value=known===data.snapshot?"":known.slice(0,10);
  $("time").showModal();
};
$("cancelTime").onclick=()=>$("time").close();
$("applyTime").onclick=()=>{
  when=cutoff($("effective"));known=cutoff($("knowledge"));
  $("timeBtn").lastChild.textContent=$("effective").value||($("knowledge").value?"Known "+$("knowledge").value:"Now");
  $("timeBtn").title="Effective "+dateText(when)+" · Known "+dateText(known);
  $("time").close();preview=null;focus=null;
  project();selected=nodes.get(selected?.id);refresh(true);
};
$("resetTime").onclick=()=>{$("effective").value=$("knowledge").value="";$("applyTime").click();};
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
    ...(n.sections||[]).map(s=>s.label+" "+s.body),...(n.states||[]).map(r=>[r.title,r.body,r.evidence].join(" "))]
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
  if(e.ctrlKey||e.altKey||e.metaKey||$("guide").open||$("time").open)return;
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
const overviewRoot=all.find(n=>n.kind==="active"&&n.live.length>=3&&n.live.length<=10&&n.live.some(l=>l.to.versions.length));
selected=compact.matches?null:overviewRoot||all.find(n=>n.kind==="active")||all[0];
refresh(true);
new ResizeObserver(fit).observe($("space"));
