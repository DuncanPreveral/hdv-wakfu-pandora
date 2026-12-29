// Calcul des ressources et rapprochement des textes lus avec les noms officiels.
export const RARETES=['Commun','Inhabituel','Rare','Mythique','Légendaire','Relique','Souvenir','Épique'];
const MOTS={commun:0,commune:0,inhabituel:1,inhabituelle:1,rare:2,mythique:3,legendaire:4,relique:5,souvenir:6,epique:7};
const NIVEAU=/\b(?:niveau|niv|nv|lvl)\s*(\d{1,3})\b/;
const BRUIT=/\b(?:(?:niveau|niv|nv|lvl)\s*\d{1,3}|x\s*\d+|\d+\s*x)\b/g;
export const normaliser=t=>t.toLowerCase().replace(/œ/g,'oe').replace(/æ/g,'ae').normalize('NFD').replace(/\p{M}/gu,'').replace(/[^a-z0-9]+/g,' ').trim();
const pousser=(m,k,v)=>{const l=m.get(k);l?l.push(v):m.set(k,[v])};

// Similarité de 0 à 100 : 200 × plus longue sous-suite commune / longueur totale.
export function ressemblance(a,b,mini=0){
  const t=a.length+b.length;if(200*Math.min(a.length,b.length)/t<mini)return 0;
  const l=new Uint16Array(b.length+1);
  for(let i=0;i<a.length;i++){let diag=0;for(let j=1;j<=b.length;j++){const haut=l[j];l[j]=a[i]===b[j-1]?diag+1:Math.max(haut,l[j-1]);diag=haut}}
  return 200*l[b.length]/t;
}

