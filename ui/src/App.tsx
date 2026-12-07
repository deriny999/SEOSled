import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, download, requestId, ApiError } from "./api";
import {FindingsPanel,ProfessionalExports} from "./FindingsPanel";
import {CompareStudio} from "./nexus/CompareStudio";
import {MissionControl} from "./nexus/MissionControl";
import {GraphStudio} from "./nexus/GraphStudio";
import {SiteExplorer,type ExplorerFilterFocus} from "./nexus/SiteExplorer";
import {SEOHealth,type HealthFocus} from "./nexus/SEOHealth";
import type { Analysis, Backup, Comparison, Config, Info, Jobs, Project, Run, Site } from "./types";

import {BrandMark,VisualIcon,WorkspaceOverview} from "./visual/WorkspaceVisual";

import {AppearanceSettings,CommandPalette,ResultSection,UI_VERSION,usePreference} from "./visual/ProfessionalControls";

type Screen = "overview" | "projects" | "jobs" | "results" | "compare" | "settings";
const names: Record<Screen,string> = {overview:"Обзор",projects:"Проекты",jobs:"Задания",results:"Результаты",compare:"Сравнение",settings:"Настройки"};
const screenSubtitles:Record<Screen,string>={
  overview:"Сводка проектов, истории аудитов и активных заданий.",
  projects:"Управление сайтами, параметрами сканирования и историей.",
  jobs:"Очередь обходов, анализов и сравнений.",
  results:"Технические наблюдения и аналитика выбранного обхода.",
  compare:"Сопоставление сохранённых снимков сайта.",
  settings:"Локальное хранилище, резервное копирование и параметры среды."
};
const navGroups:{title:string;items:Screen[]}[]=[
  {title:"РАБОЧЕЕ ПРОСТРАНСТВО",items:["overview","projects","jobs"]},
  {title:"SEO-АНАЛИТИКА",items:["results","compare"]},
  {title:"СИСТЕМА",items:["settings"]}
];
const stateNames: Record<string,string> = {
  queued:"В очереди",running:"Выполняется",pause_requested:"Приостановка",stop_requested:"Завершение",
  stop_queued:"Ожидает завершения",paused:"Пауза",interrupted:"Прерван",finalizing:"Сохранение снимка",
  finished:"Завершён",partial:"Частичный снимок",stopped:"Остановлен",imported:"Импортирован",
  import_failed:"Ошибка импорта",publication_error:"Ошибка публикации",
  ready:"Готов",failed:"Ошибка",done:"Обработан",pending:"Ожидает",leased:"В работе",skipped:"Пропущен",
};
const profiles: Record<string,string> = {quick:"Быстрый",standard:"Стандартный",deep:"Глубокий"};
const kinds:Record<string,string> = {all:"Все типы",page:"Страницы",asset:"Ресурсы",sitemap:"Sitemap",robots:"Robots.txt"};
const issueLabels: Record<string,string> = {
  broken_404:"Ссылки на 404",gone_410:"Ссылки на 410",redirects:"Редиректы",server_errors:"Ошибки сервера",
  access_errors:"Ограничения доступа",other_client_errors:"Другие 4xx",network_errors:"Сетевые ошибки",
  title_missing:"Нет Title",title_empty:"Пустой Title",description_missing:"Нет Description",h1_missing:"Нет H1",
  canonical_missing:"Нет canonical (рекомендация)",canonical_conflicting_targets:"Конфликт canonical",
  eligible:"Допустимые по признакам",blocked:"Заблокированы",ineligible:"Ограничены",unknown:"Неизвестно",
  alternate:"Другая предпочтительная URL",conditional:"Условно",
};
const isSealed=(r:Run)=>["finished","partial","stopped","imported"].includes(r.state)&&!!r.snapshot_sha256;
const dt=(value?:number|null)=>value?new Date(value*1000).toLocaleString("ru-RU",{dateStyle:"short",timeStyle:"short"}):"—";
const n=(value?:number|null)=>typeof value==="number"?value.toLocaleString("ru-RU"):"—";
const duration=(s?:number|null)=>s==null?"—":s<60?Math.round(s)+" с":s<3600?Math.round(s/60)+" мин":(s/3600).toFixed(1)+" ч";
const size=(b:number)=>b>=1024**3?(b/1024**3).toFixed(1)+" ГиБ":(b/1024**2).toFixed(1)+" МиБ";
const textLabel=(v:string)=>issueLabels[v]||v.replaceAll("_"," ");
function Status({state}:{state:string}) {return <span className={"status "+state}><i/>{stateNames[state]||state}</span>;}
function Empty({children}:{children:ReactNode}) {return <div className="empty">{children}</div>;}
function Metric({label,value}:{label:string;value:ReactNode}) {return <div className="metric"><small>{label}</small><strong>{value}</strong></div>;}
function Section({title,aside,children,id}:{title:string;aside?:ReactNode;children:ReactNode;id?:string}) {return <section id={id} tabIndex={id?-1:undefined} className="panel"><div className="panel-head"><h2>{title}</h2>{aside}</div>{children}</section>;}
type ResultView="overview"|"health"|"issues"|"explorer"|"graph"|"reports"|"sessions";
const resultLabels:Record<ResultView,string>={overview:"Обход",health:"SEO Health",issues:"Находки",explorer:"URL",graph:"Site Graph",reports:"Отчёты",sessions:"История"};
const resultIds:Record<ResultView,string>={overview:"result-overview",health:"result-analysis",issues:"result-issues",explorer:"result-explorer",graph:"result-graph",reports:"result-reports",sessions:"result-sessions"};
function ResultNavigator({sealed,issues,active,onChange}:{sealed:boolean;issues:boolean;active:ResultView;onChange:(v:ResultView)=>void}){
  const entries:ResultView[]=["overview",...(sealed?["health" as const]:[]),...(issues?["issues" as const]:[]),"explorer",...(sealed?["graph" as const,"reports" as const]:[]),"sessions"];
  return <nav className="nexus-result-nav pro-result-nav" aria-label="Разделы результатов"><span>СНИМОК</span>{entries.map(k=><button key={k} type="button" aria-current={active===k?"page":undefined} onClick={()=>onChange(k)}>{resultLabels[k]}</button>)}</nav>;
}
function Button({children,onClick,secondary=false,disabled=false}:{children:ReactNode;onClick:()=>void;secondary?:boolean;disabled?:boolean}) {return <button className={secondary?"secondary":"primary"} onClick={onClick} disabled={disabled}>{children}</button>;}

function RunActions({run,control,busy}:{run:Run;control:(run:Run,action:string,options?:Record<string,number|null>)=>void;busy:boolean}) {
  if(run.engine_blocked)return <p className="notice small">Обход создан движком {run.engine_version}. Продолжение и завершение новым движком заблокированы. Используй прежнюю версию на отдельной копии или начни новый обход.</p>;
  return <div className="actions">
    {["queued","running"].includes(run.state)&&<Button secondary disabled={busy} onClick={()=>control(run,"pause")}>Пауза</Button>}
    {["paused","interrupted"].includes(run.state)&&<Button disabled={busy} onClick={()=>control(run,"resume")}>Продолжить</Button>}
    {["queued","paused","interrupted","running","pause_requested"].includes(run.state)&&<Button secondary disabled={busy} onClick={()=>{if(confirm("Завершить этот обход и сохранить доступные данные? После запечатывания продолжение создаётся новым запуском."))control(run,"finish");}}>Завершить</Button>}
    {["queued","stop_queued"].includes(run.state)&&<Button secondary disabled={busy} onClick={()=>control(run,"prioritize")}>В начало очереди</Button>}
  </div>;
}

