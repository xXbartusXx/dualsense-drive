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
let bridge,online=false,live=false,paused=false,quality=3,request=0,waiting=false,marked=false;
let dx=0,dy=0,left=0,right=0,held=null,keyset=new Set(),blocked=false,lastFrame=0;
const clamp=(v,lo,hi)=>Math.min(hi,Math.max(lo,v));
const btOption=new Option('Kierunkowy BT','60');
$('#pulse').prepend(btOption);
btOption.disabled=true;$('#pulse').value='40';
let canWave=false,steering=0,actualFreq=62;
let fast=false,previousHz=62;
const directional=()=>canWave&&$('#pulse').value==='60';
const boosting=()=>fast&&dy>0&&Math.abs(dx)<.1;
function updateFrequency(){
 const f=+$('#frequency').value;
 actualFreq=f;$('#hz').textContent=f+' Hz';
 $('#frequency').style.setProperty('--percent',((f-40)/.8)+'%');
}
$('#frequency').oninput=()=>{release();fast=false;updateSpeed();updateFrequency()};
$('#frequency').onchange=()=>$('#frequency').blur();
updateFrequency();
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
 const ready=online&&live&&!blocked&&!dialog.open;
 stick.classList.toggle('reverseReady',!active&&canWave);
 $('#motion').textContent=!active?(canWave?'▼ WSTECZ':'POSTÓJ'):!online?'BRAK PADA':!live?'BRAK OBRAZU':!+speed.value?'POSTÓJ':Math.abs(dx)<.15?'NAPRZÓD':dx<0?'W LEWO':'W PRAWO';
 const turn=dx*($('#swap').checked?-1:1);
 const bias=+$('#bias').value/100;
 const gain=ready ? +speed.value/100 : 0;
 if(dy<0){
  const power=canWave?-dy*gain:0;
  $('#motion').textContent=!online?'BRAK PADA':!live?'BRAK OBRAZU':!canWave?'TYLKO BT':power?'WSTECZ':'POSTÓJ';
  $('#hz').textContent=power?'27 Hz':$('#frequency').value+' Hz';
  outputs(power,power);
  if(!power)bridge?.neutral();
  return;
 }
 if(directional()){
  const power=Math.min(1,Math.hypot(dx,dy))*gain;
  const signedTurn=Math.atan2(turn,dy)*180/Math.PI;
  const frac=Math.abs(signedTurn)/90;
  const baseHz=fast&&active&&!boosting()?previousHz:+$('#frequency').value;
  actualFreq=Math.round(baseHz+($('#turnHz').checked?(60-baseHz)*frac*frac:0));
  $('#hz').textContent=actualFreq+' Hz';
  const offset=actualFreq===62?21:12;
  steering=Math.round(clamp(signedTurn+(1-frac)*(offset+bias*100),-90,90));
  outputs(power,power);
 }else outputs(clamp(dy+turn,0,1)*gain*(1+Math.min(0,bias)),clamp(dy-turn,0,1)*gain*(1-Math.max(0,bias)));
 if(!(left||right))bridge?.neutral();
}
function transmit(){
 if(!left&&!right)return;
 if(document.hidden||!document.hasFocus()||performance.now()-lastFrame>500){release();return}
 const mode=dy<0?6000:boosting()?5800000+400*actualFreq+180+steering:directional()?10000+200*actualFreq+90+steering:+$('#pulse').value;
 const straight=dy>.1&&Math.abs(dx)<.1;
 bridge?.motors(left,right,mode,Date.now(),!!($('#assist').checked&&marked&&straight),straight&&directional()&&!boosting(),$('#turnHz').checked);
}
setInterval(transmit,38);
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
 if(e.button!==0||held!==null||blocked||dialog.open)return;
 release();held=e.pointerId;stick.setPointerCapture(held);drag(e);transmit();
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
 if(e.code==='Escape'){stop();if(document.body.classList.contains('expanded'))expand();return}
 if(dialog.open||$('#cropDialog').open)return;
 if(edit&&(e.ctrlKey||e.metaKey)&&e.code==='KeyZ'&&!e.shiftKey){
  e.preventDefault();if(!e.repeat)undoPick();return;
 }
 if(edit==='zone'&&e.code==='Enter'&&e.target.tagName!=='BUTTON'){
  e.preventDefault();if(!e.repeat&&picks.length>=3)finishPick();return;
 }
 if(e.code==='Enter'&&+$('#pulse').value===99&&lastMode!==null&&e.target.tagName!=='SELECT'){
  e.preventDefault();choose();return;
 }
 if(e.target.tagName==='SELECT'&&e.code.startsWith('Arrow'))return;
 if(e.code==='Space'){e.preventDefault();blocked=true;stop();return}
 if(!(e.code in directions)||e.ctrlKey||e.altKey||e.metaKey)return;
 if(e.target.type==='range'&&e.code.startsWith('Arrow'))return;
 e.preventDefault();
 if(held!==null||blocked||e.repeat)return;
 keyset.add(e.code);keys();transmit();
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
function normalSpeed(){
 if(fast){fast=false;$('#frequency').value=previousHz;updateFrequency()}
 updateSpeed();
}
speed.oninput=normalSpeed;speed.onchange=()=>speed.blur();
$$('[data-speed]').forEach(b=>b.onclick=()=>{speed.value=b.dataset.speed;normalSpeed()});
$('#fast').onclick=()=>{
 release();
 if(fast){normalSpeed();return}
 if(!directional())return;
 previousHz=+$('#frequency').value;
 fast=true;speed.value=100;$('#frequency').value=61;updateFrequency();updateSpeed();
};
function settings(){
 stop();
 $('#signalStatus').textContent='';
 bridge?.signalOptions(raw=>{
  const [lights,sound,available]=JSON.parse(raw);
  $('#indicators').checked=lights;
  $('#reverseSound').checked=sound;
  $('#reverseSound').disabled=!available;
  if(!available)$('#signalStatus').textContent='Brak pliku dźwięku';
 });
 $('#connection').textContent=online?'DualSense jest połączony. Wibracje są dostępne.':'Włącz sparowany pad przyciskiem PS lub podłącz go przez USB. Panel ponowi próbę automatycznie.';
 dialog.showModal();
}
function saveSignals(demo=false){
 bridge?.setSignals($('#indicators').checked,$('#reverseSound').checked,demo,err=>{
  $('#signalStatus').textContent=err||(demo?'Test sygnałów · bez napędu':'Zapisano');
 });
}
$('#indicators').onchange=$('#reverseSound').onchange=()=>saveSignals();
$('#signalTest').onclick=()=>saveSignals(true);
dialog.addEventListener('close',()=>bridge?.halt());
$('#settings').onclick=$('#pad').onclick=settings;
$('#done').onclick=$('#close').onclick=()=>dialog.close();
let lastMode=null;
function rhythm(playing){
 $('.frequency').hidden=$('#fast').hidden=!directional();
 $('#reverseKey').hidden=!canWave;
 if(!directional()&&fast)normalSpeed();
 const trial=+$('#pulse').value===99;
 if(trial&&playing!=null)lastMode=playing;
 const pick=trial&&lastMode!==null;
 const name=$$('#pulse option').find(o=>+o.value===(pick?lastMode:+$('#pulse').value))?.textContent;
 $('#mode').textContent=pick?name+'  ·  Wybierz ↵':trial?'Przytrzymaj W, żeby porównać rytmy':name+'  ·  Zmień rytm';
 $('#mode').classList.toggle('pick',pick);
}
function choose(){
 if(lastMode!==null&&+$('#pulse').value===99){
  $('#pulse').value=String(lastMode);$('#pulse').onchange();
 }else{$('#pulse').focus();$('#pulse').showPicker?.()}
}
$('#mode').onclick=choose;
$('#pulse').onchange=()=>{release();lastMode=null;rhythm();$('#pulse').blur()};
$('#bias').oninput=()=>{
 const v=+$('#bias').value;
 $('#balance').textContent=(v<0?'W lewo ':v>0?'W prawo ':'')+Math.abs(v)+'%';
 $('#bias').style.setProperty('--percent',(50+v)+'%');
};
$('#reset').onclick=()=>{
 fast=false;
 $('#indicators').checked=$('#reverseSound').checked=false;saveSignals();
 $('#reverseDock').checked=false;sendPark('direct',true);
 $('#bias').value=0;$('#bias').oninput();$('#swap').checked=false;$('#assist').checked=true;$('#turnHz').checked=true;$('#frequency').value=62;updateFrequency();$('#pulse').value=canWave?60:40;$('#pulse').onchange();speed.value=100;updateSpeed();
};
$('#bias').oninput();
updateSpeed();rhythm();
function status(){
 bridge.state(raw=>{
  const [connected,power,label,playing,wave]=JSON.parse(raw);
  if(!!wave!==canWave){
   release();canWave=!!wave;btOption.disabled=!canWave;
   $('#pulse').value=canWave?60:40;
   mix(0,0);
  }
  rhythm(playing);
  if(online!==connected)release();
  online=connected;
  $('#pad').classList.toggle('connected',online);
  $('#padstate').textContent=online?'Połączony':label;
  const levels={full:'Pełna',high:'Wysoka',medium:'Średnia',low:'Niska',empty:'Rozładowana',wired:'Zasilanie USB'};
  $('#power').classList.toggle('show',!!(online&&levels[power]));
  $('#power span').textContent=levels[power]||'';
  $('#power').title='Bateria';
 });
}
function offline(text,error=false){
 if(live||held!==null||keyset.size)release();
 if(live){bridge?.previewLost();cancelEdit()}
 $('#parkstate').textContent='Czekam na obraz';
 live=false;screenEl.classList.remove('live');
 $('#live').textContent=paused?'WYŁĄCZONA':error?'BRAK SYGNAŁU':'ŁĄCZENIE';
 $('#message').textContent=text;
 $('#retry').style.display=error?'inline-flex':'none';
 $('#meta').textContent='';
}
function start(q){
 release();quality=q;request++;
 marked=false;
 resetParkingUI(q);
 $('#stream').removeAttribute('src');
 offline(paused?'Podgląd wyłączony':'Łączę z kamerą…');
 bridge?.camera(paused?-1:q);
}
function frame(){
 if(paused||waiting||document.hidden)return;
 if(live&&performance.now()-lastFrame>600)offline('Brak bieżącego obrazu.',true);
 const id=request;
 waiting=true;
 bridge.frame(raw=>{
  waiting=false;
  if(id!==request||!raw)return;
  const f=JSON.parse(raw);
  if(f.error){offline(f.error,true);return}
  lastFrame=performance.now();
  if(!live){release();live=true;screenEl.classList.add('live');$('#live').textContent='NA ŻYWO'}
  $('#stream').src='data:image/jpeg;base64,'+f.jpeg;
  $('#meta').textContent=f.w+' × '+f.h+(f.fps?'  ·  '+f.fps+' FPS':'');
  drawParking(f);
  marked=!!f.pose?.tracked;
  $('#imu').textContent=f.pose?.calibrated?'':f.pose?.accel_xyz?'Kalibracja · nie ruszaj pada':'';
  $('#notice').textContent=f.test?'Pomiar ruchu · Spacja zatrzymuje':'';
  if(directional())$('#hz').textContent=(f.driveHz||$('#frequency').value)+' Hz';
  if(f.trim&&marked)$('#notice').textContent=f.phase?'Korekta fazy · '+(f.trim>0?'+':'')+f.trim+'°':'Korekta · '+(f.trim>0?'lewy':'prawy')+' −'+Math.abs(f.trim)+'%';
 });
}
$('#source').onchange=e=>{quality=+e.target.value;e.target.blur();if(paused)pause(false);else start(quality)};
initParking();
$('#lines').onclick=()=>$('#grid').style.display=$('#lines').classList.toggle('on')?'block':'none';
function syncView(){release();bridge?.view?.($('#picture').classList.contains('rotated'),$('#picture').classList.contains('flip'))}
$('#mirror').onclick=()=>{$('#mirror').classList.toggle('on',$('#picture').classList.toggle('flip'));syncView()};
$('#rotate').onclick=()=>{
 const on=$('#picture').classList.toggle('rotated');
 $('#rotate').classList.toggle('on',on);
 $('#rotate').setAttribute('aria-pressed',String(on));
 syncView();
};
function pause(v){
 paused=v;
 icon($('#pause i'),v?'play':'pause');
 $('#pause').title=v?'Włącz kamerę':'Wyłącz kamerę';start(quality);
}
$('#pause').onclick=()=>pause(!paused);
$('#retry').onclick=()=>start(quality);
function expand(){
 release();const full=document.body.classList.toggle('expanded');
 icon($('#expand i'),full?'shrink':'expand');
 $('#expand').title=full?'Przywróć panel (Esc)':'Powiększ podgląd';
}
$('#expand').onclick=expand;
if(window.qt&&window.QWebChannel){
 new QWebChannel(qt.webChannelTransport,channel=>{
  bridge=channel.objects.bridge;
  status();syncView();start(quality);
  setInterval(status,90);
  setInterval(frame,26);
 });
}else{
 offline('Otwórz DualSense Drive.exe, aby podłączyć urządzenia.');
 $('#padstate').textContent='Offline';
}