export class Moteur{
  constructor(d){
    this.version=d.version;
    this.objets=new Map(d.objets.map(([id,nom,niveau,rarete,eq,gfx])=>[id,{id,nom,niveau,rarete,equipement:!!eq,gfx}]));
    this.parProduit=new Map();
    for(const[id,metier,niveau,base,produit,rendement,l]of d.recettes){
      const ingredients=[];for(let i=0;i<l.length;i+=2)ingredients.push([l[i],l[i+1]]);
      pousser(this.parProduit,produit,{id,metier,niveau,base,produit,rendement,ingredients});
    }
    for(const o of this.objets.values())o.fabricable=this.parProduit.has(o.id);
    // La recette qui part du même objet passe en premier.
    const autre=r=>{const p=this.precedent(r);return p&&this.objets.get(p[0]).nom===this.objets.get(r.produit).nom?0:1};
    for(const rs of this.parProduit.values())rs.sort((a,b)=>autre(a)-autre(b));
    this.parNom=new Map();
    for(const o of this.objets.values())pousser(this.parNom,normaliser(o.nom),o);
    this.autres=new Map(d.autres.map(n=>[normaliser(n),n]));
    this.noms=[...new Set([...[...this.parNom].filter(([,os])=>os.some(o=>o.equipement||o.fabricable)).map(([n])=>n),...this.autres.keys()])].filter(n=>n.length>2);
    this.ensemble=new Set(this.noms);
    this.hauteurs=new Map();
  }
  // [id, quantité] de l'objet amélioré par la recette, ou null.
  precedent(r){
    const p=this.objets.get(r.produit);if(!p.equipement)return null;
    return r.ingredients.find(([i])=>i===r.base)
      ||r.ingredients.find(([i])=>{const o=this.objets.get(i);return o.equipement&&o.nom===p.nom})
      // Requis par le jeu mais absent de la liste d'ingrédients.
      ||(r.base&&r.base!==r.produit&&this.objets.has(r.base)?[r.base,1]:null);
  }
  hauteur(id){
    let h=this.hauteurs.get(id);
    if(h===undefined){h=1;for(const r of this.parProduit.get(id)||[])for(const[i]of r.ingredients)h=Math.max(h,1+this.hauteur(i));this.hauteurs.set(id,h)}
    return h;
  }
  recette(id,choix={}){const rs=this.parProduit.get(id);return rs?rs.find(r=>r.id===choix[id])||rs[0]:null}
  chaine(id,choix){
    const s=[id];let r=this.recette(id,choix),p;
    while(r&&(p=this.precedent(r))&&!s.includes(p[0])){s.push(p[0]);r=this.recette(p[0],choix)}
    return s.reverse();
  }
  famille(nom){
    let os=this.parNom.get(normaliser(nom))||[];
    if(os.some(o=>o.equipement))os=os.filter(o=>o.equipement);
    return[...os].sort((a,b)=>a.niveau-b.niveau||a.rarete-b.rarete);
  }
  chercher(q,max=20){
    q=normaliser(q);if(q.length<2)return[];
    return[...this.parNom].filter(([n,os])=>n.includes(q)&&os.some(o=>o.fabricable))
      .map(([n,os])=>[+!n.startsWith(q),+!os.some(o=>o.equipement),n.length,os[0].nom])
      .sort((a,b)=>a[0]-b[0]||a[1]-b[1]||a[2]-b[2]).slice(0,max).map(x=>x[3]);
  }
  calculer(cibles,{ouverts=[],tout=false,stock={},choix={}}={}){
    const besoin=new Map(),etapes=[],plus=(i,q)=>besoin.set(i,(besoin.get(i)||0)+q);
    for(const c of cibles){
      const chaine=this.chaine(c.id,choix),faites=[];let id=c.id,qte=c.qte||1;
      while(id!==c.possede){
        const r=this.recette(id,choix);
        if(!r){plus(id,qte);break}            // pas de recette : à obtenir en jeu
        let p=this.precedent(r);if(p&&!chaine.includes(p[0]))p=null;
        const fois=Math.ceil(qte/r.rendement),ings=r.ingredients.filter(([i])=>!p||i!==p[0]).map(([i,q])=>[i,q*fois]);
        ings.forEach(([i,q])=>plus(i,q));
        faites.unshift({de:p&&this.objets.get(p[0]),vers:this.objets.get(id),qte,metier:r.metier,niveau:r.niveau,ingredients:ings.map(([i,q])=>({...this.objets.get(i),besoin:q}))});
        if(!p)break;
        qte=p[1]*fois;id=p[0];
      }
      etapes.push(...faites);
    }
    // Du plus composé au plus simple : la demande d'un objet est complète avant d'être détaillée.
    const attente=new Set(besoin.keys()),lignes=[];
    while(attente.size){
      let id=null;for(const i of attente)if(id===null||this.hauteur(i)>this.hauteur(id))id=i;
      attente.delete(id);
      const o=this.objets.get(id),r=this.recette(id,choix),manque=Math.max(0,besoin.get(id)-(stock[id]||0)),ouvert=!!r&&(tout||ouverts.includes(id));
      if(ouvert&&manque){const fois=Math.ceil(manque/r.rendement);for(const[i,q]of r.ingredients){plus(i,q*fois);attente.add(i)}}
      lignes.push({...o,besoin:besoin.get(id),manque,ouvert,metier:r?.metier,recette:r?.id,
        recettes:(this.parProduit.get(id)||[]).map(x=>({id:x.id,texte:x.ingredients.map(([i,q])=>q+' × '+this.objets.get(i).nom).join(', ')}))});
    }
    lignes.sort((a,b)=>a.ouvert-b.ouvert||b.equipement-a.equipement||b.rarete-a.rarete||a.nom.localeCompare(b.nom,'fr'));
    return{lignes,etapes};
  }

