import type {ReactNode} from "react";
import type {Project,Site,Run,Jobs} from "../types";

export type VisualIconName="overview"|"projects"|"jobs"|"results"|"compare"|"settings"|"refresh"|"search"|"site"|"arrow"|"plus"|"shield"|"history"|"menu"|"chevron"|"database"|"check"|"activity";
const paths:Record<VisualIconName,ReactNode>={
  overview:<><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></>,
  projects:<path d="M3 19V6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>,
  jobs:<><path d="M3 12h4l3-8 4 16 3-8h4"/></>,
  results:<><path d="M4 4v16h16M9 16v-5m5 5V7m5 9v-7"/></>,
  compare:<><path d="M4 8h16m-4-4 4 4-4 4M20 16H4m4-4-4 4 4 4"/></>,
  settings:<><circle cx="12" cy="12" r="3"/><path d="m10 3-.7 2.8-2 .9L4.8 5.3 3 8.4l2.1 2v2.3L3 14.7l1.8 3.1 2.5-1.3 2 .9L10 21h4l.7-3.6 2-.9 2.5 1.3 1.8-3.1-2.1-2v-2.3L21 8.4l-1.8-3.1-2.5 1.4-2-.9L14 3Z"/></>,
  refresh:<><path d="M20 7v5h-5M4 17v-5h5"/><path d="M4.9 8a8 8 0 0 1 13.5-2L20 8M4 16l1.6 2A8 8 0 0 0 19.1 16"/></>,
  search:<><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></>,
  site:<><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18Z"/></>,
  arrow:<path d="M4 12h15m-6-6 6 6-6 6"/>,plus:<path d="M12 5v14M5 12h14"/>,
  shield:<><path d="M12 3 4 6v6c0 4.8 3.7 7.8 8 9 4.3-1.2 8-4.2 8-9V6Z"/><path d="m8 12 3 3 5-5"/></>,
  history:<><path d="M3 12a9 9 0 1 1 2.5 6.3M3 7v5h5M12 7v5l3 2"/></>,
  menu:<path d="M4 6h16M4 12h16M4 18h16"/>,chevron:<path d="m9 6 6 6-6 6"/>,
  database:<><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/></>,
  check:<path d="m5 12 4 4L19 6"/>,activity:<path d="M3 12h4l3-8 4 16 3-8h4"/>
};
export function VisualIcon({name,size=20}:{name:VisualIconName;size?:number}){
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>;
}
export function BrandMark(){return <svg aria-hidden="true" viewBox="0 0 40 40" width="40" height="40"><rect width="40" height="40" rx="11" fill="#645df8"/><path d="M10 28 19 10h6l-4 8h9L20 30h-6l5-9h-9Z" fill="#fff"/><circle cx="30" cy="10" r="3" fill="#b5ffdc"/></svg>}
const fmt=(v:number)=>v.toLocaleString("ru-RU");
const dt=(v:number)=>new Date(v*1000).toLocaleString("ru-RU",{dateStyle:"short",timeStyle:"short"});
const stateText:Record<string,string>={finished:"Завершён",partial:"Частичный",stopped:"Остановлен",imported:"Импортирован",running:"Выполняется",queued:"В очереди",paused:"Пауза",interrupted:"Прерван",finalizing:"Сохранение",failed:"Ошибка",pause_requested:"Приостановка",stop_requested:"Завершение",stop_queued:"Завершение",publication_error:"Ошибка публикации",import_failed:"Ошибка импорта"};
export function WorkspaceOverview({projects,site,history,jobs,activeJobs,onProjects,onJobs,onOpen,ready}:{projects:Project[];site?:Site;history:Run[];jobs:Jobs;activeJobs:number;onProjects:()=>void;onJobs:()=>void;onOpen:(r:Run)=>void;ready:boolean}){
  const sites=projects.flatMap(p=>p.sites);
  const totals=[["projects","Проекты",projects.filter(p=>!p.archived).length,"Активные проекты"],["site","Сайты",sites.length,"В каталоге проектов"],["history","Обходы",sites.reduce((a,s)=>a+s.run_count,0),"Сохранённая история"],["activity","Активные задания",activeJobs,"Обход, анализ и сравнение"]] as const;
  const currentHistory=history.filter(r=>r.site_id===site?.id);
  return <div className="visual-overview">
    <section className="visual-welcome">
      <div className="visual-welcome-copy"><span className="visual-eyebrow"><i/> NEXUS WORKSPACE</span><h2>Технический SEO.<br/>Всё под контролем.</h2><p>Сканируй сайты, исследуй структуру и отслеживай изменения в едином локальном пространстве.</p><div className="visual-welcome-actions"><button className="primary" onClick={onProjects}><VisualIcon name={projects.length?"arrow":"plus"} size={18}/>{projects.length?"Перейти к проектам":"Создать первый проект"}</button><button className="visual-ghost" onClick={onJobs}><VisualIcon name="activity" size={18}/> Диспетчер заданий</button></div></div>
      <div className="visual-welcome-art" aria-hidden="true"><svg viewBox="0 0 320 224" fill="none"><defs><pattern id="overview-grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0H0V24" stroke="#a4b5fe" strokeOpacity=".13"/></pattern><linearGradient id="overview-line" x1="30" y1="200" x2="280" y2="20" gradientUnits="userSpaceOnUse"><stop stopColor="#58e2bc"/><stop offset="1" stopColor="#a9a1ff"/></linearGradient></defs><rect width="320" height="224" rx="18" fill="url(#overview-grid)"/><circle cx="168" cy="112" r="76" stroke="#afbeff" strokeOpacity=".22"/><circle cx="168" cy="112" r="101" stroke="#afbeff" strokeOpacity=".15" strokeDasharray="3 6"/><path d="M48 156 111 76 168 112 237 42 275 160 168 112 112 192 48 156 111 76 237 42" stroke="url(#overview-line)" strokeWidth="1.5" strokeOpacity=".78"/>{[[48,156],[111,76],[237,42],[275,160],[112,192]].map(([x,y])=><g key={x}><circle cx={x} cy={y} r="12" fill="#19264a" stroke="#a7b6ff" strokeOpacity=".7"/><circle cx={x} cy={y} r="4" fill="#86f8ce"/></g>)}<circle cx="168" cy="112" r="27" fill="#8174ff" fillOpacity=".2" stroke="#a8a4ff"/><circle cx="168" cy="112" r="16" fill="#8174ff"/><path d="m162 112 4 4 8-9" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/></svg></div>
    </section>
    <div className="visual-stat-grid">{totals.map(([icon,label,value,sub])=><div className="visual-stat" key={label}><span className={"visual-stat-icon "+icon}><VisualIcon name={icon} size={19}/></span><span className="visual-stat-label">{label}</span><strong>{ready?fmt(value):"—"}</strong><small>{sub}</small></div>)}</div>
    <div className="visual-dashboard-grid"><section className="panel visual-recent"><div className="panel-head"><div><span className="visual-section-kicker">ИСТОРИЯ</span><h2>Последние обходы</h2><p className="muted small">{site?.name??"Сайт не выбран"}</p></div><button className="secondary" onClick={onProjects}>Все обходы <VisualIcon name="arrow" size={16}/></button></div>
      {currentHistory.length?<div className="visual-recent-list">{currentHistory.slice(0,5).map(r=><button key={r.id} className="visual-recent-row" onClick={()=>onOpen(r)}><span className="visual-tile-icon"><VisualIcon name="results" size={18}/></span><span><b>{dt(r.created)}</b><small>{r.imported?"Импорт":r.config.mode==="list"?"List · список URL":"Spider · обход сайта"}</small></span><span className={"status "+r.state}><i/>{stateText[r.state]??r.state}</span><VisualIcon name="chevron" size={16}/></button>)}</div>:<div className="visual-empty"><span className="visual-tile-icon"><VisualIcon name="history" size={24}/></span><b>Нет сохранённых обходов</b><p>Добавь сайт или выбери существующий проект, чтобы начать аудит.</p></div>}
    </section><section className="panel visual-queue"><div className="panel-head"><div><span className="visual-section-kicker">МОНИТОРИНГ</span><h2>Диспетчер</h2></div><span className="visual-live"><i/> Локально</span></div>
      {jobs.runs.length?<div className="visual-recent-list">{jobs.runs.slice(0,5).map(r=><button key={r.id} className="visual-recent-row" onClick={()=>onOpen(r)}><span className="visual-tile-icon"><VisualIcon name="jobs" size={18}/></span><span><b>{r.site_name??r.seed??"Обход"}</b><small>{stateText[r.state]??r.state}</small></span><VisualIcon name="chevron" size={16}/></button>)}</div>:<div className="visual-empty"><span className="visual-tile-icon"><VisualIcon name="check" size={24}/></span><b>Очередь обходов пуста</b><p>{jobs.analyses.length+jobs.comparisons.length? "Есть задания анализа или сравнения.": "Нет активных или приостановленных обходов."}</p></div>}<button className="secondary visual-wide" onClick={onJobs}>Открыть задания <VisualIcon name="arrow" size={16}/></button>
    </section></div>
    <div className="visual-privacy"><VisualIcon name="shield" size={20}/><span><b>Данные остаются у тебя.</b> Локальное хранилище · без обязательного облака и телеметрии.</span></div>
  </div>;
}
