import {useEffect,useState} from "react";
import {api} from "../api";
import type {Analysis,Run} from "../types";
import "./nexus.css";

export type HealthFocus={analysisId:string;category:string;status:string;sequence:number};
type Counts=Record<string,number>;
type Health={analysis_id:string;run_id:string;pages:number|null;http:Counts|null;indexability:Counts|null;depth:Counts|null;rule_counts:Counts|null;severity:Counts|null;affected_urls:number|null;groups:number|null;rule_categories:Record<string,{counts:Counts;rules:number}>|null;modules:Record<string,string>;coverage:{status:string;scope:string;html_pages:number|null;observed_html_sources:number|null;sitemap_gaps:number|null;reasons:string[];rendering:string;render_counts:Counts|null}};
type Item={key:string;label:string;tone:string};
const checks:Item[]=[{key:"PASS",label:"Пройдено",tone:"pass"},{key:"FAIL",label:"Находки",tone:"fail"},{key:"UNKNOWN",label:"Неизвестно",tone:"unknown"},{key:"NOT_APPLICABLE",label:"Неприменимо",tone:"neutral"},{key:"NOT_RUN",label:"Не выполнялось",tone:"unrun"}];
const httpItems:Item[]=[{key:"2xx",label:"2xx · успех",tone:"pass"},{key:"3xx",label:"3xx · перенаправление",tone:"warn"},{key:"4xx",label:"4xx · клиентские",tone:"fail"},{key:"5xx",label:"5xx · серверные",tone:"server"},{key:"1xx",label:"1xx · информационные",tone:"neutral"},{key:"none",label:"Нет итогового HTTP-кода",tone:"unknown"}];
const indexItems:Item[]=[{key:"eligible",label:"Допустимые по признакам",tone:"pass"},{key:"alternate",label:"Canonical на другой URL",tone:"neutral"},{key:"conditional",label:"Зависит от поискового агента",tone:"warn"},{key:"blocked",label:"Запрещён обход",tone:"server"},{key:"ineligible",label:"Ограничены",tone:"fail"},{key:"unknown",label:"Неизвестно",tone:"unknown"}];
const depthItems:Item[]=[{key:"0",label:"Стартовый URL",tone:"depth0"},{key:"1",label:"1 шаг",tone:"depth1"},{key:"2",label:"2 шага",tone:"depth2"},{key:"3",label:"3 шага",tone:"depth3"},{key:"4plus",label:"4 и более шагов",tone:"depth4"},{key:"unknown",label:"Путь не сохранён",tone:"unknown"}];
const renderItems:Item[]=[{key:"complete",label:"Полный в изоляции",tone:"pass"},{key:"partial",label:"Частичный DOM",tone:"warn"},{key:"fallback",label:"Статический fallback",tone:"fail"},{key:"source_only",label:"DOM не запускался",tone:"unrun"},{key:"unrecorded",label:"Нет записи о DOM",tone:"unknown"}];
const categories:Record<string,string>={http:"HTTP и доступность",rendering:"JavaScript-рендеринг",indexing:"Индексируемость",metadata:"Метаданные",canonical:"Canonical",links:"Внутренние ссылки",duplicates:"Дубли",content:"Контент",markup:"Разметка",resources:"Ресурсы",sitemap:"XML Sitemap",graph:"Структура сайта",other:"Другие правила"};
const modules:Record<string,string>={links:"Ссылки",seo:"SEO",site:"Структура",internal_rank:"Внутренний вес",content:"Контент",similarity:"Близкие дубли",markup:"Разметка",urls:"URL",resources:"Ресурсы"};
const statusNames:Record<string,string>={complete_within_crawl:"Охват подтверждён в рамках обхода",limited:"Обход ограничен",incomplete:"Обход неполный",unavailable:"Недостаточно данных для полного анализа",unknown:"Полнота неизвестна"};
const fmt=(v:number|null|undefined)=>typeof v==="number"?v.toLocaleString("ru-RU"):"—";
const total=(counts:Counts|null)=>counts?Object.values(counts).reduce((a,b)=>a+b,0):null;
function Bar({values,items}:{values:Counts;items:Item[]}){
  const sum=total(values)??0;
  return <div className="nexus-health-bar" aria-hidden="true">{sum>0&&items.map(i=>(values[i.key]??0)>0?<span key={i.key} className={"health-tone-"+i.tone} style={{flexGrow:values[i.key],flexBasis:0}}/>:null)}</div>;
}
const toneColors:Record<string,string>={pass:"#22966c",fail:"#d35a69",unknown:"#8995b0",neutral:"#b2b9cc",unrun:"#dfe3ec",warn:"#d99b36",server:"#9d4780",depth0:"#5145bf",depth1:"#7566d8",depth2:"#9989ed",depth3:"#b0a5f1",depth4:"#c8bff5"};
function Donut({values,items,selected}:{values:Counts;items:Item[];selected:string|null}){
  const sum=total(values)??0;
  const radius=42, circumference=2*Math.PI*radius;
  let offset=0;
  const slices=items.map(item=>{const value=values[item.key]??0;const length=sum>0?value/sum*circumference:0;const start=offset;offset+=length;return {item,length,start};});
  const chosen=selected===null?sum:values[selected]??0;
  const short=chosen>=10000?new Intl.NumberFormat("ru-RU",{notation:"compact",maximumFractionDigits:1}).format(chosen):fmt(chosen);
  const share=sum>0?(chosen/sum*100).toLocaleString("ru-RU",{maximumFractionDigits:1})+"%":"—";
  return <div className="visual-donut" aria-hidden="true"><svg viewBox="0 0 104 104"><circle cx="52" cy="52" r={radius} fill="none" stroke="#e9edf5" strokeWidth="12"/>{slices.filter(s=>s.length>0).map(({item,length,start})=><circle key={item.key} cx="52" cy="52" r={radius} fill="none" stroke={toneColors[item.tone]??"#a4abc0"} strokeOpacity={selected!==null&&item.key!==selected?0.22:1} strokeWidth="12" strokeDasharray={length+" "+(circumference-length)} strokeDashoffset={-start}/>)}</svg><div className="visual-donut-label"><strong>{short}</strong><small>{selected===null?"всего":share}</small></div></div>;
}
function Distribution({title,description,values,items,unit,onExplore,exploreLabel}:{title:string;description:string;values:Counts|null;items:Item[];unit:string;onExplore?:(key:string)=>void;exploreLabel?:string}){
  const [selected,setSelected]=useState<string|null>(null);
  const sum=total(values)??0;
  return <section className="nexus-health-distribution"><div className="nexus-health-subhead"><h3>{title}</h3><b>{fmt(total(values))}</b></div><p className="nexus-note">{description}</p>
    {values===null?<p className="nexus-health-unavailable">Данные не сохранены или недостаточны.</p>:<>
      <div className="visual-section-chart"><Donut values={values} items={items} selected={selected}/>
      <div className="nexus-health-legend visual-chart-legend">{items.map(i=><button key={i.key} type="button" aria-pressed={selected===i.key} onClick={()=>setSelected(v=>v===i.key?null:i.key)} aria-label={title+" · "+i.label}><span><i className={"health-tone-"+i.tone}/>{i.label}</span><b>{fmt(values[i.key])}</b></button>)}</div></div>
      <p className="visual-chart-selection" aria-live="polite">{selected!==null?((items.find(i=>i.key===selected)?.label??selected)+": "+fmt(values[selected]??0)+(sum>0?" · "+((values[selected]??0)/sum*100).toLocaleString("ru-RU",{maximumFractionDigits:1})+"%":"")):"Выбери категорию в легенде для детализации доли."}</p>
      {onExplore&&selected!==null&&<button type="button" className="secondary pro-chart-drilldown" onClick={()=>onExplore(selected)}>{exploreLabel??"Открыть соответствующий фильтр"}</button>}
      <p className="nexus-note">Единица измерения: {unit}. {total(values)===0?"Нет записей в этой выборке.":""}</p>
    </>}
  </section>;
}
export function SEOHealth({analysis,run,onFocus,onExplore}:{analysis:Analysis;run:Run;onFocus:(category:string,status:string)=>void;onExplore:(filter:{http?:string;rendering?:string})=>void}){
  const [health,setHealth]=useState<Health|null>(null),[error,setError]=useState(""),[loading,setLoading]=useState(true),[refresh,setRefresh]=useState(0);
  useEffect(()=>{let active=true;const controller=new AbortController();setHealth(null);setLoading(true);setError("");
    api<Health>("/analyses/"+analysis.id+"/health","GET",undefined,controller.signal).then(h=>{
      if(h.analysis_id!==analysis.id||h.run_id!==run.id)throw new Error("Несоответствие выбранного снимка");
      if(active)setHealth(h);
    }).catch(e=>{if(active)setError(e instanceof Error?e.message:String(e));}).finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;controller.abort();};
  },[analysis.id,run.id,refresh]);
  const c=health?.coverage;
  const matrix=health?.rule_categories;
  return <section className="nexus-health" aria-label="SEO Health">
    <div className="nexus-health-heading"><div><span className="nexus-kicker nexus-light-kicker">SEO HEALTH</span><h3>Техническое состояние сайта</h3></div><button className="secondary" type="button" onClick={()=>setRefresh(x=>x+1)}>Обновить сводку</button></div>
    {loading&&<p role="status" className="nexus-note">Чтение сохранённого анализа…</p>}
    {error&&<p role="alert" className="error">{error}</p>}
    {health&&c&&<>
      <div className="nexus-health-hero">
        <div className="nexus-health-hero-top"><div><span className="nexus-kicker">ОХВАТ НАБЛЮДЕНИЙ</span><h3>{statusNames[c.status]??"Полнота неизвестна"}</h3></div><span className="nexus-health-scope">{c.scope==="list"?"List · список URL":c.scope==="spider"?"Spider · область обхода":"Область неизвестна"}</span></div>
        <div className="nexus-health-hero-values"><div><strong>{fmt(health.pages)}</strong><span>URL страниц в анализе</span></div><div><strong>{fmt(c.html_pages)}</strong><span>HTML-страниц в снимке</span></div><div><strong>{fmt(c.observed_html_sources)}</strong><span>Полные HTML-наблюдения</span></div><div><strong>{fmt(c.sitemap_gaps)}</strong><span>Пробелы Sitemap</span></div></div>
        <p>{c.scope==="list"?"Проверялся список адресов; выводы о всём сайте не подтверждены.":"Показатели относятся к выбранному снимку, а не ко всем существующим URL."} {c.reasons.length?"Ограничения: "+c.reasons.join(" · "):""}</p>
      </div>
      <div className="nexus-health-kpis"><div><span>Технические находки</span><b>{fmt(health.rule_counts?.FAIL)}</b></div><div><span>Затронутые URL</span><b>{fmt(health.affected_urls)}</b></div><div><span>Высокая важность</span><b>{fmt(health.severity?.high)}</b></div><div><span>Неизвестные проверки</span><b>{fmt(health.rule_counts?.UNKNOWN)}</b></div></div>
      <p className="nexus-note">Переход к фильтру URL открывает сохранённые задачи обхода; их состав может отличаться от выборки готового анализа.</p>
      <div className="nexus-health-distributions">
        <Distribution title="HTTP-ответы" description="Только итоговые HTTP-наблюдения в выбранном анализе. Отсутствие кода не равно 404." values={health.http} items={httpItems} unit="URL страниц" onExplore={key=>onExplore({http:key})} exploreLabel="Открыть HTTP-фильтр в URL"/>
        <Distribution title="Техническая индексируемость" description="Признаки по сохранённым данным, не фактическое присутствие в индексе поисковика." values={health.indexability} items={indexItems} unit="URL страниц"/>
        <Distribution title="Результаты SEO-правил" description="Один URL может иметь несколько проверок. UNKNOWN и NOT_RUN не являются PASS." values={health.rule_counts} items={checks} unit="результаты правил" onExplore={analysis.summary?.findings?key=>onFocus("",key):undefined} exploreLabel="Открыть результаты правила"/>
        {c.rendering==="isolated_javascript"?<Distribution title="Покрытие JavaScript" description="Полученный DOM может быть частичным. Полный DOM относится только к изолированному режиму." values={c.render_counts} items={renderItems.filter(i=>i.key!=="source_only"||c.render_counts?.source_only!==undefined)} unit="HTML-страницы" onExplore={key=>onExplore({rendering:key})} exploreLabel="Открыть фильтр DOM в URL"/>:
          <section className="nexus-health-distribution"><h3>Покрытие JavaScript</h3><p className="nexus-note">{c.rendering==="static_html"?"Снимок статического HTML: браузерный рендеринг не выполнялся.":"Режим рендеринга исторического снимка не установлен."}</p><p className="nexus-health-unavailable">Не оценивается как успешный JS-рендеринг.</p></section>}
      </div>
      {c.scope==="spider"&&<Distribution title="Наблюдаемая глубина страниц" description="Кратчайший сохранённый путь от стартового URL по ссылкам и редиректам. Не является точным числом кликов. Неизвестный путь не доказывает, что URL — сирота." values={health.depth} items={depthItems} unit="URL страниц"/>}
      <section className="nexus-health-matrix"><div className="nexus-health-subhead"><h3>Карта SEO-проверок по категориям</h3><span className="nexus-note">Открыть находки по категории</span></div>
        {!matrix?<p className="nexus-health-unavailable">Полная матрица правил недоступна. При необходимости пересчитай анализ без нового обхода.</p>:<div className="table-wrap"><table><thead><tr><th>Категория</th><th>Охват результатов</th>{checks.map(i=><th key={i.key}>{i.label}</th>)}</tr></thead><tbody>
          {Object.entries(matrix).sort((a,b)=>b[1].counts.FAIL-a[1].counts.FAIL||a[0].localeCompare(b[0])).map(([key,row])=><tr key={key}><td>{key==="other"?categories.other:<button type="button" className="link-button" onClick={()=>onFocus(key,"FAIL")}>{categories[key]??key}</button>}<small className="nexus-url-title">{row.rules} правил</small></td><td><Bar values={row.counts} items={checks}/></td>{checks.map(i=><td key={i.key}>{key!=="other"&&row.counts[i.key]>0?<button type="button" className="nexus-health-count" aria-label={(categories[key]??key)+" · "+i.label} onClick={()=>onFocus(key,i.key)}>{fmt(row.counts[i.key])}</button>:fmt(row.counts[i.key])}</td>)}</tr>)}
        </tbody></table></div>}
        <p className="nexus-note">Группировка по категориям текущего реестра. Суммы отражают отдельные результаты правил, не долю исправного сайта.</p>
      </section>
      <section className="nexus-health-modules"><h3>Модули анализа</h3><div>{Object.entries(health.modules).map(([key,value])=><span key={key} className={"nexus-module "+(value==="calculated"?"calculated":"unrun")}><i/>{modules[key]??key} · {value==="calculated"?"рассчитан":"не выполнялся"}</span>)}</div>{!Object.keys(health.modules).length&&<p className="nexus-note">Сведения о модулях не сохранены.</p>}</section>
    </>}
  </section>;
}
