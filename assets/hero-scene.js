/* Case Cipher: The Cipher Knot — V5 "Ember". Original procedural geometry, WebGL2, no external dependencies.
   V5 adds: HDR emissive pass + multi-level bloom, breathing seam light, spin-driven energy,
   tap-to-ignite comet with shockwave, and hover heat trails. Physics/fallbacks unchanged from V4. */
(()=>{'use strict';
const host=document.querySelector('.livingHero'), stage=host.querySelector('.sculptureStage'), still=host.querySelector('.heroStill'), motion=matchMedia('(prefers-reduced-motion: reduce)');
const N=180,M=9,TAU=Math.PI*2, motionSpec={dragGain:.0055,spinFriction:5.4,detentStiffness:3.2,detentReleaseSpeed:1.5,leanGain:.26,leanEase:2.6,restTiltX:-.52,idleDriftX:.021,idleDriftY:.043};
if(motion.matches)return;
const canvas=document.createElement('canvas');canvas.setAttribute('aria-hidden','true');canvas.className='sculptureCanvas';stage.append(canvas);
// premultipliedAlpha (default) lets the bloom halo glow over the card's background.
const gl=canvas.getContext('webgl2',{alpha:true,antialias:false,powerPreference:'high-performance',premultipliedAlpha:true});if(!gl){canvas.remove();return;}
let running=true, visible=true,raf=0,frame=0,previous=0,elapsed=0,spin=0,velocity=0,leanX=0,leanY=0,pulse=.18,px=0,py=0,over=false,drag=null,dragged=false,paused=false;
let energy=0,comet=0,cometAmp=0,cometDir=1,wave={ring:0,r:0,amp:0},lastEnergyCss=-1;
const V=(x,y,z)=>[x,y,z],add=(a,b)=>a.map((v,i)=>v+b[i]),sub=(a,b)=>a.map((v,i)=>v-b[i]),mul=(a,s)=>a.map(v=>v*s),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0),cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],norm=a=>mul(a,1/Math.hypot(...a));
const curve=t=>[(1.75+.64*Math.cos(3*t))*Math.cos(2*t),(1.75+.64*Math.cos(3*t))*Math.sin(2*t),.64*Math.sin(3*t)];
// Thin, shingled machined scales. Graphite top, brass chamfers, recessed amber seam.
// The shared mesh is instanced 1,620 times; ring pitch overlaps by 7%.
const mesh=[];function tri(a,b,c,material){let n=norm(cross(sub(b,a),sub(c,a)));for(const p of [a,b,c])mesh.push(...p,...n,material)}function quad(a,b,c,d,m){tri(a,b,c,m);tri(a,c,d,m)}
// Cross sections from the recessed leading edge to the lapped trailing edge.
// x=along curve, y=radial, z=across tube. Curved crown closes circumferential seams.
const sections=[[-.54,-.26,.49],[-.49,.03,.49],[-.43,.06,.49],[-.37,.38,.49],[.39,.55,.49],[.49,.30,.49],[.54,-.22,.49]];
const strips=[2,2,1,0,1,2],across=[-1,-.87,0,.87,1];
function point(k,j){const [x,y,w]=sections[k],z=across[j];return [x,y-.22*z*z,w*z]}
for(let k=0;k<sections.length-1;k++)for(let j=0;j<across.length-1;j++){
 const m=strips[k]===0&&(j===0||j===3)?1:strips[k];
 quad(point(k,j),point(k,j+1),point(k+1,j+1),point(k+1,j),m);
}
// Recessed inner surface and sidewalls; thin edge catches light, never a glowing top plate.
const under=(k,j)=>{let p=point(k,j);p[1]=-.52-.22*across[j]*across[j];return p};
for(let k=0;k<sections.length-1;k++){
 quad(point(k,0),point(k+1,0),under(k+1,0),under(k,0),2);
 quad(point(k+1,4),point(k,4),under(k,4),under(k+1,4),2);
}
for(let j=0;j<across.length-1;j++){
 quad(point(0,j+1),point(0,j),under(0,j),under(0,j+1),2);
 const k=sections.length-1;quad(point(k,j),point(k,j+1),under(k,j+1),under(k,j),2);
 quad(under(0,j+1),under(0,j),under(k,j),under(k,j+1),2);
}
const instances=[],centres=[],ringCentres=[],lifts=new Float32Array(N*M),speeds=new Float32Array(N*M);for(let i=0;i<N;i++){const t=i*TAU/N,c=curve(t),tangent=norm(sub(curve(t+.001),curve(t-.001))),normal=norm(cross(tangent,[0,0,1])),binormal=norm(cross(tangent,normal)),length=Math.hypot(...sub(curve(t+TAU/N),c))*.99;ringCentres.push(c);for(let j=0;j<M;j++){let a=j*TAU/M,rad=add(mul(normal,Math.cos(a)),mul(binormal,Math.sin(a))),side=norm(cross(tangent,rad)),center=add(c,mul(rad,.247));centres.push({center,rad});instances.push(...center,...tangent,...rad,...side,length,.076,.185,i/N)}}
const heats=new Float32Array(N*M),liftHeat=new Float32Array(N*M*2);
const vs=`#version 300 es
precision highp float;
layout(location=0) in vec3 pos;layout(location=1) in vec3 normal;layout(location=2) in float mat;layout(location=3) in vec3 centre;layout(location=4) in vec3 tangent;layout(location=5) in vec3 radial;layout(location=6) in vec3 side;layout(location=7) in vec4 sizes;layout(location=8) in vec2 lh;
uniform float rx,ry,rz,aspect,zoom;out vec3 vN,vP;out float vM,vRing,vHeat;
vec3 rot(vec3 p){float c=cos(ry),s=sin(ry);p=vec3(c*p.x+s*p.z,p.y,-s*p.x+c*p.z);c=cos(rx);s=sin(rx);p=vec3(p.x,c*p.y-s*p.z,s*p.y+c*p.z);c=cos(rz);s=sin(rz);return vec3(c*p.x-s*p.y,s*p.x+c*p.y,p.z);}
void main(){vec3 p=centre+radial*lh.x+tangent*pos.x*sizes.x+radial*pos.y*sizes.y+side*pos.z*sizes.z;vP=rot(p);vN=normalize(rot(tangent*normal.x/sizes.x+radial*normal.y/sizes.y+side*normal.z/sizes.z));vM=mat;vRing=sizes.w;vHeat=lh.y;float d=8.8-vP.z;gl_Position=vec4(vP.x*zoom/aspect,vP.y*zoom,1.020202*d-.2020202,d);}`;
const fs=`#version 300 es
precision highp float;in vec3 vN,vP;in float vM,vRing,vHeat;
uniform float phase,energy,comet,cometAmp,cometDir,time,glowEnc;
layout(location=0) out vec4 color;layout(location=1) out vec4 glowOut;
vec3 aces(vec3 x){return clamp((x*(2.51*x+.03))/(x*(2.43*x+.59)+.14),0.,1.);}
float wrapd(float x){return abs(fract(x+.5)-.5);}
void main(){
 vec3 n=normalize(vN),v=normalize(vec3(0,0,8.8)-vP);vec3 r=reflect(-v,n);
 float ndv=max(dot(n,v),0.);float fresnel=pow(1.-ndv,5.);
 float sky=smoothstep(-.40,.75,r.y);
 vec3 env=mix(vec3(.024,.027,.025),vec3(.43,.49,.53),sky);
 vec3 boxDir=normalize(vec3(-.54,.65,.53));vec3 boxRight=normalize(cross(vec3(0.,1.,0.),boxDir));vec3 boxUp=cross(boxDir,boxRight);
 float facing=max(dot(r,boxDir),.001);
 float bx=abs(dot(r,boxRight))/facing,by=abs(dot(r,boxUp))/facing;
 float softbox=(1.-smoothstep(.36,.74,bx))*(1.-smoothstep(.11,.37,by))*smoothstep(.05,.35,facing);
 env+=vec3(1.36,1.23,1.04)*softbox;
 float rim=pow(max(dot(r,normalize(vec3(.7,-.12,.5))),0.),18.);
 env+=vec3(.11,.18,.15)*rim;
 bool brass=vM>.5&&vM<1.5;bool inner=vM>1.5;
 vec3 f0=brass?vec3(.65,.39,.13):(inner?vec3(.16,.079,.025):vec3(.19,.21,.22));
 vec3 f=f0+(vec3(1.)-f0)*fresnel;
 vec3 base=brass?vec3(.12,.066,.023):(inner?vec3(.027,.014,.006):vec3(.028,.035,.037));
 float diffuse=.25+.75*max(dot(n,normalize(vec3(-.6,.85,1.))),0.);
 vec3 col=base*diffuse+env*f*(inner?.32:1.);
 // ---- Emissive: the light lives in the seams and chamfers, the graphite only catches spill ----
 vec3 amber=vec3(1.,.40,.07),hot=vec3(1.,.74,.42);
 float matGain=inner?2.6:(brass?1.25:.09);
 float d=wrapd(vRing-phase);
 float core=exp(-d*d/(.0034*(1.+1.1*energy))),tail=exp(-d*d/(.03*(1.+.6*energy)));
 float breathe=.55+.45*sin(time*1.35-vRing*6.2831853*4.);
 float idle=(inner?.16:(brass?.05:0.))*breathe;
 vec3 e=amber*(matGain*(core*1.25+tail*(.16+.16*energy))+idle*(1.+energy));
 float behind=fract((comet-vRing)*cometDir),h=min(behind,1.-behind);
 float cometE=cometAmp*(exp(-h*h/.00028)*1.6+exp(-behind/.075)*step(behind,.5)*.6);
 e+=mix(amber,hot,.65)*cometE*(inner?1.7:(brass?1.05:.22));
 e+=mix(amber,hot,.4)*vHeat*(inner?1.5:(brass?.85:.14));
 float nearDepth=smoothstep(-1.18,1.08,vP.z);
 col=mix(vec3(dot(col,vec3(.2126,.7152,.0722))),col,mix(.60,1.,nearDepth))*mix(.49,1.0,nearDepth);
 e*=mix(.5,1.,nearDepth);
 color=vec4(pow(aces(col+e*.5),vec3(1./2.2)),1.);
 glowOut=vec4(e*glowEnc,1.);
}`;
// ---- Post-processing shaders (full-screen triangle, no attributes) ----
const fsq=`#version 300 es
out vec2 uv;void main(){vec2 p=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2));uv=p;gl_Position=vec4(p*2.-1.,0.,1.);}`;
const downFs=`#version 300 es
precision highp float;in vec2 uv;uniform sampler2D src;uniform vec2 texel;out vec4 o;
void main(){vec2 t=texel*.5;o=(texture(src,uv+vec2(-t.x,-t.y))+texture(src,uv+vec2(t.x,-t.y))+texture(src,uv+vec2(-t.x,t.y))+texture(src,uv+vec2(t.x,t.y)))*.25;}`;
const blurFs=`#version 300 es
precision highp float;in vec2 uv;uniform sampler2D src;uniform vec2 dir;out vec4 o;
void main(){o=texture(src,uv)*.2270270270+(texture(src,uv+dir*1.3846153846)+texture(src,uv-dir*1.3846153846))*.3162162162+(texture(src,uv+dir*3.2307692308)+texture(src,uv-dir*3.2307692308))*.0702702703;}`;
const compFs=`#version 300 es
precision highp float;in vec2 uv;uniform sampler2D scene,b1,b2,b3;uniform float gain;out vec4 o;
void main(){vec4 s=texture(scene,uv);
 vec3 b=(texture(b1,uv).rgb*.85+texture(b2,uv).rgb*1.15+texture(b3,uv).rgb*1.5)*gain;
 b=vec3(1.)-exp(-b);
 vec3 pre=s.rgb*s.a+b;float a=clamp(max(s.a,max(pre.r,max(pre.g,pre.b))),0.,1.);
 o=vec4(min(pre,vec3(a)),a);}`;
