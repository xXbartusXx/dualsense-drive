'use strict';
const cinema=$('#cinema'),player=$('#player'),beep=$('#beep');
player.muted=true;
function playFilm(button){
 const file='media/'+button.dataset.video;
 for(const b of $$('[data-video]'))b.setAttribute('aria-pressed',String(b===button));
 player.poster=file+'.jpg';
 player.src=$('#saveFilm').href=file+'.mp4';
 player.play().catch(()=>{});
}
function showFilms(){
 stop();cinema.showModal();
 playFilm($$('[data-video]').find(b=>'#'+b.dataset.video===location.hash)||$('[data-video]'));
}
$('#films').onclick=showFilms;
for(const b of $$('[data-video]'))b.onclick=()=>playFilm(b);
$('#exitFilms').onclick=()=>cinema.close();
cinema.onclose=()=>{
 player.pause();
 if(filmLink())history.replaceState(null,'',location.pathname+location.search);
};
$('#muteFilm').onclick=()=>{player.muted=!player.muted;if(player.paused)player.play().catch(()=>{})};
player.onvolumechange=()=>$('#muteFilm').textContent=player.muted?'Włącz dźwięk':'Wycisz';
const filmLink=()=>location.hash==='#filmy'||$$('[data-video]').some(b=>'#'+b.dataset.video===location.hash);
if(filmLink())window.addEventListener('load',showFilms,{once:true});
window.addEventListener('hashchange',()=>{if(filmLink())showFilms()});

const pressed=id=>$(id).getAttribute('aria-pressed')==='true';
let previewUntil=0,playing=false;
function sound(on){
 if(playing===on)return;
 playing=on;
 if(!on){beep.pause();beep.currentTime=0;return}
 beep.play().catch(err=>{
  if(err.name!=='AbortError'){warn('Kliknij Dźwięk, aby zezwolić na odtwarzanie');playing=false}
 });
}
for(const id of ['#audioToggle','#ledToggle'])$(id).onclick=()=>{
 $(id).setAttribute('aria-pressed',String(!pressed(id)));
 if(id==='#audioToggle'){
  previewUntil=pressed(id)?performance.now()+800:0;
  sound(pressed(id));
 }
};
$('#testSignal').onclick=()=>{
 previewUntil=performance.now()+1800;
 $('#testLights').textContent=pressed('#ledToggle')?'● ● ● ● ●':'Diody wyłączone';
 sound(pressed('#audioToggle'));
};
const lights=$$('#leds s');
function signals(now){
 const test=now<previewUntil;
 const active=!document.hidden&&!cinema.open&&(test||live&&!dialog.open&&!edit&&+speed.value>0);
 sound(active&&pressed('#audioToggle')&&(test||reversing));
 const phase=Math.floor(now/105)%7;
 const turn=test?1:indicator;
 for(let i=0;i<5;i++){
  const on=active&&pressed('#ledToggle')&&turn!==0&&phase<5&&(turn>0?i:4-i)<=phase;
  lights[i].classList.toggle('lit',on);
 }
 if(!test)$('#testLights').textContent='';
 else if(pressed('#ledToggle'))$('#testLights').style.opacity=phase<5?1:.25;
}
let centerRequired=true,controllerActive=false;
function readController(){
 const enabled=$('#gamepad').checked;
 const padInput=enabled&&navigator.getGamepads&&Array.from(navigator.getGamepads()).find(p=>p?.axes.length>=2);
 const status=!enabled?'Po podłączeniu kontrolera naciśnij na nim przycisk.':padInput?'Połączono · użyj lewej gałki':'Czekam na kontroler. Naciśnij przycisk na padzie.';
 if($('#controllerState').textContent!==status)$('#controllerState').textContent=status;
 if(held!==null||keyset.size){controllerActive=false;centerRequired=true;return}
 const idle=!padInput||Math.hypot(...padInput.axes.slice(0,2))<.17;
 if(!live||edit||dialog.open||cinema.open||blocked||!document.hasFocus()||!padInput)centerRequired=true;
 else if(idle)centerRequired=false;
 if(centerRequired||idle){
  if(controllerActive)mix(0,0);
  controllerActive=false;return;
 }
 controllerActive=true;
 const [x,y]=padInput.axes;
 mix(x,Math.abs(y)<.13?0:-y);
}
const camera=$('#camera');
function endCamera(){
 camera.srcObject?.getTracks().forEach(t=>t.stop());
 camera.srcObject=null;camera.hidden=true;
 $('#camSwitch').textContent='Włącz kamerę jako tło';
}
$('#camSwitch').onclick=async()=>{
 if(camera.srcObject)return endCamera();
 $('#camSwitch').disabled=true;
 try{
  camera.srcObject=await navigator.mediaDevices.getUserMedia({video:true,audio:false});
  camera.hidden=false;$('#camSwitch').textContent='Wyłącz kamerę';
  camera.srcObject.getVideoTracks()[0].onended=endCamera;
  $('#camHint').textContent='Kamera służy wyłącznie jako tło. Obraz pozostaje na Twoim urządzeniu.';
 }catch{
  $('#camHint').textContent='Kamera niedostępna. Sprawdź uprawnienia przeglądarki. Symulacja działa też bez kamery.';
 }finally{$('#camSwitch').disabled=false}
};
window.addEventListener('pagehide',()=>{endCamera();sound(false);player.pause()});
document.addEventListener('visibilitychange',()=>{if(document.hidden){stop();previewUntil=0;sound(false)}});
function settingsUI(){
 for(const el of $$('#dialog input[type=range]'))el.style.setProperty('--percent',100*(el.value-el.min)/(el.max-el.min)+'%');
 $('#hz').textContent=$('#frequency').value+' Hz';
 $('#balance').textContent=$('#bias').value+'%';
 $('#cropZoom').textContent=$('#zoom').value+'%';
 camera.style.transform='scale('+$('#zoom').value/100+')';
}
for(const el of $$('#dialog input[type=range]'))el.oninput=settingsUI;
$('#showPlan').onchange=$('#showTrail').onchange=()=>render();
$('#defaults').onclick=()=>{
 for(const el of $$('#dialog input')){
  if(el.type==='checkbox')el.checked=el.defaultChecked;
  else el.value=el.defaultValue;
 }
 $('#pulse').selectedIndex=0;
 $('#audioToggle').setAttribute('aria-pressed','false');
 $('#ledToggle').setAttribute('aria-pressed','true');
 endCamera();settingsUI();$('#reverseDock').onchange();render();
};
settingsUI();
function rhythm(){
 const t=performance.now()/1000;
 let style=+$('#pulse').value;
 if(style===99)style=[60,41,20,6][Math.floor(t/2)%4];
 const hz=+$('#frequency').value;
 let gain=Math.min(1.25,Math.sqrt(hz/62)),drift=6;
 if([3,6,10,41,42].includes(style)){
  const rate=style>40?5:style;
  gain*=t*rate%1<(style===42?.78:.6)?1.2:.12;
 }else if(style>=20&&style<=23){
  drift+=Math.sin(t*2*Math.PI*(style===23?8:4))*32+(style===21?20:style===22?-20:0);
  gain*=.86;
 }else if(style===0||style===40)gain*=style===40?.9:.78;
 return {gain,drift:($('#assist').checked?0:drift)+Number($('#bias').value)*.8};
}
