import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, download, requestId, ApiError } from "./api";
import {FindingsPanel,ComparisonFindings} from "./FindingsPanel";
import type { Analysis, Backup, Comparison, Config, Info, Jobs, Project, Run, Site, TaskPage } from "./types";

type Screen = "projects" | "jobs" | "results" | "compare" | "settings";
const names: Record<Screen,string> = {projects:"Проекты",jobs:"Задания",results:"Результаты",compare:"Сравнение",settings:"Настройки"};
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
function Section({title,aside,children}:{title:string;aside?:ReactNode;children:ReactNode}) {return <section className="panel"><div className="panel-head"><h2>{title}</h2>{aside}</div>{children}</section>;}
function Button({children,onClick,secondary=false,disabled=false}:{children:ReactNode;onClick:()=>void;secondary?:boolean;disabled?:boolean}) {return <button className={secondary?"secondary":"primary"} onClick={onClick} disabled={disabled}>{children}</button>;}

function ProgressView({run}:{run:Run}) {
  const p=run.progress||{};
  const total=p.known_tasks||0;
  const done=p.terminal_tasks||0;
  const running=["running","pause_requested","stop_requested"].includes(run.state);
  return <div className="progress-box">
    <div className="metrics">
      <Metric label="Известно задач" value={n(p.known_tasks)}/>
      <Metric label="Обработано" value={n(p.terminal_tasks)}/>
      <Metric label="В очереди" value={n(p.pending_tasks)}/>
      <Metric label="Сетевые попытки" value={n(p.network_attempts)}/>
      <Metric label="Оценка очереди" value={running?duration(p.known_queue_eta_seconds):"—"}/>
    </div>
    <div className="progress-label"><span>Обработано из известных задач</span><b>{total?Math.round(done/total*100)+"%":"—"}</b></div>
    <progress value={total?done:0} max={total||1}/>
    {running&&p.active_task&&<p className="muted small break">Текущее задание: {p.active_task.url}</p>}
    {p.last_transport_error&&<p className="muted small break">Последняя транспортная ошибка: {({"response_wait":"ожидание HTTP-ответа","response_body":"чтение тела ответа","dns":"DNS","connect":"подключение","tls":"TLS","request_write":"отправка запроса","local_pool":"локальная очередь","budget":"бюджет времени"} as Record<string,string>)[p.last_transport_error.failure_stage||""]||p.last_transport_error.error} · {p.last_transport_error.url}</p>}
    {p.recovery_state&&p.recovery_state!=="normal"&&p.recovery_probe&&<p className="notice small break">Контрольный URL: {p.recovery_probe.url}{p.recovery_pause_until?" · повтор не ранее "+new Date(p.recovery_pause_until*1000).toLocaleTimeString("ru-RU"):""}</p>}
    <p className="muted small">Объём очереди может увеличиваться. Прогноз не включает ещё не обнаруженные URL. {p.deferred_tasks?("Отложено по лимиту: "+n(p.deferred_tasks)+". "):""}{p.recovery_state&&p.recovery_state!=="normal"?("Проверка доступности: "+(p.recovery_state==="paused"?"временная задержка перед повторной попыткой":p.recovery_state==="exhausted"?"лимит повторных попыток исчерпан":p.recovery_state)+"."):""}</p>
  </div>;
}

