import React,{useEffect,useRef,useState} from "react";
import {api,saveBlob} from "../api";
import type {Analysis,Run,Task,TaskPage} from "../types";
import {useJsonPreference} from "../visual/ProfessionalControls";
import {ColumnSettings,SavedViews,PageCheckbox,columnLabels,defaultFilters,sortLabels,httpFilters,useExplorerPreferences,type Column,type Sort,type Direction,type Filters,type ExplorerView} from "../visual/ExplorerPreferences";
import {NeighborhoodGraph} from "../visual/NeighborhoodGraph";
import {URLInspector} from "./URLInspector";
import {RenderDiagnostics} from "./RenderDiagnostics";
import "./nexus.css";

const kinds:Record<string,string>={all:"Все типы",page:"Страницы",asset:"Ресурсы",sitemap:"Sitemap",robots:"Robots.txt"};
const states:Record<string,string>={done:"Обработан",failed:"Ошибка",pending:"Ожидает",leased:"В работе",skipped:"Пропущен"};
const renders:Record<string,string>={complete:"Полный DOM",partial:"Частичный DOM",fallback:"Fallback",source_only:"Только исходный HTML",unrecorded:"Нет записи о рендеринге"};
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

const validWidth=(v:unknown):v is number=>typeof v==="number"&&Number.isFinite(v)&&v>=32&&v<=65;
export type ExplorerFilterFocus={sequence:number;http?:string;rendering?:string};
export function SiteExplorer({run,analysis,focus,filterFocus}:{run:Run;analysis?:Analysis;focus?:{id:number;sequence:number};filterFocus?:ExplorerFilterFocus}){
  const {columns,setColumns,widths,setWidths,pageSize,setPageSize,views,setViews}=useExplorerPreferences();
  const [inspectorWidth,setInspectorWidth]=useJsonPreference("explorer.inspector",42,validWidth);
  const [activeView,setActiveView]=useState("");
  const [sort,setSort]=useState<Sort>("id"),[direction,setDirection]=useState<Direction>("asc");
  const [searchBy,setSearchBy]=useState<Filters["searchBy"]>("url");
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
  const lastQuery=useRef("");
  const tableRef=useRef<HTMLTableElement>(null);
  const gridRef=useRef<HTMLDivElement>(null);
  const inspectorRef=useRef<HTMLElement>(null);
  const inspectorOpener=useRef<HTMLElement|null>(null);
  const inspectorOriginId=useRef<number|null>(null);
  const [inspectorFocus,setInspectorFocus]=useState(0);
  const rowLinks=useRef(new Map<number,HTMLButtonElement>());
  useEffect(()=>{if(filterFocus){applyFilters({...defaultFilters,http:filterFocus.http??"all",rendering:filterFocus.rendering??"all"});setActiveView("");}},[filterFocus?.sequence]);
  useEffect(()=>{if(focus){inspectorOpener.current=null;inspectorOriginId.current=null;setSelected(focus.id);setDiagnosticFocus(focus.id);}},[focus?.sequence]);
  function focusInspector(){
    const target=inspectorRef.current;
    if(target&&target.getClientRects().length){target.scrollIntoView({block:"start",behavior:"auto"});target.focus({preventScroll:true});}
  }
  useEffect(()=>{if(inspectorFocus)focusInspector();},[inspectorFocus]);
  useEffect(()=>{
    if(diagnosticFocus===null||selected!==diagnosticFocus||!detail||typeof detail!=="object"||!("id" in detail)||detail.id!==diagnosticFocus)return;
    focusInspector();
    setDiagnosticFocus(null);
  },[diagnosticFocus,selected,detail]);
  const analysisId=analysis?.state==="ready"?analysis.id:undefined;
  const reset=()=>{setCursor(0);setPrevious([]);setSelected(null);setDiagnosticFocus(null);inspectorOpener.current=null;inspectorOriginId.current=null;setChecked({});setCopyStatus("");};
  function openInspector(id:number,opener?:HTMLElement|null,originId?:number){
    if(opener){inspectorOpener.current=opener;inspectorOriginId.current=originId??null;}
    setDiagnosticFocus(null);setSelected(id);setInspectorFocus(n=>n+1);
  }
  function focusGrid(){
    const grid=gridRef.current;
    if(grid&&grid.getClientRects().length){
      grid.scrollTop=0;grid.scrollIntoView({block:"nearest",behavior:"auto"});grid.focus({preventScroll:true});
    }
  }
  function clearInspector(){
    const opener=inspectorOpener.current,originId=inspectorOriginId.current;
    inspectorOpener.current=null;inspectorOriginId.current=null;
    setDiagnosticFocus(null);setSelected(null);
    requestAnimationFrame(()=>{
      if(inspectorRef.current||document.activeElement!==document.body)return;
      const target=opener?.isConnected?opener:originId!==null?rowLinks.current.get(originId):undefined;
      if(target?.isConnected&&target.getClientRects().length)target.focus();
      else focusGrid();
    });
  }
  function changePage(next:number,history:number[]){
    // Focus the persistent region before loading disables pager buttons
    // and removes the old rows. Do not steal focus on async completion.
    focusGrid();setCursor(next);setPrevious(history);
    setSelected(null);setDiagnosticFocus(null);inspectorOpener.current=null;inspectorOriginId.current=null;
  }
  function pageFocus(id:number,key:string){const rows=data.tasks;const idx=rows.findIndex(t=>t.id===id);const target=key==="Home"?rows[0]:key==="End"?rows.at(-1):rows[idx+(key==="ArrowDown"?1:-1)];if(target)rowLinks.current.get(target.id)?.focus();}

  useEffect(()=>{
    let active=true;const controller=new AbortController();setLoading(true);setError("");setData({tasks:[],has_more:false,next_after_id:cursor});
    const params=new URLSearchParams({kind,query,after_id:String(cursor),limit:String(pageSize),http,rendering,sort,direction,search_by:searchBy});
    if(state)params.set("state",state);
    const delay=lastQuery.current!==query?180:0;lastQuery.current=query;
    const timer=setTimeout(()=>{
      api<TaskPage>("/runs/"+run.id+"/tasks?"+params,"GET",undefined,controller.signal)
        .then(value=>{if(active)setData(value);})
        .catch(e=>{if(active)setError(errorText(e));})
        .finally(()=>{if(active)setLoading(false);});
    },delay);
    return()=>{active=false;controller.abort();clearTimeout(timer);};
  },[run.id,kind,state,query,http,rendering,sort,direction,searchBy,pageSize,cursor,refresh]);
  useEffect(()=>{
    let active=true;const controller=new AbortController();setDetail(null);setDetailError("");
    if(selected===null){setDetailLoading(false);return;}
    setDetailLoading(true);
    api<unknown>("/runs/"+run.id+"/tasks/"+selected+(analysisId?"?analysis_id="+analysisId:""),"GET",undefined,controller.signal)
      .then(value=>{if(active)setDetail(value);})
      .catch(e=>{if(active)setDetailError(errorText(e));})
      .finally(()=>{if(active)setDetailLoading(false);});
    return()=>{active=false;controller.abort();};
  },[run.id,selected,analysisId,refresh]);
  function applyFilters(f:Filters){setKind(f.kind);setState(f.state);setHttp(f.http);setRendering(f.rendering);setQuery(f.query);setSearchBy(f.searchBy);reset();}
  function applyView(v:ExplorerView){applyFilters(v.filters);setColumns(v.columns);setWidths(v.widths);setSort(v.sort);setDirection(v.direction);setPageSize(v.pageSize);setActiveView(v.id);}
  function saveView(name:string,id?:string){const view:ExplorerView={id:id??crypto.randomUUID(),name,filters:{kind,state,http,rendering,query,searchBy},sort,direction,columns:[...columns],widths:{...widths},pageSize};setViews(old=>id?old.map(v=>v.id===id?view:v):[...old,view]);setActiveView(view.id);}
  const currentView=views.find(v=>v.id===activeView);
  const viewDirty=!!currentView&&JSON.stringify([currentView.filters,currentView.sort,currentView.direction,currentView.columns,currentView.widths,currentView.pageSize])!==JSON.stringify([{kind,state,http,rendering,query,searchBy},sort,direction,columns,widths,pageSize]);

  function changeSort(value:Sort){setDirection(sort===value&&direction==="asc"?"desc":"asc");setSort(value);reset();}
  const selectedUrls=Object.values(checked);
  const allPage=data.tasks.length>0&&data.tasks.every(t=>checked[t.id]!==undefined);
  const somePage=data.tasks.some(t=>checked[t.id]!==undefined);
  const capReached=selectedUrls.length>=500;
  const removeAtCap=capReached&&somePage&&!allPage;
  function togglePage(){setChecked(old=>{
    const next={...old};let count=Object.keys(next).length;
    const remove=data.tasks.every(t=>next[t.id]!==undefined)||count>=500;
    for(const t of data.tasks){
      if(remove){if(next[t.id]!==undefined){delete next[t.id];count--;}}
      else if(count<500&&next[t.id]===undefined){next[t.id]=t.url;count++;}
    }
    return next;
  });}
  function sortHeader(key:Sort,label:string){return <th scope="col" aria-sort={sort===key?(direction==="asc"?"ascending":"descending"):undefined}><button type="button" className="pro-sort" onClick={()=>changeSort(key)} aria-label={"Сортировать "+label}>{label}<span aria-hidden="true">{sort===key?(direction==="asc"?"↑":"↓"):"↕"}</span></button></th>;}
  function cell(t:Task,key:Column){switch(key){case "kind":return kinds[t.kind]||t.kind;case "http":return <Http code={t.http_status}/>;case "state":return <span className={"status "+t.state}><i/>{states[t.state]??t.state}</span>;case "rendering":return t.render_status?(renders[t.render_status]??t.render_status):"—";case "attempts":return t.attempts??"—";case "reason":return t.reason||"—";case "title":return t.title||"—";}}
  const filtered=kind!=="page"||!!state||!!query||http!=="all"||rendering!=="all"||searchBy!=="url";
  const tableWidth=40+widths.url+columns.reduce((a,k)=>a+widths[k],0);
  return <section id="result-explorer" tabIndex={-1} className="panel nexus-explorer">
    <div className="panel-head"><div><span className="nexus-kicker nexus-light-kicker">SITE EXPLORER</span><h2>URL и наблюдения</h2></div><button type="button" className="secondary" onClick={()=>setRefresh(x=>x+1)}>Обновить</button></div>
    {["finished","partial","stopped","imported"].includes(run.state)&&run.coverage?.rendering==="isolated_javascript"&&
      <RenderDiagnostics key={run.id} runId={run.id} onOpenTask={id=>openInspector(id,document.activeElement instanceof HTMLElement?document.activeElement:null)}/>}
    <div className="pro-explorer-toolbar"><div className="pro-filter-presets"><button type="button" className="secondary" onClick={()=>applyFilters(defaultFilters)}>Все страницы</button><button type="button" className="secondary" onClick={()=>applyFilters({...defaultFilters,http:"4xx"})}>4xx</button><button type="button" className="secondary" onClick={()=>applyFilters({...defaultFilters,http:"3xx"})}>Редиректы</button><button type="button" className="secondary" onClick={()=>applyFilters({...defaultFilters,rendering:"partial"})}>Частичный DOM</button></div><ColumnSettings columns={columns} widths={widths} onColumns={setColumns} onWidths={setWidths}/></div>
    <div className="nexus-explorer-tools">
      <input aria-label="Поиск URL" placeholder={searchBy==="title"?"Поиск по Title":searchBy==="both"?"URL или Title":"Поиск по адресу"} value={query} maxLength={512} onChange={e=>{setQuery(e.target.value);reset();}}/>
      <select aria-label="Область поиска" value={searchBy} onChange={e=>{setSearchBy(e.target.value as Filters["searchBy"]);reset();}}><option value="url">По URL</option><option value="title">По Title</option><option value="both">URL и Title</option></select>
      <select aria-label="Тип задачи" value={kind} onChange={e=>{setKind(e.target.value);reset();}}>{Object.entries(kinds).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <select aria-label="HTTP-статус" value={http} onChange={e=>{setHttp(e.target.value);reset();}}><option value="all">Все HTTP</option>{httpFilters.filter(v=>v!=="all"&&v!=="none").map(v=><option key={v} value={v}>{v}</option>)}<option value="none">Нет HTTP-кода</option></select>
      <select aria-label="Состояние" value={state} onChange={e=>{setState(e.target.value);reset();}}><option value="">Все состояния</option>{Object.entries(states).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <select aria-label="Результат рендеринга" value={rendering} onChange={e=>{setRendering(e.target.value);reset();}}><option value="all">Весь рендеринг</option>{Object.entries(renders).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
      <button type="button" className="secondary" disabled={!filtered} onClick={()=>applyFilters(defaultFilters)}>Сбросить</button>
    </div>
    <div className="pro-explorer-toolbar"><SavedViews views={views} activeId={activeView} onApply={applyView} onSave={saveView} onDelete={id=>{setViews(old=>old.filter(v=>v.id!==id));setActiveView("");}}/>{viewDirty&&<span className="muted small">Вид изменён</span>}<div className="actions pro-grid-options"><label className="pro-sort-select">Сортировка<select aria-label="Сортировка URL" value={sort+":"+direction} onChange={e=>{const [key,dir]=e.target.value.split(":");setSort(key as Sort);setDirection(dir as Direction);reset();}}>{Object.entries(sortLabels).flatMap(([key,label])=>["asc","desc"].map(dir=><option key={key+dir} value={key+":"+dir}>{label} · {dir==="asc"?"↑":"↓"}</option>))}</select></label><label className="pro-sort-select">Строк<select aria-label="Размер страницы" value={pageSize} onChange={e=>{setPageSize(+e.target.value as 50|100|200);reset();}}>{[50,100,200].map(n=><option value={n} key={n}>{n}</option>)}</select></label></div></div>
    <div className="pro-explorer-toolbar pro-selection-bar"><span role="status" className="muted small">Выбрано: {selectedUrls.length} / 500{capReached&&" · достигнут лимит"}</span><div className="actions"><button type="button" className="secondary" disabled={!selectedUrls.length} onClick={()=>void navigator.clipboard.writeText(selectedUrls.join("\n")).then(()=>setCopyStatus("Скопировано: "+selectedUrls.length)).catch(()=>setCopyStatus("Буфер обмена недоступен."))}>Копировать URL ({selectedUrls.length})</button><button type="button" className="secondary" disabled={!selectedUrls.length} onClick={()=>saveBlob(new Blob([selectedUrls.join("\n")+"\n"],{type:"text/plain;charset=utf-8"}),"selected-urls.txt")}>Скачать TXT</button><button type="button" className="link-button" disabled={!selectedUrls.length} onClick={()=>setChecked({})}>Снять выбор</button><span role="status" className="muted small">{copyStatus}</span></div></div>
    <div className="nexus-explorer-summary"><span>Сохранённые данные · до {pageSize} строк · страница {previous.length+1}</span><span role="status">{loading?"Загрузка…":error?"Ошибка чтения":data.tasks.length+" записей"+(data.has_more?" · есть ещё":"")}</span></div>
    {error&&<p role="alert" className="error">{error}</p>}
    {!["finished","partial","stopped","imported"].includes(run.state)&&sort!=="id"&&<p className="notice small">При активном обходе значения сортировки могут меняться. Для фиксированного порядка используй сортировку по порядку обхода.</p>}
    <div className={"pro-explorer-split "+(selected!==null?"has-inspector":"")} style={{"--inspector-width":inspectorWidth+"%"} as React.CSSProperties}>
    <div className="pro-table-pane"><div ref={gridRef} className="table-wrap nexus-url-table pro-data-grid" tabIndex={0} role="region" aria-label="Таблица наблюдений URL" aria-busy={loading}><table ref={tableRef} className="pro-fixed-grid" style={{"--url-width":widths.url+"px",width:tableWidth,minWidth:tableWidth} as React.CSSProperties}><colgroup><col style={{width:40}}/><col style={{width:widths.url}}/>{columns.map(k=><col key={k} style={{width:widths[k]}}/>)}</colgroup><thead><tr><th scope="col" className="pro-select-cell"><PageCheckbox all={allPage} some={somePage} removeAtCap={removeAtCap} disabled={loading||!data.tasks.length||(capReached&&!somePage)} onChange={togglePage}/></th>{sortHeader("url","URL")}{columns.map(k=><React.Fragment key={k}>{sortHeader(k,columnLabels[k])}</React.Fragment>)}</tr></thead><tbody>
      {data.tasks.map(t=><tr key={t.id} className={selected===t.id?"nexus-selected-row":""}><td className="pro-select-cell"><input type="checkbox" aria-label={"Выбрать "+t.url} checked={checked[t.id]!==undefined} disabled={checked[t.id]===undefined&&selectedUrls.length>=500} onChange={()=>setChecked(old=>{const next={...old};if(next[t.id]!==undefined)delete next[t.id];else if(Object.keys(next).length<500)next[t.id]=t.url;return next;})}/></td><td className="url"><button ref={el=>{if(el)rowLinks.current.set(t.id,el);else rowLinks.current.delete(t.id);}} type="button" className="link-button" aria-current={selected===t.id?"true":undefined} onKeyDown={e=>{if(["ArrowDown","ArrowUp","Home","End"].includes(e.key)){e.preventDefault();pageFocus(t.id,e.key);}}} onClick={e=>openInspector(t.id,e.currentTarget,t.id)} aria-expanded={selected===t.id} aria-controls={selected===t.id?"result-explorer-detail":undefined}>{t.url}</button></td>{columns.map(k=><td key={k} className={"pro-col-"+k}>{cell(t,k)}</td>)}</tr>)}
    </tbody></table></div>
    {!data.tasks.length&&!error&&<div className="empty">{loading?"Загрузка…":"Нет наблюдений по выбранному фильтру."}</div>}
    <div className="pager"><span className="muted">Вся выборка · по {pageSize} строк · выбор до 500 URL</span><button type="button" className="secondary" disabled={!previous.length||loading} onClick={()=>changePage(previous[previous.length-1],previous.slice(0,-1))}>Назад</button><button type="button" className="secondary" disabled={!data.has_more||loading} onClick={()=>changePage(data.next_after_id,[...previous,cursor])}>Далее</button></div>
    </div>
    {selected!==null&&<section ref={inspectorRef} id="result-explorer-detail" tabIndex={-1} aria-labelledby="url-inspector-heading" className="detail nexus-explorer-detail"><div className="panel-head"><h3 id="url-inspector-heading">Карточка URL · сохранённые данные</h3><button className="link-button" onClick={clearInspector}>Закрыть</button></div><label className="pro-inspector-size">Ширина инспектора · {inspectorWidth}%<input aria-label="Ширина инспектора URL" type="range" min="32" max="65" value={inspectorWidth} onChange={e=>setInspectorWidth(+e.target.value)}/></label>
      {detailLoading&&<p role="status">Загрузка URL…</p>}{detailError&&<p role="alert" className="error">{detailError}</p>}
      {detail!==null&&<><URLInspector detail={detail}/><SiteGraph key={selected} runId={run.id} taskId={selected} onSelect={id=>openInspector(id)}/></>}
    </section>}
    </div>
  </section>;
}
