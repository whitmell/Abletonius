const canvas = document.querySelector("canvas");
const ctx = canvas.getContext("2d");
const {sin, cos, PI, min, max} = Math;
let active = false, energy = 0, last = 0, time = 0, level = 0, reduced = false;
export function signal(listening, volume, reduce) {
  active = listening;
  level = volume;
  reduced = reduce;
}
function draw(now) {
  requestAnimationFrame(draw);
  if (now-last < (reduced ? 100 : active ? 30 : 48)) return;
  const dt = min(.12,(now-last)/1000);
  last = now;
  energy += (level-energy)*.25;
  if (!reduced) time += dt * (active ? .92+energy : .24);
  const w=canvas.clientWidth,h=canvas.clientHeight,d=min(2,devicePixelRatio);
  if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){
    canvas.width=Math.round(w*d); canvas.height=Math.round(h*d);
  }
  ctx.setTransform(d,0,0,d,w*d/2,h*d/2);
  ctx.clearRect(-w/2,-h/2,w,h);
  const t=time, power=active ? .28+energy*.72 : 0;
  const r=min(h*.285,w*.332,226)*(1+.07*power);
  ctx.globalCompositeOperation="lighter";
  // A field of short meter ticks flanks the voice display.
  for(let x=r*1.14;x<min(590,w*.48);x+=6){
    const u=(x-r*1.14)/(min(590,w*.48)-r*1.14);
    for(const side of [-1,1]){
      const n=x*side, shape=(.56+.44*sin(n*.045+t*2))*(.65+.35*cos(n*.21+t));
      const y=1+(1-u)*shape*(15+power*r*.9);
      ctx.fillStyle=side<0?"#65cfff":"#c189ff";
      ctx.globalAlpha=(.38+power*.48)*(1-u)**1.5;
      ctx.fillRect(n,-y,2,y*2);
    }
  }
  ctx.scale(r,r);
  function glow(x,y,size,color,alpha){
    const g=ctx.createRadialGradient(x,y,0,x,y,size);
    g.addColorStop(0,color);g.addColorStop(1,color+"00");
    ctx.globalAlpha=alpha;ctx.fillStyle=g;ctx.fillRect(x-size,y-size,2*size,2*size);
  }
  glow(-.46,-.25,1.6,"#1265ff",.24+.12*power);
  glow(.46,.22,1.58,"#8e29ff",.26+.13*power);
  glow(.3,-.5,.88,"#ff4786",.17);
  if(active && !reduced){
    for(let i=0;i<2;i++){
      const p=(t*.5+i*.5)%1;
      ctx.strokeStyle="#aa94ff";ctx.lineWidth=.007;ctx.globalAlpha=(1-p)*.42;
      ctx.beginPath();ctx.arc(0,0,1.02+p*.52,0,2*PI);ctx.stroke();
    }
  }
  const ink=ctx.createLinearGradient(-1,.3,1,-.3);
  ["#20ecff","#2376ff","#653aff","#b556ff","#ff63ae"].forEach((c,i)=>ink.addColorStop(i/4,c));
  ctx.strokeStyle=ink;
  // Each filament is a closed curve on a tilted, rippling surface.
  for(let band=0;band<3;band++){
    const phase=t+band*2.1;
    const tilt=[-.55,.39,-.24][band]+.16*sin(phase);
    ctx.save();ctx.rotate(tilt);
    for(let j=0;j<=56;j++){
      const f=j/56;
      ctx.beginPath();
      for(let k=0;k<=168;k++){
        const a=k*PI/84, b=a+phase;
        const radius=.94+.052*sin(3*b+f*3)+.043*cos(2*a-phase+f*4)+power*.046*sin(6*a+t*4);
        const x=radius*cos(a);
        const y=radius*sin(a)*(1-f*(band===2?.48:.82)) +
          f*(.27*sin(2*a+phase)+.19*cos(3*a-phase+f)) + .05*sin(3*b);
        ctx.lineTo(x,y);
      }
      ctx.closePath();
      ctx.lineWidth=(j%14===0?1.1:.62)/r;
      ctx.globalAlpha=.19+.22*cos(f*PI)**6;
      ctx.stroke();
      if(j%4===0){
        ctx.lineWidth=.056;ctx.globalAlpha=.044;ctx.stroke();
      }
    }
    ctx.restore();
  }
  ctx.globalAlpha=1;
}
requestAnimationFrame(draw);
