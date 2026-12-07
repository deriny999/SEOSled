
issues=>{
 const rows=[];
 const all=issues.flatMap(i=>i.id==="color-contrast"?i.details:[]);
 const nodes=all.filter(n=>["elmPartiallyObscured","bgOverlap","imgNode","shortTextContent","nonBmp"].includes(n.checks[0].data.messageKey));
 const original=new Map();
 const save=el=>{if(el&&!original.has(el))original.set(el,[el.scrollLeft,el.scrollTop]);};
 const scrollTo=(el,x,y)=>el.scrollTo({left:x,top:y,behavior:"instant"});
 const start=[scrollX,scrollY];
 function points(e){
   const w=document.createTreeWalker(e,NodeFilter.SHOW_TEXT);
   const out=[];let n;
   while(n=w.nextNode()){
     if(!n.textContent.trim())continue;
     if(n.parentElement.closest("title"))continue;
     const range=document.createRange();range.selectNodeContents(n);
     for(const r of range.getClientRects()){
       if(r.width<1||r.height<1)continue;
       out.push({x:r.x+r.width*.5,y:r.y+r.height*.5});
     }
   }
   return out;
 }
 function visibility(e){
   const p=points(e);
   const seen=p.filter(q=>q.x>=0&&q.x<innerWidth&&q.y>=0&&q.y<innerHeight&&e.contains(document.elementFromPoint(q.x,q.y))).length;
   return {points:p.length,visible:seen};
 }
 function hit(e){
   let best=visibility(e),tries=0;
   const table=e.closest(".table-wrap");
   if(!table)return {state:"no_table",...best,tries};
   for(let p=table;p;p=p.parentElement)save(p);
   const evaluate=()=>{
     const q=visibility(e);tries++;
     if(q.visible>best.visible)best=q;
     return q.points>0&&q.visible===q.points;
   };
   // Never change DOM styles, text or position rules to reveal a cell.
   // Align by real scroll offsets and try only bounded, ordinary positions.
   const alignment=["center","start","end","nearest"];
   for(const inline of alignment){
     e.scrollIntoView({block:"center",inline,behavior:"instant"});
     if(evaluate())return {state:"reachable",...best,tries};
     const b=table.getBoundingClientRect(),r=e.getBoundingClientRect();
     const left=table.scrollLeft,top=table.scrollTop;
     const xs=[left+r.left-b.left-(b.width-r.width)/2,0,table.scrollWidth-table.clientWidth,left];
     const ys=[top+r.top-b.top-(b.height-r.height)/2,top,0,table.scrollHeight-table.clientHeight];
     for(const x of [...new Set(xs)]){
       for(const y of [...new Set(ys)]){
         scrollTo(table,x,y);
         if(evaluate())return {state:"reachable",...best,tries};
       }
     }
   }
   return {state:best.visible?"partially_reachable":"unresolved",...best,tries};
 }
 function svg(e){
   const style=getComputedStyle(e),b=e.getBBox(),svg=e.ownerSVGElement;
   const graph=e.closest(".pro-graph-node"),allCircles=[...svg.querySelectorAll("circle")];
   const corners=[[b.x,b.y],[b.x+b.width,b.y],[b.x,b.y+b.height],[b.x+b.width,b.y+b.height]];
   const contains=(c)=>corners.every(([x,y])=>Math.hypot(x-c.cx.baseVal.value,y-c.cy.baseVal.value)<c.r.baseVal.value-Number(getComputedStyle(c).strokeWidth.replace("px",""))/2);
   // The source graphs use a single solid circle behind count labels,
   // or a known canvas background behind exterior path labels. Do not
   // assume exterior labels are free of drawn edges.
   const circle=(graph?[...graph.querySelectorAll("circle")]:allCircles).filter(c=>contains(c)&&getComputedStyle(c).fillOpacity==="1"&&getComputedStyle(c).fill!=="none").at(-1);
   const canvas=e.closest(".pro-graph-canvas");
   return {text:e.textContent,fill:style.fill,opacity:style.opacity,fillOpacity:style.fillOpacity,
           bounds:[b.x,b.y,b.width,b.height],circle:circle?{fill:getComputedStyle(circle).fill,opacity:getComputedStyle(circle).opacity,cx:circle.cx.baseVal.value,cy:circle.cy.baseVal.value,r:circle.r.baseVal.value}:null,
           graphLabel:!!graph,canvas:canvas?getComputedStyle(canvas).backgroundColor:null,
           edgeOverlapUnresolved:!!graph&&!circle};
 }
 try{
   for(const n of nodes){
     const reason=n.checks[0].data.messageKey;
     const target=n.target;
     const e=target.length===1&&typeof target[0]==="string"?document.querySelector(target[0]):null;
     if(!e){rows.push({target,reason,kind:"unresolved_target"});continue;}
     if(reason==="elmPartiallyObscured"){
       const v=hit(e);
       rows.push({target,reason,kind:"scroll",...v});
     }else if(e.tagName==="text"&&e.ownerSVGElement){
       rows.push({target,reason,kind:"svg",...svg(e)});
     }else if(reason==="nonBmp"){
       rows.push({target,reason,kind:"symbol",hidden:e.getAttribute("aria-hidden")==="true",text:e.textContent,
         className:e.className});
     }
   }
 }finally{
   for(const [e,[x,y]] of [...original].reverse())scrollTo(e,x,y);
   window.scrollTo({left:start[0],top:start[1],behavior:"instant"});
 }
 return rows;
}
