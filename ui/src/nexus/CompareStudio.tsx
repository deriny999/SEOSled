import {useEffect,useLayoutEffect,useRef,useState} from "react";
import type {KeyboardEvent,Ref} from "react";
import {api} from "../api";
import type {Comparison,Run} from "../types";
import "./nexus.css";

type Rule={id:string;title:string;category:string;version:number};
type Finding={id:string;rule_id:string;rule_version:number;url:string;target:string|null;status:string;severity:string;confidence:string;evidence:Record<string,unknown>};
type Delta={id:string;status:string;reason:string;before:Finding|null;after:Finding|null};
type URLDelta={url:string;fields?:Record<string,{before:unknown;after:unknown}>;[key:string]:unknown};
type FindingPage={items:Delta[];has_more:boolean;next_after_id:string};
type URLPage={available:boolean;reason?:string;items:URLDelta[];has_more:boolean;next_after_url:string};
const statuses:Record<string,string>={new:"Впервые обнаружены",persists:"Сохраняются",resolved:"Подтверждено",not_rechecked:"Не перепроверены",regression:"Регрессии"};
const reasons:Record<string,string>={reobserved_fail:"Повторно обнаружено",reobserved_pass:"Повторная проверка пройдена",relation_removed_from_observed_html:"Ссылка удалена из проверенного HTML",canonical_relation_removed:"Связь canonical удалена",removed_from_reobserved_sitemaps:"Удалён из перепроверенных XML-карт",different_or_incomplete_scope:"Различие или неполнота охвата",no_observation:"Нет наблюдения",previously_passed:"Ранее проверка пройдена",first_detected:"Впервые обнаружено",older_observed_fail_then_pass_then_fail:"Ранее найдено, затем исправлено и снова обнаружено",incompatible_observation_profile:"Несопоставимый профиль наблюдений"};
const checkNames:Record<string,string>={PASS:"Пройдено",FAIL:"Находка",UNKNOWN:"Неизвестно",NOT_APPLICABLE:"Неприменимо",NOT_RUN:"Не выполнялось",observed:"Есть наблюдение",unobserved:"Нет наблюдения"};
const categories:Record<string,string>={http:"HTTP",rendering:"Рендеринг",indexing:"Индексируемость",metadata:"Метаданные",canonical:"Canonical",links:"Ссылки",duplicates:"Дубли",content:"Контент",markup:"Разметка",resources:"Ресурсы",sitemap:"Sitemap",graph:"Структура",other:"Другие"};
const severities:Record<string,string>={high:"Высокая",medium:"Средняя",low:"Низкая",info:"Информация"};
const views:Record<string,string>={changed:"Изменились поля",unavailable:"Поля несопоставимы",first_observed:"Впервые получен ответ",not_observed_after:"Нет повторного ответа",only_before:"URL только в первом снимке",only_after:"URL только во втором снимке",unobserved_both:"Нет ответа в обоих",graph_sources:"Изменились исходящие ссылки",graph_targets:"Изменились входящие ссылки"};
const fields:Record<string,string>={http_status:"HTTP-статус",location:"Location",redirect_target:"Цель редиректа",canonical:"Canonical",title:"Title",titles:"Title (все)",descriptions:"Description",h1:"H1",h2:"H2",meta_robots:"Meta robots",x_robots_tag:"X-Robots-Tag",noindex:"Noindex",content_word_count:"Количество слов",content_fingerprint:"Отпечаток контента",json_ld_types:"Типы JSON-LD",meta_keywords:"Keywords"};
const coverageLabels:Record<string,string>={complete_within_crawl:"Полон в рамках области",limited:"Ограничен",incomplete:"Неполный",unavailable:"Недостаточно данных",unknown:"Неизвестно"};
const profileLabels:Record<string,string>={matched:"Профили совпадают",mismatch:"Профили различаются",unknown:"Сопоставимость неизвестна"};
const stateLabels:Record<string,string>={queued:"В очереди",running:"Сравнивается",ready:"Готово",failed:"Ошибка"};
const fmt=(v:unknown)=>typeof v==="number"?v.toLocaleString("ru-RU"):"—";
const date=(t?:number)=>t?new Date(t*1000).toLocaleString("ru-RU",{dateStyle:"short",timeStyle:"medium"}):"Дата недоступна";
const asObject=(v:unknown):Record<string,unknown>=>v&&typeof v==="object"&&!Array.isArray(v)?v as Record<string,unknown>:{};
const text=(v:unknown)=>v===undefined?"Нет наблюдения":v===null?"null (сохранено)":typeof v==="boolean"?(v?"Да":"Нет"):typeof v==="string"?v===""?"Пустая строка":v:JSON.stringify(v,null,2);
const preview=(v:unknown)=>{const s=text(v);return s.length>700?s.slice(0,700)+"…":s;};
const why=(v:string)=>reasons[v]||checkNames[v]||v;

