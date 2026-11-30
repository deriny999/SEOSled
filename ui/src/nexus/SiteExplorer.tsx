import React,{useEffect,useState} from "react";
import {api} from "../api";
import type {Analysis,Run,Task,TaskPage} from "../types";
import {useJsonPreference} from "../visual/ProfessionalControls";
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

const columnLabels={kind:"Тип",http:"HTTP",state:"Состояние",rendering:"Рендеринг",attempts:"Попытки",reason:"Причина",title:"Title"} as const;
type Column=keyof typeof columnLabels;
type Sort="id"|"url"|"http"|"state"|"attempts";
type Filters={kind:string;state:string;http:string;rendering:string;query:string};
const defaults:Filters={kind:"page",state:"",http:"all",rendering:"all",query:""};
const validCols=(v:unknown):v is Column[]=>Array.isArray(v)&&v.length<=7&&new Set(v).size===v.length&&v.every(c=>typeof c==="string"&&Object.hasOwn(columnLabels,c));
const validFilters=(v:unknown):v is Filters|null=>v===null||!!v&&typeof v==="object"&&"kind" in v&&["all","page","asset","robots","sitemap"].includes(String(v.kind))&&"state" in v&&["",...Object.keys(states)].includes(String(v.state))&&"http" in v&&["all","2xx","3xx","4xx","404","410","5xx","none"].includes(String(v.http))&&"rendering" in v&&["all",...Object.keys(renders)].includes(String(v.rendering))&&"query" in v&&typeof v.query==="string"&&v.query.length<=512;
const validWidth=(v:unknown):v is number=>typeof v==="number"&&Number.isFinite(v)&&v>=32&&v<=65;
const validUrlWidth=(v:unknown):v is number=>typeof v==="number"&&Number.isFinite(v)&&v>=180&&v<=640;
export function SiteExplorer({run,analysis,focus}:{run:Run;analysis?:Analysis;focus?:{id:number;sequence:number}}){
  const [columns,setColumns]=useJsonPreference<Column[]>("explorer.columns",["kind","http","state","rendering","attempts","reason","title"],validCols);
  const [inspectorWidth,setInspectorWidth]=useJsonPreference("explorer.inspector",42,validWidth);
  const [urlWidth,setUrlWidth]=useJsonPreference("explorer.urlWidth",280,validUrlWidth);
  const [saved,setSaved]=useJsonPreference<Filters|null>("explorer.saved",null,validFilters);
  const [sort,setSort]=useState<Sort>("id"),[direction,setDirection]=useState<"asc"|"desc">("asc");
  const [checked,setChecked]=useState<Record<number,string>>({});
  const [copyStatus,setCopyStatus]=useState("");
  const [kind,setKind]=useState("page"),[state,setState]=useState(""),[query,setQuery]=useState("");
  const [http,setHttp]=useState("all"),[rendering,setRendering]=useState("all");
  const [cursor,setCursor]=useState(0),[previous,setPrevious]=useState<number[]>([]);
  const [data,setData]=useState<TaskPage>({tasks:[],has_more:false,next_after_id:0});
  const [loading,setLoading]=useState(true),[error,setError]=useState("");
  const [selected,setSelected]=useState<number|null>(null),[detail,setDetail]=useState<unknown>(null);
  const [detailLoading,setDetailLoading]=useState(false),[detailError,setDetailError]=useState("");
  const [refresh,setRefresh]=useState(0);
  const [diagnosticFocus,setDiagnosticFocus]=useState<number|null>(null);
  useEffect(()=>{if(focus){setSelected(focus.id);setDiagnosticFocus(focus.id);}},[focus?.sequence]);
  useEffect(()=>{
    if(diagnosticFocus===null||selected!==diagnosticFocus||!detail||typeof detail!=="object"||!("id" in detail)||detail.id!==diagnosticFocus)return;
    const target=document.getElementById("result-explorer-detail");
    target?.scrollIntoView({block:"start",behavior:"auto"});
    target?.focus({preventScroll:true});
    setDiagnosticFocus(null);
  },[diagnosticFocus,selected,detail]);
  const analysisId=analysis?.state==="ready"?analysis.id:undefined;
  const reset=()=>{setCursor(0);setPrevious([]);setSelected(null);setDiagnosticFocus(null);setChecked({});setCopyStatus("");};
  useEffect(()=>{
    let active=true;setLoading(true);setError("");setData({tasks:[],has_more:false,next_after_id:cursor});
    const params=new URLSearchParams({kind,query,after_id:String(cursor),limit:"100",http,rendering,sort,direction});
    if(state)params.set("state",state);
    const timer=setTimeout(()=>{
      api<TaskPage>("/runs/"+run.id+"/tasks?"+params)
        .then(value=>{if(active)setData(value);})
        .catch(e=>{if(active)setError(errorText(e));})
        .finally(()=>{if(active)setLoading(false);});
    },200);
    return()=>{active=false;clearTimeout(timer);};
  },[run.id,kind,state,query,http,rendering,sort,direction,cursor,refresh]);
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
  function applyFilters(f:Filters){setKind(f.kind);setState(f.state);setHttp(f.http);setRendering(f.rendering);setQuery(f.query);reset();}
  function changeSort(value:Sort){setDirection(sort===value&&direction==="asc"?"desc":"asc");setSort(value);reset();}
  const selectedUrls=Object.values(checked);
  const allPage=data.tasks.length>0&&data.tasks.every(t=>checked[t.id]!==undefined);
  function togglePage(){setChecked(old=>{const next={...old};for(const t of data.tasks){if(allPage)delete next[t.id];else if(Object.keys(next).length<500)next[t.id]=t.url;}return next;});}
  function sortHeader(key:Sort,label:string){return <th scope="col" aria-sort={sort===key?(direction==="asc"?"ascending":"descending"):"none"}><button type="button" className="pro-sort" onClick={()=>changeSort(key)} aria-label={"Сортировать "+label}>{label}<span aria-hidden="true">{sort===key?(direction==="asc"?"↑":"↓"):"↕"}</span></button></th>;}
  function cell(t:Task,key:Column){switch(key){case "kind":return kinds[t.kind]||t.kind;case "http":return <Http code={t.http_status}/>;case "state":return <span className={"status "+t.state}><i/>{states[t.state]??t.state}</span>;case "rendering":return t.render_status?(renders[t.render_status]??t.render_status):"—";case "attempts":return t.attempts??"—";case "reason":return t.reason||"—";case "title":return t.title||"—";}}
  const filtered=kind!=="page"||!!state||!!query||http!=="all"||rendering!=="all";
  return <section id="result-explorer" tabIndex={-1} className="panel nexus-explorer">
    <div className="panel-head"><div><span className="nexus-kicker nexus-light-kicker">SITE EXPLORER</span><h2>URL и наблюдения</h2></div><button type="button" className="secondary" onClick={()=>setRefresh(x=>x+1)}>Обновить</button></div>
    {["finished","partial","stopped","imported"].includes(run.state)&&run.coverage?.rendering==="isolated_javascript"&&
      <RenderDiagnostics key={run.id} runId={run.id} onOpenTask={id=>{setSelected(id);setDiagnosticFocus(id);}}/>}
    <div className="pro-explorer-toolbar"><div className="pro-filter-presets"><button type="button" className="secondary" onClick={()=>applyFilters(defaults)}>Все страницы</button><button type="button" className="secondary" onClick={()=>applyFilters({...defaults,http:"4xx"})}>4xx</button><button type="button" className="secondary" onClick={()=>applyFilters({...defaults,http:"3xx"})}>Редиректы</button><button type="button" className="secondary" onClick={()=>applyFilters({...defaults,rendering:"partial"})}>Частичный DOM</button>{saved&&<button type="button" className="secondary" onClick={()=>applyFilters(saved)}>Мой фильтр</button>}</div><details className="pro-column-controls"><summary>Столбцы и вид</summary><div className="pro-column-menu"><div className="checks">{(Object.keys(columnLabels) as Column[]).map(k=><label key={k}><input type="checkbox" checked={columns.includes(k)} onChange={()=>setColumns(old=>old.includes(k)?old.filter(v=>v!==k):[...old,k])}/>{columnLabels[k]}</label>)}</div><label>Ширина URL · {urlWidth} px<input aria-label="Ширина столбца URL" type="range" min="180" max="640" value={urlWidth} onChange={e=>setUrlWidth(+e.target.value)}/></label><button type="button" className="secondary" onClick={()=>{setColumns(["kind","http","state","rendering","attempts","reason","title"]);setUrlWidth(280);}}>Сбросить столбцы</button></div></details></div>
    <div className="nexus-explorer-tools">
      <input aria-label="Поиск URL" placeholder="Поиск по адресу" value={query} maxLength={512} onChange={e=>{setQuery(e.target.value);reset();}}/>
      <select aria-label="Тип задачи" value={kind} onChange={e=>{setKind(e.target.value);reset();}}>{Object.entries(kinds).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <select aria-label="HTTP-статус" value={http} onChange={e=>{setHttp(e.target.value);reset();}}><option value="all">Все HTTP</option>{["2xx","3xx","4xx","404","410","5xx"].map(v=><option key={v} value={v}>{v}</option>)}<option value="none">Нет HTTP-кода</option></select>
      <select aria-label="Состояние" value={state} onChange={e=>{setState(e.target.value);reset();}}><option value="">Все состояния</option>{Object.entries(states).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <select aria-label="Результат рендеринга" value={rendering} onChange={e=>{setRendering(e.target.value);reset();}}><option value="all">Весь рендеринг</option>{Object.entries(renders).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <button type="button" className="secondary" disabled={!filtered} onClick={()=>{setKind("page");setState("");setQuery("");setHttp("all");setRendering("all");reset();}}>Сбросить</button>
    </div>
    <div className="pro-explorer-toolbar"><div className="actions"><button type="button" className="secondary" onClick={()=>setSaved({kind,state,http,rendering,query})}>Сохранить фильтр</button>{saved&&<button type="button" className="link-button" onClick={()=>setSaved(null)}>Удалить сохранённый фильтр</button>}<label className="pro-sort-select">Сортировка<select aria-label="Сортировка URL" value={sort+":"+direction} onChange={e=>{const [key,dir]=e.target.value.split(":");setSort(key as Sort);setDirection(dir as "asc"|"desc");reset();}}>{([["id","Порядок обхода"],["url","URL"],["http","HTTP"],["state","Состояние"],["attempts","Попытки"]] as const).flatMap(([key,label])=>["asc","desc"].map(dir=><option key={key+dir} value={key+":"+dir}>{label} · {dir==="asc"?"↑":"↓"}</option>))}</select></label></div><div className="actions"><button type="button" className="secondary" disabled={!selectedUrls.length} onClick={()=>void navigator.clipboard.writeText(selectedUrls.join("\n")).then(()=>setCopyStatus("Скопировано: "+selectedUrls.length)).catch(()=>setCopyStatus("Буфер обмена недоступен."))}>Копировать URL ({selectedUrls.length})</button><button type="button" className="link-button" disabled={!selectedUrls.length} onClick={()=>setChecked({})}>Снять выбор</button><span role="status" className="muted small">{copyStatus}</span></div></div>
    <div className="nexus-explorer-summary"><span>Сохранённые данные · до 100 строк · страница {previous.length+1}</span><span>{loading?"Загрузка…":error?"Ошибка чтения":data.tasks.length+" записей"+(data.has_more?" · есть ещё":"")}</span></div>
    {error&&<p role="alert" className="error">{error}</p>}
    {!["finished","partial","stopped","imported"].includes(run.state)&&sort!=="id"&&<p className="notice small">При активном обходе значения сортировки могут меняться. Для фиксированного порядка используй сортировку по порядку обхода.</p>}
    <div className={"pro-explorer-split "+(selected!==null?"has-inspector":"")} style={{"--inspector-width":inspectorWidth+"%"} as React.CSSProperties}>
    <div className="pro-table-pane"><div className="table-wrap nexus-url-table pro-data-grid" tabIndex={0} aria-label="Таблица наблюдений URL"><table style={{"--url-width":urlWidth+"px"} as React.CSSProperties}><thead><tr><th scope="col" className="pro-select-cell"><input type="checkbox" aria-label="Выбрать URL на странице" checked={allPage} onChange={togglePage}/></th>{sortHeader("url","URL")}{columns.map(k=>k==="http"||k==="state"||k==="attempts"?<React.Fragment key={k}>{sortHeader(k,columnLabels[k])}</React.Fragment>:<th scope="col" key={k}>{columnLabels[k]}</th>)}</tr></thead><tbody>
      {data.tasks.map(t=><tr key={t.id} className={selected===t.id?"nexus-selected-row":""}><td className="pro-select-cell"><input type="checkbox" aria-label={"Выбрать "+t.url} checked={checked[t.id]!==undefined} disabled={checked[t.id]===undefined&&selectedUrls.length>=500} onChange={()=>setChecked(old=>{const next={...old};if(next[t.id]!==undefined)delete next[t.id];else if(Object.keys(next).length<500)next[t.id]=t.url;return next;})}/></td><td className="url"><button type="button" className="link-button" aria-current={selected===t.id?"true":undefined} onClick={()=>setSelected(t.id)}>{t.url}</button></td>{columns.map(k=><td key={k} className={"pro-col-"+k}>{cell(t,k)}</td>)}</tr>)}
    </tbody></table></div>
    {!data.tasks.length&&!error&&<div className="empty">{loading?"Загрузка…":"Нет наблюдений по выбранному фильтру."}</div>}
    <div className="pager"><span className="muted">Вся выборка · по 100 строк · выбор до 500 URL</span><button type="button" className="secondary" disabled={!previous.length||loading} onClick={()=>{setCursor(previous[previous.length-1]);setPrevious(x=>x.slice(0,-1));setSelected(null);}}>Назад</button><button type="button" className="secondary" disabled={!data.has_more||loading} onClick={()=>{setPrevious(x=>[...x,cursor]);setCursor(data.next_after_id);setSelected(null);}}>Далее</button></div>
    </div>
    {selected!==null&&<div id="result-explorer-detail" tabIndex={-1} className="detail nexus-explorer-detail"><div className="panel-head"><h3>Карточка URL · сохранённые данные</h3><button className="link-button" onClick={()=>setSelected(null)}>Закрыть</button></div><label className="pro-inspector-size">Ширина инспектора · {inspectorWidth}%<input aria-label="Ширина инспектора URL" type="range" min="32" max="65" value={inspectorWidth} onChange={e=>setInspectorWidth(+e.target.value)}/></label>
      {detailLoading&&<p role="status">Загрузка URL…</p>}{detailError&&<p role="alert" className="error">{detailError}</p>}
      {detail!==null&&<><URLInspector detail={detail}/><SiteGraph key={selected} runId={run.id} taskId={selected} onSelect={setSelected}/></>}
    </div>}
    </div>
  </section>;
}