function RunActions({run,control,busy}:{run:Run;control:(run:Run,action:string,options?:Record<string,number|null>)=>void;busy:boolean}) {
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
  const [expanded,setExpanded]=useState(false);
  const [fileError,setFileError]=useState("");
  const set=<K extends keyof Config>(key:K,value:Config[K])=>setConfig(c=>({...c,[key]:value}));
  const final=():Config=>({...config,entry_urls:entry.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),sitemap_urls:config.mode==="list"?[]:maps.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),probe_sitemap:config.mode==="list"?false:config.probe_sitemap,
    render_data_urls:dataUrls.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)});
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
      <label>Рендеринг<select aria-label="Рендеринг" value={config.rendering||"static"} onChange={e=>set("rendering",e.target.value as Config["rendering"])}><option value="static">Статический HTML</option><option value="javascript">JavaScript — изолированный DOM</option></select></label>
      <label>Профиль анализа<select value={config.analysis_profile} onChange={e=>set("analysis_profile",e.target.value as Config["analysis_profile"])}>{Object.entries(profiles).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <label>Общий лимит задач<input type="number" min="7" max="5000000" required value={config.max_discovered} onChange={e=>set("max_discovered",Number(e.target.value))}/></label>
      <label>Интервал, секунд<input type="number" min="0.1" max="120" step="0.05" required value={config.request_interval} onChange={e=>set("request_interval",Number(e.target.value))}/></label>
    </div>
    <div className="checks"><label><input type="checkbox" checked={config.resources} onChange={e=>set("resources",e.target.checked)}/> Изображения, CSS, JS</label><label><input type="checkbox" checked={config.canonical_targets} onChange={e=>set("canonical_targets",e.target.checked)}/> Проверять canonical-цели</label>{config.mode==="spider"&&<label><input type="checkbox" checked={config.probe_sitemap} onChange={e=>set("probe_sitemap",e.target.checked)}/> Искать sitemap.xml</label>}</div>
    <p className="notice small">{config.rendering==="javascript"?"JavaScript: каждая HTML-страница обрабатывается в изолированном Chromium; внешние и неподдерживаемые зависимости блокируются. Неполный DOM не считается полной проверкой.":"Статический HTML."} Один разрешённый origin · robots.txt соблюдается.</p>
    {config.rendering==="javascript"&&<div className="advanced"><div className="form-grid">
      <label>Дедлайн рендеринга, секунд<input type="number" min="1" max="180" value={config.render_timeout??60} onChange={e=>set("render_timeout",+e.target.value)}/></label>
      <label>Ожидание DOM, секунд<input type="number" min="0" max="10" step=".25" value={config.render_wait??1} onChange={e=>set("render_wait",+e.target.value)}/></label>
      <label>Зависимостей на страницу<input type="number" min="0" max="100" value={config.render_max_requests??40} onChange={e=>set("render_max_requests",+e.target.value)}/></label></div>
      <label>Разрешённые точные JSON GET URL (необязательно, по одному в строке)<textarea rows={2} value={dataUrls} onChange={e=>setDataUrls(e.target.value)} placeholder="/api/public-data"/></label>
      <p className="muted small">Только явно разрешённые адреса того же origin, без авторизации и изменений состояния. Не добавляй endpoints выполнения действий. Все остальные fetch/XHR блокируются.</p></div>}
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

function TaskTable({run,analysis}:{run:Run;analysis?:Analysis}) {
  const [kind,setKind]=useState("page"),[state,setState]=useState(""),[query,setQuery]=useState("");
  const [cursor,setCursor]=useState(0),[previous,setPrevious]=useState<number[]>([]);
  const [data,setData]=useState<TaskPage>({tasks:[],has_more:false,next_after_id:0});
  const [error,setError]=useState(""),[detail,setDetail]=useState<unknown>(null),[loading,setLoading]=useState(true);
  const [refresh,setRefresh]=useState(0);
  useEffect(()=>{
    let active=true;setLoading(true);setDetail(null);
    const params=new URLSearchParams({kind,query,after_id:String(cursor),limit:"100"});
    if(state)params.set("state",state);
    api<TaskPage>("/runs/"+run.id+"/tasks?"+params).then(x=>{if(active){setData(x);setError("");}}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;};
  },[run.id,kind,state,query,cursor,refresh]);
  const reset=()=>{setCursor(0);setPrevious([]);};
  async function open(id:number){try{setDetail(await api("/runs/"+run.id+"/tasks/"+id+(analysis?.state==="ready"?"?analysis_id="+analysis.id:"")));}catch(e){setError(e instanceof Error?e.message:String(e));}}
  return <Section title="URL и наблюдения" aside={<Button secondary onClick={()=>setRefresh(x=>x+1)}>Обновить</Button>}>
    <div className="filters"><input aria-label="Поиск URL" placeholder="Поиск по адресу" value={query} onChange={e=>{setQuery(e.target.value);reset();}}/><select aria-label="Тип задачи" value={kind} onChange={e=>{setKind(e.target.value);reset();}}>{Object.entries(kinds).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select><select aria-label="Состояние" value={state} onChange={e=>{setState(e.target.value);reset();}}><option value="">Все состояния</option>{["done","failed","pending","leased","skipped"].map(s=><option key={s} value={s}>{stateNames[s]}</option>)}</select></div>
    {error&&<p className="error">{error}</p>}
    <div className="table-wrap"><table><thead><tr><th>URL</th><th>Тип</th><th>HTTP</th><th>Состояние</th><th>Попытки</th><th>Причина</th></tr></thead><tbody>{data.tasks.map(t=><tr key={t.id}><td className="url"><button className="link-button" onClick={()=>void open(t.id)}>{t.url}</button></td><td>{kinds[t.kind]||t.kind}</td><td>{t.http_status??"—"}</td><td><Status state={t.state}/></td><td>{t.attempts??"—"}</td><td>{t.reason||"—"}</td></tr>)}</tbody></table></div>
    {!data.tasks.length&&<Empty>{loading?"Загрузка…":"Нет наблюдений по выбранному фильтру."}</Empty>}
    <div className="pager"><span className="muted">До 100 записей на странице</span><Button secondary disabled={!previous.length} onClick={()=>{setCursor(previous[previous.length-1]);setPrevious(x=>x.slice(0,-1));}}>Назад</Button><Button secondary disabled={!data.has_more} onClick={()=>{setPrevious(x=>[...x,cursor]);setCursor(data.next_after_id);}}>Далее</Button></div>
    {detail!==null&&<div className="detail"><div className="panel-head"><h3>Карточка URL · сохранённые данные</h3><button className="link-button" onClick={()=>setDetail(null)}>Закрыть</button></div><pre>{JSON.stringify(detail,null,2)}</pre></div>}
  </Section>;
}

export default function App() {
  const [screen,setScreen]=useState<Screen>("projects");
  const [projects,setProjects]=useState<Project[]>([]);
  const [jobs,setJobs]=useState<Jobs>({runs:[],analyses:[],comparisons:[]});
  const [info,setInfo]=useState<Info>();
  const [projectId,setProjectId]=useState(""),[siteId,setSiteId]=useState(""),[runId,setRunId]=useState("");
  const [history,setHistory]=useState<Run[]>([]),[moreHistory,setMoreHistory]=useState(false);
  const [run,setRun]=useState<Run>();
  const [analId,setAnalId]=useState(""),[newProfile,setNewProfile]=useState("standard");
  const [comparisons,setComparisons]=useState<Comparison[]>([]);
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
  const reportError=useCallback((e:unknown)=>{
    if(e instanceof ApiError&&e.status===401)setAuthError(true);
    setError(e instanceof Error?e.message:String(e));
  },[]);
  const refreshProjects=useCallback(async()=>setProjects(await api<Project[]>("/projects")),[]);
  const refreshJobs=useCallback(async()=>setJobs(await api<Jobs>("/jobs")),[]);
  const refreshHistory=useCallback(async()=>{
    if(!siteId)return;
    const result=await api<{runs:Run[];has_more:boolean}>("/sites/"+siteId+"/runs");
    setHistory(result.runs);setMoreHistory(result.has_more);
  },[siteId]);
  const refreshRun=useCallback(async()=>{if(runId)setRun(await api<Run>("/runs/"+runId));},[runId]);
  const refreshComparisons=useCallback(async()=>{if(siteId)setComparisons(await api<Comparison[]>("/sites/"+siteId+"/comparisons"));},[siteId]);
  const refreshBackups=useCallback(async()=>setBackups(await api<Backup[]>("/backups")),[]);
  useEffect(()=>{
    let alive=true;
    Promise.all([api<Info>("/info"),api<Project[]>("/projects"),api<Jobs>("/jobs")]).then(([i,p,j])=>{if(alive){setInfo(i);setProjects(p);setJobs(j);}}).catch(reportError);
    return()=>{alive=false;};
  },[reportError]);
  useEffect(()=>{
    if(authError)return;
    let alive=true;let fetching=false;
    async function poll(){
      if(fetching)return;
      fetching=true;
      try{
        const [j,i]=await Promise.all([api<Jobs>("/jobs"),api<Info>("/info")]);
        if(!alive)return;setJobs(j);setInfo(i);
        if(runId&&screen==="results"){const result=await api<Run>("/runs/"+runId);if(alive)setRun(result);}
        if(siteId&&screen==="compare"){const result=await api<Comparison[]>("/sites/"+siteId+"/comparisons");if(alive)setComparisons(result);}
      }catch(e){if(alive)reportError(e);}finally{fetching=false;}
    }
    const id=setInterval(()=>void poll(),2200);return()=>{alive=false;clearInterval(id);};
  },[authError,screen,siteId,runId,reportError]);
  useEffect(()=>{if(screen==="projects"){void refreshProjects().catch(reportError);void refreshHistory().catch(reportError);}if(screen==="compare"){void refreshHistory().catch(reportError);void refreshComparisons().catch(reportError);}if(screen==="settings"){void refreshBackups().catch(reportError);}},[screen,siteId,refreshProjects,refreshHistory,refreshComparisons,refreshBackups,reportError]);
  useEffect(()=>{setRun(undefined);setAnalId("");if(runId)void api<Run>("/runs/"+runId).then(r=>{setRun(r);setNewLimit(r.config.max_discovered);setNewInterval(r.config.request_interval);setNewPages(r.config.max_pages||0);setNewAssets(r.config.max_assets||0);}).catch(reportError);},[runId,reportError]);
  useEffect(()=>{if(!projectId&&projects.length){const p=projects.find(x=>!x.archived)||projects[0];setProjectId(p.id);if(p.sites.length)setSiteId(p.sites[0].id);}},[projects,projectId]);
  async function act(fn:()=>Promise<void>,message?:string){
    if(busyRef.current)return;busyRef.current=true;setBusy(true);setError("");setNotice("");
    try{await fn();if(message)setNotice(message);}catch(e){reportError(e);}finally{busyRef.current=false;setBusy(false);}
  }
  function chooseProject(p:Project){setProjectId(p.id);setSiteId(p.sites[0]?.id||"");setRunId("");setHistory([]);setBefore("");setAfter("");setScreen("projects");}
  function chooseSite(s:Site){setSiteId(s.id);setHistory([]);setBefore("");setAfter("");setScreen("projects");}
  function openRun(r:Run){setRunId(r.id);if(r.site_id!==siteId){const p=projects.find(p=>p.sites.some(s=>s.id===r.site_id));if(p){setProjectId(p.id);setSiteId(r.site_id);}}setScreen("results");}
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
  const activeJobs=jobs.runs.filter(r=>["queued","running","pause_requested","stop_requested","finalizing","stop_queued"].includes(r.state)).length+jobs.analyses.filter(x=>["queued","running"].includes(x.state)).length+jobs.comparisons.filter(x=>["queued","running"].includes(x.state)).length;
  if(authError)return <main className="login"><h1>SEOSled</h1><p>Локальная сессия недоступна. Открой ссылку из окна запуска программы. Токен не сохраняется на сервере вне текущего сеанса.</p></main>;
  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><div className="logo">S</div><div><b>SEOSled</b><small>SEO WORKSPACE</small></div></div>
      <div className="side-caption">УПРАВЛЕНИЕ</div>
      <nav>{(Object.keys(names) as Screen[]).map(k=><button key={k} className={screen===k?"selected":""} onClick={()=>setScreen(k)}><span className="nav-icon">{({projects:"▤",jobs:"↻",results:"▦",compare:"⇄",settings:"⚙"})[k]}</span>{names[k]}{k==="jobs"&&activeJobs>0&&<span className="nav-count">{activeJobs}</span>}</button>)}</nav>
      <div className="side-caption">ПРОЕКТЫ</div>
      <div className="project-nav">{projects.map(p=><div key={p.id}><button className={"project-link "+(projectId===p.id?"active":"")} onClick={()=>chooseProject(p)}>{p.name}{p.archived?" · архив":""}</button>{projectId===p.id&&p.sites.map(s=><button key={s.id} className={"site-link "+(siteId===s.id?"active":"")} onClick={()=>chooseSite(s)}>{s.name}</button>)}</div>)}</div>
      <div className="sidebar-foot"><span className="online-dot"/> Локальный режим <small>{info?.version||"…"}</small></div>
    </aside>
    <main className="main">
      <header className="topbar"><div><div className="breadcrumb">Рабочее пространство {project&&" / "+project.name}{site&&" / "+site.name}</div><h1>{names[screen]}</h1></div><div className="top-meta"><span className="status finished"><i/> Локально</span><button className="secondary" disabled={busy} onClick={()=>void act(async()=>{await refreshProjects();await refreshJobs();await refreshHistory();await refreshRun();await refreshComparisons();await refreshBackups();})}>Обновить</button></div></header>
      <div className="content">
      {error&&<div role="alert" className="error banner"><span>{error}</span><button className="link-button" onClick={()=>setError("")}>×</button></div>}
      {notice&&<div role="status" className="success banner"><span>{notice}</span><button className="link-button" onClick={()=>setNotice("")}>×</button></div>}
      {info?.scheduler_error&&<p className="error">Диспетчер: {info.scheduler_error}</p>}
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
          {jobs.runs.map(r=><div className="job-card" key={r.id}><div className="job-head"><div><b>{r.site_name}</b><p className="muted small">{r.project_name} · {r.seed}</p></div><Status state={r.state}/></div><ProgressView run={r}/>{r.reason&&<p className="muted small">Причина: {r.reason}</p>}{r.error&&<p className="error">{r.error}</p>}<div className="job-bottom"><RunActions run={r} control={control} busy={busy}/><button className="link-button" onClick={()=>openRun(r)}>Открыть обход</button></div></div>)}
        </Section>
        <Section title="Анализ и сравнения">{[...jobs.analyses,...jobs.comparisons].map(j=><div key={j.id} className="job-row"><div><b>{j.site_name}</b><small>{"profile" in j?"Анализ · "+profiles[j.profile]:"Сравнение"}</small>{j.error&&<p className="error small">{j.error}</p>}</div><Status state={j.state}/></div>)}{!jobs.analyses.length&&!jobs.comparisons.length&&<Empty>Нет ожидающих вычислений.</Empty>}</Section>
      </>}
      {screen==="results"&&(!run?<Section title="Открыть обход"><Empty>Выбери сохранённый обход из истории проекта или диспетчера заданий.</Empty><Button onClick={()=>setScreen("projects")}>Перейти к проектам</Button></Section>:<>
        <Section title={"Обход · "+dt(run.created)} aside={<Status state={run.state}/>}>
          <p className="muted small">ID {run.id.slice(0,12)} · движок {run.engine_version} · {run.imported?"импортированный снимок":run.config.mode+" · "+profiles[run.config.analysis_profile]}</p>
          {run.storage_warning&&<p className="error">{run.storage_warning}</p>}{run.error&&<p className="error">{run.error}</p>}
          <ProgressView run={run}/>
          <div className="actions"><RunActions run={run} control={control} busy={busy}/>{isSealed(run)&&<><Button secondary disabled={busy} onClick={()=>dl("/runs/"+run.id+"/snapshot","crawl.json")}>Скачать снимок JSON</Button>{!project?.archived&&<Button secondary disabled={busy} onClick={()=>createRun(undefined,run)}>Повторить обход</Button>}</>}</div>
          {run.reason&&<p className="muted small">Причина состояния: {run.reason}</p>}
          {run.recheck_plan&&<p className="notice">Перепроверка: {run.recheck_plan.finding_ids.length} находок · {run.recheck_plan.entry_urls.length} исходных URL. Это новый List-снимок, а не повтор полного сайта. После завершения сравни с исходным снимком.</p>}
          {run.config.rendering==="javascript"&&<p className="notice">JavaScript · дополнительных сетевых попыток: {n(run.progress?.render_network_attempts)}. {run.coverage?.rendering_counts&&Object.entries(run.coverage.rendering_counts).map(([k,v])=>({complete:"Полный DOM",partial:"Частичный DOM",fallback:"Статический fallback"}[k]||k)+": "+n(v)).join(" · ")}</p>}
          {run.coverage&&<p className="notice">{run.coverage.complete?"Обход завершён в заданной области.":"Частичные данные: полнота не подтверждена."} {run.coverage.scope_mode==="list"?"Проверялся список URL, а не весь сайт.":""} {run.coverage.reasons?.join(" · ")}</p>}
          {["paused","interrupted"].includes(run.state)&&<details><summary>Изменить эксплуатационные лимиты при продолжении</summary><div className="form-grid"><label>Общий лимит задач<input type="number" min={run.config.max_discovered} value={newLimit} onChange={e=>setNewLimit(+e.target.value)}/></label><label>Интервал, секунд<input type="number" min=".1" max="120" step=".05" value={newInterval} onChange={e=>setNewInterval(+e.target.value)}/></label><label>Лимит страниц (0 — снять отдельный лимит)<input type="number" min="0" value={newPages} onChange={e=>setNewPages(+e.target.value)}/></label><label>Лимит ресурсов (0 — снять отдельный лимит)<input type="number" min="0" value={newAssets} onChange={e=>setNewAssets(+e.target.value)}/></label></div><Button disabled={busy} onClick={()=>control(run,"resume",{max_discovered:newLimit,request_interval:newInterval,max_pages:newPages||null,max_assets:newAssets||null})}>Применить и продолжить</Button></details>}
        </Section>
        {isSealed(run)&&<Section title="Анализ и отчёты">
          <div className="filters"><select aria-label="Версия анализа" value={selectedAnalysis?.id||""} onChange={e=>setAnalId(e.target.value)}><option value="">Выбери анализ</option>{run.analyses?.map(a=><option key={a.id} value={a.id}>{profiles[a.profile]} · {a.engine_version} · {stateNames[a.state]||a.state}</option>)}</select><select aria-label="Профиль нового анализа" value={newProfile} onChange={e=>setNewProfile(e.target.value)}>{Object.entries(profiles).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select><Button secondary disabled={busy} onClick={()=>void act(async()=>{await api("/runs/"+run.id+"/analysis","POST",{profile:newProfile});await refreshRun();},"Анализ поставлен в очередь.")}>Пересчитать без обхода</Button></div>
          {selectedAnalysis&&<><Status state={selectedAnalysis.state}/>{selectedAnalysis.error&&<p className="error">{selectedAnalysis.error}</p>}{selectedAnalysis.summary&&<><div className="metrics"><Metric label="Страницы в анализе" value={n(selectedAnalysis.summary.pages)}/><Metric label="Группы 404" value={n(selectedAnalysis.summary.link_groups.broken_404)}/><Metric label="Группы 5xx" value={n(selectedAnalysis.summary.link_groups.server_errors)}/><Metric label="Допустимые" value={n(selectedAnalysis.summary.indexability.eligible)}/></div><div className="split"><div><h3>Индексируемость по признакам</h3>{Object.entries(selectedAnalysis.summary.indexability).map(([k,v])=><div key={k} className="stat-row"><span>{textLabel(k)}</span><b>{n(v)}</b></div>)}</div><div><h3>SEO-наблюдения</h3>{Object.entries(selectedAnalysis.summary.seo_issues).sort((a,b)=>b[1]-a[1]).slice(0,12).map(([k,v])=><div key={k} className="stat-row"><span>{textLabel(k)}</span><b>{n(v)}</b></div>)}</div></div></>}
          {selectedAnalysis.state==="ready"&&<div className="actions report-buttons">{["dashboard.html","audit.json","pages.csv","link-issues.csv","links.csv","sitemap.csv","resources.csv","manifest.json"].filter(f=>f!=="resources.csv"||selectedAnalysis.summary?.modules.resources!=="not_run").map(f=><Button key={f} secondary disabled={busy} onClick={()=>dl("/analyses/"+selectedAnalysis.id+"/download/"+f,f)}>{f}</Button>)}</div>}</>}
          {!selectedAnalysis&&<Empty>Анализ появится после выполнения задания. Для импорта можно создать его вручную.</Empty>}
        </Section>}
        {selectedAnalysis?.state==="ready"&&<FindingsPanel key={selectedAnalysis.id} analysis={selectedAnalysis} run={run} onRun={r=>{void refreshProjects();void refreshJobs();openRun(r);}}/>}
        <TaskTable key={run.id} run={run} analysis={selectedAnalysis}/>
        <Section title="История сеансов" aside={<span className="muted">Время работы: {duration(run.active_seconds)}</span>}><div className="table-wrap"><table><thead><tr><th>Начало</th><th>Окончание</th><th>Запросов в сеансе</th><th>Причина</th><th>Версия</th></tr></thead><tbody>{run.sessions?.map(s=><tr key={s.id}><td>{dt(s.started)}</td><td>{dt(s.ended)}</td><td>{s.requests_end==null?"—":n(s.requests_end-s.requests_start)}</td><td>{s.reason||"—"}</td><td>{s.engine_version}</td></tr>)}</tbody></table></div>{!run.sessions?.length&&<Empty>Сеансов пока нет.</Empty>}<details><summary>Журнал событий</summary>{run.events?.map(e=><div className="stat-row small" key={e.id}><span>{dt(e.time)} · {e.action}</span><span>{e.detail||""}</span></div>)}</details></Section>
      </>)}
      {screen==="compare"&&<Section title="Сравнение исторических снимков" aside={<span className="muted small">{site?.name||"Сайт не выбран"}</span>}>
        {!site?<Empty>Выбери сайт в разделе «Проекты».</Empty>:<>
          <p className="notice">Сравниваются сохранённые наблюдения. Отсутствие URL в новом обходе не доказывает его удаление или исправление.</p>
          <div className="form-grid"><label>Было<select aria-label="Было" value={before} onChange={e=>setBefore(e.target.value)}><option value="">Выбери обход</option>{sealedHistory.map(r=><option key={r.id} value={r.id}>{dt(r.created)} · {stateNames[r.state]}</option>)}</select></label><label>Стало<select aria-label="Стало" value={after} onChange={e=>setAfter(e.target.value)}><option value="">Выбери обход</option>{sealedHistory.map(r=><option key={r.id} value={r.id}>{dt(r.created)} · {stateNames[r.state]}</option>)}</select></label></div>
          {moreHistory&&<div className="actions"><Button secondary onClick={()=>void act(async()=>{const result=await api<{runs:Run[];has_more:boolean}>("/sites/"+site.id+"/runs?before="+history[history.length-1].created);setHistory(h=>[...h,...result.runs]);setMoreHistory(result.has_more);})}>Загрузить более ранние обходы</Button></div>}
          <Button disabled={busy||!before||!after||before===after} onClick={()=>void act(async()=>{await api("/comparisons","POST",{before_id:before,after_id:after});await refreshComparisons();},"Сравнение добавлено в очередь.")}>Сравнить снимки</Button>
          {comparisons.map(c=><div className="job-card" key={c.id}><div className="job-head"><b>{dt(history.find(r=>r.id===c.before_id)?.created)} → {dt(history.find(r=>r.id===c.after_id)?.created)}</b><Status state={c.state}/></div>{c.error&&<p className="error">{c.error}</p>}{c.summary&&<><div className="metrics"><Metric label="Проверено в обоих" value={n(c.summary.shared_observed)}/><Metric label="Изменились факты" value={n(c.summary.changed)}/><Metric label="Впервые наблюдались" value={n(c.summary.first_observed)}/><Metric label="Не наблюдались повторно" value={n(c.summary.not_observed_after)}/></div><p className="muted small">Сопоставимость профиля: {c.summary.profile.status} · граф: {c.summary.graph_status}. {c.summary.limitations.join(" · ")}</p><ComparisonFindings key={c.id} comparison={c}/><Button secondary disabled={busy} onClick={()=>dl("/comparisons/"+c.id+"/download","comparison.json")}>Скачать сравнение JSON</Button></>}</div>)}
          {!comparisons.length&&<Empty>Сравнений пока нет.</Empty>}
        </>}
      </Section>}
      {screen==="settings"&&<>
        <Section title="Хранилище"><div className="stat-row"><span>Версия приложения</span><b>{info?.version||"—"}</b></div><div className="stat-row"><span>Каталог данных</span><b className="break">{info?.workspace||"—"}</b></div><div className="stat-row"><span>Свободно на диске</span><b>{info?size(info.disk_free):"—"}</b></div><div className="stat-row"><span>Активных workers</span><b>не более 1</b></div><div className="stat-row"><span>Браузерный компонент</span><b>{info?.browser_rendering_available?"Обнаружен (проверяется при запуске)":"Не обнаружен"}</b></div><p className="muted">Локальные данные не отправляются на сервер автора. Для обходов используется интернет; приложение не требует облачной учётной записи.</p></Section>
        <Section title="Резервные копии" aside={<Button disabled={busy} onClick={()=>void act(async()=>{await api("/backups","POST");await refreshBackups();},"Резервная копия создана.")}>Создать копию</Button>}><p className="notice">Сначала поставь активные обходы на паузу и дождись завершения анализа. Архив содержит приватную историю. Перенос — восстановление в новый каталог, без перезаписи текущего.</p>{backups.map(b=><div className="stat-row" key={b.id}><span>{dt(b.created)} · {size(b.bytes)}</span><div className="actions"><Button secondary disabled={busy} onClick={()=>dl("/backups/"+b.id+"/download",b.name)}>Скачать ZIP</Button><Button secondary disabled={busy} onClick={()=>{if(confirm("Восстановить эту копию в новый отдельный каталог? Текущее пространство не изменится."))void act(async()=>{const result=await api<{workspace:string}>("/backups/"+b.id+"/restore","POST");setNotice("Восстановлено в: "+result.workspace+". Запусти SEOSled с этим --workspace.");});}}>Восстановить отдельно</Button></div></div>)}{!backups.length&&<Empty>Резервных копий пока нет.</Empty>}<h3>Восстановление</h3><p className="muted small">Останови приложение. В терминале запусти восстановление, указав архив и новый каталог:</p><pre>python -m workspace_app --restore "backup.zip" --workspace "restored-data"</pre><p className="muted small">Затем запусти приложение с тем же новым --workspace. Восстановление текущего каталога поверх существующих данных запрещено.</p></Section>
      </>}
      </div>
      <footer>SEOSled · локальная система технического SEO · {info?.version||""}</footer>
    </main>
  </div>;
}
