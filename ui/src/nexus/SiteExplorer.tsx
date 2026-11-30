import {useEffect,useState} from "react";
import {api} from "../api";
import type {Analysis,Run,TaskPage} from "../types";
import {NeighborhoodGraph} from "../visual/NeighborhoodGraph";
import {URLInspector} from "./URLInspector";
import {RenderDiagnostics} from "./RenderDiagnostics";
import "./nexus.css";

const kinds:Record<string,string>={all:"Все типы",page:"Страницы",asset:"Ресурсы",sitemap:"Sitemap",robots:"Robots.txt"};
const states:Record<string,string>={done:"Обработан",failed:"Ошибка",pending:"Ожидает",leased:"В работе",skipped:"Пропущен"};
const renders:Record<string,string>={complete:"Полный DOM",partial:"Частичный DOM",fallback:"Fallback",unrecorded:"Нет записи о рендеринге"};
const relations:Record<string,string>={link:"Гиперссылки",static_link:"Только исходный HTML",canonical:"Canonical",redirect:"Редиректы"};
type Neighbor={id:number|null;url:string;state:string|null;http_status:number|null;reason:string|null;occurrences?:number};
type Graph={available:boolean;reason?:string;center:Neighbor;relation?:string;incoming?:Neighbor[];outgoing?:Neighbor[];incoming_more?:boolean;outgoing_more?:boolean;limit?:number;coverage?:string};

function errorText(e:unknown){return e instanceof Error?e.message:String(e);}
function Http({code}:{code:number|null}){
  const cls=code===null?"none":code>=400?"error-code":code>=300?"redirect-code":code>=200?"ok-code":"none";
  return <span className={"nexus-http "+cls}>{code??"—"}</span>;
}
function Node({node,onSelect}:{node:Neighbor;onSelect:(id:number)=>void}){
  return <div className="nexus-graph-node">
    <div className="nexus-node-meta"><Http code={node.http_status}/><span>{node.id===null?"Нет задачи страницы":states[node.state??""]??node.state??"Нет наблюдения"}</span></div>
    {node.id!==null?<button type="button" className="nexus-node-link" onClick={()=>onSelect(node.id!)} aria-label={"Открыть узел "+node.url}>{node.url}</button>:<span className="nexus-node-address">{node.url}</span>}
    {node.occurrences!==undefined&&<small>{node.occurrences.toLocaleString("ru-RU")} вхожд.</small>}
  </div>;
}
function SiteGraph({runId,taskId,onSelect}:{runId:string;taskId:number;onSelect:(id:number)=>void}){
  const [relation,setRelation]=useState("link");
  const [limit,setLimit]=useState(10);
  const [graph,setGraph]=useState<Graph|null>(null);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState("");
  useEffect(()=>{
    let active=true;setGraph(null);setError("");setLoading(true);
    const q=new URLSearchParams({relation,limit:String(limit)});
    api<Graph>("/runs/"+runId+"/tasks/"+taskId+"/graph?"+q)
      .then(value=>{if(active)setGraph(value);})
      .catch(e=>{if(active)setError(errorText(e));})
      .finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;};
  },[runId,taskId,relation,limit]);
  const reasons:Record<string,string>={page_only:"Граф доступен только для задач типа «Страница».",edges_unavailable:"В этом снимке нет сохранённого индекса связей.",query_budget:"Запрос связей превысил лимит локального чтения."};
  return <section className="nexus-site-graph" aria-label="Локальный граф связей">
    <div className="nexus-graph-head"><div><span className="nexus-kicker">SITE GRAPH</span><h3>Связи выбранного URL</h3></div>
      <div className="nexus-graph-controls"><select aria-label="Тип связи графа" value={relation} onChange={e=>setRelation(e.target.value)}>{Object.entries(relations).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
        <select aria-label="Лимит соседей" value={limit} onChange={e=>setLimit(Number(e.target.value))}><option value="10">10 на сторону</option><option value="20">20 на сторону</option></select></div>
    </div>
    <p className="nexus-note">Непосредственные сохранённые связи в пределах области обхода. Граф не показывает все пути, глубину сайта или доказанные страницы-сироты.</p>
    {loading&&<p role="status" className="nexus-note">Загрузка связей…</p>}
    {error&&<p role="alert" className="error">{error}</p>}
    {graph&&!graph.available&&<p className="nexus-note">{reasons[graph.reason??""]??"Связи недоступны."}</p>}
    {graph?.available&&<><NeighborhoodGraph center={graph.center} incoming={graph.incoming??[]} outgoing={graph.outgoing??[]} onSelect={onSelect}/><div className="nexus-graph-layout">
      <div className="nexus-graph-side"><div className="nexus-graph-side-head"><h4>Входящие</h4><span>{graph.incoming?.length??0}{graph.incoming_more?"+":""}</span></div>
        {(graph.incoming??[]).map((node,i)=><Node key={node.url+i} node={node} onSelect={onSelect}/>)}
        {!graph.incoming?.length&&<p className="nexus-note">В сохранённых данных не наблюдались.</p>}
        {graph.incoming_more&&<p className="nexus-note">Показана часть соседей.</p>}
      </div>
      <div className="nexus-graph-center"><span className="nexus-flow-arrow" aria-hidden="true">→</span><div className="nexus-center-card"><small>ВЫБРАННЫЙ URL</small><Http code={graph.center.http_status}/><b>{graph.center.url}</b><span>{states[graph.center.state??""]??graph.center.state}</span></div><span className="nexus-flow-arrow" aria-hidden="true">→</span></div>
      <div className="nexus-graph-side"><div className="nexus-graph-side-head"><h4>Исходящие</h4><span>{graph.outgoing?.length??0}{graph.outgoing_more?"+":""}</span></div>
        {(graph.outgoing??[]).map((node,i)=><Node key={node.url+i} node={node} onSelect={onSelect}/>)}
        {!graph.outgoing?.length&&<p className="nexus-note">В сохранённых данных не наблюдались.</p>}
        {graph.outgoing_more&&<p className="nexus-note">Показана часть соседей.</p>}
      </div>
    </div></>}
  </section>;
}