function SnapshotCard({label,run,id,coverage,onOpen}:{label:string;run?:Run;id:string;coverage:unknown;onOpen:(r:Run)=>void}){
  const c=asObject(coverage);
  return <div className="nexus-compare-snapshot"><span className="nexus-kicker">{label}</span>
    <h4>{date(run?.created)}</h4><p>{coverageLabels[String(c.status)]??"Охват неизвестен"}</p>
    <div className="nexus-compare-snapshot-meta"><span>{c.scope_mode==="list"?"List · список URL":c.scope_mode==="spider"?"Spider · область обхода":"Область неизвестна"}</span><span>{run?.engine_version??"Версия неизвестна"}</span></div>
    <small>ID {id.slice(0,12)}{run?.imported?" · импорт":""}</small>
    {run&&<button type="button" className="nexus-quiet" onClick={()=>onOpen(run)}>Открыть снимок</button>}
  </div>;
}
function Evidence({label,finding}:{label:string;finding:Finding|null}){
  return <div className="nexus-compare-evidence"><h4>{label}</h4>{!finding?<p className="nexus-note">Нет сохранённого результата правила. Это не PASS.</p>:<>
    <div className="nexus-compare-evidence-meta"><b>{checkNames[finding.status]??finding.status}</b><span>Версия правила {finding.rule_version} · {finding.confidence}</span></div>
    <dl>{Object.entries(finding.evidence??{}).slice(0,10).map(([k,v])=><div key={k}><dt>{fields[k]??k}</dt><dd>{preview(v)}</dd></div>)}</dl>
    <details><summary>Полное сохранённое доказательство (JSON)</summary><pre>{JSON.stringify(finding.evidence,null,2)}</pre></details>
  </>}</div>;
}
function PageEvidence({row,view,detailRef,onClose,onKeyDown}:{row:URLDelta;view:string;detailRef:Ref<HTMLDivElement>;onClose:()=>void;onKeyDown:(event:KeyboardEvent<HTMLDivElement>)=>void}){
  return <div ref={detailRef} id="compare-url-detail" role="region" aria-labelledby="compare-url-detail-heading" tabIndex={-1} className="detail nexus-compare-detail" onKeyDown={onKeyDown}><div className="panel-head"><h3 id="compare-url-detail-heading">Различия URL</h3><button type="button" className="link-button" onClick={onClose}>Закрыть</button></div><p className="break">{row.url}</p>
    {row.fields?<div className="table-wrap" role="region" aria-label="Таблица различий полей" tabIndex={0}><table><thead><tr><th>Поле</th><th>Было</th><th>Стало</th></tr></thead><tbody>{Object.entries(row.fields).map(([key,value])=><tr key={key}><td>{fields[key]??key}</td><td className="nexus-compare-value">{view==="unavailable"?text(checkNames[String(value.before)]??value.before):preview(value.before)}</td><td className="nexus-compare-value">{view==="unavailable"?text(checkNames[String(value.after)]??value.after):preview(value.after)}</td></tr>)}</tbody></table></div>:
      view==="graph_sources"?<><p className="nexus-note">Изменившихся целей: {fmt(row.changed_targets)} · вхождения по этим целям: {fmt(row.before_changed_occurrences)} → {fmt(row.after_changed_occurrences)}</p><div className="table-wrap" role="region" aria-label="Таблица изменений исходящих ссылок" tabIndex={0}><table><thead><tr><th>Цель</th><th>Было</th><th>Стало</th></tr></thead><tbody>{(Array.isArray(row.targets)?row.targets:[]).map((t,i)=><tr key={i}><td className="url">{t.url}</td><td>{fmt(t.before_occurrences)}</td><td>{fmt(t.after_occurrences)}</td></tr>)}</tbody></table></div>{!!row.targets_truncated&&<p className="nexus-note">Показаны первые 20 целей. Полный состав — в JSON.</p>}</>:
      view==="graph_targets"?<div className="nexus-compare-two">{["before","after"].map(side=>{const value=asObject(row[side]);return <div className="nexus-compare-evidence" key={side}><h4>{side==="before"?"Было":"Стало"}</h4><p>Вхождений: {fmt(value.occurrences)} · источников: {fmt(value.source_count)}</p><dl>{(Array.isArray(value.sources)?value.sources:[]).map((t,i)=><div key={i}><dt className="break">{t.url}</dt><dd>{fmt(t.occurrences)}</dd></div>)}</dl>{!!value.sources_truncated&&<p className="nexus-note">Первые 20 источников. Полный состав — в JSON.</p>}</div>;})}</div>:
      <p className="nexus-note">Этот URL относится к выбранной категории охвата. Отсутствие в снимке не доказывает удаление, появление или исправление.</p>}
    <details><summary>Сохранённые данные строки (JSON)</summary><pre>{JSON.stringify(row,null,2)}</pre></details>
  </div>;
}