function CrawlForm({site,busy,onSave,onStart}:{site:Site;busy:boolean;onSave:(c:Config)=>void;onStart:(c:Config)=>void}) {
  const [config,setConfig]=useState<Config>(()=>({...site.defaults}));
  const [entry,setEntry]=useState(site.defaults.entry_urls.join("\n"));
  const [maps,setMaps]=useState(site.defaults.sitemap_urls.join("\n"));
  const [dataUrls,setDataUrls]=useState((site.defaults.render_data_urls||[]).join("\n"));
  const [scriptDataUrls,setScriptDataUrls]=useState((site.defaults.render_script_data_urls||[]).join("\n"));
  const [svgDataUrls,setSvgDataUrls]=useState((site.defaults.render_svg_data_urls||[]).join("\n"));
  const [expanded,setExpanded]=useState(false);
  const [fileError,setFileError]=useState("");
  const set=<K extends keyof Config>(key:K,value:Config[K])=>setConfig(c=>({...c,[key]:value}));
  const final=():Config=>({...config,max_document_bytes:config.rendering==="javascript"?2*1024*1024:config.max_document_bytes??2*1024*1024,concurrency:config.rendering==="javascript"||(config.max_document_bytes??0)>2*1024*1024?Math.min(2,config.concurrency??1):config.concurrency??1,entry_urls:entry.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),sitemap_urls:config.mode==="list"?[]:maps.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),probe_sitemap:config.mode==="list"?false:config.probe_sitemap,
    render_data_urls:dataUrls.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),render_script_data_urls:scriptDataUrls.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),render_svg_data_urls:svgDataUrls.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)});
  async function loadList(file?:File) {
    if(!file)return;
    setFileError("");
    try {
      if(file.size>8*1024*1024)throw Error("Файл больше 8 МиБ.");
      let source=(await file.text()).replace(/^\uFEFF/,"");
      if(file.name.toLowerCase().endsWith(".csv")){
        // CSV URL / Address column; supports quoted cells and escaped quotes.
        const rows:string[][]=[];let row:string[]=[],cell="",quoted=false;
        for(let i=0;i<source.length;i++){const c=source[i];if(c==='"'){if(quoted&&source[i+1]==='"'){cell+='"';i++;}else quoted=!quoted;}else if(!quoted&&(c===","||c==="\n")){row.push(cell.replace(/\r$/,""));cell="";if(c==="\n"){rows.push(row);row=[];}}else cell+=c;}
        if(quoted)throw Error("Незакрытая CSV-кавычка.");
        if(row.length||cell){row.push(cell.replace(/\r$/,""));rows.push(row);}
        const column=rows[0]?.findIndex(x=>["url","address"].includes(x.trim().toLowerCase()))??-1;
        if(column<0)throw Error("Нужен столбец URL или Address.");
        source=rows.slice(1).map(r=>r[column]||"").join("\n");
      }
      setEntry(source.split(/\r?\n/).filter(x=>x.trim()&&!x.trim().startsWith("#")).join("\n"));
    }catch(e){setFileError(e instanceof Error?e.message:String(e));}
  }
  return <form onSubmit={e=>{e.preventDefault();onStart(final());}}>
    <div className="form-grid">
      <label>Режим обхода<select value={config.mode} onChange={e=>set("mode",e.target.value as Config["mode"])}><option value="spider">Spider — сайт</option><option value="list">List — список URL</option></select></label>
      <label>Рендеринг<select aria-label="Рендеринг" value={config.rendering||"static"} onChange={e=>setConfig(c=>({...c,rendering:e.target.value as Config["rendering"],max_document_bytes:e.target.value==="javascript"?2*1024*1024:c.max_document_bytes??2*1024*1024,render_strategy:e.target.value==="javascript"?c.render_strategy??"full":"full",concurrency:e.target.value==="javascript"?Math.min(2,c.concurrency??1):c.concurrency??1}))}><option value="static">Статический HTML</option><option value="javascript">JavaScript — изолированный DOM</option></select></label>
      <label>Лимит HTML-документа<select aria-label="Лимит HTML-документа" disabled={config.rendering==="javascript"} value={config.rendering==="javascript"?2*1024*1024:config.max_document_bytes??2*1024*1024} onChange={e=>{const n=Number(e.target.value);setConfig(c=>({...c,max_document_bytes:n,concurrency:n>2*1024*1024?Math.min(2,c.concurrency??1):c.concurrency??1}));}}>{[2,4,8].map(n=><option key={n} value={n*1024*1024}>{n} МиБ{n===2?" — стандарт":" — расширенный"}</option>)}</select></label>
      <label>Профиль анализа<select value={config.analysis_profile} onChange={e=>set("analysis_profile",e.target.value as Config["analysis_profile"])}>{Object.entries(profiles).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <label>Общий лимит задач<input type="number" min="7" max="5000000" required value={config.max_discovered} onChange={e=>set("max_discovered",Number(e.target.value))}/></label>
      <label>Параллельные задания (эксперимент)<select aria-label="Параллельные HTTP-задания" value={config.rendering==="javascript"||(config.max_document_bytes??0)>2*1024*1024?Math.min(2,config.concurrency??1):config.concurrency??1} onChange={e=>set("concurrency",Number(e.target.value))}>{(config.rendering==="javascript"||(config.max_document_bytes??0)>2*1024*1024?[1,2]:[1,2,3,4,5,6,7,8]).map(n=><option key={n} value={n}>{n===1?"1 — последовательный":n+" — конкурентный"}</option>)}</select></label>
      <label>Интервал, секунд<input type="number" min="0.1" max="120" step="0.05" required value={config.request_interval} onChange={e=>set("request_interval",Number(e.target.value))}/></label>
    </div>
    <div className="checks"><label><input type="checkbox" checked={config.resources} onChange={e=>set("resources",e.target.checked)}/> Изображения, CSS, JS</label><label><input type="checkbox" checked={config.canonical_targets} onChange={e=>set("canonical_targets",e.target.checked)}/> Проверять canonical-цели</label>{config.mode==="spider"&&<label><input type="checkbox" checked={config.probe_sitemap} onChange={e=>set("probe_sitemap",e.target.checked)}/> Искать sitemap.xml</label>}</div>
    <p className="notice small">{config.rendering==="javascript"?(config.render_strategy==="adaptive"?"JavaScript: выборочный изолированный DOM по сигналам исходного HTML.":"JavaScript: каждая HTML-страница обрабатывается в изолированном Chromium.")+" Внешние и неподдерживаемые зависимости блокируются. Неполный DOM не считается полной проверкой.":"Статический HTML."} Один разрешённый origin · robots.txt соблюдается. {(config.concurrency??1)>1?"Параллельные задания используют общий интервал выдачи запросов, а не отдельный лимит на каждый поток. После 429/503 новые задания ждут Retry-After; уже отправленные запросы завершаются.":""}</p>
    {(config.max_document_bytes??0)>2*1024*1024&&config.rendering!=="javascript"&&<p className="notice small">Расширенный лимит: только статический HTML, не более двух параллельных заданий. Лимит фиксируется для нового обхода; потребление памяти выше. Размер robots.txt, ресурсов и DOM не увеличивается.</p>}
    {config.rendering==="javascript"&&<div className="advanced"><label>Стратегия JavaScript<select aria-label="Стратегия JavaScript" value={config.render_strategy??"full"} onChange={e=>set("render_strategy",e.target.value as Config["render_strategy"])}><option value="full">Полный обход DOM</option><option value="adaptive">Выборочный DOM — эксперимент</option></select></label>{config.render_strategy==="adaptive"&&<p className="notice small">Страницы без обнаруженных сигналов выполнения сохраняются как исходный HTML. DOM для них не проверен, результаты могут содержать UNKNOWN. Не использовать как эквивалент полного JS-аудита.</p>}<div className="form-grid">
      <label>Дедлайн рендеринга, секунд<input type="number" min="1" max="180" value={config.render_timeout??60} onChange={e=>set("render_timeout",+e.target.value)}/></label>
      <label>Ожидание DOM, секунд<input type="number" min="0" max="10" step=".25" value={config.render_wait??1} onChange={e=>set("render_wait",+e.target.value)}/></label>
      <label>Зависимостей на страницу<input type="number" min="0" max="100" value={config.render_max_requests??40} onChange={e=>set("render_max_requests",+e.target.value)}/></label></div>
      <label>Разрешённые точные JSON GET URL (необязательно, по одному в строке)<textarea rows={2} value={dataUrls} onChange={e=>setDataUrls(e.target.value)} placeholder="/api/public-data"/></label>
      <label>Разрешённые JS-файлы для fetch/XHR GET (эксперимент, точные URL)<textarea rows={2} value={scriptDataUrls} onChange={e=>setScriptDataUrls(e.target.value)} placeholder="/scripts/public-module.js"/></label>
      <label>Разрешённые SVG-файлы для fetch/XHR GET (эксперимент, точные URL)<textarea rows={2} value={svgDataUrls} onChange={e=>setSvgDataUrls(e.target.value)} placeholder="/maps/diagram.svg"/></label>
      <p className="muted small">Только явно разрешённые адреса того же origin, без авторизации и изменений состояния. SVG — ограниченный XML без DTD; JS — только .js/.mjs с подходящим MIME; не добавляй endpoints выполнения действий. Все остальные fetch/XHR блокируются. Изменение списка требует нового обхода.</p></div>}
    {config.mode==="list"&&<><label>Адреса для проверки<textarea rows={5} required value={entry} onChange={e=>setEntry(e.target.value)} placeholder="/page-1&#10;/page-2"/></label><label>Импорт TXT или CSV<input type="file" accept=".txt,.csv" onChange={e=>void loadList(e.target.files?.[0])}/></label>{fileError&&<p className="error">{fileError}</p>}</>}
    <button type="button" className="link-button" onClick={()=>setExpanded(x=>!x)}>{expanded?"Скрыть":"Расширенные настройки"}</button>
    {expanded&&<div className="advanced">
      {config.mode==="spider"&&<><label>Приоритетные URL<textarea rows={3} value={entry} onChange={e=>setEntry(e.target.value)}/></label><label>XML-карты<textarea rows={2} value={maps} onChange={e=>setMaps(e.target.value)}/></label></>}
      <div className="form-grid">
        <label>Лимит страниц (0 — нет отдельного)<input type="number" min="0" max="5000000" value={config.max_pages||0} onChange={e=>set("max_pages",+e.target.value||null)}/></label>
        <label>Лимит ресурсов (0 — нет отдельного)<input type="number" min="0" max="5000000" value={config.max_assets||0} onChange={e=>set("max_assets",+e.target.value||null)}/></label>
        <label>Таймаут, секунд<input type="number" min="1" max="120" value={config.timeout_seconds} onChange={e=>set("timeout_seconds",+e.target.value)}/></label>
        <label>Повторы<input type="number" min="1" max="10" value={config.max_attempts} onChange={e=>set("max_attempts",+e.target.value)}/></label>
        <label>Запросов за сеанс<input type="number" min="1" max="10000000" value={config.max_requests} onChange={e=>set("max_requests",+e.target.value)}/></label>
        <label>Секунд за сеанс<input type="number" min="1" max="604800" value={config.max_seconds} onChange={e=>set("max_seconds",+e.target.value)}/></label>
      </div>
      <div className="checks"><label><input type="checkbox" checked={config.page_first} onChange={e=>set("page_first",e.target.checked)}/> Страницы прежде ресурсов</label><label><input type="checkbox" checked={config.reuse_connections} onChange={e=>set("reuse_connections",e.target.checked)}/> Переиспользовать соединения</label><label><input type="checkbox" checked={config.reuse_responses} onChange={e=>set("reuse_responses",e.target.checked)}/> Переиспользовать ответы</label></div>
    </div>}
    <div className="actions"><button className="primary" disabled={busy}>Запустить новый обход</button><button type="button" className="secondary" disabled={busy} onClick={()=>onSave(final())}>Сохранить настройки сайта</button></div>
  </form>;
}

