'use strict';
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const icons={
rotate:'M4 10a8 8 0 1 1 1.4 7M4 4v6h6M9 12h6m-2-2 2 2-2 2',
pad:'M7 6h10q3 0 4 5l1 6c0 3-3 4-5 1l-2-2H9l-2 2c-2 3-5 2-5-1l1-6q1-5 4-5ZM6 11h4m-2-2v4m7-1h.1m2.4-2h.1',
battery:'M4 6h13q2 0 2 2v8q0 2-2 2H4q-2 0-2-2V8q0-2 2-2Zm18 5v2M6 10v4m4-4v4m4-4v4',
settings:'M10 3l.6-1h3L15 5l2 .8 2.4-.5 2 3-1.6 2.4v2.6l1.6 2.4-2 3-2.4-.5-2 .8-1.4 3h-3L9 19l-2-.8-2.4.5-2-3 1.6-2.4v-2.6L2.6 8.3l2-3 2.4.5L9 5ZM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
camera:'M4 6h10q2 0 2 2v8q0 2-2 2H4q-2 0-2-2V8q0-2 2-2ZM16 10l6-3v10l-6-3',
joystick:'M16 6a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 10v6m-4-3H6l-3 4v4h18v-4l-3-4h-2M3 17h18',
pause:'M8 5v14m8-14v14',play:'M6 4l13 8-13 8Z',grid:'M4 3h16q1 0 1 1v16q0 1-1 1H4q-1 0-1-1V4q0-1 1-1ZM9 3v18m6-18v18M3 9h18M3 15h18',
mirror:'M12 2v3m0 5v4m0 5v3M8 6 2 18h6ZM16 6l6 12h-6Z',
expand:'M3 9V3h6m6 0h6v6m0 6v6h-6M9 21H3v-6',shrink:'M9 3v6H3m18 0h-6V3M3 15h6v6m6 0v-6h6',
target:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 2v5m0 10v5M2 12h5m10 0h5M12 12h.1',
stop:'M7 2h10l5 5v10l-5 5H7l-5-5V7ZM9 9h6v6H9Z',info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v6m0-10v.1',
close:'M6 6l12 12M6 18 18 6'};
function icon(el,name){
 el.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="'+(name==='pause'?3:1.85)+'" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[name]+'"/></svg>';
}
$$('i').forEach(el=>icon(el,el.dataset.i));
const screenEl=$('#screen'),stick=$('#stick'),dialog=$('#dialog'),speed=$('#speed');
let bridge,live=true;
let dx=0,dy=0,left=0,right=0,held=null,keyset=new Set(),blocked=false,lastFrame=0;
const clamp=(v,lo,hi)=>Math.min(hi,Math.max(lo,v));
let fast=false;
function outputs(l,r){
 left=l;right=r;
 for(const [side,v] of [['L',l],['R',r]]){
   const percent=Math.round(v*100)+'%';
   $('#'+side).style.width=percent;
   $('#'+side+'val').textContent=percent;
 }
}
function mix(x,y){
 const len=Math.max(1,Math.hypot(x,y));
 dx=x/len;dy=y/len;
 if(dy<0)dx=0;
 if(Math.hypot(dx,dy)<.10)dx=dy=0;
 $('#knob').style.transform='translate('+dx*58+'%,'+(-dy*58)+'%)';
 const angle=dy<0?0:Math.atan2(dx,dy)*180/Math.PI;
 stick.classList.toggle('back',dy<0);
 $('#arc').style.setProperty('--start',Math.min(angle,0)+'deg');
 $('#arc').style.setProperty('--amount',Math.abs(angle)+'deg');
 const active=!!(dx||dy);
 const ready=live&&!edit&&!blocked&&!dialog.open;
 stick.classList.toggle('reverseReady',!active);
 const turn=dx*($('#swap').checked?-1:1);
 const gain=ready ? +speed.value/100 : 0;
 $('#motion').textContent=!active?'▼ WSTECZ':!gain?'POSTÓJ':dy<0?'WSTECZ':Math.abs(turn)<.15?'NAPRZÓD':turn<0?'W LEWO':'W PRAWO';
 const power=Math.hypot(dx,dy)*gain;
 outputs(power*(1+Math.min(0,turn)),power*(1-Math.max(0,turn)));
 if(active&&ready)warning='';
}
function release(){
 keyset.clear();held=null;
 $$('.keys kbd').forEach(k=>k.classList.remove('pressed'));
 mix(0,0);
}
window.releaseDrive=release;
window.headingStop=()=>{release();$('#motion').textContent='LIMIT 3°'};
window.reverseStop=reason=>{if(dy<0){release();$('#motion').textContent=reason}};
function stop(){
 release();bridge?.halt();$('#stop').classList.add('pressed');
 lastPark.repeat=false;showRepeat(false);
 setTimeout(()=>$('#stop').classList.remove('pressed'),230);
}
$('#stop').onpointerdown=stop;
$('#stop').onclick=stop;
function drag(e){
 if(e.pointerId!==held)return;
 const b=stick.getBoundingClientRect();
 const x=(e.clientX-b.left)/b.width-.5, y=.5-(e.clientY-b.top)/b.height;
 // A downward drag must pass through neutral without triggering a turn.
 if(y<-.085&&-y>=Math.abs(x)*.8)mix(0,Math.max(-1,y/.22));
 else if(y<0&&(Math.abs(x)<.20||y<-.12))mix(0,0);
 else mix(x/.30,Math.max(0,y/.30));
}
stick.onpointerdown=e=>{
 if(e.button!==0||held!==null||blocked||dialog.open||!live||edit)return;
 release();held=e.pointerId;stick.setPointerCapture(held);drag(e);
};
stick.onpointermove=drag;
stick.onlostpointercapture=stick.onpointerup=stick.onpointercancel=e=>{if(held===e.pointerId)release()};
const directions={KeyW:'W',ArrowUp:'W',KeyA:'A',ArrowLeft:'A',KeyD:'D',ArrowRight:'D',KeyS:'S',ArrowDown:'S'};
function keys(){
 const active=new Set([...keyset].map(c=>directions[c]));
 $$('.keys kbd').forEach(k=>k.classList.toggle('pressed',active.has(k.textContent)));
 if(active.has('S'))mix(0,active.size===1?-1:0);
 else mix(+active.has('D')-active.has('A'),+active.has('W'));
}
window.addEventListener('keydown',e=>{
 if($('#cinema').open||dialog.open)return;
 if(e.code==='Escape'){stop();if(document.body.classList.contains('expanded'))expand();return}
 if(edit&&(e.ctrlKey||e.metaKey)&&e.code==='KeyZ'&&!e.shiftKey){
  e.preventDefault();if(!e.repeat)undoPick();return;
 }
 if(edit==='zone'&&e.code==='Enter'&&e.target.tagName!=='BUTTON'){
  e.preventDefault();if(!e.repeat&&picks.length>=3)finishPick();return;
 }
 if(e.code==='Space'){e.preventDefault();blocked=true;stop();return}
 if(!(e.code in directions)||e.ctrlKey||e.altKey||e.metaKey)return;
 if((e.target.type==='range'||e.target.tagName==='SELECT')&&e.code.startsWith('Arrow'))return;
 e.preventDefault();
 if(held!==null||blocked||edit||!live||e.repeat)return;
 keyset.add(e.code);keys();
});
window.addEventListener('keyup',e=>{
 if(e.code==='Space')blocked=false;
 if(keyset.delete(e.code))keys();
});
window.addEventListener('blur',()=>{blocked=false;release()});
document.addEventListener('visibilitychange',release);
window.addEventListener('pagehide',release);
function updateSpeed(){
 speed.style.setProperty('--percent',speed.value+'%');
 $('#value').textContent=speed.value;
 $$('[data-speed]').forEach(b=>b.classList.toggle('selected',!fast&&b.dataset.speed===speed.value));
 $('#fast').classList.toggle('selected',fast);
 $('#fast').setAttribute('aria-pressed',String(fast));
 mix(dx,dy);
}

function normalSpeed(){fast=false;updateSpeed()}
speed.oninput=normalSpeed;speed.onchange=()=>speed.blur();
$$('[data-speed]').forEach(b=>b.onclick=()=>{speed.value=b.dataset.speed;normalSpeed()});
$('#fast').onclick=()=>{speed.value=100;fast=!fast;updateSpeed()};
$('#settings').onclick=()=>{stop();dialog.showModal()};
$('#done').onclick=$('#close').onclick=()=>dialog.close();
initParking();
$('#lines').onclick=()=>$('#grid').style.display=$('#lines').classList.toggle('on')?'block':'none';
function syncView(){stop()}
$('#mirror').onclick=()=>{$('#mirror').classList.toggle('on',$('#picture').classList.toggle('flip'));syncView()};
$('#rotate').onclick=()=>{
 const on=$('#picture').classList.toggle('rotated');
 $('#rotate').classList.toggle('on',on);
 $('#rotate').setAttribute('aria-pressed',String(on));
 syncView();
};
function expand(){
 release();const full=document.body.classList.toggle('expanded');
 icon($('#expand i'),full?'shrink':'expand');
 $('#expand').title=full?'Przywróć panel (Esc)':'Powiększ podgląd';
}
$('#expand').onclick=expand;
