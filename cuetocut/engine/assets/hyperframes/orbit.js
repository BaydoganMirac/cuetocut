// Trusted, seekable planetarium stage. All maps are checked before crossing the browser boundary.
// Each take has its own duration. The shared camera path meets at the same pose between takes.
const film=document.createElement('canvas');
film.width=1080;
film.height=1920;
const W=1080,H=1920,pi=Math.PI, tau=pi*2;
const c=film.getContext('2d',{alpha:false});
const rgba=(a,b,c,v)=>'rgba('+a+','+b+','+c+','+Math.min(1,Math.max(0,v))+')';
const sat=x=>Math.min(1,Math.max(0,x)),mix=(a,b,x)=>a+(b-a)*x;
const S=(a,b,t)=>{let x=sat((t-a)/(b-a));return x*x*(3-2*x)};
const E=(a,b,t)=>{let x=sat((t-a)/(b-a));return x*x*x*(10+x*(-15+x*6))};
let seed=1249011;const random=()=>{seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed/4294967296};
const sky=document.createElement('canvas');sky.width=1360;sky.height=2160;
const planets=document.createElement('canvas');planets.width=W;planets.height=H;
let language,gl,P;
function circle(ctx,x,y,r,color){ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,Math.max(.001,r),0,tau);ctx.fill()}
function bloom(ctx,x,y,r,rgb,a=1,ratio=1){
 ctx.save();ctx.translate(x,y);ctx.scale(1,ratio);let g=ctx.createRadialGradient(0,0,0,0,0,r);
 for(let [s,q] of [[0,1],[.09,.68],[.21,.37],[.52,.11],[1,0]])g.addColorStop(s,rgba(...rgb,q*a));
 ctx.fillStyle=g;ctx.fillRect(-r,-r,r*2,r*2);ctx.restore();
}
function stars(){
 const s=sky.getContext('2d');s.fillStyle='#020611';s.fillRect(0,0,1360,2160);
 s.globalCompositeOperation='lighter';bloom(s,430,905,1120,[13,46,77],.85);bloom(s,1180,550,900,[19,43,80],.52);
 for(let i=0;i<1700;i++){
  let x=random()*1600-100,y=1410-.68*x+140*Math.sin(x*.007)+(random()+random()+random()-1.5)*500;
  let r=8+random()*141,blue=random()<.82;
  bloom(s,x,y,r,blue?[42,90,141]:[118,68,70],.012+random()*.042,.22+.8*random());
 }
 for(let i=0;i<2850;i++){
  const x=random()*1360,y=random()*2160,p=random()**7,r=.31+1.34*p;
  let rgb=random()>.22?[182,221,255]:[255,227,193];
  if(p>.65)bloom(s,x,y,r*5,rgb,p*.23);
  circle(s,x,y,r,rgba(...rgb,.2+.64*p));
  if(p>.99){bloom(s,x,y,r*15,rgb,p*.29,.08);bloom(s,x,y,r*2,rgb,p*.2,4)}
 }
}
const fragment=`#version 300 es
precision highp float;
uniform vec3 earth, moon;
uniform float t,shadow,heat,macro;
uniform sampler2D atlas, rock;
out vec4 col;
const float PI=3.14159265;
vec2 uv(vec3 n,float az,float tilt){
 n.yz=mat2(cos(tilt),sin(tilt),-sin(tilt),cos(tilt))*n.yz;
 return vec2(.5+atan(n.x,n.z)/6.28318531+az,.5-asin(clamp(n.y,-1.,1.))/PI);
}
void main(){
 vec2 frag=vec2(gl_FragCoord.x,1920.-gl_FragCoord.y);
 vec2 a=(frag-earth.xy)/earth.z; a.y=-a.y;
 vec2 b=(frag-moon.xy)/moon.z; b.y=-b.y;
 float de=length(a),dm=length(b);
 col=vec4(0.);
 if(de<1.35){
  vec3 n=vec3(a,sqrt(max(0.,1.-dot(a,a))));
  float day=dot(normalize(vec3(-1.,.31,.13)),n);
  float env=clamp(.62-.62*a.x+.48*a.y,0.,1.);
  float rim=max(.0,1.-abs(1.-de));
  vec3 atmosphere=mix(vec3(.18,.39,.95),vec3(.13,.67,1.),env);
  float line=.012+macro*.012;
  if(de>1.){
    float g=(exp((1.-de)/(.075+macro*.060))*(.24+.39*macro)+exp((1.-de)/line)*.85+exp((1.-de)*230.)*.33)*(.15+.85*env);
    vec3 air=atmosphere+vec3(.56,.42,.28)*exp((1.-de)*104.);
    col=vec4(air,clamp(g,0.,1.));
  } else {
    vec2 p=uv(n,.067+t*.002,-.26);
    vec3 albedo=texture(atlas,p).rgb;
    float light=smoothstep(-.025,.67,day);
    vec3 surface=pow(albedo,vec3(.88))*(vec3(.05,.11,.21)+light*vec3(.95,1.04,1.26));
    surface+=vec3(.0,.075,.17)*light;
    surface+=vec3(.015,.034,.063)*(1.-light);
    float edge=pow(rim,8.)*.42+pow(rim,42.)*.65;
    surface=mix(surface,atmosphere,edge*env*.91);
    surface+=vec3(.91,.96,1.)*pow(rim,124.)*env*.96;
    col=vec4(surface,1.);
  }
 }
 if(dm<1.25){
   vec2 q=mat2(.97,-.243,.243,.97)*b;
   vec3 n=vec3(q,sqrt(max(0.,1.-dot(q,q))));
   vec2 p=uv(n,.005,-.033);
   vec3 tex=texture(rock,p).rgb;
   float l=dot(tex,vec3(.3,.6,.1));
   float base=textureLod(rock,p,2.).g;
   float details=(l-base)*1.4;
   float tone=clamp((l-.66)*2.23+.53+details*.84,.055,.95);
   float edge=pow(clamp(1.-n.z,0.,1.),.7);
   float f=clamp(.72-.39*b.y-.16*b.x,0.,1.);
   float k=-b.y+.27*b.x+.195*b.x*b.x;
   float bright=smoothstep(shadow-.19,shadow+.07,k);
   vec3 night=mix(vec3(.28,.049,.052),vec3(.98,.326,.125),f*f);
   night+=vec3(.07,.12,.10)*max(0.,f-.72);
   vec3 red=night*(.31+.84*tone)*(.53+.44*heat);
   red+=vec3(.21,.054,.018)*edge*f;
   vec3 silver=vec3(1.01,1.02,1.)*(.18+.82*tone);
   vec3 lit=mix(red,silver,bright);
   lit*=.78+.22*n.z;
   if(dm<1.)col=vec4(lit,1.);
   else {
     float gl=exp((1.-dm)*17.)*.13+exp((1.-dm)*72.)*.16;
     col=vec4(mix(vec3(.91,.21,.055),vec3(.84,.88,1.),bright),gl*(.23+.77*f));
   }
 }
}`;
globalThis.prepareOrbit=async ({lang,land,stone,range})=>{
 language=lang;
 globalThis.drawOrbit=p=>{
   draw(mix(range[0],range[1],p));
   if(gl.isContextLost()) throw new Error('WebGL context lost');
   return film.toDataURL('image/jpeg',.977).split(',')[1];
 };
 stars();
 gl=planets.getContext('webgl2',{alpha:true,antialias:false,preserveDrawingBuffer:true,premultipliedAlpha:false});
 P=gl.createProgram();
 for(let [type,source] of [[gl.VERTEX_SHADER,'#version 300 es\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0,1);}'],[gl.FRAGMENT_SHADER,fragment]]){
  let sh=gl.createShader(type);gl.shaderSource(sh,source);gl.compileShader(sh);if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));gl.attachShader(P,sh);
 }
 gl.linkProgram(P);if(!gl.getProgramParameter(P,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(P));
 gl.useProgram(P);
 for(const [i,name,d] of [[0,'atlas',land],[1,'rock',stone]]){
   const im=await createImageBitmap(new Blob([Uint8Array.from(atob(d),c=>c.charCodeAt(0))]));
   gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
   gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,im);gl.generateMipmap(gl.TEXTURE_2D);im.close();
   gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);gl.uniform1i(gl.getUniformLocation(P,name),i);
 }
}
function stroke(points,color,width,blur=0){
 c.beginPath();c.moveTo(...points[0]);for(const [x,y]of points.slice(1))c.lineTo(x,y);
 c.lineWidth=width;c.lineCap='round';c.lineJoin='round';c.strokeStyle=color;c.shadowBlur=blur;c.shadowColor=color;c.stroke();c.shadowBlur=0;
}
function label(x,y,str,sz,color,weight=600,tracking=0,align='center'){
 c.font=weight+' '+sz+'px "Segoe UI"';c.textBaseline='middle';c.textAlign=align;c.letterSpacing=tracking+'px';c.fillStyle=color;c.fillText(str,x,y);c.letterSpacing='0px';
}
function draw(t){
 const wide=E(.18,1.69,t),back=E(12.34,14.23,t);
 const hero=1-wide+back,macro=E(3.1,5.04,t)*(1-E(10.41,12.21,t));
 const focus=E(4.0,10.91,t);
 const mx=575,my=211-182*S(.52,3.44,t);
 const zh=3.95+.22*S(13.1,15,t),za=4.68+.69*focus,zw=.973+.013*Math.sin(t*1.55);
 const zoom=zw*(1-macro-hero)+za*macro+zh*hero;
 const ex=(1-macro-hero)*273+hero*(540-mx*zh)+macro*(540-za*mix(-82,47,focus));
 const ey=(1-macro-hero)*798+hero*(803-my*zh)+macro*(823+za*287);
 const X=x=>ex+x*zoom,Y=y=>ey+y*zoom;
 const moonX=X(mx),moonY=Y(my),moonR=98*zoom,R=255*zoom;
 const heat=.44+.51*S(1.86,3.2,t)-.6*S(3.7,4.45,t)+.65*S(12.47,13.68,t);
 c.drawImage(sky,-144+38*Math.sin(t*.29)-38*hero,-90-42*macro-12*t/5);
 c.save();c.globalCompositeOperation='lighter';bloom(c,0,ey-75*zoom,600,[40,78,121],.36);
 bloom(c,moonX,moonY,moonR*2.1,[220,60,10],.19*heat);c.restore();
 const diagram=(1-S(.01,.32,hero))*(1-S(0,.22,macro));
 if(diagram>0){
   c.save();c.globalAlpha=diagram;
   const shade=c.createLinearGradient(ex,ey,X(900),ey);shade.addColorStop(0,'#010411');shade.addColorStop(.85,'#010511cb');shade.addColorStop(1,'#0306165c');
   c.fillStyle=shade;c.beginPath();c.moveTo(ex,ey-R);c.lineTo(X(920),Y(-171));c.lineTo(X(920),Y(171));c.lineTo(ex,ey+R);c.closePath();c.fill();
   for(let side of [-1,1]){
     stroke([[ex,ey+side*R],[X(935),Y(side*170)]],'#6b92ae7a',1.6);
     c.save();c.setLineDash([6,13]);stroke([[X(517),Y(-351)],[X(642),Y(398)]],'#a1cde495',1.6);c.restore();
   }
   for(let j=-3;j<=3;j++){
     const yy=ey+j*72*zoom;
     const l=c.createLinearGradient(-10,0,ex+95,0);l.addColorStop(0,'#ffe9b9cc');l.addColorStop(1,'#ffd49100');
     stroke([[-25,yy],[ex+40,yy]],l,2);
     let x=((t*.97+j*.15+9)%1)*435-90;
     bloom(c,x,yy,59,[255,215,133],.72,.08);
   }
   c.restore();
 }
 for(let [name,x,y,r]of [['earth',ex,ey,R],['moon',moonX,moonY,moonR]])gl.uniform3f(gl.getUniformLocation(P,name),x,y,r);
 for(let [name,v]of Object.entries({t,macro,heat,shadow:-.03+1.48*S(.0,3.54,t)}))gl.uniform1f(gl.getUniformLocation(P,name),v);
 gl.drawArrays(gl.TRIANGLES,0,3);
 c.drawImage(planets,0,0);
 const light=S(3.39,4.2,t)*(1-S(13.24,13.75,t));
 if(light>0){
  c.save();c.globalAlpha=light;c.globalCompositeOperation='lighter';
  let front=mix(-265,23,S(3.85,7.26,t))+105*S(7.31,10.71,t)+375.55*S(10.74,13.16,t);
  let split=S(7.59,8.52,t);
  const beamY=x=>-287+Math.max(0,x+116)**2*.00065;
  const point=(x,dy=0)=>[X(x),Y(beamY(x)+dy)];
  const line=(a,b,offset)=>{let l=[];for(let j=0;j<=110;j++)l.push(point(mix(a,b,j/110),offset));return l};
  const y0=Y(-287);
  bloom(c,Math.max(-20,X(-170)),y0,520,[248,186,94],.48,.65);
  bloom(c,Math.max(-20,X(-170)),y0,1300,[255,218,148],.41,.045);
  let end=Math.min(front,503.55);
  const strip=line(-520,end,0);
  const focusX=X(-29);
  const glow=(a,b,d)=>{let g=c.createLinearGradient(focusX-228,0,focusX+125,0);g.addColorStop(0,a);g.addColorStop(1,b);return g};
  const ray=(a,b)=>glow(a,rgba(255,mix(230,60,split),mix(210,22,split),b));
  stroke(strip,ray('#fcb15d17',.12),72,48);
  stroke(strip,ray('#efa4533a',.26),27,22);
  stroke(strip,ray('#ffe7b790',.68),10,10);
  stroke(strip,ray('#ffefd9',1),4.8,0);
  for(let i=0;i<11;i++){
    let phase=(i+3)*.88+t*1.7;
    let x=front-((t*44+i*29)%340);
    const yy=2.15*Math.sin(phase);
    stroke(line(x-55,x,yy),ray('#ffd89c4a',.25),1.5);
    bloom(c,...point(x,yy),23,x>-30&&split>.3?[255,66,21]:[255,202,139],.47);
  }
  const tip=point(end);
  bloom(c,...tip,195,[255,mix(222,55,split),mix(150,18,split)],.57);
  bloom(c,...tip,41,[255,204,143],.83);circle(c,...tip,4.4,'#fff7e5');
  if(t>7.68){
    for(let k=0;k<45;k++){
      const n=k/45,rx=-40+105*((.28+k*.618)%1),birth=7.70+n*1.42,age=(t-birth)/1.61;
      if(age<0||age>1.61||rx>front)continue;
      let dir=.38+((k*.382+.15)%1)*2.54;
      let reach=(30+85*((.61+k*.357)%1)),side=k%4===0?1:-1;
      const start=point(rx);
      function loc(q){
        let dist=reach*(1-(1-sat(q))**1.64)*zoom;
        return [start[0]+Math.cos(dir)*dist,start[1]+side*Math.sin(dir)*dist*(side===1?.49:1)];
      }
      const h=loc(age),trail=loc(age-.19);
      let op=light*split*S(0,.08,age)*(1-S(.75,1.34,age))*(.36+.62*((k*.386)%1));
      c.globalAlpha=op;stroke([start,h],'#1466de46',2.2);stroke([trail,h],'#218affaf',3.1,14);
      bloom(c,...h,46,[22,106,255],.65);circle(c,...h,2+k%3,'#8be2ff');
      if(k%4===1 && age>.29){
       let angle=Math.atan2(h[1]-trail[1],h[0]-trail[0]);
       c.save();c.translate(...h);c.rotate(angle);stroke([[-16,-7],[0,0],[-16,7]],'#7ddaff',3);c.restore();
      }
    }
    c.globalAlpha=light;
  }
  if(t>10.04){
    c.globalAlpha=light*S(10.04,11.5,t)*.7;
    stroke(line(-520,Math.min(end,480.8),0).map(([x,y])=>[x,2*ey-y]),'#ff492181',4,13);
  }
  c.restore();
 }
 c.save();c.globalCompositeOperation='lighter';
 if(t>11.4)bloom(c,moonX-moonR*.73,moonY-moonR*.33,moonR*1.3,[231,65,11],.58*S(12.82,13.18,t)*(1-S(13.18,13.73,t)));
 c.restore();
 const vignette=c.createLinearGradient(0,0,0,H);
 for(const [n,color]of [[0,'#01030baf'],[.24,'#02081300'],[.57,'#01071300'],[.72,'#01040ab7'],[.83,'#01040ad4'],[1,'#010408fa']])vignette.addColorStop(n,color);
 c.fillStyle=vignette;c.fillRect(0,0,W,H);
 if(diagram>.03){
  c.save();c.globalAlpha=diagram*.92;
  label(268,ey+R+41,language==='tr'?'DÜNYA':'EARTH',25,'#bcdaef',600,5);
  label(moonX,moonY+moonR+46,language==='tr'?'AY':'MOON',25,'#ffcc9f',600,5);
  c.restore();
 }
}
