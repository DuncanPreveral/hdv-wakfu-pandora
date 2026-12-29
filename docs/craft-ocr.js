// Lecture de texte dans le navigateur (worker) : l'image ne quitte jamais l'appareil.
// Modèles PP-OCRv6 « tiny », voir ocr/LISEZMOI.txt.
const ORT='https://cdn.jsdelivr.net/npm/onnxruntime-web@1.31.1/dist/';
const SEUIL=.3,ELARGIR=1.6;
let pret=null;
async function charger(){
  const ort=await import(ORT+'ort.wasm.min.mjs');
  ort.env.wasm.wasmPaths=ORT;ort.env.wasm.numThreads=1;
  const[det,rec,txt]=await Promise.all([ort.InferenceSession.create('ocr/det.onnx'),ort.InferenceSession.create('ocr/rec.onnx'),
    fetch('ocr/caracteres.txt').then(r=>{if(!r.ok)throw Error('alphabet introuvable');return r.text()})]);
  return{ort,det,rec,alphabet:['',...txt.split('\n'),' ']};
}
function toile(w,h){const c=new OffscreenCanvas(w,h).getContext('2d',{willReadFrequently:true});c.imageSmoothingQuality='high';return c}
// Pixels → tenseur BGR, plan par plan.
function tenseur(ort,px,w,h){
  const n=w*h,t=new Float32Array(3*n);
  for(let i=0;i<n;i++)for(let c=0;c<3;c++)t[c*n+i]=(px[4*i+2-c]/255-.5)/.5;
  return new ort.Tensor('float32',t,[1,3,h,w]);
}
async function lancer(s,t){const r=await s.run({[s.inputNames[0]]:t});return r[s.outputNames[0]]}

// Zones de texte : composantes connexes de la carte de probabilité, élargies.
function boites(p,w,h){
  const vu=new Uint8Array(w*h),pile=[],res=[];
  for(let d=0;d<w*h;d++){
    if(vu[d]||p[d]<=SEUIL)continue;
    let x0=w,x1=0,y0=h,y1=0,somme=0,n=0;vu[d]=1;pile.push(d);
    while(pile.length){
      const i=pile.pop(),x=i%w,y=(i-x)/w;somme+=p[i];n++;
      if(x<x0)x0=x;if(x>x1)x1=x;if(y<y0)y0=y;if(y>y1)y1=y;
      for(let a=-1;a<2;a++)for(let b=-1;b<2;b++){const X=x+a,Y=y+b,j=Y*w+X;if(X>=0&&X<w&&Y>=0&&Y<h&&!vu[j]&&p[j]>SEUIL){vu[j]=1;pile.push(j)}}
    }
    const L=x1-x0+1,H=y1-y0+1;if(Math.min(L,H)<3||somme/n<.4)continue;
    const m=L*H*ELARGIR/(2*(L+H));
    res.push([Math.max(0,x0-m),Math.max(0,y0-m),Math.min(w,x1+1+m),Math.min(h,y1+1+m)]);
  }
  return res.sort((a,b)=>a[1]-b[1]||a[0]-b[0]);
}

// Couleur médiane des pixels les plus clairs, donc du texte.
function couleur(px){
  const l=[];for(let i=0;i<px.length;i+=4)l.push([Math.max(px[i],px[i+1],px[i+2]),px[i],px[i+1],px[i+2]]);
  l.sort((a,b)=>b[0]-a[0]);const k=l.slice(0,Math.ceil(l.length*.15)).filter(x=>x[0]>140);
  return k.length?[1,2,3].map(c=>k.map(x=>x[c]).sort((a,b)=>a-b)[k.length>>1]):null;
}

async function lire(fichier){
  const{ort,det,rec,alphabet}=await(pret??=charger().catch(e=>{pret=null;throw e}));
  const img=await createImageBitmap(fichier);
  // Petits textes agrandis, très grandes captures réduites.
  const e=Math.min(1.35,2600/Math.max(img.width,img.height)),W=Math.max(1,Math.round(img.width*e)),H=Math.max(1,Math.round(img.height*e));
  // Une image très petite est posée sur un fond noir : le modèle a besoin de contexte.
  const w=Math.max(320,Math.ceil(W/32)*32),h=Math.max(320,Math.ceil(H/32)*32),g=toile(w,h);
  g.fillRect(0,0,w,h);g.drawImage(img,0,0,W,H);img.close();
  const carte=await lancer(det,tenseur(ort,g.getImageData(0,0,w,h).data,w,h));
  const zones=boites(carte.data,w,h),lignes=[];
  for(const[k,[x0,y0,x1,y1]]of zones.entries()){
    const lw=x1-x0,lh=y1-y0,rw=Math.min(1600,Math.max(8,Math.ceil(48*lw/lh))),tw=Math.max(320,Math.ceil(rw/8)*8),c=toile(tw,48);
    c.fillStyle='#808080';c.fillRect(0,0,tw,48);c.drawImage(g.canvas,x0,y0,lw,lh,0,0,rw,48);
    const s=await lancer(rec,tenseur(ort,c.getImageData(0,0,tw,48).data,tw,48));
    const[,T,N]=s.dims;let texte='',avant=0,conf=0,n=0;
    for(let t=0;t<T;t++){
      let m=0;for(let i=1;i<N;i++)if(s.data[t*N+i]>s.data[t*N+m])m=i;
      if(m&&m!==avant){texte+=alphabet[m];conf+=s.data[t*N+m];n++}
      avant=m;
    }
    if(n&&conf/n>=.5)lignes.push({texte,x0,y0,x1,y1,couleur:couleur(c.getImageData(0,0,rw,48).data)});
    if(k%8===0)postMessage({avancement:k/zones.length});
  }
  return lignes;
}
let file=Promise.resolve();
onmessage=({data})=>{file=file.then(()=>lire(data.fichier)).then(lignes=>postMessage({id:data.id,lignes}),e=>postMessage({id:data.id,erreur:String(e?.message||e)}))};