function shader(kind,src){let s=gl.createShader(kind);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s}
function link(vsrc,fsrc){const p=gl.createProgram();gl.attachShader(p,shader(gl.VERTEX_SHADER,vsrc));gl.attachShader(p,shader(gl.FRAGMENT_SHADER,fsrc));gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));return p}
let program;try{program=link(vs,fs)}catch(e){canvas.remove();return;}
gl.useProgram(program);const vao=gl.createVertexArray();gl.bindVertexArray(vao);function buffer(data,attrs,stride,usage,divisor){const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,data,usage);for(const [i,size,offset] of attrs){gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,size,gl.FLOAT,false,stride*4,offset*4);gl.vertexAttribDivisor(i,divisor)}return b}buffer(new Float32Array(mesh),[[0,3,0],[1,3,3],[2,1,6]],7,gl.STATIC_DRAW,0);buffer(new Float32Array(instances),[[3,3,0],[4,3,3],[5,3,6],[6,3,9],[7,4,12]],16,gl.STATIC_DRAW,1);const liftBuffer=buffer(liftHeat,[[8,2,0]],2,gl.DYNAMIC_DRAW,1);
const u={};for(let k of ['rx','ry','rz','aspect','zoom','phase','energy','comet','cometAmp','cometDir','time','glowEnc'])u[k]=gl.getUniformLocation(program,k);
// ---- Bloom setup. Any failure drops to direct rendering (no bloom) instead of breaking the hero. ----
let post=null;
try{
 const half=!!gl.getExtension('EXT_color_buffer_float');
 const fmt=half?gl.RGBA16F:gl.RGBA8, type=half?gl.HALF_FLOAT:gl.UNSIGNED_BYTE;
 const samples=Math.min(4,gl.getParameter(gl.MAX_SAMPLES)||0);
 const P={down:link(fsq,downFs),blur:link(fsq,blurFs),comp:link(fsq,compFs),empty:gl.createVertexArray(),fmt,type,samples,enc:half?1:.35,w:0,h:0};
 P.loc=(p,n)=>gl.getUniformLocation(p,n);
 P.tex=(w,h,f,t)=>{const x=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,x);gl.texImage2D(gl.TEXTURE_2D,0,f,w,h,0,gl.RGBA,t,null);for(const [k,vv] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]])gl.texParameteri(gl.TEXTURE_2D,k,vv);return x};
 P.fbo=tex=>{const f=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,tex,0);if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw Error('fbo');return f};
 post=P;
}catch(e){post=null}
function freePost(){if(!post||!post.objs)return;for(const o of post.objs){if(o instanceof WebGLTexture)gl.deleteTexture(o);else if(o instanceof WebGLRenderbuffer)gl.deleteRenderbuffer(o);else if(o instanceof WebGLFramebuffer)gl.deleteFramebuffer(o)}post.objs=null}
function buildPost(w,h){
 const P=post;freePost();const objs=[];
 const rb=f=>{const r=gl.createRenderbuffer();gl.bindRenderbuffer(gl.RENDERBUFFER,r);if(P.samples>0)gl.renderbufferStorageMultisample(gl.RENDERBUFFER,P.samples,f,w,h);else gl.renderbufferStorage(gl.RENDERBUFFER,f,w,h);objs.push(r);return r};
 P.ms=gl.createFramebuffer();objs.push(P.ms);gl.bindFramebuffer(gl.FRAMEBUFFER,P.ms);
 gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.RENDERBUFFER,rb(gl.RGBA8));
 gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT1,gl.RENDERBUFFER,rb(P.fmt));
 gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,rb(gl.DEPTH_COMPONENT24));
 gl.drawBuffers([gl.COLOR_ATTACHMENT0,gl.COLOR_ATTACHMENT1]);
 if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw Error('ms fbo');
 P.sceneTex=P.tex(w,h,gl.RGBA8,gl.UNSIGNED_BYTE);P.glowTex=P.tex(w,h,P.fmt,P.type);objs.push(P.sceneTex,P.glowTex);
 P.sceneF=P.fbo(P.sceneTex);P.glowF=P.fbo(P.glowTex);objs.push(P.sceneF,P.glowF);
 P.levels=[];let lw=w,lh=h;
 for(let l=0;l<3;l++){lw=Math.max(1,lw>>1);lh=Math.max(1,lh>>1);const a=P.tex(lw,lh,P.fmt,P.type),b=P.tex(lw,lh,P.fmt,P.type),fa=P.fbo(a),fb=P.fbo(b);objs.push(a,b,fa,fb);P.levels.push({w:lw,h:lh,a,b,fa,fb})}
 P.objs=objs;P.w=w;P.h=h;gl.bindFramebuffer(gl.FRAMEBUFFER,null);
}
function quadPass(prog,fbo,w,h,bind){gl.bindFramebuffer(gl.FRAMEBUFFER,fbo);gl.viewport(0,0,w,h);gl.useProgram(prog);gl.bindVertexArray(post.empty);bind();gl.drawArrays(gl.TRIANGLES,0,3)}
function runPost(w,h){
 const P=post;
 gl.bindFramebuffer(gl.READ_FRAMEBUFFER,P.ms);
 gl.readBuffer(gl.COLOR_ATTACHMENT0);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,P.sceneF);gl.blitFramebuffer(0,0,w,h,0,0,w,h,gl.COLOR_BUFFER_BIT,gl.NEAREST);
 gl.readBuffer(gl.COLOR_ATTACHMENT1);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,P.glowF);gl.blitFramebuffer(0,0,w,h,0,0,w,h,gl.COLOR_BUFFER_BIT,gl.NEAREST);
 gl.bindFramebuffer(gl.READ_FRAMEBUFFER,null);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,null);
 gl.disable(gl.DEPTH_TEST);gl.activeTexture(gl.TEXTURE0);
 let src=P.glowTex,sw=w,sh=h;
 for(const L of P.levels){
  quadPass(P.down,L.fa,L.w,L.h,()=>{gl.bindTexture(gl.TEXTURE_2D,src);gl.uniform1i(P.loc(P.down,'src'),0);gl.uniform2f(P.loc(P.down,'texel'),1/sw,1/sh)});
  quadPass(P.blur,L.fb,L.w,L.h,()=>{gl.bindTexture(gl.TEXTURE_2D,L.a);gl.uniform1i(P.loc(P.blur,'src'),0);gl.uniform2f(P.loc(P.blur,'dir'),1/L.w,0)});
  quadPass(P.blur,L.fa,L.w,L.h,()=>{gl.bindTexture(gl.TEXTURE_2D,L.b);gl.uniform2f(P.loc(P.blur,'dir'),0,1/L.h)});
  src=L.a;sw=L.w;sh=L.h;
 }
 quadPass(P.comp,null,w,h,()=>{const names=['scene','b1','b2','b3'],texs=[P.sceneTex,P.levels[0].a,P.levels[1].a,P.levels[2].a];names.forEach((nm,i)=>{gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,texs[i]);gl.uniform1i(P.loc(P.comp,nm),i)});gl.uniform1f(P.loc(P.comp,'gain'),(1.0+.5*energy)/P.enc)});
 gl.activeTexture(gl.TEXTURE0);gl.enable(gl.DEPTH_TEST);
}
gl.enable(gl.DEPTH_TEST);gl.clearColor(0,0,0,0);const ease=(a,b,k,dt)=>a+(b-a)*(1-Math.exp(-k*dt));let angles=[-.52,0,.18],zoom=2.72;
const ringDist=(a,b)=>Math.abs((((a-b)%1)+1.5)%1-.5);
function resize(){let r=stage.getBoundingClientRect(),dpr=Math.min(devicePixelRatio||1,1.75);let w=Math.max(1,Math.round(r.width*dpr)),h=Math.max(1,Math.round(r.height*dpr));if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}if(post&&(post.w!==w||post.h!==h)){try{buildPost(w,h)}catch(e){freePost();post=null}}gl.viewport(0,0,w,h)}
function rot(p){let [rx,ry,rz]=angles,[x,y,z]=p,c=Math.cos(ry),s=Math.sin(ry);[x,z]=[c*x+s*z,-s*x+c*z];c=Math.cos(rx);s=Math.sin(rx);[y,z]=[c*y-s*z,s*y+c*z];c=Math.cos(rz);s=Math.sin(rz);return[c*x-s*y,s*x+c*y,z]}
function nearestRing(){const aspect=canvas.width/canvas.height;let best=Infinity,nearest=0;for(let i=0;i<N;i++){const p=rot(ringCentres[i]),d=8.8-p[2],sx=p[0]*zoom/aspect/d,sy=p[1]*zoom/d;const dist=((sx-px)*aspect)**2+(sy-py)**2;if(dist<best){best=dist;nearest=i}}return nearest}
function ignite(){const ring=nearestRing()/N;comet=ring;cometAmp=1;cometDir=velocity<-.05?-1:1;wave={ring,r:0,amp:1};}
function render(dt,advance=true){resize();if(advance){elapsed+=dt;if(!drag||!dragged){spin+=velocity*dt;velocity*=Math.exp(-motionSpec.spinFriction*dt);if(Math.abs(velocity)<motionSpec.detentReleaseSpeed)spin=ease(spin,Math.round(spin/(TAU/3))*(TAU/3),motionSpec.detentStiffness,dt)}leanX=ease(leanX,over?-py*.26:0,2.6,dt);leanY=ease(leanY,over?px*.26:0,2.6,dt);angles=[-.52+leanX+Math.sin(elapsed*.68)*.021,spin+leanY+Math.sin(elapsed*.37)*.043,.18];
 // Energy: spinning charges the knot, hovering warms it, a comet flares it. Rises fast, settles slowly.
 const eT=Math.min(1.2,Math.min(1,Math.abs(velocity)/3.5)+(over?.22:0)+cometAmp*.55);energy=ease(energy,eT,eT>energy?6:1.4,dt);
 if(cometAmp>.002){comet=((comet+cometDir*.42*dt)%1+1)%1;cometAmp*=Math.exp(-.7*dt)}else cometAmp=0;
 if(wave.amp>.01){wave.r+=.33*dt;wave.amp*=Math.exp(-1.3*dt)}else wave.amp=0;}
const aspect=canvas.width/canvas.height;
let targetPhase=(.18+elapsed*.071)%1;
if(over)targetPhase=nearestRing()/N;
if(advance){const delta=((targetPhase-pulse+.5)%1+1)%1-.5;pulse=((pulse+delta*(1-Math.exp(-3.5*dt)))%1+1)%1;}
const step=Math.min(dt,.02);
for(let i=0;i<centres.length;i++){const ring=((i/M)|0)/N;let p=rot(centres[i].center),d=8.8-p[2],sx=p[0]*zoom/aspect/d,sy=p[1]*zoom/d;const hover=over&&!dragged?Math.exp(-((sx-px)**2+(sy-py)**2)/.012):0;let target=.10*hover;
 if(wave.amp>0){const dr=ringDist(ring,wave.ring)-wave.r;target+=.085*wave.amp*Math.exp(-dr*dr/.0009)}
 speeds[i]+=(180*(target-lifts[i])-18*speeds[i])*step;lifts[i]+=speeds[i]*step;
 if(advance){const cd=cometAmp>0?ringDist(ring,comet):1;const hT=Math.min(1.4,hover*.8+.75*cometAmp*Math.exp(-cd*cd/.00012));heats[i]=ease(heats[i],hT,hT>heats[i]?14:1.9,dt)}
 liftHeat[2*i]=lifts[i];liftHeat[2*i+1]=heats[i]}
gl.bindBuffer(gl.ARRAY_BUFFER,liftBuffer);gl.bufferSubData(gl.ARRAY_BUFFER,0,liftHeat);
const W=canvas.width,H=canvas.height;
if(post){gl.bindFramebuffer(gl.FRAMEBUFFER,post.ms);gl.viewport(0,0,W,H);gl.clearBufferfv(gl.COLOR,0,[0,0,0,0]);gl.clearBufferfv(gl.COLOR,1,[0,0,0,0]);gl.clear(gl.DEPTH_BUFFER_BIT)}else{gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT)}
gl.useProgram(program);gl.bindVertexArray(vao);for(const [k,v] of Object.entries({rx:angles[0],ry:angles[1],rz:angles[2],aspect,zoom,phase:pulse,energy,comet,cometAmp,cometDir,time:elapsed,glowEnc:post?post.enc:1}))gl.uniform1f(u[k],v);gl.drawArraysInstanced(gl.TRIANGLES,0,mesh.length/7,N*M);
if(post)runPost(W,H);
if(Math.abs(energy-lastEnergyCss)>.01){lastEnergyCss=energy;host.style.setProperty('--knot-energy',energy.toFixed(3))}
frame++;host.dataset.frames=String(frame);host.dataset.spin=spin.toFixed(4);host.dataset.phase=pulse.toFixed(4);host.dataset.bloom=post?'on':'off';host.dataset.energy=energy.toFixed(3);}
function tick(t){raf=0;if(!running||!visible||paused||document.hidden)return;let dt=previous?Math.min(.04,(t-previous)/1000):.016;previous=t;render(dt);if(frame===1){host.classList.add('sceneReady');host.dataset.mode='webgl';}raf=requestAnimationFrame(tick)}function start(){if(!raf&&running&&visible&&!paused&&!document.hidden){previous=0;raf=requestAnimationFrame(tick)}}function stop(){if(raf)cancelAnimationFrame(raf);raf=0;previous=0}function fallback(){running=false;stop();host.classList.remove('sceneReady');host.dataset.mode='still';canvas.remove();host.querySelector('.motionToggle').hidden=true;host.querySelector('.heroHint').textContent='The Cipher Knot · still view'}
canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();fallback()},{once:true});motion.addEventListener('change',e=>{if(e.matches)fallback()});document.addEventListener('visibilitychange',()=>document.hidden?stop():start());new IntersectionObserver(e=>{visible=e[0].isIntersecting;visible?start():stop()},{threshold:0.01}).observe(stage);new ResizeObserver(()=>{if(paused&&running)render(0,false)}).observe(stage);
function pointer(e){const r=stage.getBoundingClientRect();px=Math.max(-1,Math.min(1,2*(e.clientX-r.left)/r.width-1));py=Math.max(-1,Math.min(1,1-2*(e.clientY-r.top)/r.height));over=true}stage.addEventListener('pointermove',e=>{pointer(e);if(!drag||e.pointerId!==drag.id)return;let dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(!dragged){if(Math.abs(dy)>Math.abs(dx)&&Math.abs(dy)>8&&e.pointerType==='touch'){drag=null;return}if(Math.abs(dx)<7)return;dragged=true;stage.setPointerCapture(e.pointerId)}let now=performance.now(),dt=Math.max(.01,(now-drag.time)/1000),delta=e.clientX-drag.last;spin+=delta*motionSpec.dragGain;velocity=Math.max(-8,Math.min(8,delta*motionSpec.dragGain/dt));drag.last=e.clientX;drag.time=now;});stage.addEventListener('pointerdown',e=>{if(paused||!e.isPrimary||e.button!==0)return;pointer(e);drag={id:e.pointerId,x:e.clientX,y:e.clientY,last:e.clientX,time:performance.now(),down:performance.now()};dragged=false;velocity=0});
// A short, still press (mouse click or finger tap) ignites a comet from the nearest ring.
function up(e){if(drag&&drag.id===e.pointerId){if(!dragged&&performance.now()-drag.down<350&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<10)ignite();if(performance.now()-drag.time>130)velocity=0;drag=null;dragged=false}if(e.pointerType==='touch')over=false}stage.addEventListener('pointerup',up);stage.addEventListener('pointercancel',up);stage.addEventListener('pointerleave',()=>{over=false;if(!dragged)drag=null});
// Ambient halo behind the knot, driven by --knot-energy. Injected here so the still-only path is untouched.
const halo=document.createElement('style');halo.textContent='.livingHero.sceneReady .sculptureStage::after{content:"";position:absolute;inset:16%;border-radius:50%;background:radial-gradient(circle,#ff8f2e 0%,#ff8f2e00 68%);opacity:calc(.10 + var(--knot-energy,0) * .26);filter:blur(28px);pointer-events:none;z-index:-1;transition:opacity .25s}';document.head.append(halo);
const toggle=host.querySelector('.motionToggle');toggle.hidden=false;toggle.addEventListener('click',()=>{paused=!paused;toggle.textContent=paused?'Resume motion':'Pause motion';toggle.setAttribute('aria-pressed',String(paused));paused?stop():start()});host.querySelector('.heroHint').textContent='Move to lead the light · drag to turn · tap to ignite';
start();})();