export function CompareStudio({comparison,history,onOpenRun,onDownload,busy}:{comparison:Comparison;history:Run[];onOpenRun:(r:Run)=>void;onDownload:()=>void;busy:boolean}){
  const s=comparison.summary;
  const [rules,setRules]=useState<Record<string,Rule>>({});
  const [ruleError,setRuleError]=useState("");
  const [expanded,setExpanded]=useState(false),[tab,setTab]=useState<"findings"|"urls">("findings");
  const [status,setStatus]=useState("all"),[category,setCategory]=useState(""),[ruleId,setRuleId]=useState(""),[severity,setSeverity]=useState("");
  const [view,setView]=useState("changed"),[query,setQuery]=useState(""),[cursor,setCursor]=useState(""),[previous,setPrevious]=useState<string[]>([]);
  const [findings,setFindings]=useState<FindingPage|null>(null),[urls,setUrls]=useState<URLPage|null>(null);
  const [findingDetail,setFindingDetail]=useState<Delta|null>(null),[urlDetail,setUrlDetail]=useState<URLDelta|null>(null);
  const [loading,setLoading]=useState(false),[error,setError]=useState("");
  const [refresh,setRefresh]=useState(0);
  const detailRef=useRef<HTMLDivElement>(null),browserRef=useRef<HTMLDivElement>(null),tableRef=useRef<HTMLDivElement>(null);
  const opener=useRef<HTMLButtonElement|null>(null),returnDetailFocus=useRef(false);
  const pageFocus=useRef<HTMLButtonElement|null>(null);
  const focusBrowser=useRef(false);
  function clearDetails(){
    opener.current=null;returnDetailFocus.current=false;
    setFindingDetail(null);setUrlDetail(null);
  }
  const reset=()=>{pageFocus.current=null;setCursor("");setPrevious([]);clearDetails();};
  function closeDetail(){returnDetailFocus.current=true;setFindingDetail(null);setUrlDetail(null);}
  function detailKeyDown(event:KeyboardEvent<HTMLDivElement>){
    if(event.key==="Escape"&&!event.defaultPrevented){event.preventDefault();event.stopPropagation();closeDetail();}
  }
  useLayoutEffect(()=>{
    if(findingDetail||urlDetail){detailRef.current?.focus();return;}
    if(returnDetailFocus.current){
      returnDetailFocus.current=false;
      const target=opener.current;opener.current=null;
      if(target?.isConnected&&!target.disabled)target.focus();
      else (tableRef.current??browserRef.current)?.focus();
    }
  },[findingDetail,urlDetail]);
  useLayoutEffect(()=>{
    if(expanded&&focusBrowser.current){focusBrowser.current=false;browserRef.current?.focus();}
  },[expanded,tab,status,category,view]);
  useLayoutEffect(()=>{
    if(!pageFocus.current||loading||(!findings&&!urls&&!error))return;
    const target=pageFocus.current;pageFocus.current=null;
    // A disabled pager button can lose focus to body while rows load.
    // Never steal focus from a filter or another control the user chose.
    if(document.activeElement===target||document.activeElement===document.body){
      (tableRef.current??browserRef.current)?.focus();
    }
  },[findings,urls,loading,error]);
  useEffect(()=>{let active=true;
    api<{rules:Rule[]}>("/rules").then(x=>{if(active)setRules(Object.fromEntries(x.rules.map(r=>[r.id,r])));}).catch(e=>{if(active)setRuleError(e.message);});
    return()=>{active=false;};
  },[]);
  useEffect(()=>{
    if(!expanded||comparison.state!=="ready")return;
    if(tab==="findings"&&!s?.findings)return;
    let active=true;setLoading(true);setError("");setFindings(null);setUrls(null);
    const p=new URLSearchParams({limit:"50",query});
    if(tab==="findings"){p.set("status",status);p.set("after_id",cursor);if(category)p.set("category",category);if(ruleId)p.set("rule_id",ruleId);if(severity)p.set("severity",severity);}
    else{p.set("view",view);p.set("after_url",cursor);}
    const timer=setTimeout(()=>{
      const path="/comparisons/"+comparison.id+(tab==="findings"?"/findings?":"/urls?")+p;
      const request=tab==="findings"?api<FindingPage>(path).then(x=>{if(active)setFindings(x);}):api<URLPage>(path).then(x=>{if(active)setUrls(x);});
      request.catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});
    },180);
    return()=>{active=false;clearTimeout(timer);};
  },[comparison.id,comparison.state,!!s?.findings,expanded,tab,status,category,ruleId,severity,view,query,cursor,refresh]);
  function openFindings(nextStatus="all",nextCategory="",moveFocus=true){if(moveFocus&&!expanded)focusBrowser.current=true;setTab("findings");setStatus(nextStatus);setCategory(nextCategory);setRuleId("");setSeverity("");setQuery("");reset();setExpanded(true);}
  function openURLs(nextView="changed",moveFocus=true){if(moveFocus&&!expanded)focusBrowser.current=true;setTab("urls");setView(nextView);setQuery("");reset();setExpanded(true);}
  const before=history.find(r=>r.id===comparison.before_id),after=history.find(r=>r.id===comparison.after_id);
  const coverage=asObject(s?.coverage),studio=s?.studio;
  const p=studio?.population;
  const urlCounts:Record<string,number|null|undefined>=studio?.url_views??{changed:s?.changed,unavailable:s?.unavailable_fields_pages,first_observed:s?.first_observed,not_observed_after:s?.not_observed_after,only_before:s?.only_before,only_after:s?.only_after};
  const more=tab==="findings"?findings?.has_more:urls?.has_more;
  const next=tab==="findings"?findings?.next_after_id:urls?.next_after_url;
  return <section className="nexus-compare-studio">
    <div className="panel-head"><div><span className="nexus-kicker nexus-light-kicker">COMPARE STUDIO</span><h2>Изменения между обходами</h2></div><span className={"status "+comparison.state}><i/>{stateLabels[comparison.state]??comparison.state}</span></div>
    <p className="nexus-note">Сравнение от {date(comparison.created)} · {comparison.engine_version??"историческая версия"}</p>
    <div className="nexus-compare-pair"><SnapshotCard label="БЫЛО" id={comparison.before_id} run={before} coverage={coverage.before} onOpen={onOpenRun}/><span aria-hidden="true" className="nexus-compare-arrow">→</span><SnapshotCard label="СТАЛО" id={comparison.after_id} run={after} coverage={coverage.after} onOpen={onOpenRun}/></div>
    {before&&after&&before.created>=after.created&&<p className="notice">Порядок снимков обратный или даты совпадают. Это выбранное направление сравнения, не доказанная хронология изменений.</p>}
    {!!(before?.imported||after?.imported)&&<p className="nexus-note">Дата импортированного снимка может означать дату импорта, а не обхода.</p>}
    {comparison.error&&<p role="alert" className="error">{comparison.error}</p>}
    {!s?<p className="nexus-note">Сводка станет доступна после расчёта сравнения.</p>:<>
      <div className="nexus-compare-scope"><div><b>{profileLabels[s.profile?.status]??"Сопоставимость неизвестна"}</b><p>Общие итоговые HTTP-наблюдения: {fmt(s.shared_observed)} · граф: {coverageLabels[s.graph_status]??(s.graph_status==="partial"?"частичный":"недоступен")}</p></div>
        <details><summary>Границы сопоставимости</summary><p>Различающиеся параметры: {s.profile?.differing_keys?.join(", ")||"не указаны"}</p><p>Недостающие параметры: {JSON.stringify(s.profile?.missing_or_invalid_keys??{})}</p><p>{s.limitations?.join(" · ")}</p></details></div>
      <h3>Динамика конкретных находок</h3>
      {s.findings?<><div className="nexus-compare-deltas">{Object.entries(statuses).map(([k,label])=><button key={k} type="button" className={"nexus-delta-tile "+k} aria-pressed={expanded&&tab==="findings"&&status===k&&category===""} onClick={()=>openFindings(k)}><span>{label}</span><strong>{fmt(s.findings?.[k])}</strong></button>)}</div>
        <p className="nexus-note">Впервые обнаруженная находка не обязательно возникла после первого обхода. Подтверждение относится к конкретному правилу или связи, а не ко всему URL.</p></>:<p className="nexus-note">Для старого сравнения реестр правил недоступен. Создай сравнение в текущей версии.</p>}
      <div className="nexus-compare-two"><section className="nexus-compare-box"><h3>Сопоставление URL</h3><div className="nexus-compare-pop"><div><small>Было · всего</small><b>{fmt(p?.before_count)}</b></div><div><small>Стало · всего</small><b>{fmt(p?.after_count)}</b></div><div><small>Общие HTTP</small><b>{fmt(s.shared_observed)}</b></div></div>
        {Object.entries(views).filter(([k])=>!k.startsWith("graph_")).map(([k,label])=><button type="button" className="nexus-compare-link-row" key={k} onClick={()=>openURLs(k)}><span>{label}</span><b>{fmt(urlCounts[k])}</b></button>)}<p className="nexus-note">Категории могут пересекаться; не складываются в общее число URL.</p></section>
        <section className="nexus-compare-box"><h3>Изменения ссылочного графа</h3><div className="nexus-compare-pop"><div><small>HTML-источники до</small><b>{fmt(studio?.graph_population?.before_observed_html_sources_count)}</b></div><div><small>После</small><b>{fmt(studio?.graph_population?.after_observed_html_sources_count)}</b></div><div><small>Общие</small><b>{fmt(studio?.graph_population?.shared_observed_html_sources_count)}</b></div></div>
          {["graph_sources","graph_targets"].map(k=><button type="button" className="nexus-compare-link-row" key={k} onClick={()=>openURLs(k)}><span>{views[k]}</span><b>{fmt(urlCounts[k])}</b></button>)}
          <p className="nexus-note">Сравниваются вхождения ссылок только с HTML-источников, наблюдавшихся в обоих снимках. Это не полное изменение всех ссылок сайта.</p>
        </section></div>
      {studio?.findings_by_category&&<div className="nexus-compare-box"><h3>Изменения по категориям</h3><div className="table-wrap"><table><thead><tr><th>Категория</th>{Object.entries(statuses).map(([k,v])=><th key={k}>{v}</th>)}</tr></thead><tbody>{Object.entries(studio.findings_by_category).sort((a,b)=>a[0].localeCompare(b[0])).map(([k,counts])=><tr key={k}><td>{categories[k]??k}</td>{Object.keys(statuses).map(st=><td key={st}>{k!=="other"&&counts[st]>0?<button type="button" className="nexus-health-count" onClick={()=>openFindings(st,k)} aria-label={(categories[k]??k)+" · "+statuses[st]}>{fmt(counts[st])}</button>:fmt(counts[st])}</td>)}</tr>)}</tbody></table></div></div>}
      <div className="actions"><button type="button" className="primary" aria-expanded={expanded} aria-controls={expanded?"compare-result-browser":undefined} onClick={()=>{if(expanded){focusBrowser.current=false;pageFocus.current=null;clearDetails();setExpanded(false);}else if(s.findings)openFindings();else openURLs();}}>{expanded?"Скрыть детализацию":"Открыть детализацию"}</button><button type="button" className="secondary" disabled={busy||comparison.state!=="ready"} onClick={onDownload}>Скачать сравнение JSON</button></div>
      {expanded&&<div ref={browserRef} id="compare-result-browser" role="region" aria-label="Детализация сравнения" tabIndex={-1} className="nexus-compare-browser"><div className="actions"><button type="button" aria-pressed={tab==="findings"} className={tab==="findings"?"primary":"secondary"} disabled={!s.findings} onClick={()=>openFindings("all","",false)}>Находки</button><button type="button" aria-pressed={tab==="urls"} className={tab==="urls"?"primary":"secondary"} onClick={()=>openURLs("changed",false)}>Изменения URL</button></div>
        <div className="filters">
          {tab==="findings"?<><select aria-label="Статус изменения" value={status} onChange={e=>{setStatus(e.target.value);reset();}}><option value="all">Все изменения</option>{Object.entries(statuses).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
          <select aria-label="Категория сравнения" value={category} onChange={e=>{setCategory(e.target.value);setRuleId("");reset();}}><option value="">Все категории</option>{Object.entries(categories).filter(([k])=>k!=="other").map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
          <select aria-label="Правило сравнения" value={ruleId} onChange={e=>{setRuleId(e.target.value);reset();}}><option value="">Все правила</option>{Object.values(rules).filter(r=>!category||r.category===category).map(r=><option key={r.id} value={r.id}>{r.title}</option>)}</select>
          <select aria-label="Важность сравнения" value={severity} onChange={e=>{setSeverity(e.target.value);reset();}}><option value="">Любая важность</option>{Object.entries(severities).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></>:
          <select aria-label="Тип изменения URL" value={view} onChange={e=>{setView(e.target.value);reset();}}>{Object.entries(views).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>}
          <input aria-label="Поиск в сравнении" placeholder="URL или цель" maxLength={512} value={query} onChange={e=>{setQuery(e.target.value);reset();}}/><button type="button" className="secondary" onClick={()=>{pageFocus.current=null;clearDetails();setRefresh(x=>x+1);}}>Обновить выборку</button>
        </div>
        {ruleError&&tab==="findings"&&<p className="nexus-note">Справочник правил недоступен; отображаются идентификаторы.</p>}
        <p role="status" aria-live="polite" aria-atomic="true" className="nexus-note">{loading?"Чтение изменений…":error?"Не удалось прочитать изменения.":tab==="findings"&&findings?"Строк на странице: "+findings.items.length:tab==="urls"&&urls?.available?"Строк на странице: "+urls.items.length:""}</p>{error&&<p role="alert" className="error">{error}</p>}
        {tab==="findings"&&findings&&<><div ref={tableRef} className="table-wrap" role="region" aria-label="Таблица изменений находок" tabIndex={0}><table><thead><tr><th>Правило</th><th>URL / цель</th><th>Важность</th><th>Статус</th><th>Основание</th></tr></thead><tbody>{findings.items.map(d=>{const row=d.after||d.before;if(!row)return null;return <tr key={d.id} className={findingDetail?.id===d.id?"nexus-selected-row":""}><td><button type="button" className="link-button" aria-expanded={findingDetail?.id===d.id} aria-controls={findingDetail?.id===d.id?"compare-finding-detail":undefined} onClick={e=>{opener.current=e.currentTarget;returnDetailFocus.current=false;setUrlDetail(null);setFindingDetail(d);}}>{rules[row.rule_id]?.version===row.rule_version?rules[row.rule_id].title:row.rule_id}</button></td><td className="url">{row.url}{row.target&&<small className="target-line">→ {row.target}</small>}</td><td>{severities[row.severity]??row.severity}</td><td>{statuses[d.status]??d.status}</td><td>{why(d.reason)}</td></tr>;})}</tbody></table></div>{!findings.items.length&&<p className="empty">Нет результатов по фильтру.</p>}</>}
        {tab==="urls"&&urls&&(!urls.available?<p className="notice">Исторический индекс не содержит постраничных различий URL. Создай новое сравнение этих снимков; исходные данные не изменятся.</p>:<><div ref={tableRef} className="table-wrap" role="region" aria-label="Таблица изменений URL" tabIndex={0}><table><thead><tr><th>URL</th><th>Наблюдение</th></tr></thead><tbody>{urls.items.map(row=><tr key={row.url} className={urlDetail?.url===row.url?"nexus-selected-row":""}><td className="url"><button type="button" className="link-button" aria-expanded={urlDetail?.url===row.url} aria-controls={urlDetail?.url===row.url?"compare-url-detail":undefined} onClick={e=>{opener.current=e.currentTarget;returnDetailFocus.current=false;setFindingDetail(null);setUrlDetail(row);}}>{row.url}</button></td><td>{row.fields?Object.keys(row.fields).map(k=>fields[k]??k).join(" · "):views[view]}</td></tr>)}</tbody></table></div>{!urls.items.length&&<p className="empty">Нет результатов по фильтру.</p>}</>)}
        <div className="pager"><span className="muted">До 50 строк · страница {previous.length+1}</span><button type="button" className="secondary" disabled={loading||!previous.length} onClick={e=>{pageFocus.current=e.currentTarget;clearDetails();setCursor(previous[previous.length-1]);setPrevious(p=>p.slice(0,-1));}}>Назад</button><button type="button" className="secondary" disabled={loading||!more||!next} onClick={e=>{if(next){pageFocus.current=e.currentTarget;clearDetails();setPrevious(p=>[...p,cursor]);setCursor(next);}}}>Далее</button></div>
        {tab==="findings"&&findingDetail&&<div ref={detailRef} id="compare-finding-detail" role="region" aria-labelledby="compare-finding-detail-heading" tabIndex={-1} className="detail nexus-compare-detail" onKeyDown={detailKeyDown}><div className="panel-head"><h3 id="compare-finding-detail-heading">Доказательства изменения</h3><button type="button" className="link-button" onClick={closeDetail}>Закрыть</button></div><p className="break">{(findingDetail.after||findingDetail.before)?.url}</p><p className="notice">{statuses[findingDetail.status]} · {why(findingDetail.reason)}</p><div className="nexus-compare-two"><Evidence label="Было" finding={findingDetail.before}/><Evidence label="Стало" finding={findingDetail.after}/></div></div>}
        {tab==="urls"&&urlDetail&&<PageEvidence row={urlDetail} view={view} detailRef={detailRef} onClose={closeDetail} onKeyDown={detailKeyDown}/>}
      </div>}
    </>}
  </section>;
}