export default function App() {
  const [screen,setScreen]=useState<Screen>("overview");
  const [projectQuery,setProjectQuery]=useState("");
  const [resultView,setResultView]=useState<ResultView>("overview");
  const [commandOpen,setCommandOpen]=useState(false);
  const [theme,setTheme]=usePreference("theme",["light","dark","system"] as const,"light");
  const [sidebarMode,setSidebarMode]=usePreference("sidebar",["expanded","collapsed"] as const,"expanded");
  const [density,setDensity]=usePreference("density",["comfortable","compact"] as const,"compact");
  const focusResult=useRef(false);
  function navigateResult(view:ResultView){focusResult.current=true;setResultView(view);setScreen("results");}
  useEffect(()=>{const media=matchMedia("(prefers-color-scheme: dark)");const apply=()=>{document.documentElement.dataset.theme=theme==="system"?(media.matches?"dark":"light"):theme;};apply();media.addEventListener("change",apply);return()=>media.removeEventListener("change",apply);},[theme]);
  useEffect(()=>{document.documentElement.dataset.density=density;},[density]);
  useEffect(()=>{function key(e:KeyboardEvent){if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();setCommandOpen(v=>!v);}}window.addEventListener("keydown",key);return()=>window.removeEventListener("keydown",key);},[]);
  useEffect(()=>{if(screen==="results"&&focusResult.current){focusResult.current=false;window.scrollTo({top:0,behavior:"instant"});document.getElementById(resultIds[resultView])?.focus({preventScroll:true});}},[resultView,screen]);
  useEffect(()=>{window.scrollTo({top:0,behavior:"instant"});},[screen]);
  const [projects,setProjects]=useState<Project[]>([]);
  const [jobs,setJobs]=useState<Jobs>({runs:[],analyses:[],comparisons:[]});
  const [info,setInfo]=useState<Info>();
  const [projectId,setProjectId]=useState(""),[siteId,setSiteId]=useState(""),[runId,setRunId]=useState("");
  const [history,setHistory]=useState<Run[]>([]),[moreHistory,setMoreHistory]=useState(false);
  const [run,setRun]=useState<Run>();
  const [analId,setAnalId]=useState(""),[newProfile,setNewProfile]=useState("standard");
  const [healthFocus,setHealthFocus]=useState<HealthFocus>();
  const [explorerFocus,setExplorerFocus]=useState<{runId:string;id:number;sequence:number}>();
  const [explorerFilterFocus,setExplorerFilterFocus]=useState<ExplorerFilterFocus&{runId:string}>();
  const runRef=useRef<Run|undefined>(undefined);
  runRef.current=run;
  const [comparisons,setComparisons]=useState<Comparison[]>([]);
  const [comparisonId,setComparisonId]=useState("");
  const comparisonSite=useRef(siteId);
  comparisonSite.current=siteId;
  const selectedComparison=comparisons.find(c=>c.id===comparisonId)||comparisons[0];
  const [before,setBefore]=useState(""),[after,setAfter]=useState("");
  const [backups,setBackups]=useState<Backup[]>([]);
  const [error,setError]=useState(""),[notice,setNotice]=useState(""),[busy,setBusy]=useState(false),[authError,setAuthError]=useState(false);
  const [pName,setPName]=useState(""),[sName,setSName]=useState(""),[seed,setSeed]=useState("");
  const [newLimit,setNewLimit]=useState(25000),[newInterval,setNewInterval]=useState(1.05);
  const [newPages,setNewPages]=useState(0),[newAssets,setNewAssets]=useState(0);
  const busyRef=useRef(false);
  const pendingStart=useRef<{signature:string;id:string}|null>(null);
  const project=projects.find(p=>p.id===projectId);
  const site=project?.sites.find(s=>s.id===siteId);
  const selectedAnalysis=run?.analyses?.find(a=>a.id===analId)||run?.analyses?.find(a=>a.state==="ready");
  useEffect(()=>{if(run&&((["health","graph","reports"].includes(resultView)&&!isSealed(run))||(resultView==="issues"&&!(selectedAnalysis?.state==="ready"&&selectedAnalysis.summary?.findings))))setResultView("overview");},[run?.id,run?.state,resultView,selectedAnalysis?.id,selectedAnalysis?.state]);
  const reportError=useCallback((e:unknown)=>{
    if(e instanceof ApiError&&e.status===401)setAuthError(true);
    setError(e instanceof Error?e.message:String(e));
  },[]);
  const refreshProjects=useCallback(async()=>setProjects(await api<Project[]>("/projects")),[]);
  const refreshJobs=useCallback(async()=>setJobs(await api<Jobs>("/jobs")),[]);
  const refreshHistory=useCallback(async()=>{
    if(!siteId)return;
    const result=await api<{runs:Run[];has_more:boolean}>("/sites/"+siteId+"/runs");
    if(comparisonSite.current===siteId){setHistory(result.runs);setMoreHistory(result.has_more);}
  },[siteId]);
  const selectedRunId=useRef(runId);
  selectedRunId.current=runId;
  const refreshRun=useCallback(async()=>{if(runId){const next=await api<Run>("/runs/"+runId);if(selectedRunId.current===runId)setRun(next);}},[runId]);
  const refreshComparisons=useCallback(async()=>{if(siteId){const rows=await api<Comparison[]>("/sites/"+siteId+"/comparisons");if(comparisonSite.current===siteId)setComparisons(rows);}},[siteId]);
  const refreshBackups=useCallback(async()=>setBackups(await api<Backup[]>("/backups")),[]);
  useEffect(()=>{
    let alive=true;
    Promise.all([api<Info>("/info"),api<Project[]>("/projects"),api<Jobs>("/jobs")]).then(([i,p,j])=>{if(alive){setInfo(i);setProjects(p);setJobs(j);}}).catch(reportError);
    return()=>{alive=false;};
  },[reportError]);
  useEffect(()=>{
    if(authError)return;
    let alive=true,fetching=false,lastInfo=0,lastRun=0,lastCompare=0,hadWork=false;
    const controller=new AbortController();
    const get=<T,>(path:string)=>api<T>(path,"GET",undefined,controller.signal);
    async function poll(force=false){
      if(fetching||document.hidden)return;
      fetching=true;
      try{
        const j=await get<Jobs>("/jobs");
        if(!alive)return;
        setJobs(j);
        const working=j.runs.some(r=>!r.engine_blocked&&["queued","running","pause_requested","stop_requested","finalizing","stop_queued"].includes(r.state))||j.analyses.some(a=>!a.engine_blocked&&["queued","running"].includes(a.state))||j.comparisons.some(c=>!c.engine_blocked&&["queued","running"].includes(c.state));
        const justFinished=hadWork&&!working;hadWork=working;
        const now=performance.now();
        const refreshInfo=force||!lastInfo||working||now-lastInfo>=15000;
        const activeRun=runRef.current;
        const refreshActiveRun=screen==="results"&&!!runId&&(force||!lastRun||!activeRun||!isSealed(activeRun)||working||justFinished||activeRun.analyses?.some(a=>["queued","running"].includes(a.state))||now-lastRun>=15000);
        const refreshComparison=screen==="compare"&&!!siteId&&(force||!lastCompare||working||justFinished||now-lastCompare>=15000);
        await Promise.all([
          refreshInfo?get<Info>("/info").then(i=>{if(alive){setInfo(i);lastInfo=now;}}):Promise.resolve(),
          refreshActiveRun?get<Run>("/runs/"+runId).then(r=>{if(alive&&selectedRunId.current===runId){setRun(r);lastRun=now;}}):Promise.resolve(),
          refreshComparison?get<Comparison[]>("/sites/"+siteId+"/comparisons").then(rows=>{if(alive&&comparisonSite.current===siteId){setComparisons(rows);lastCompare=now;}}):Promise.resolve()
        ]);
      }catch(e){if(alive)reportError(e);}finally{fetching=false;}
    }
    const onVisibility=()=>{if(!document.hidden)void poll(true);};
    document.addEventListener("visibilitychange",onVisibility);
    const id=setInterval(()=>void poll(),2200);
    return()=>{alive=false;controller.abort();clearInterval(id);document.removeEventListener("visibilitychange",onVisibility);};
  },[authError,screen,siteId,runId,reportError]);
  useEffect(()=>{if(screen==="projects"||screen==="overview"||screen==="results"){void refreshProjects().catch(reportError);void refreshHistory().catch(reportError);}if(screen==="compare"){void refreshHistory().catch(reportError);void refreshComparisons().catch(reportError);}if(screen==="settings"){void refreshBackups().catch(reportError);}},[screen,siteId,refreshProjects,refreshHistory,refreshComparisons,refreshBackups,reportError]);
  useEffect(()=>{setComparisons([]);setComparisonId("");setBefore("");setAfter("");setHistory([]);setMoreHistory(false);},[siteId]);
  useEffect(()=>{let active=true;setRun(undefined);setAnalId("");if(runId)void api<Run>("/runs/"+runId).then(r=>{if(active){setRun(r);setNewLimit(r.config.max_discovered);setNewInterval(r.config.request_interval);setNewPages(r.config.max_pages||0);setNewAssets(r.config.max_assets||0);}}).catch(e=>{if(active)reportError(e);});return()=>{active=false;};},[runId,reportError]);
  useEffect(()=>{if(!projectId&&projects.length){const p=projects.find(x=>!x.archived)||projects[0];setProjectId(p.id);if(p.sites.length)setSiteId(p.sites[0].id);}},[projects,projectId]);
  async function act(fn:()=>Promise<void>,message?:string){
    if(busyRef.current)return;busyRef.current=true;setBusy(true);setError("");setNotice("");
    try{await fn();if(message)setNotice(message);}catch(e){reportError(e);}finally{busyRef.current=false;setBusy(false);}
  }
  function chooseProject(p:Project){const next=p.sites[0]?.id||"";setProjectId(p.id);if(next!==siteId){setSiteId(next);setRunId("");}setScreen("projects");}
  function chooseSite(s:Site){if(s.id!==siteId){setSiteId(s.id);setRunId("");}setScreen("projects");}
  function openRun(r:Run){if(r.id!==runId){setResultView("overview");setHealthFocus(undefined);setExplorerFocus(undefined);setExplorerFilterFocus(undefined);}setRunId(r.id);if(r.site_id!==siteId){const p=projects.find(p=>p.sites.some(s=>s.id===r.site_id));if(p){setProjectId(p.id);setSiteId(r.site_id);}}setScreen("results");}
  function control(r:Run,action:string,options?:Record<string,number|null>){void act(async()=>{await api("/runs/"+r.id+"/control","POST",{action,options});await refreshJobs();if(runId===r.id)await refreshRun();},"Команда сохранена.");}
  function createRun(config?:Config,parent?:Run){
    const target=parent?.site_id||site?.id;if(!target)return;
    const signature=JSON.stringify({site_id:target,config,parent_id:parent?.id});
    if(pendingStart.current?.signature!==signature)pendingStart.current={signature,id:requestId()};
    const id=pendingStart.current.id;
    void act(async()=>{
      const result=await api<Run>("/runs","POST",{site_id:target,config,parent_id:parent?.id,request_id:id});
      pendingStart.current=null;await refreshProjects();await refreshJobs();openRun(result);
    },"Обход добавлен в очередь.");
  }
  const dl=(path:string,name:string)=>void act(()=>download(path,name));
  const sealedHistory=history.filter(isSealed);
  const activeJobs=jobs.runs.filter(r=>!r.engine_blocked&&["queued","running","pause_requested","stop_requested","finalizing","stop_queued"].includes(r.state)).length+jobs.analyses.filter(x=>!x.engine_blocked&&["queued","running"].includes(x.state)).length+jobs.comparisons.filter(x=>!x.engine_blocked&&["queued","running"].includes(x.state)).length;
  const query=projectQuery.trim().toLocaleLowerCase();
  const visibleProjects=projects.filter(p=>!query||p.name.toLocaleLowerCase().includes(query)||p.sites.some(s=>(s.name+" "+s.seed).toLocaleLowerCase().includes(query)));
  if(authError)return <main className="login"><h1>SEOSled</h1><p>Локальная сессия недоступна. Открой ссылку из окна запуска программы. Токен не сохраняется на сервере вне текущего сеанса.</p></main>;
  const commands=[...(Object.keys(names) as Screen[]).map(k=>({id:k,label:names[k],description:screenSubtitles[k],action:()=>setScreen(k)})),...(run?(["overview","explorer","sessions",...(isSealed(run)?["health","graph","reports"]:[]),...(selectedAnalysis?.state==="ready"&&selectedAnalysis.summary?.findings?["issues"]:[])] as ResultView[]).map(v=>({id:"result-"+v,label:resultLabels[v],description:"Выбранный снимок",action:()=>navigateResult(v)})):[]),{id:"density",label:density==="compact"?"Комфортная плотность":"Компактная плотность",action:()=>setDensity(density==="compact"?"comfortable":"compact")},{id:"theme",label:theme==="dark"?"Светлая тема":"Тёмная тема",action:()=>setTheme(theme==="dark"?"light":"dark")}];
  return <div className={"shell "+(sidebarMode==="collapsed"?"pro-sidebar-collapsed":"")}><CommandPalette open={commandOpen} onClose={()=>setCommandOpen(false)} commands={commands}/>
    <a className="pro-skip-link" href="#workspace-main" onClick={e=>{e.preventDefault();document.getElementById("workspace-main")?.focus();}}>Перейти к основному содержимому</a>
    <aside className="sidebar">
      <div className="brand"><BrandMark/><div className="pro-brand-text"><b>SEOSled</b><small>NEXUS WORKSPACE</small></div></div>
      <nav aria-label="Основная навигация">{navGroups.map(group=><div key={group.title} className="visual-nav-group"><div className="side-caption">{group.title}</div>{group.items.map(k=><button key={k} className={screen===k?"selected":""} aria-current={screen===k?"page":undefined} title={names[k]} onClick={()=>setScreen(k)}><span className="nav-icon"><VisualIcon name={k}/></span><span className="pro-nav-label">{names[k]}</span>{k==="jobs"&&activeJobs>0&&<span className="nav-count" aria-label={activeJobs+" активных заданий"}>{activeJobs}</span>}</button>)}</div>)}</nav>
      <div className="visual-project-header"><div className="side-caption">ПРОЕКТЫ И САЙТЫ</div><button className="visual-icon-button" aria-label="Управление проектами" onClick={()=>setScreen("projects")}><VisualIcon name="plus" size={17}/></button></div>
      <div className="visual-search"><VisualIcon name="search" size={16}/><input aria-label="Поиск проектов и сайтов" placeholder="Поиск проектов…" value={projectQuery} onChange={e=>setProjectQuery(e.target.value)}/></div>
      <div className="project-nav">{visibleProjects.map(p=><div key={p.id}><button className={"project-link "+(projectId===p.id?"active":"")} onClick={()=>chooseProject(p)}><VisualIcon name="projects" size={16}/><span>{p.name}{p.archived?" · архив":""}</span></button>{(projectId===p.id||!!query)&&p.sites.filter(s=>!query||p.name.toLocaleLowerCase().includes(query)||(s.name+" "+s.seed).toLocaleLowerCase().includes(query)).map(s=><button key={s.id} className={"site-link "+(siteId===s.id?"active":"")} onClick={()=>{setProjectId(p.id);chooseSite(s);}}><VisualIcon name="site" size={14}/>{s.name}</button>)}</div>)}{!visibleProjects.length&&<p className="visual-no-projects">{query?"Ничего не найдено":"Нет проектов"}</p>}</div>
      <div className="sidebar-foot"><span className="online-dot"/><b>Локальный режим</b><small>UI {UI_VERSION} · ядро {info?.engine_version||info?.version||"…"}</small></div>
    </aside>
    <main className="main" id="workspace-main" tabIndex={-1}>
      <header className="topbar"><div className="pro-title-group"><button className="secondary pro-sidebar-toggle" type="button" aria-label="Свернуть или развернуть боковую панель" aria-pressed={sidebarMode==="collapsed"} onClick={()=>setSidebarMode(sidebarMode==="collapsed"?"expanded":"collapsed")}><VisualIcon name="menu" size={18}/></button><div className="visual-title-copy"><div className="breadcrumb">Рабочее пространство {project&&" / "+project.name}{site&&" / "+site.name}</div><h1>{names[screen]}</h1><p className="visual-screen-subtitle">{screenSubtitles[screen]}</p></div></div><div className="top-meta"><button type="button" className="secondary pro-command-trigger" onClick={()=>setCommandOpen(true)}><VisualIcon name="search" size={17}/> Команды <kbd>Ctrl K</kbd></button>{site&&<div className="visual-context-chip" title={site.seed}><VisualIcon name="site" size={17}/><span>{site.name}</span></div>}<button className="secondary" disabled={busy} onClick={()=>void act(async()=>{await refreshProjects();await refreshJobs();await refreshHistory();await refreshRun();await refreshComparisons();await refreshBackups();})}><VisualIcon name="refresh" size={17}/> Обновить</button></div></header>
      <div className="content">
      {error&&<div role="alert" className="error banner"><span>{error}</span><button className="link-button" aria-label="Закрыть сообщение об ошибке" onClick={()=>setError("")}>×</button></div>}
      {notice&&<div role="status" className="success banner"><span>{notice}</span><button className="link-button" aria-label="Закрыть уведомление" onClick={()=>setNotice("")}>×</button></div>}
      {info?.scheduler_error&&<p className="error">Диспетчер: {info.scheduler_error}</p>}
      {screen==="overview"&&<WorkspaceOverview projects={projects} site={site} history={history} jobs={jobs} activeJobs={activeJobs} ready={!!info} onProjects={()=>setScreen("projects")} onJobs={()=>setScreen("jobs")} onOpen={openRun}/>}
      {screen==="projects"&&<>
        <div className="metrics overview"><Metric label="Проекты" value={n(projects.length)}/><Metric label="Сайты" value={n(projects.reduce((x,p)=>x+p.sites.length,0))}/><Metric label="Обходы в истории" value={n(projects.reduce((x,p)=>x+p.sites.reduce((a,s)=>a+s.run_count,0),0))}/><Metric label="Активные задания" value={n(activeJobs)}/></div>
        <div className="split">
          <Section title="Проекты">
            {projects.map(p=><button key={p.id} className={"project-card "+(p.id===projectId?"chosen":"")} onClick={()=>chooseProject(p)}><b>{p.name}</b><small>{p.sites.length} сайтов · {p.sites.reduce((a,s)=>a+s.run_count,0)} обходов {p.archived?" · архив":""}</small></button>)}
            {!projects.length&&<Empty>Рабочее пространство пустое. Создай первый проект.</Empty>}
            <form className="inline-form" onSubmit={e=>{e.preventDefault();void act(async()=>{const p=await api<Project>("/projects","POST",{name:pName});setPName("");await refreshProjects();setProjectId(p.id);setSiteId("");},"Проект создан.");}}><input aria-label="Название проекта" placeholder="Название нового проекта" required maxLength={200} value={pName} onChange={e=>setPName(e.target.value)}/><button disabled={busy} className="primary">Создать</button></form>
          </Section>
          <Section title={project?project.name:"Сайты"} aside={project&&<Button secondary disabled={busy} onClick={()=>void act(async()=>{await api("/projects/"+project.id+"/archive","POST",{archived:!project.archived});await refreshProjects();})}>{project.archived?"Восстановить":"В архив"}</Button>}>
            {project?.sites.map(s=><button key={s.id} className={"project-card "+(s.id===siteId?"chosen":"")} onClick={()=>chooseSite(s)}><b>{s.name}</b><small>{s.seed}</small><small>{s.run_count} обходов {s.last_run_state?" · "+(stateNames[s.last_run_state]||s.last_run_state):""}</small></button>)}
            {project&&!project.archived&&<form onSubmit={e=>{e.preventDefault();void act(async()=>{const s=await api<Site>("/sites","POST",{project_id:project.id,name:sName,seed});setSName("");setSeed("");await refreshProjects();setSiteId(s.id);},"Сайт добавлен.");}}><label>Название сайта<input required value={sName} onChange={e=>setSName(e.target.value)} placeholder="Основной сайт"/></label><label>Стартовый URL<input type="url" required value={seed} onChange={e=>setSeed(e.target.value)} placeholder="https://example.test/"/></label><button disabled={busy} className="primary">Добавить сайт</button></form>}
            {!project&&<Empty>Выбери или создай проект.</Empty>}
          </Section>
        </div>
        {site&&<>
          {!project?.archived&&<Section title={"Новый обход · "+site.name} aside={<span className="muted small">{site.seed}</span>}><CrawlForm key={site.id} site={site} busy={busy} onStart={createRun} onSave={c=>void act(async()=>{await api("/sites/"+site.id+"/settings","POST",{config:c});await refreshProjects();},"Настройки сайта сохранены.")}/></Section>}
          <Section title="История обходов" aside={<div className="actions"><Button secondary disabled={busy} onClick={()=>setScreen("compare")}>Сравнить</Button><Button secondary disabled={busy} onClick={()=>void act(refreshHistory)}>Обновить</Button></div>}>
            <div className="table-wrap"><table><thead><tr><th>Создан</th><th>Режим</th><th>Статус</th><th>HTML</th><th>Запросы</th><th>Действие</th></tr></thead><tbody>{history.map(r=><tr key={r.id}><td>{dt(r.created)}</td><td>{r.imported?"Импорт":r.config.mode}</td><td><Status state={r.state}/></td><td>{n(r.coverage?.html_pages)}</td><td>{n(r.progress?.network_attempts)}</td><td><button className="link-button" onClick={()=>openRun(r)}>Открыть</button>{isSealed(r)&&!project?.archived&&<> · <button disabled={busy} className="link-button" onClick={()=>createRun(undefined,r)}>Повторить</button></>}</td></tr>)}</tbody></table></div>
            {!history.length&&<Empty>История пока пуста.</Empty>}
            {moreHistory&&<Button secondary onClick={()=>void act(async()=>{const result=await api<{runs:Run[];has_more:boolean}>("/sites/"+site.id+"/runs?before="+history[history.length-1].created);setHistory(h=>[...h,...result.runs]);setMoreHistory(result.has_more);})}>Показать более ранние</Button>}
            {!project?.archived&&<details className="import-box"><summary>Импорт сохранённого JSON-обхода</summary><p className="muted small">Исторический снимок будет доступен без сетевого обхода. Стартовый URL должен совпадать с сайтом.</p><input type="file" accept=".json,application/json" disabled={busy} onChange={e=>{const file=e.target.files?.[0];if(file)void act(async()=>{const r=await api<Run>("/sites/"+site.id+"/import","POST",file);await refreshProjects();openRun(r);},"История импортирована.");}}/></details>}
          </Section>
        </>}
      </>}
      {screen==="jobs"&&<>
        <Section title="Диспетчер заданий" aside={<span className="muted small">Один активный worker · обновление 2,2 с</span>}>
          {!jobs.runs.length&&<Empty>Нет активных или приостановленных обходов.</Empty>}
          {jobs.runs.map(r=><div className="job-card" key={r.id}><div className="job-head"><div><b>{r.site_name}</b><p className="muted small">{r.project_name} · {r.seed}</p></div><Status state={r.state}/></div><MissionControl run={r}/>{r.reason&&<p className="muted small">Причина: {r.reason}</p>}{r.error&&<p className="error">{r.error}</p>}<div className="job-bottom"><RunActions run={r} control={control} busy={busy}/><button className="link-button" onClick={()=>openRun(r)}>Открыть обход</button></div></div>)}
        </Section>
        <Section title="Анализ и сравнения">{[...jobs.analyses,...jobs.comparisons].map(j=><div key={j.id} className="job-row"><div><b>{j.site_name}</b><small>{"profile" in j?"Анализ · "+profiles[j.profile]:"Сравнение"}</small>{j.engine_blocked&&<p className="notice small">Задание предыдущего движка {j.engine_version}. Создай новый анализ или сравнение; старая очередь сохранена.</p>}{j.error&&<p className="error small">{j.error}</p>}</div><Status state={j.state}/></div>)}{!jobs.analyses.length&&!jobs.comparisons.length&&<Empty>Нет ожидающих вычислений.</Empty>}</Section>
      </>}
      {screen==="results"&&site&&<div className="visual-result-picker pro-snapshot-bar"><label>Снимок сайта · {site.name}<select aria-label="Выбрать обход" value={history.some(r=>r.id===runId)?runId:""} onChange={e=>{const r=history.find(r=>r.id===e.target.value);if(r)openRun(r);else setRunId("");}}><option value="">Выбери обход из истории</option>{history.map(r=><option key={r.id} value={r.id}>{dt(r.created)} · {stateNames[r.state]||r.state}</option>)}</select></label>{run&&isSealed(run)&&<label>Версия анализа<select aria-label="Версия анализа" value={selectedAnalysis?.id||""} onChange={e=>{setAnalId(e.target.value);setHealthFocus(undefined);}}><option value="">Выбери анализ</option>{run.analyses?.map(a=><option key={a.id} value={a.id}>{profiles[a.profile]} · {a.engine_version} · {stateNames[a.state]||a.state}</option>)}</select></label>}{moreHistory&&<Button secondary onClick={()=>void act(async()=>{const result=await api<{runs:Run[];has_more:boolean}>("/sites/"+site.id+"/runs?before="+history[history.length-1].created);setHistory(h=>[...h,...result.runs]);setMoreHistory(result.has_more);})}>Более ранние</Button>}<Button secondary onClick={()=>setScreen("projects")}>Все обходы</Button></div>}
      {screen==="results"&&(!run?<Section title="Открыть обход"><Empty>Выбери сохранённый обход из истории проекта или диспетчера заданий.</Empty><Button onClick={()=>setScreen("projects")}>Перейти к проектам</Button></Section>:<>
        <ResultNavigator sealed={isSealed(run)} issues={selectedAnalysis?.state==="ready"&&!!selectedAnalysis.summary?.findings} active={resultView} onChange={navigateResult}/>

        <ResultSection key={run.id+":overview"} active={resultView==="overview"}>
        <Section id="result-overview" title={"Обход · "+dt(run.created)} aside={<Status state={run.state}/>}>
          <p className="muted small">ID {run.id.slice(0,12)} · движок {run.engine_version} · {run.imported?"импортированный снимок":run.config.mode+" · "+profiles[run.config.analysis_profile]}</p>
          {run.storage_warning&&<p className="error">{run.storage_warning}</p>}{run.error&&<p className="error">{run.error}</p>}
          <MissionControl run={run}/>
          <div className="actions"><RunActions run={run} control={control} busy={busy}/>{run.engine_blocked&&!project?.archived&&<Button secondary disabled={busy} onClick={()=>{if(confirm("Создать новый обход с прежними настройками? Сохранённые задачи старого обхода не изменятся."))createRun(undefined,run);}}>Новый обход с прежними настройками</Button>}{isSealed(run)&&<><Button secondary disabled={busy} onClick={()=>dl("/runs/"+run.id+"/snapshot","crawl.json")}>Скачать снимок JSON</Button>{!project?.archived&&<Button secondary disabled={busy} onClick={()=>createRun(undefined,run)}>Повторить обход</Button>}</>}</div>
          {run.reason&&<p className="muted small">Причина состояния: {run.reason}</p>}
          {run.recheck_plan&&<p className="notice">Перепроверка: {run.recheck_plan.finding_ids.length} находок · {run.recheck_plan.entry_urls.length} исходных URL. Это новый List-снимок, а не повтор полного сайта. После завершения сравни с исходным снимком.</p>}
          {run.config.rendering==="javascript"&&<p className="notice">JavaScript · дополнительных сетевых попыток: {n(run.progress?.render_network_attempts)}. {run.coverage?.rendering_counts&&Object.entries(run.coverage.rendering_counts).map(([k,v])=>({complete:"Полный DOM",partial:"Частичный DOM",fallback:"Статический fallback",source_only:"Только исходный HTML (DOM не запускался)"}[k]||k)+": "+n(v)).join(" · ")}</p>}
          {run.coverage&&<p className="notice">{run.coverage.complete?"Обход завершён в заданной области.":"Частичные данные: полнота не подтверждена."} {run.coverage.scope_mode==="list"?"Проверялся список URL, а не весь сайт.":""} {run.coverage.reasons?.join(" · ")}</p>}
          {!run.engine_blocked&&["paused","interrupted"].includes(run.state)&&<details><summary>Изменить эксплуатационные лимиты при продолжении</summary><div className="form-grid"><label>Общий лимит задач<input type="number" min={run.config.max_discovered} value={newLimit} onChange={e=>setNewLimit(+e.target.value)}/></label><label>Интервал, секунд<input type="number" min=".1" max="120" step=".05" value={newInterval} onChange={e=>setNewInterval(+e.target.value)}/></label><label>Лимит страниц (0 — снять отдельный лимит)<input type="number" min="0" value={newPages} onChange={e=>setNewPages(+e.target.value)}/></label><label>Лимит ресурсов (0 — снять отдельный лимит)<input type="number" min="0" value={newAssets} onChange={e=>setNewAssets(+e.target.value)}/></label></div><Button disabled={busy} onClick={()=>control(run,"resume",{max_discovered:newLimit,request_interval:newInterval,max_pages:newPages||null,max_assets:newAssets||null})}>Применить и продолжить</Button></details>}
        </Section>
        </ResultSection>
        {isSealed(run)&&<ResultSection key={run.id+":health"} active={resultView==="health"}><Section id="result-analysis" title="Анализ и отчёты"><div className="pro-analysis-picker"><label>Профиль нового анализа<select aria-label="Профиль нового анализа" value={newProfile} onChange={e=>setNewProfile(e.target.value)}>{Object.entries(profiles).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label><Button secondary disabled={busy} onClick={()=>void act(async()=>{await api("/runs/"+run.id+"/analysis","POST",{profile:newProfile});await refreshRun();},"Анализ поставлен в очередь.")}>Пересчитать без обхода</Button></div>
          {selectedAnalysis?<><Status state={selectedAnalysis.state}/>{selectedAnalysis.error&&<p className="error">{selectedAnalysis.error}</p>}{selectedAnalysis.state==="ready"&&<SEOHealth key={selectedAnalysis.id} analysis={selectedAnalysis} run={run} onFocus={(category,status)=>{setHealthFocus(old=>({analysisId:selectedAnalysis.id,category,status,sequence:(old?.sequence??0)+1}));navigateResult("issues");}} onExplore={filter=>{setExplorerFilterFocus(old=>({...filter,runId:run.id,sequence:(old?.sequence??0)+1}));setExplorerFocus(undefined);navigateResult("explorer");}}/>}</>:<Empty>Анализ появится после выполнения задания. Для импорта можно создать его вручную.</Empty>}
        </Section></ResultSection>}
        {selectedAnalysis?.state==="ready"&&<ResultSection key={selectedAnalysis.id+":issues"} active={resultView==="issues"}><FindingsPanel key={selectedAnalysis.id} analysis={selectedAnalysis} run={run} focus={healthFocus?.analysisId===selectedAnalysis.id?healthFocus:undefined} onRun={r=>{void refreshProjects();void refreshJobs();openRun(r);}}/></ResultSection>}
        <ResultSection key={run.id+":explorer"} active={resultView==="explorer"}><SiteExplorer key={run.id} run={run} analysis={selectedAnalysis} focus={explorerFocus?.runId===run.id?explorerFocus:undefined} filterFocus={explorerFilterFocus?.runId===run.id?explorerFilterFocus:undefined}/></ResultSection>
        {isSealed(run)&&<ResultSection key={run.id+":graph"} active={resultView==="graph"}><GraphStudio key={run.id} run={run} onOpen={id=>{setExplorerFilterFocus(undefined);setExplorerFocus(old=>({runId:run.id,id,sequence:(old?.sequence??0)+1}));navigateResult("explorer");}}/></ResultSection>}
        {isSealed(run)&&<ResultSection key={run.id+":reports"} active={resultView==="reports"}><Section id="result-reports" title="Отчёты и экспорт">{selectedAnalysis?.state==="ready"?<><h3>Технические отчёты</h3><div className="actions report-buttons">{["dashboard.html","audit.json","pages.csv","link-issues.csv","links.csv","sitemap.csv","resources.csv","manifest.json"].filter(f=>f!=="resources.csv"||selectedAnalysis.summary?.modules.resources!=="not_run").map(f=><Button key={f} secondary disabled={busy} onClick={()=>dl("/analyses/"+selectedAnalysis.id+"/download/"+f,f)}>{f}</Button>)}</div><ProfessionalExports key={selectedAnalysis.id} analysis={selectedAnalysis}/></>:<Empty>Выбери готовый анализ для скачивания отчётов.</Empty>}</Section></ResultSection>}
        <ResultSection key={run.id+":sessions"} active={resultView==="sessions"}>
        <Section id="result-sessions" title="История сеансов" aside={<span className="muted">Время работы: {duration(run.active_seconds)}</span>}><div className="table-wrap" role="region" aria-label="Таблица истории сеансов" tabIndex={0}><table><thead><tr><th>Начало</th><th>Окончание</th><th>Запросов в сеансе</th><th>Причина</th><th>Версия</th></tr></thead><tbody>{run.sessions?.map(s=><tr key={s.id}><td>{dt(s.started)}</td><td>{dt(s.ended)}</td><td>{s.requests_end==null?"—":n(s.requests_end-s.requests_start)}</td><td>{s.reason||"—"}</td><td>{s.engine_version}</td></tr>)}</tbody></table></div>{!run.sessions?.length&&<Empty>Сеансов пока нет.</Empty>}<details><summary>Журнал событий</summary>{run.events?.map(e=><div className="stat-row small" key={e.id}><span>{dt(e.time)} · {e.action}</span><span>{e.detail||""}</span></div>)}</details></Section>
        </ResultSection>
      </>)}
      {screen==="compare"&&<Section title="Сравнение исторических снимков" aside={<span className="muted small">{site?.name||"Сайт не выбран"}</span>}>
        {!site?<Empty>Выбери сайт в разделе «Проекты».</Empty>:<>
          <p className="notice">Сравниваются сохранённые наблюдения. Отсутствие URL в новом обходе не доказывает его удаление или исправление.</p>
          <div className="form-grid"><label>Было<select aria-label="Было" value={before} onChange={e=>setBefore(e.target.value)}><option value="">Выбери обход</option>{sealedHistory.map(r=><option key={r.id} value={r.id}>{dt(r.created)} · {stateNames[r.state]}</option>)}</select></label><label>Стало<select aria-label="Стало" value={after} onChange={e=>setAfter(e.target.value)}><option value="">Выбери обход</option>{sealedHistory.map(r=><option key={r.id} value={r.id}>{dt(r.created)} · {stateNames[r.state]}</option>)}</select></label></div>
          {moreHistory&&<div className="actions"><Button secondary onClick={()=>void act(async()=>{const result=await api<{runs:Run[];has_more:boolean}>("/sites/"+site.id+"/runs?before="+history[history.length-1].created);setHistory(h=>[...h,...result.runs]);setMoreHistory(result.has_more);})}>Загрузить более ранние обходы</Button></div>}
          <Button disabled={busy||!before||!after||before===after} onClick={()=>void act(async()=>{const c=await api<Comparison>("/comparisons","POST",{before_id:before,after_id:after});setComparisonId(c.id);await refreshComparisons();},"Сравнение добавлено в очередь.")}>Сравнить снимки</Button>
          {comparisons.length>0&&<div className="nexus-compare-selection"><label>История сравнений<select aria-label="Сохранённое сравнение" value={selectedComparison?.id??""} onChange={e=>setComparisonId(e.target.value)}>{comparisons.map(c=><option key={c.id} value={c.id}>{dt(history.find(r=>r.id===c.before_id)?.created)} → {dt(history.find(r=>r.id===c.after_id)?.created)} · {stateNames[c.state]||c.state} · {c.id.slice(0,8)}</option>)}</select></label></div>}
          {selectedComparison&&<CompareStudio key={selectedComparison.id} comparison={selectedComparison} history={history} onOpenRun={openRun} busy={busy} onDownload={()=>dl("/comparisons/"+selectedComparison.id+"/download","comparison.json")}/>}
          {!comparisons.length&&<Empty>Сравнений пока нет.</Empty>}
        </>}
      </Section>}
      {screen==="settings"&&<><AppearanceSettings theme={theme} density={density} setTheme={setTheme} setDensity={setDensity}/>
        <Section title="Хранилище"><div className="stat-row"><span>Версия интерфейса</span><b>{UI_VERSION} · Nexus Professional</b></div><div className="stat-row"><span>Версия приложения</span><b>{info?.version||"—"}</b></div><div className="stat-row"><span>Версия ядра</span><b>{info?.engine_version||info?.version||"—"}</b></div><div className="stat-row"><span>Каталог данных</span><b className="break">{info?.workspace||"—"}</b></div><div className="stat-row"><span>Свободно на диске</span><b>{info?size(info.disk_free):"—"}</b></div><div className="stat-row"><span>Активных workers</span><b>не более 1</b></div><div className="stat-row"><span>Браузерный компонент</span><b>{info?.browser_rendering_available?"Обнаружен (проверяется при запуске)":"Не обнаружен"}</b></div><p className="muted">Локальные данные не отправляются на сервер автора. Для обходов используется интернет; приложение не требует облачной учётной записи.</p></Section>
        <Section title="Резервные копии" aside={<Button disabled={busy} onClick={()=>void act(async()=>{await api("/backups","POST");await refreshBackups();},"Резервная копия создана.")}>Создать копию</Button>}><p className="notice">Сначала поставь активные обходы на паузу и дождись завершения анализа. Архив содержит приватную историю. Перенос — восстановление в новый каталог, без перезаписи текущего.</p>{backups.map(b=><div className="stat-row" key={b.id}><span>{dt(b.created)} · {size(b.bytes)}</span><div className="actions"><Button secondary disabled={busy} onClick={()=>dl("/backups/"+b.id+"/download",b.name)}>Скачать ZIP</Button><Button secondary disabled={busy} onClick={()=>{if(confirm("Восстановить эту копию в новый отдельный каталог? Текущее пространство не изменится."))void act(async()=>{const result=await api<{workspace:string}>("/backups/"+b.id+"/restore","POST");setNotice("Восстановлено в: "+result.workspace+". Запусти SEOSled с этим --workspace.");});}}>Восстановить отдельно</Button></div></div>)}{!backups.length&&<Empty>Резервных копий пока нет.</Empty>}<h3>Восстановление</h3><p className="muted small">Останови приложение. В терминале запусти восстановление, указав архив и новый каталог:</p><pre>python -m workspace_app --restore "backup.zip" --workspace "restored-data"</pre><p className="muted small">Затем запусти приложение с тем же новым --workspace. Восстановление текущего каталога поверх существующих данных запрещено.</p></Section>
      </>}
      </div>
      <footer>SEOSled · локальная система технического SEO · {info?.version||""}</footer>
    </main>
  </div>;
}