export function SiteExplorer({run,analysis}:{run:Run;analysis?:Analysis}){
  const [kind,setKind]=useState("page"),[state,setState]=useState(""),[query,setQuery]=useState("");
  const [http,setHttp]=useState("all"),[rendering,setRendering]=useState("all");
  const [cursor,setCursor]=useState(0),[previous,setPrevious]=useState<number[]>([]);
  const [data,setData]=useState<TaskPage>({tasks:[],has_more:false,next_after_id:0});
  const [loading,setLoading]=useState(true),[error,setError]=useState("");
  const [selected,setSelected]=useState<number|null>(null),[detail,setDetail]=useState<unknown>(null);
  const [detailLoading,setDetailLoading]=useState(false),[detailError,setDetailError]=useState("");
  const [refresh,setRefresh]=useState(0);
  const [diagnosticFocus,setDiagnosticFocus]=useState<number|null>(null);
  useEffect(()=>{
    if(diagnosticFocus===null||selected!==diagnosticFocus||!detail||typeof detail!=="object"||!("id" in detail)||detail.id!==diagnosticFocus)return;
    const target=document.getElementById("result-explorer-detail");
    target?.scrollIntoView({block:"start",behavior:"auto"});
    target?.focus({preventScroll:true});
    setDiagnosticFocus(null);
  },[diagnosticFocus,selected,detail]);
  const analysisId=analysis?.state==="ready"?analysis.id:undefined;
  const reset=()=>{setCursor(0);setPrevious([]);setSelected(null);setDiagnosticFocus(null);};
  useEffect(()=>{
    let active=true;setLoading(true);setError("");setData({tasks:[],has_more:false,next_after_id:cursor});
    const params=new URLSearchParams({kind,query,after_id:String(cursor),limit:"100",http,rendering});
    if(state)params.set("state",state);
    const timer=setTimeout(()=>{
      api<TaskPage>("/runs/"+run.id+"/tasks?"+params)
        .then(value=>{if(active)setData(value);})
        .catch(e=>{if(active)setError(errorText(e));})
        .finally(()=>{if(active)setLoading(false);});
    },200);
    return()=>{active=false;clearTimeout(timer);};
  },[run.id,kind,state,query,http,rendering,cursor,refresh]);
  useEffect(()=>{
    let active=true;setDetail(null);setDetailError("");
    if(selected===null){setDetailLoading(false);return;}
    setDetailLoading(true);
    api<unknown>("/runs/"+run.id+"/tasks/"+selected+(analysisId?"?analysis_id="+analysisId:""))
      .then(value=>{if(active)setDetail(value);})
      .catch(e=>{if(active)setDetailError(errorText(e));})
      .finally(()=>{if(active)setDetailLoading(false);});
    return()=>{active=false;};
  },[run.id,selected,analysisId,refresh]);
  const filtered=kind!=="page"||!!state||!!query||http!=="all"||rendering!=="all";
  return <section id="result-explorer" tabIndex={-1} className="panel nexus-explorer">
    <div className="panel-head"><div><span className="nexus-kicker nexus-light-kicker">SITE EXPLORER</span><h2>URL и наблюдения</h2></div><button type="button" className="secondary" onClick={()=>setRefresh(x=>x+1)}>Обновить</button></div>
    {["finished","partial","stopped","imported"].includes(run.state)&&run.coverage?.rendering==="isolated_javascript"&&
      <RenderDiagnostics key={run.id} runId={run.id} onOpenTask={id=>{setSelected(id);setDiagnosticFocus(id);}}/>}
    <div className="nexus-explorer-tools">
      <input aria-label="Поиск URL" placeholder="Поиск по адресу" value={query} maxLength={512} onChange={e=>{setQuery(e.target.value);reset();}}/>
      <select aria-label="Тип задачи" value={kind} onChange={e=>{setKind(e.target.value);reset();}}>{Object.entries(kinds).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <select aria-label="HTTP-статус" value={http} onChange={e=>{setHttp(e.target.value);reset();}}><option value="all">Все HTTP</option>{["2xx","3xx","4xx","404","410","5xx"].map(v=><option key={v} value={v}>{v}</option>)}<option value="none">Нет HTTP-кода</option></select>
      <select aria-label="Состояние" value={state} onChange={e=>{setState(e.target.value);reset();}}><option value="">Все состояния</option>{Object.entries(states).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <select aria-label="Результат рендеринга" value={rendering} onChange={e=>{setRendering(e.target.value);reset();}}><option value="all">Весь рендеринг</option>{Object.entries(renders).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <button type="button" className="secondary" disabled={!filtered} onClick={()=>{setKind("page");setState("");setQuery("");setHttp("all");setRendering("all");reset();}}>Сбросить</button>
    </div>
    <div className="nexus-explorer-summary"><span>Сохранённые данные · до 100 строк · страница {previous.length+1}</span><span>{loading?"Загрузка…":error?"Ошибка чтения":data.tasks.length+" записей"+(data.has_more?" · есть ещё":"")}</span></div>
    {error&&<p role="alert" className="error">{error}</p>}
    <div className="table-wrap nexus-url-table"><table><thead><tr><th>URL / Title</th><th>Тип</th><th>HTTP</th><th>Состояние</th><th>Рендеринг</th><th>Попытки</th><th>Причина</th></tr></thead><tbody>
      {data.tasks.map(t=><tr key={t.id} className={selected===t.id?"nexus-selected-row":""}><td className="url"><button className="link-button" onClick={()=>setSelected(t.id)}>{t.url}</button>{t.title&&<small className="nexus-url-title">{t.title}</small>}</td><td>{kinds[t.kind]||t.kind}</td><td><Http code={t.http_status}/></td><td><span className={"status "+t.state}><i/>{states[t.state]??t.state}</span></td><td>{t.render_status?(renders[t.render_status]??t.render_status):"—"}</td><td>{t.attempts??"—"}</td><td>{t.reason||"—"}</td></tr>)}
    </tbody></table></div>
    {!data.tasks.length&&!error&&<div className="empty">{loading?"Загрузка…":"Нет наблюдений по выбранному фильтру."}</div>}
    <div className="pager"><span className="muted">Постраничное чтение SQLite</span><button type="button" className="secondary" disabled={!previous.length||loading} onClick={()=>{setCursor(previous[previous.length-1]);setPrevious(x=>x.slice(0,-1));setSelected(null);}}>Назад</button><button type="button" className="secondary" disabled={!data.has_more||loading} onClick={()=>{setPrevious(x=>[...x,cursor]);setCursor(data.next_after_id);setSelected(null);}}>Далее</button></div>
    {selected!==null&&<div id="result-explorer-detail" tabIndex={-1} className="detail nexus-explorer-detail"><div className="panel-head"><h3>Карточка URL · сохранённые данные</h3><button className="link-button" onClick={()=>setSelected(null)}>Закрыть</button></div>
      {detailLoading&&<p role="status">Загрузка URL…</p>}{detailError&&<p role="alert" className="error">{detailError}</p>}
      {detail!==null&&<><URLInspector detail={detail}/><SiteGraph key={selected} runId={run.id} taskId={selected} onSelect={setSelected}/></>}
    </div>}
  </section>;
}
