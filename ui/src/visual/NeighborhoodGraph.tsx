import {useState} from "react";
type Neighbor={id:number|null;url:string;http_status:number|null;occurrences?:number};
type Point={node:Neighbor;x:number;y:number;key:string;incoming:boolean};
const color=(status:number|null)=>status===null?"#8c97ad":status>=400?"#da6173":status>=300?"#dba046":status>=200?"#28b28e":"#8c97ad";
const positions=(nodes:Neighbor[],incoming:boolean):Point[]=>nodes.map((node,i)=>{
  const rows=Math.min(nodes.length,10),column=Math.floor(i/10),row=i%10,n=Math.min(rows,nodes.length-column*10);
  return {node,x:incoming?116-column*56:584+column*56,y:36+(row+.5)*280/Math.max(1,n),key:(incoming?"in":"out")+i,incoming};
});
export function NeighborhoodGraph({center,incoming,outgoing,onSelect}:{center:Neighbor;incoming:Neighbor[];outgoing:Neighbor[];onSelect:(id:number)=>void}){
  const [active,setActive]=useState<Point|null>(null);
  const points=[...positions(incoming,true),...positions(outgoing,false)];
  const width=700,height=352;
  return <div className="visual-graph">
    <div className="visual-graph-toolbar"><span><i className="graph-dot in"/> Входящие · {incoming.length}</span><b>Наблюдаемые связи</b><span><i className="graph-dot out"/> Исходящие · {outgoing.length}</span></div>
    <svg viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Интерактивная схема непосредственных связей URL">
      <rect width={width} height={height} rx="12" fill="#18223b"/>
      {Array.from({length:18},(_,i)=><path key={"x"+i} d={`M${i*40} 0V352`} stroke="#53648d" strokeOpacity=".12"/>)}
      {Array.from({length:9},(_,i)=><path key={"y"+i} d={`M0 ${i*44}H700`} stroke="#53648d" strokeOpacity=".12"/>)}
      <circle cx="350" cy="176" r="85" fill="none" stroke="#7383ae" strokeOpacity=".16" strokeDasharray="3 8"/>
      <circle cx="350" cy="176" r="50" fill="#6658d9" fillOpacity=".18" stroke="#a69cff" strokeOpacity=".5"/>
      {points.map(p=><path key={p.key} d={`M${p.x} ${p.y} Q${p.incoming?240:460} ${p.y} 350 176`} fill="none" stroke={active?.key===p.key?"#c5baff":p.incoming?"#72dcc1":"#a99bff"} strokeOpacity={active?.key===p.key?1:.43} strokeWidth={active?.key===p.key?2.4:1.2}/>)}
      <circle cx="350" cy="176" r="31" fill="#6e60eb" stroke="#b4aaff" strokeWidth="2"/>
      <text x="350" y="172" textAnchor="middle" fill="#fff" fontSize="10" fontWeight="700">URL</text><text x="350" y="187" textAnchor="middle" fill="#fff" fontSize="12">{center.http_status??"—"}</text>
      {points.map(p=><g key={p.key} role={p.node.id!==null?"button":undefined} tabIndex={p.node.id!==null?0:undefined} aria-label={p.node.id!==null?"Узел схемы "+p.node.url:undefined} className={p.node.id!==null?"visual-graph-node clickable":"visual-graph-node"} onMouseEnter={()=>setActive(p)} onMouseLeave={()=>setActive(null)} onFocus={()=>setActive(p)} onBlur={()=>setActive(null)} onClick={()=>{if(p.node.id!==null)onSelect(p.node.id)}} onKeyDown={e=>{if(p.node.id!==null&&(e.key==="Enter"||e.key===" ")){e.preventDefault();onSelect(p.node.id)}}}><title>{p.node.url} · HTTP {p.node.http_status??"—"}</title><circle cx={p.x} cy={p.y} r="12" fill="#25314f" stroke={active?.key===p.key?"#fff":color(p.node.http_status)} strokeWidth={active?.key===p.key?2.5:1.5}/><circle cx={p.x} cy={p.y} r="4" fill={color(p.node.http_status)}/></g>)}
    </svg>
    <div className="visual-graph-info" aria-live="polite">{active?<><b>{active.incoming?"Входящий":"Исходящий"} URL · HTTP {active.node.http_status??"—"}</b><span>{active.node.url}</span>{active.node.id!==null&&<span>Нажми Enter или кликни для открытия.</span>}</>:<><b>{center.url}</b><span>Выбери узел, чтобы открыть сохранённое наблюдение. Полный список связей расположен ниже.</span></>}</div>
  </div>;
}
