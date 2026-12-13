'use strict';
let frameW=480,frameH=360,edit='',picks=[],lastPark={},warning='',expires=0;
const confirmHint='Kliknij ponownie, jeśli granica pokrywa się z blatem';
const maxZonePoints=128;
let changes=[],closedDraft=false,moving=null,hoverPoint=-1;
function warn(msg){
 warning=msg;expires=performance.now()+3600;
}
function sendPark(action,payload=[],done=()=>{}){
 if(!bridge)return;
 bridge.parking(action,JSON.stringify(payload),err=>{
  if(err){warn(err);return}
  warning='';done();
 });
}
function resetParkingUI(q){
 cancelEdit();lastPark={};
 $('#parking').hidden=q<3;$('#crop').disabled=q<3;
 $('#map').innerHTML='';$('#parkstate').textContent='Czekam na obraz';
 $('#auto').classList.remove('armed');
 showRepeat(false);
}
function beginEdit(kind,points=[],closed=false){
 edit=kind;picks=points;warning='';changes=[];closedDraft=closed;moving=null;hoverPoint=-1;
}
function cancelEdit(){beginEdit('')}
function remember(){
 if(changes.length>=256)changes.shift();
 changes.push({points:picks.slice(),closed:closedDraft});
}
function undoPick(){
 if(moving){picks=moving.before;moving=null;return}
 const change=changes.pop();
 if(change){picks=change.points;closedDraft=change.closed}
 warning='';hoverPoint=-1;
}
function finishPick(){
 const saved={zone:'Granica zapisana',dock:'Dok i kierunek zapisane'};
 const message=saved[edit];
 sendPark(edit,picks,()=>{cancelEdit();warn(message)});
}
function closestEdge(x,y){
 let best=Infinity,index=0;
 picks.forEach(([a,b],i)=>{
  const [c,d]=picks[(i+1)%picks.length];
  const dx=(c-a)*frameW,dy=(d-b)*frameH;
  const u=(x-a)*frameW,v=(y-b)*frameH;
  const t=clamp((u*dx+v*dy)/(dx*dx+dy*dy||1),0,1);
  const dist=Math.hypot(u-t*dx,v-t*dy);
  if(dist<best){best=dist;index=i+1}
 });
 return index;
}
function parkClick(x,y){
 if(!edit)return;
 warning='';
 if(edit==='zone'&&picks.length>=maxZonePoints){warn('Limit 128 punktów · zamknij obrys');return}
 if(edit==='dock'&&picks.length>=2)return;
 remember();
 if(closedDraft)picks.splice(closestEdge(x,y),0,[x,y]);
 else picks.push([x,y]);
 if(edit==='dock'&&picks.length===2)finishPick();
}
function initMapPointer(){
 const picture=$('#picture');
 function position(e){
  const b=picture.getBoundingClientRect();
  let x=clamp((e.clientX-b.left)/b.width,0,1),y=clamp((e.clientY-b.top)/b.height,0,1);
  if(picture.classList.contains('flip'))x=1-x;
  if(picture.classList.contains('rotated')){x=1-x;y=1-y}
  return [x,y];
 }
 function hit([x,y]){
  let idx=-1,best=Infinity;
  const box=picture.getBoundingClientRect();
  if(edit==='zone')picks.forEach(([u,v],i)=>{
   const dist=Math.hypot((x-u)*box.width,(y-v)*box.height);
   if(dist<best&&dist<=Math.max(7,(i?4:6)*box.width/480)){best=dist;idx=i}
  });
  return idx;
 }
 picture.onpointerdown=e=>{
  if(!live||!edit||e.button!==0||moving)return;
  e.preventDefault();release();document.activeElement?.blur();
  picture.setPointerCapture(e.pointerId);
  moving={id:e.pointerId,x:e.clientX,y:e.clientY,index:hit(position(e)),before:picks.slice(),drag:false};
 };
 picture.onpointermove=e=>{
  if(!edit)return;
  const point=position(e);
  hoverPoint=hit(point);
  if(moving&&moving.id===e.pointerId&&moving.index>=0){
   if(Math.hypot(e.clientX-moving.x,e.clientY-moving.y)>3)moving.drag=true;
   if(moving.drag){picks[moving.index]=point;warning=''}
  }
  picture.style.cursor=moving?.drag?'grabbing':hoverPoint>=0?'grab':'crosshair';
 };
 picture.onpointerup=e=>{
  if(!moving||moving.id!==e.pointerId)return;
  const m=moving;moving=null;
  if(!live||!edit){picks=m.before;return}
  if(m.drag){
   picks=m.before;remember();picks[m.index]=position(e);
  }else if(m.index===0&&picks.length>=3)finishPick();
  else if(m.index<0)parkClick(...position(e));
 };
 picture.onpointercancel=picture.onlostpointercapture=e=>{
  if(moving?.id===e.pointerId){picks=moving.before;moving=null}
 };
 picture.onpointerleave=()=>{hoverPoint=-1};
}
function initParking(){
 initMapPointer();
 $('#reverseDock').onchange=()=>sendPark('direct',!$('#reverseDock').checked);
 $('#confirmMap').onclick=()=>{
  stop();
  if($('#confirmMap').dataset.ready==='yes'){
   sendPark('confirm',[],()=>warn('Kadr zapisany'));
   $('#confirmMap').dataset.ready='';
  }else{
   $('#confirmMap').dataset.ready='yes';warn(confirmHint);
   setTimeout(()=>$('#confirmMap').dataset.ready='',4000);
  }
 };
 for(const id of ['zone','dock']){
  $('#'+id).onclick=()=>{
   if(!live)return;
   stop();
   sendPark('edit',[],()=>{
    const saved=id==='zone'&&lastPark.zone?.length;
    beginEdit(id,saved?lastPark.zone.map(([x,y])=>[x/frameW,y/frameH]):[],!!saved);
   });
  };
 }
 $('#undo').onclick=undoPick;
 $('#restartZone').onclick=()=>{remember();picks=[];closedDraft=false;warning='';hoverPoint=-1};
 $('#finish').onclick=finishPick;
 $('#cancel').onclick=()=>sendPark('cancel',[],cancelEdit);
 for(const id of ['home','auto','repeat'])$('#'+id).onclick=()=>{
  if(id==='repeat'&&lastPark.repeat){stop();return}
  if(!live||edit)return;
  release();
  if((id==='auto'&&lastPark.auto&&!lastPark.repeat)||(id==='home'&&lastPark.phase)){stop();return}
  sendPark(id,+speed.value/100);
 };
 const fields=$('#cropFields');
 fields.innerHTML=['Lewa','Góra','Prawa','Dół'].map(s=>'<label class="row">'+s+'<input type="number" min="0" max="100" step="0.5"></label>').join('');
 const cropFields=$$('#cropFields input');
 function fill(arr){cropFields.forEach((f,i)=>f.value=+(arr[i]*100).toFixed(2))}
 const desk=[.345,.43,.625,.875];
 $('#crop').onclick=()=>{stop();fill(lastPark.crop||desk);$('#cropDialog').showModal()};
 $('#cropDefault').onclick=()=>fill(desk);
 $('#cropClose').onclick=()=>$('#cropDialog').close();
 $('#cropApply').onclick=()=>{
  const vals=cropFields.map(f=>+f.value/100);
  if(cropFields.some(f=>!f.value||+f.value<0||+f.value>100)||vals[2]-vals[0]<.22||vals[3]-vals[1]<.3){
   $('#cropDialog p').textContent='Sprawdź zakres. Minimum to 22% szerokości i 30% wysokości.';return;
  }
  $('#cropDialog').close();
  sendPark('crop',vals,()=>{cancelEdit()});
 };
}
function drawParking(f){
 const {w,h,scene,parking:p}=f;
 if(frameW!==w||frameH!==h||!$('#map').hasAttribute('viewBox')){
  frameW=w;frameH=h;
  $('#picture').style.width='min(100cqw,'+(w*100/h)+'cqh)';
  $('#picture').style.aspectRatio=w+'/'+h;
  
  $('#map').setAttribute('viewBox','0 0 '+w+' '+h);
 }
 lastPark=p;
 if(!scene){$('#map').innerHTML='';return}
 if(p.draft&&!edit){
  stop();
  sendPark('edit',[],()=>{
   beginEdit('zone');
   for(const pt of p.draft){remember();picks.push(pt)}
   warn('Odzyskany szkic · sprawdź i zamknij obrys');
  });
 }
 const pad=p.held?null:scene.pad,d=p.dock,zone=p.zone,scale=w/480;
 const cyan='#3df4ed',yellow='#ffce35',red='#ff5d63',green='#62ff9c';
 let svg='';
 const pts=arr=>arr.map(x=>x.join(',')).join(' ');
 function line(arr,color,dash='',width=2){
  svg+='<polyline points="'+pts(arr)+'" fill="none" stroke="'+color+'" stroke-width="'+scale*width+'" stroke-dasharray="'+dash+'"/>';
 }
 function dot([x,y],r,color,fill='none'){
  svg+='<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+fill+'" stroke="'+color+'" stroke-width="'+1.7*scale+'"/>';
 }
 function arrow([x,y],angle,len,color){
  svg+='<g transform="translate('+x+' '+y+') rotate('+angle+') scale('+scale+')"><path d="M0 0H'+len/scale+'l-7 -4m7 4l-7 4" stroke="'+color+'" fill="none" stroke-width="2.4"/></g>';
 }
 if(zone.length&&edit!=='zone'){
  svg+='<path d="M0 0H'+w+'V'+h+'H0Z M'+pts(zone)+'Z" fill="#ec303b44" fill-rule="evenodd"/>';
  line([...zone,zone[0]],red,'',2.4);
 }
 if(d&&edit!=='zone'&&edit!=='dock'){
  if(pad){
   const pos=[pad.x,pad.y];
   if(p.route?.length){
    line([pos,...p.route],'#ffffffe6',5*scale+' '+4*scale,1.65);
    for(const pt of p.route.slice(0,-1))dot(pt,3.2*scale,'#16232b','#fff');
   }
   if(p.phase&&p.path.length>1)line(p.path,'#ffce35aa','',1.8);
   if(p.phase&&p.preview?.length)line([pos,...p.preview],cyan,'',2);
  }
  dot(d.end,4.6*scale,'#10231d',p.routeError?red:green);
 }
 if(pad){
  const pos=[pad.x,pad.y];
  if(pad.outline?.length){
   const shell=pts(pad.outline);
   const showLimit=zone.length&&edit!=='zone';
   svg+='<polygon points="'+shell+'" fill="none" stroke="'+cyan+'" stroke-linejoin="round" stroke-width="'+1.5*scale+'"/>';
   if(showLimit){
    svg+='<defs><clipPath id="outsideDesk"><path clip-rule="evenodd" d="M0 0H'+w+'V'+h+'H0Z M'+pts(zone)+'Z"/></clipPath></defs>';
    svg+='<polygon points="'+shell+'" clip-path="url(#outsideDesk)" fill="#ff473c66" stroke="'+red+'" stroke-width="'+2*scale+'"/>';
   }
  }
  arrow(pos,pad.a,26*scale,yellow);
  dot(pos,3.8*scale,'#272520',yellow);
 }
 const draft=picks.map(([x,y])=>[x*w,y*h]);
 if(draft.length){
  line(draft,edit==='zone'?red:cyan);
  if(edit==='zone'&&draft.length>=3){
   line([draft.at(-1),draft[0]],red,closedDraft||hoverPoint===0?'':4*scale+' '+3*scale);
  }
  draft.forEach((pt,i)=>dot(pt,scale*(i?3:5)*(i===hoverPoint?1.28:1),'white',edit==='zone'?(i?red:yellow):cyan));
 }
 $('#map').innerHTML=svg;
 const confirm=$('#confirmMap');
 confirm.hidden=!!edit||!zone.length||!scene.confirm;
 if(confirm.hidden)confirm.dataset.ready='';
 $('#zone').textContent=zone.length?'Zmień granicę':'Granica';
 $('#dock').textContent=d?'Zmień dok':'Dok';
 for(const id of ['zone','dock']){
  $('#'+id).classList.toggle('editing',id===edit);
  $('#'+id).disabled=!!edit;
 }
 const disabled=!!edit||!live||!d||!scene.stable;
 $('#home').disabled=$('#auto').disabled=disabled;
 $('#repeat').disabled=disabled&&!p.repeat;
 $('#home').textContent=p.phase?'■ Przerwij':'⌂ HOME';
 $('#auto').classList.toggle('armed',p.auto&&!p.repeat);
 $('#auto').textContent=p.auto&&!p.repeat?'Auto · ON':'Auto · 10 s';
 showRepeat(p.repeat);
 $('#cancel').hidden=!edit;
 $('#restartZone').hidden=edit!=='zone'||!picks.length;
 $('#undo').hidden=!edit;
 $('#undo').disabled=!changes.length;
 $('#finish').textContent=closedDraft?'Zapisz obrys':'Zamknij obrys';
 $('#finish').hidden=edit!=='zone'||picks.length<3;
 let msg=scene.error||(p.held&&p.note)||p.block||p.note||(!pad?'Szukam pada w kadrze…':!zone.length?'Wykryto pad · zaznacz bezpieczną granicę':!d?'Granica zapisana · wybierz Dok':!p.route?.length&&Math.hypot(pad.x-d.end[0],pad.y-d.end[1])>1?'Brak przejazdu do doku':p.direct?'Trasa do doku':'Plan · dojazd  →  obrót  →  cofanie');
 if(scene.stable&&warning===confirmHint)warning='';
 if(pad&&d&&p.route?.length&&!p.block&&!scene.error&&!edit){
  const pts=[[pad.x,pad.y],...p.route];
  const length=p.route.reduce((sum,[x,y],i)=>sum+Math.hypot(x-pts[i][0],y-pts[i][1]),0);
  msg+=(msg==='Trasa do doku'?' · ':' · trasa ')+length.toFixed(1)+' px';
 }
 if(edit==='zone')msg=picks.length+'/128 · '+(closedDraft?'Przeciągnij punkt lub dodaj nowy':picks.length<3?'Klikaj narożniki · Ctrl+Z':hoverPoint===0?'Kliknij, aby zamknąć':'Kliknij żółty punkt, by zamknąć');
 if(edit==='dock')msg=picks.length?'Wskaż, gdzie ma patrzeć przód':'Wskaż punkt docelowy';
 if(warning&&performance.now()<expires)msg=warning;
 $('#parkstate').textContent=msg;
 $('#parkstate').classList.toggle('danger',!!(p.block&&!p.held&&!edit||warning&&performance.now()<expires)&&!msg.includes('zapisan'));
 $('#picture').classList.toggle('mapping',!!edit);
 if(!edit)$('#picture').style.cursor='';
 $('#meta').textContent=(pad?'Pad '+Math.round(pad.score*100)+'%  ·  ':'')+(f.fps||'–')+' FPS';
}
function showRepeat(active){
 $('#repeat').classList.toggle('armed',!!active);
 $('#repeat').setAttribute('aria-pressed',String(!!active));
 $('#repeat').textContent=active?'■ Do skutku':'Do skutku';
}
