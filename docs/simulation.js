'use strict';
// The simulated drive uses the coordinate system of the map editor.
const W=960,H=680,R=67,rad=Math.PI/180;
const dist=([a,b],[c,d])=>Math.hypot(a-c,b-d);
const toPixels=([x,y])=>[x*W,y*H];
const offset=([x,y],a,r)=>[x+r*Math.cos(a*rad),y+r*Math.sin(a*rad)];
const direction=([x,y],[u,v])=>Math.atan2(v-y,u-x)/rad;
const wrap=a=>((a+540)%360+360)%360-180;
let pad,park,mode,still,trailTime,previous=performance.now(),message;
const here=()=>[pad.x,pad.y];
function dockAt(end,a){return {end,a,stage:offset(end,a,110)}}
function resetDesk(){
 cancelEdit();warning='';mode='';message='';still=0;trailTime=0;
 pad={x:296,y:413,a:-54};
 park={zone:[[54,86],[906,86],[906,586],[54,586]],dock:dockAt([718,230],135),
  path:[],direct:!$('#reverseDock').checked,phase:'',repeat:false,auto:false};
 const layout=$('#layout').selectedIndex;
 if(layout!==1){
  park.zone=layout===0?[[54,86],[906,86],[906,586],[572,586],[572,328],[54,328]]:
   [[54,86],[906,86],[906,586],[630,586],[630,310],[330,310],[330,586],[54,586]];
  pad=layout===0?{x:212,y:202,a:0}:{x:185,y:450,a:-90};
  park.dock=dockAt([755,455],-90);
 }
 park.route=plan();live=true;release();pauseUI();render();
}
function fits([x,y],zone=park.zone){
 // Keep the entire circular clearance area inside the polygon, including concavities.
 let inside=false;
 for(let i=0;i<zone.length;i++){
  const [a,b]=zone[i],[c,d]=zone[(i+1)%zone.length];
  const u=c-a,v=d-b;
  const t=clamp(((x-a)*u+(y-b)*v)/(u*u+v*v||1),0,1);
  if(Math.hypot(x-a-t*u,y-b-t*v)<R)return false;
  if((b>y)!==(d>y)&&x<a+u*(y-b)/v)inside=!inside;
 }
 return inside;
}
function simple(zone){
 const side=([a,b],[c,d],[x,y])=>(c-a)*(y-b)-(d-b)*(x-a);
 const n=zone.length;
 for(let i=0;i<n;i++){
  const a=zone[i],b=zone[(i+1)%n];
  if(dist(a,b)<3)return false;
  for(let j=i+2;j<n;j++){
   if(!i&&j===n-1)continue;
   const c=zone[j],d=zone[(j+1)%n];
   if(side(a,b,c)*side(a,b,d)<=0&&side(c,d,a)*side(c,d,b)<=0&&
    [0,1].every(k=>Math.max(a[k],b[k])>=Math.min(c[k],d[k])&&Math.max(c[k],d[k])>=Math.min(a[k],b[k])))return false;
  }
 }
 return n>=3;
}
function halt(){
 mode='';park.phase='';park.repeat=park.auto=false;
 still=0;message='';warning='';park.path=[];park.route=null;centerRequired=true;
}
bridge={halt,parking(action,raw,done){
 const value=JSON.parse(raw);
 if(action==='direct')park.direct=value;
 if(action==='zone'){
  const zone=value.map(toPixels);
  if(!simple(zone))return done('Sprawdź punkty i przecięcia granicy');
  if(!fits(here(),zone)||!fits(park.dock.end,zone))return done('Zostaw więcej miejsca wokół pada i doku');
  park.zone=zone;
 }
 if(action==='dock'){
  const [end,front]=value.map(toPixels);
  if(!fits(end))return done('Wskaż dok dalej od granicy');
  if(dist(end,front)<5)return done('Wybierz dok i wskaż kierunek dalej od punktu');
  park.dock=dockAt(end,direction(end,front));
 }
 if(['home','auto','repeat'].includes(action)){
  halt();mode=action;park.auto=action!=='home';park.repeat=action==='repeat';
 }
 park.route=null;message='';done();
}};
let indicator=0,reversing=false;
function step(dt){
 indicator=0;reversing=false;
 if(!live||edit||dialog.open||cinema.open)return;
 const power=+speed.value/100;
 if(dx||dy){
  // Manual input interrupts a single return, but keeps recurring modes armed.
  if(mode==='home')halt();
  still=0;park.phase='';park.path=[];message='';park.route=null;
  const turn=dx*($('#swap').checked?-1:1);
  indicator=power?Math.sign(turn):0;reversing=power>0&&dy<0;
  if(!power){message='Zwiększ moc napędu';return}
  const {gain,drift}=rhythm();
  pad.a=wrap(pad.a+(turn*($('#turnHz').checked?175:155*gain)+drift*dy)*power*dt);
  const stride=power*gain*dt*(dy<0?115*dy:(fast&&Math.abs(dx)<.1?280:176)*dy+42*Math.abs(dx));
  const next=offset(here(),pad.a,stride);
  if(fits(next))[pad.x,pad.y]=next;
  else message='Granica · cofnij lub skręć';
  return;
 }
 if(!park.route)park.route=plan();
 if(!mode)return;
 const d=park.dock;
 if(!park.phase&&dist(here(),d.end)<.1&&(park.direct||Math.abs(wrap(d.a-pad.a))<1)){
  message='Zaparkowano';if(mode==='home')mode='';return;
 }
 if(!power){message='Zwiększ moc napędu';return}
 still+=dt;
 if(mode==='repeat'&&still<.65){message='Do skutku';return}
 if(mode==='auto'&&still<10){message='Powrót za '+Math.ceil(10-still)+' s';return}
 if(!park.route.length){message='Brak przejazdu · zmień granicę lub dok';if(mode==='home')mode='';return}
 if(!park.phase){
  park.phase='approach';park.path=[here()];
 }
 const back=!park.direct&&park.route.length===1,goal=park.route[0];
 if(back)park.phase='back';
 const remaining=dist(here(),goal);
 const delta=wrap((back?d.a:direction(here(),goal))-pad.a);
 message=back?'Cofanie do doku':'Powrót do doku';
 if(remaining>.01&&Math.abs(delta)>.1){
  indicator=Math.sign(delta);
  const limit=dt*power*210;
  pad.a=wrap(pad.a+clamp(delta,-limit,limit));
  return;
 }
 reversing=back;
 const stride=dt*power*(back?105:fast?280:186);
 const next=remaining<=stride?goal:offset(here(),direction(here(),goal),stride);
 if(!fits(next)){park.phase='';park.route=[];message='Droga zablokowana · podjedź ręcznie';return}
 [pad.x,pad.y]=next;
 trailTime+=dt;
 if(trailTime>.06){park.path.push(next);trailTime=0}
 if(dist(next,goal)<.01){
  park.route.shift();park.path.push(goal);
  if(!park.route.length){
   park.phase='';if(mode==='home')mode='';message='Zaparkowano';still=0;
  }
 }
}
function render(){
 const d=park.dock;
 park.note=!live?'Pauza':message||(dx||dy?'Jazda ręczna':park.route?.length?'Trasa do doku':dist(here(),d.end)<.1?'Zaparkowano':'Brak przejazdu');
 if(!park.route&&!mode&&!edit&&!dx&&!dy)park.note='Wyznaczanie trasy';
 drawParking({w:W,h:H,scene:{stable:true,pad},parking:park});
 const place=(el,[x,y],a)=>{
  el.style.left=x/W*100+'%';el.style.top=y/H*100+'%';
  el.style.transform='translate(-50%,-50%) rotate('+(a+90)+'deg)';
 };
 place($('#vehicle'),here(),pad.a);
 place($('#target'),d.end,d.a);
 $('#target').hidden=!!edit;
 $('#zone').disabled=$('#dock').disabled=!!edit||!live;
 $('#meta').textContent=Math.round(pad.a)+'°';
 if(!dx&&!dy){
  const value=live&&park.phase?speed.value/100:0;outputs(indicator<0?0:value,indicator>0?0:value);
  $('#motion').textContent=!live?'PAUZA':park.phase?'PARKOWANIE':'▼ WSTECZ';
 }
}
function pauseUI(){
 icon($('#pause i'),live?'pause':'play');
 $('#pause').title=live?'Wstrzymaj symulację':'Wznów symulację';
 $('#live').textContent=live?'SYMULACJA':'PAUZA';
 screenEl.classList.add('live');
}
$('#pause').onclick=()=>{release();live=!live;pauseUI();render()};
$('#restart').onclick=()=>{resetDesk();speed.value=100;normalSpeed()};
$('#layout').onchange=resetDesk;
$('#reverseKey').hidden=false;
window.addEventListener('blur',()=>{halt();render()});
resetDesk();updateSpeed();
let snapshot='';
function tick(now){
 const dt=Math.min(.05,(now-previous)/1000);previous=now;
 readController();step(dt);signals(now);
 const state=JSON.stringify([pad,park.phase,mode,park.direct,park.zone,park.dock,message,edit,picks,hoverPoint,
  changes.length,closedDraft,warning,expires>now,live,speed.value,!!(dx||dy),indicator,park.route?.length]);
 if(snapshot!==state){render();snapshot=state}
 requestAnimationFrame(tick);
}
requestAnimationFrame(tick);
