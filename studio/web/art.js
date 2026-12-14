// Original procedural landscapes. All drawing stays local, separate from audio.
export const colors=['#ff868b','#ffae6d','#f6d374','#72e3b4','#69cffa','#9e9aff','#d4a0ff']
const hues=[351,24,43,166,199,235,273]
export function lotus(i){
  const n=[4,6,10,12,16,8,14][i],shape=[0,1,2,3,4,5,6][i]
  let petals=''
  for(let j=0;j<n;j++){
    const w=n<8?10:n===8?8:6
    petals+=`<path transform="rotate(${360*j/n})" d="M0 -10 Q-${w} -16 0 -23 Q${w} -16 0 -10Z"/>`
    if(i===0||i===1||i===5)petals+=`<path transform="rotate(${360*(j+.5)/n})" opacity=".85" d="M0 -10 Q-5 -14 0 -19 Q5 -14 0 -10Z"/>`
  }
  const center=['<rect x="-7" y="-7" width="14" height="14"/><path d="M-5 -3H5L0 5Z"/>',
   '<path d="M-8 -3 Q0 6 8 -3 Q0 14 -8 -3Z"/>','<path d="M-9 -5H9L0 10Z"/><circle r="2"/>',
   '<path d="M-9 -5H9L0 10Z M-9 5H9L0 -10Z"/>','<path d="M-9 -5H9L0 10Z"/><circle r="4"/>',
   '<path d="M-10 0Q0 -11 10 0Q0 11 -10 0Z"/><circle r="3"/>','<circle r="7"/><circle r="3"/>'][shape]
  return `<svg viewBox="-25 -25 50 50" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round" aria-hidden="true">${petals}<circle r="11.7"/>${center}</svg>`
}
export function landscape(canvas,i){
  let seed=117+i*172
  const random=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296)
  const w=1800,h=560,water=387,xm=1278,ym=194,H=hues[i],pi=Math.PI
  canvas.width=w;canvas.height=h
  const c=canvas.getContext('2d')
  const col=(l,s=32,a=1,dh=0)=>`hsla(${H+dh},${s}%,${l}%,${a})`
  const grad=c.createLinearGradient(0,0,0,water)
  ;[[0,col(11,36,1,35)],[.45,col(33,35,1,8)],[.78,col(62,42)],[1,col(86,38)]].forEach(([p,k])=>grad.addColorStop(p,k))
  c.fillStyle=grad;c.fillRect(0,0,w,h)
  function halo(x,y,r,color){
    const g=c.createRadialGradient(x,y,1,x,y,r)
    g.addColorStop(0,color);g.addColorStop(1,col(76,44,0))
    c.fillStyle=g;c.fillRect(x-r,y-r,2*r,2*r)
  }
  halo(xm,ym,435,col(82,64,.85))
  for(let j=0;j<420;j++){
    const x=random()*w,y=random()*281
    c.fillStyle=col(93,61,random()*.78);c.beginPath();c.arc(x,y,random()*1.55,0,2*pi);c.fill()
  }
  for(let j=0;j<50;j++){
    const x=random()*w,y=133+random()*200
    c.save();c.translate(x,y);c.scale(1,.08);halo(0,0,random()*390,col(92,42,.08));c.restore()
  }
  // A softly lit disc with etched orbital lines.
  for(const r of [98,113,156,160,206,259]){
    c.strokeStyle=col(93,58,r<140?.38:.24);c.lineWidth=1.25
    c.beginPath();c.arc(xm,ym,r,0,2*pi);c.stroke()
    for(let j=0;j<5;j++){
      const t=random()*pi*2, x=xm+r*Math.cos(t),y=ym+r*Math.sin(t)
      c.fillStyle=col(98,65,.78);c.beginPath();c.arc(x,y,random()*2+1,0,pi*2);c.fill()
    }
  }
  halo(xm,ym,140,col(96,55,.53))
  c.fillStyle=col(93,63,.95);c.beginPath();c.arc(xm,ym,74,0,pi*2);c.fill()
  for(let j=0;j<160;j++){
    let t=random()*2*pi,r=random()*66
    halo(xm+r*Math.cos(t),ym+Math.sin(t)*r,random()*14,col(73,31,.1))
  }
  function hills(row,light,hue){
    const n=23,points=Array.from({length:n+1},(_,k)=>{
      const x=k*w/n,delta=Math.abs(x-xm)/530
      return 293+row*22 - Math.min(1.5,delta)*(164+47*Math.cos(row*3)) + (random()-.5)*(delta<.28?29:97)
    })
    let y=0,noise=0
    for(let x=0;x<w;x++){
      let t=x*n/w,k=Math.floor(t);noise=noise*.975+(random()-.5)*6
      y=points[k]+(points[k+1]-points[k])*(t-k)+noise*.67+3*Math.sin(x/16+row)+random()*3
      const fog=Math.abs(x-xm)/550
      const shade=col(light-8*Math.min(1,fog),30,1,hue)
      c.fillStyle=shade;c.fillRect(x,y,1,water-y+1)
      if(row>1 && random()>.49){
        const height=(random()**2+.2)*Math.max(0, row-1)*Math.min(2,fog+.1)*16
        pine(x,y+3,height,shade)
      }
    }
    const mist=c.createLinearGradient(0,water-165+row*24,0,water)
    mist.addColorStop(0,col(75,35,0));mist.addColorStop(1,col(78,38,.53))
    c.fillStyle=mist;c.fillRect(0,0,w,water)
  }
  function pine(x,y,size,shade){
    c.fillStyle=shade;c.fillRect(x,y-size,1.3,size+2)
    for(let m=1;m<size;m+=1.25){
      const d=(.035+random()*.16)*m
      c.fillRect(x-d,y-size+m,2*d,1.8)
    }
  }
  for(let j=0;j<5;j++)hills(j,51-j*8,5+j*5)
  halo(xm,water-12,260,col(87,42,.36))
  for(let j=0;j<6;j++){
    const x=1030+random()*120,y=166+random()*52,d=3+random()*7
    c.strokeStyle=col(17,24,.83);c.lineWidth=1.6
    c.beginPath();c.moveTo(x-d,y-d/3);c.quadraticCurveTo(x-1,y-d/3,x,y+2);c.quadraticCurveTo(x+1,y-d/3,x+d,y-d/2);c.stroke()
  }
  for(let y=water;y<h;y++){
    let t=(y-water)/(h-water)
    c.drawImage(canvas,0,Math.floor(water-1-t*212),w,1,(random()-.5)*(6+45*t),y,w,1)
    c.fillStyle=col(10,38,.05+t*.54,31);c.fillRect(0,y,w,1)
    c.fillStyle=col(94,60,random()*.55)
    c.fillRect(xm+Math.sin(t*150)*32+(random()-.5)*125,y,random()*70,1)
    for(let j=0;j<23;j++){
      c.fillStyle=col(85,35,random()*.15);c.fillRect(random()*w,y,random()*80,1)
    }
  }
  for(const side of [0,1]){
    for(let k=0;k<580;k++){
      const x=side?w-k:560+k,t=side?1-k/400:1-k/565
      if(t<=0)break
      const y=water+(side?38:90)*t+3*Math.sin(k/30)+random()*3
      c.fillStyle=col(7,35,1,28);c.fillRect(x,y-21*t,2,21*t)
      pine(x,y,Math.pow(t,1.8)*(random()**2*229+65),col(6+random()*4,34,1,27))
    }
  }
  const pixels=c.getImageData(0,0,w,h),data=pixels.data
  for(let j=0;j<data.length;j+=4){
    const grit=(random()-.5)*13
    for(let k=0;k<3;k++)data[j+k]+=grit
  }
  c.putImageData(pixels,0,0)
}