  // Nom officiel (normalisé) correspondant à une ligne lue, ou null.
  reconnaitre(texte){
    const plein=normaliser(texte),n=plein.replace(BRUIT,' ').replace(/\s+/g,' ').trim();
    for(const c of[plein,n])if(this.ensemble.has(c))return c;
    const mots=n.split(' ').filter(m=>!(m in MOTS)),coeur=mots.join(' ');
    if(coeur.length<4)return null;
    if(this.ensemble.has(coeur))return coeur;
    if(/(\.\.+|…)\s*$/.test(texte)&&coeur.length>=6){const l=this.noms.filter(x=>x.startsWith(coeur));if(l.length===1)return l[0]}
    for(let k=Math.min(8,mots.length);k>1;k--)for(let i=0;i+k<=mots.length;i++){
      const s=mots.slice(i,i+k).join(' ');if(s.length>=8&&this.ensemble.has(s))return s}
    let mini=coeur.length<8?93:86,nom=null;
    for(const x of this.noms){const s=ressemblance(coeur,x,mini);if(s>=mini&&(nom===null||s>mini)){mini=s;nom=x}}
    return nom;
  }
  variante(nom,ligne,lignes){
    const vs=this.famille(nom);if(vs.length===1)return vs[0].id;
    const h=ligne.y1-ligne.y0,dist=o=>Math.abs(o.y0-ligne.y0)+Math.max(0,Math.max(ligne.x0,o.x0)-Math.min(ligne.x1,o.x1));
    const pres=lignes.filter(o=>dist(o)<5*h).sort((a,b)=>dist(a)-dist(b)),duNom=nom.split(' ');
    const seul=f=>{const ok=vs.filter(f);return ok.length===1?ok[0].id:null};
    for(const o of pres){
      const rs=normaliser(o.texte).split(' ').filter(m=>m in MOTS&&!(o===ligne&&duNom.includes(m))).map(m=>MOTS[m]);
      const v=seul(x=>rs.includes(x.rarete));if(v)return v}
    for(const o of pres){const m=normaliser(o.texte).match(NIVEAU),v=m&&seul(x=>x.niveau===+m[1]);if(v)return v}
    return seul(x=>x.rarete===rareteCouleur(ligne.couleur));
  }
  // lignes : [{texte,x0,x1,y0,y1,couleur}] → objets reconnus sur la capture.
  analyser(lignes){
    const vus=new Map(),pris=new Set();
    const garder=(l,idx)=>{
      if(idx.some(i=>pris.has(i)))return;
      const nom=this.reconnaitre(l.texte);if(!nom)return;
      idx.forEach(i=>pris.add(i));
      if(!this.parNom.has(nom)){vus.set(nom,{nom:this.autres.get(nom),equipement:true,fabricable:false});return}
      const deja=vus.get(nom);if(deja){deja.variante??=this.variante(nom,l,lignes);return}
      const f=this.famille(nom);
      vus.set(nom,{nom:f[0].nom,variante:this.variante(nom,l,lignes),equipement:f[0].equipement,fabricable:f.some(o=>o.fabricable)});
    };
    // Noms coupés sur deux lignes, seulement si l'assemblage est exact.
    lignes.forEach((a,i)=>lignes.forEach((b,j)=>{
      if(b.y0>a.y0&&b.y0-a.y0<2*(a.y1-a.y0)&&Math.min(a.x1,b.x1)>Math.max(a.x0,b.x0)&&this.ensemble.has(normaliser(a.texte+' '+b.texte)))
        garder({...a,texte:a.texte+' '+b.texte,x0:Math.min(a.x0,b.x0),x1:Math.max(a.x1,b.x1)},[i,j])}));
    lignes.forEach((l,i)=>garder(l,[i]));
    // Une fenêtre d'artisanat montre aussi les ingrédients : ce ne sont pas des objectifs.
    const tous=[...vus.values()],principal=tous.some(o=>o.equipement&&o.fabricable);
    return tous.filter(o=>o.equipement||!principal);
  }
}

// Indice faible : teinte du texte du nom.
function rareteCouleur(c){
  if(!c)return null;
  const[r,g,b]=c,max=Math.max(r,g,b),d=max-Math.min(r,g,b);if(!max||d/max<.3)return null;
  const h=60*(max===r?((g-b)/d+6)%6:max===g?(b-r)/d+2:(r-g)/d+4);
  return[[14,38,3],[42,66,4],[80,160,2],[180,215,6],[255,292,5],[300,345,7]].find(([a,z])=>h>=a&&h<=z)?.[2]??null;
}
