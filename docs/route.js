'use strict';
// A direct segment must clear every edge by a full pad radius.
// Use A* on the inset desk when an inside corner obscures the dock.
function clearLeg(a,b,zone=park.zone){
 if(!fits(a,zone)||!fits(b,zone))return false;
 const [x,y]=a,u=b[0]-x,v=b[1]-y,len=u*u+v*v;
 for(let i=0;i<zone.length;i++){
  const [m,n]=zone[i],[p,q]=zone[(i+1)%zone.length];
  const h=m-x,k=n-y,l=p-m,s=q-n;
  const det=u*s-v*l;
  if(det){
   const t=(h*s-k*l)/det,r=(h*v-k*u)/det;
   if(t>=0&&t<=1&&r>=0&&r<=1)return false;
  }
  const t=clamp((h*u+k*v)/(len||1),0,1);
  if((h-t*u)**2+(k-t*v)**2<R*R)return false;
 }
 return true;
}
function route(a,b){
 if(clearLeg(a,b))return [b];
 if(!fits(a)||!fits(b))return [];
 const step=20,queue=[],best=new Map(),prev=new Map(),key=([x,y])=>x+y*W;
 const push=(p,cost,parent)=>{
  const k=key(p);
  if(cost>=(best.get(k)??Infinity))return;
  best.set(k,cost);prev.set(k,parent);
  queue.push({p,cost,total:cost+dist(p,b)});
 };
 const neighbors=(point,initial)=>{
  const x=Math.round(point[0]/step),y=Math.round(point[1]/step),n=initial?2:1,pts=[];
  for(let i=x-n;i<=x+n;i++)for(let j=y-n;j<=y+n;j++){
   const p=[i*step,j*step];
   if(p[0]>0&&p[0]<W&&p[1]>0&&p[1]<H&&dist(p,point)>0)pts.push(p);
  }
  return pts;
 };
 for(const p of neighbors(a,true))if(clearLeg(a,p))push(p,dist(a,p),null);
 while(queue.length){
  queue.sort((a,b)=>b.total-a.total);
  const {p,cost}=queue.pop();
  if(cost>best.get(key(p)))continue;
  if(dist(p,b)<step*3&&clearLeg(p,b)){
   const raw=[b];for(let q=p;q;q=prev.get(key(q)))raw.unshift(q);
   const result=[];
   for(let j=0;j<raw.length;){
    let i=raw.length-1;
    while(i>j&&!clearLeg(result.at(-1)||a,raw[i]))i--;
    result.push(raw[i]);j=i+1;
   }
   return result;
  }
  for(const q of neighbors(p,false)){
   const c=cost+dist(p,q);
   if(c<(best.get(key(q))??Infinity)&&clearLeg(p,q))push(q,c,p);
  }
 }
 return [];
}
function plan(){
 const d=park.dock;
 if(dist(here(),d.end)<.1&&(park.direct||Math.abs(wrap(d.a-pad.a))<1))return [];
 if(!park.direct&&!clearLeg(d.stage,d.end))return [];
 const legs=route(here(),park.direct?d.end:d.stage);
 if(legs.length&&!park.direct)legs.push(d.end);
 return legs;
}
