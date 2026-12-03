import {useEffect,useState,useRef} from "react";
import {api,requestId,download,saveBlob} from "./api";
import type {Analysis,Run} from "./types";
import "./nexus/nexus.css";
import type {HealthFocus} from "./nexus/SEOHealth";

type Rule={id:string;title:string;category:string;severity:string;confidence:string;action:string;acceptance:string;version:number};
type Finding={id:string;rule_id:string;rule_version:number;url:string;target:string|null;discriminator:unknown;status:string;severity:string;confidence:string;group_id:string;evidence:Record<string,unknown>;workflow?:{state:string;note:string;updated?:number}};
type Group={group_id:string;rule_id:string;target:string|null;findings:number;urls:number;severity:string};
type Page<T>={items:T[];has_more:boolean;next_after_id:string};
export type FindingsSummary={ruleset_version:number;counts:Record<string,number>;severity:Record<string,number>;by_rule:Record<string,Record<string,number>>;affected_urls:number;groups:number};
const stateLabel:Record<string,string>={PASS:"Пройдено",FAIL:"Находка",UNKNOWN:"Неизвестно",NOT_APPLICABLE:"Неприменимо",NOT_RUN:"Не выполнялось",all:"Все"};
const sevLabel:Record<string,string>={high:"Высокая",medium:"Средняя",low:"Низкая",info:"Информация"};
const decisionLabel:Record<string,string>={open:"Открыта",in_progress:"В работе",accepted:"Согласована",excluded:"Исключение"};
type IssueOverview={analysis_id:string;counts:Record<string,number>;by_severity:Record<string,Record<string,number>>;total_fail:number;actionable:number};
const categoryLabel:Record<string,string>={http:"HTTP",rendering:"Рендеринг",indexing:"Индексация",metadata:"Метаданные",canonical:"Canonical",links:"Ссылки",duplicates:"Дубли",content:"Контент",markup:"Разметка",resources:"Ресурсы",sitemap:"Sitemap",graph:"Структура"};
const needsSpider=(id:string)=>["sitemap.invalid","sitemap.target","graph.orphan"].includes(id);
const evidenceLabels:Record<string,string>={http_status:"HTTP-статус",source:"Источник",target:"Цель",status:"Статус",reason:"Причина",observed:"Наблюдение",title:"Title",titles:"Title",descriptions:"Description",h1:"H1",canonical:"Canonical",occurrences:"Вхождения",count:"Количество",source_basis:"Источник ссылки",source_coverage:"Покрытие источника",basis:"Основание",dom_coverage:"Покрытие DOM",method:"Метод проверки",search_index_verified:"Подтверждён статус в поиске",title_label:"Признак в Title",h1_label:"Признак в H1",h1_count:"Число H1",main_text_words:"Слов в основном тексте",text_source:"Источник основного текста",noindex:"Noindex",outcome:"Исход цепочки",observed_redirects:"Наблюдаемых редиректов",first_target:"Первый переход",final_url:"Конечный URL",final_http_status:"Конечный HTTP-статус",loop_at:"Вход в цикл",loop_length:"Длина цикла",cycle_key:"Представитель цикла",terminal_redirect:"Последний редирект",unobserved_url:"Непроверенная цель",unobserved_reason:"Причина неполноты",unobserved_state:"Состояние цели"};
const fmt=(x:number|undefined)=>x===undefined?"—":x.toLocaleString("ru-RU");
function useRules(){
  const [rules,setRules]=useState<Record<string,Rule>>({});
  useEffect(()=>{let active=true;api<{rules:Rule[]}>("/rules").then(r=>{if(active)setRules(Object.fromEntries(r.rules.map(v=>[v.id,v])));}).catch(()=>{});return()=>{active=false;};},[]);
  return rules;
}
function RuleText({rule}:{rule?:Rule}){
  return rule?<div className="rule-explain"><b>{rule.title}</b><p>{rule.action}</p><p><strong>Критерий приёмки:</strong> {rule.acceptance}</p></div>:null;
}
function EvidenceSummary({row}:{row:Finding}){
  const entries=Object.entries(row.evidence??{});
  const display=(value:unknown):string=>value===null?"Нет наблюдения":typeof value==="boolean"?(value?"Да":"Нет"):typeof value==="object"?Array.isArray(value)?(value.length+" записей"):"Структурированные данные":String(value);
  const basis=row.evidence?.source_basis;
  const limited=row.evidence?.source_coverage==="limited";
  return <>{row.rule_id==="http.redirect_chain"&&<p className="notice small">Цепочка построена по сохранённым HTTP-ответам. Внешние или непроверенные переходы не подтверждают конечный результат.</p>}{row.rule_id==="http.soft404_candidate"&&<p className="notice small">Эвристика по сохранённому HTML. Не подтверждает статус soft 404 в Google Search Console.</p>}{limited&&<p className="notice small">{basis==="isolated_partial"?"Ссылка зафиксирована в частичном DOM.":"Ссылка зафиксирована в исходном HTML."} HTTP-ответ или сетевой сбой цели проверяется отдельно. Полнота ссылок страницы не подтверждена.</p>}{row.evidence?.basis==="http_link"&&row.evidence?.dom_coverage==="limited"&&<p className="notice small">Доказательство из HTTP Link. Полнота DOM не подтверждена.</p>}<div className="nexus-finding-evidence">{entries.slice(0,12).map(([k,v])=><div key={k}><small>{evidenceLabels[k]||k}</small><b>{display(v).slice(0,400)}</b></div>)}
  {!entries.length&&<p className="muted small">Дополнительные поля доказательства не сохранены.</p>}</div><details><summary>Исходные доказательства (JSON)</summary><pre>{JSON.stringify(row.evidence,null,2)}</pre></details></>;
}
type TargetReview={analysis_id:string;targets:{url:string;pairs:number}[];limit:number;truncated:boolean;excluded:number};
function LinkTargetReview({analysisId}:{analysisId:string}){
  const [result,setResult]=useState<TargetReview|null>(null),[loading,setLoading]=useState(false),[error,setError]=useState("");
  async function load(){
    setLoading(true);setError("");
    try{setResult(await api<TargetReview>("/analyses/"+analysisId+"/link-target-review"));}
    catch(e){setResult(null);setError(e instanceof Error?e.message:String(e));}
    finally{setLoading(false);}
  }
  return <details className="advanced"><summary>Цели ссылок без итогового HTTP-ответа</summary>
    <p className="muted small">Выборка до 500 уникальных URL того же origin из сохранённых UNKNOWN по правилу link.target, сначала наиболее частые цели. Отсутствие итогового HTTP-кода не означает, что попытки запросов не было. Экспорт предназначен для отдельной List-проверки и ничего не запускает.</p>
    <div className="actions"><button type="button" className="secondary" disabled={loading} onClick={()=>void load()}>{loading?"Чтение…":"Подготовить выборку целей"}</button>
    <button type="button" className="secondary" disabled={!result?.targets.length||loading} onClick={()=>{if(result)saveBlob(new Blob([result.targets.map(x=>x.url).join("\n")+"\n"],{type:"text/plain;charset=utf-8"}),"link-targets-review.txt");}}>Скачать цели TXT</button></div>
    {error&&<p role="alert" className="error">{error}</p>}{result&&<><p role="status" className="muted small">Подготовлено {fmt(result.targets.length)} URL. {result.truncated?"Достигнут лимит выборки. ":""}{result.excluded?"Исключено небезопасных или внешних адресов: "+result.excluded+". ":""}Показано до 12 примеров.</p>
    {result.targets.length>0&&<div className="table-wrap" tabIndex={0} aria-label="Цели без HTTP-ответа"><table><thead><tr><th scope="col">Цель</th><th scope="col">Пар источник–цель</th></tr></thead><tbody>{result.targets.slice(0,12).map(r=><tr key={r.url}><td className="url">{r.url}</td><td>{fmt(r.pairs)}</td></tr>)}</tbody></table></div>}</>}
  </details>;
}
function ErrorLine({error}:{error:string}){return error?<p role="alert" className="error">{error}</p>:null;}

export function FindingsPanel({analysis,run,onRun,focus}:{analysis:Analysis;run:Run;onRun:(r:Run)=>void;focus?:HealthFocus}){
  const summary=analysis.summary?.findings;
  const rules=useRules();
  const [view,setView]=useState<"findings"|"groups">("findings");
  const [status,setStatus]=useState("FAIL"),[ruleId,setRuleId]=useState(""),[severity,setSeverity]=useState(""),[query,setQuery]=useState("");
  const [group,setGroup]=useState("");
  const [workflowState,setWorkflowState]=useState("");
  const [overview,setOverview]=useState<IssueOverview|null>(null),[overviewError,setOverviewError]=useState("");
  const [loading,setLoading]=useState(true);
  const [category,setCategory]=useState("");
  const [cursor,setCursor]=useState(""),[previous,setPrevious]=useState<string[]>([]);
  const [items,setItems]=useState<Finding[]>([]),[groups,setGroups]=useState<Group[]>([]);
  const [hasMore,setHasMore]=useState(false),[next,setNext]=useState("");
  const [selection,setSelection]=useState<string[]>([]),[selectedGroups,setSelectedGroups]=useState<string[]>([]);
  const [detail,setDetail]=useState<Finding|null>(null),[decision,setDecision]=useState("open"),[note,setNote]=useState("");
  const [error,setError]=useState(""),[busy,setBusy]=useState(false),[refresh,setRefresh]=useState(0);
  const recheckRequest=useRef<{key:string;id:string}|null>(null);
  const panelRef=useRef<HTMLElement>(null);
  const tableRegion=useRef<HTMLDivElement>(null);
  const detailRef=useRef<HTMLElement>(null);
  const findingButtons=useRef(new Map<string,HTMLButtonElement>());
  const [detailFocus,setDetailFocus]=useState(0);
  useEffect(()=>{
    const target=detailRef.current;
    if(detailFocus&&target?.getClientRects().length){target.scrollIntoView({block:"start",behavior:"auto"});target.focus({preventScroll:true});}
  },[detailFocus]);
  function focusTable(){
    const target=tableRegion.current;
    if(target?.getClientRects().length){target.scrollTop=0;target.scrollIntoView({block:"nearest",behavior:"auto"});target.focus({preventScroll:true});}
  }
  function openDetail(row:Finding){
    setDetail(row);setDecision(row.workflow?.state||"open");setNote(row.workflow?.note||"");setDetailFocus(n=>n+1);
  }
  function closeDetail(){
    const id=detail?.id;setDetail(null);
    requestAnimationFrame(()=>{
      if(detailRef.current||document.activeElement!==document.body)return;
      const opener=id?findingButtons.current.get(id):undefined;
      if(opener?.isConnected&&opener.getClientRects().length)opener.focus();
      else focusTable();
    });
  }
  const appliedFocus=useRef<number|null>(null);
  const reset=()=>{setCursor("");setPrevious([]);setDetail(null);};
  useEffect(()=>{
    if(!focus||focus.analysisId!==analysis.id||appliedFocus.current===focus.sequence)return;
    appliedFocus.current=focus.sequence;
    setView("findings");setCategory(focus.category);setStatus(focus.status);
    setRuleId("");setWorkflowState("");setGroup("");setSeverity("");setQuery("");reset();
    panelRef.current?.scrollIntoView({block:"start",behavior:"auto"});
    panelRef.current?.focus({preventScroll:true});
  },[focus,analysis.id]);
  function focusWorkflow(key:string){
    setView("findings");setStatus("FAIL");setWorkflowState(key);setRuleId("");setCategory("");
    setGroup("");setSeverity("");setQuery("");reset();
  }
  useEffect(()=>{if(!summary)return;let active=true;setOverviewError("");
    api<IssueOverview>("/analyses/"+analysis.id+"/issues/overview")
      .then(x=>{if(active)setOverview(x);}).catch(e=>{if(active){setOverview(null);setOverviewError(e.message);}});
    return()=>{active=false;};
  },[analysis.id,summary?.ruleset_version,refresh]);
  useEffect(()=>{let active=true;if(!summary)return;setLoading(true);setItems([]);setGroups([]);setHasMore(false);setError("");
    const params=new URLSearchParams({after_id:cursor,limit:"50"});
    if(ruleId)params.set("rule_id",ruleId);if(category)params.set("category",category);
    if(view==="findings"){params.set("status",status);if(severity)params.set("severity",severity);if(query)params.set("query",query);if(group)params.set("group_id",group);if(workflowState&&status==="FAIL")params.set("workflow_state",workflowState);}
    const endpoint="/analyses/"+analysis.id+(view==="findings"?"/findings?":"/groups?")+params;
    const timer=setTimeout(()=>{api<Page<Finding|Group>>(endpoint).then(r=>{if(active){if(view==="findings")setItems(r.items as Finding[]);else setGroups(r.items as Group[]);setHasMore(r.has_more);setNext(r.next_after_id);}}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});},200);
    return()=>{active=false;clearTimeout(timer);};
  },[analysis.id,summary?.ruleset_version,view,status,ruleId,severity,query,group,workflowState,category,cursor,refresh]);
  if(!summary)return <p className="notice">Эта версия анализа создана до появления реестра правил. Выбери «Пересчитать без обхода»; прежний отчёт сохранится.</p>;
  async function save(){
    if(!detail)return;setBusy(true);setError("");
    try{const saved=await api<{state:string;note:string}>("/analyses/"+analysis.id+"/findings/"+detail.id+"/decision","POST",{state:decision,note});setDetail(current=>current?.id===detail.id?{...current,workflow:saved}:current);setRefresh(x=>x+1);}
    catch(e){setError(e instanceof Error?e.message:String(e));}finally{setBusy(false);}
  }
  function toggle(id:string,list:string[],set:(next:string[])=>void){
    if(list.includes(id)){set(list.filter(x=>x!==id));return;}
    if(selection.length+selectedGroups.length>=500){setError("Выбери не более 500 находок или групп.");return;}
    set([...list,id]);
  }
  async function recheck(){
    if(!selection.length&&!selectedGroups.length)return;
    if(!confirm("Создать отдельный List-обход выбранных URL и зависимостей? Исторический снимок не изменится. Глобальные проверки могут остаться неперепроверенными."))return;
    setBusy(true);setError("");
    try{
      const body={finding_ids:selection.slice().sort(),group_ids:selectedGroups.slice().sort()};
      const key=JSON.stringify(body);if(recheckRequest.current?.key!==key)recheckRequest.current={key,id:requestId()};
      const r=await api<Run>("/analyses/"+analysis.id+"/recheck","POST",{...body,request_id:recheckRequest.current.id});
      recheckRequest.current=null;onRun(r);
    }catch(e){setError(e instanceof Error?e.message:String(e));}finally{setBusy(false);}
  }
  return <section id="result-issues" ref={panelRef} tabIndex={-1} className="panel nexus-issue-center">
    <div className="panel-head"><div><span className="nexus-kicker nexus-light-kicker">ISSUE CENTER</span><h2>Реестр SEO-находок</h2></div><span className="muted small">Версия правил {summary.ruleset_version}</span></div>
    <div className="metrics"><div className="metric"><small>Находки</small><strong>{fmt(summary.counts.FAIL)}</strong></div><div className="metric"><small>Затронутые URL</small><strong>{fmt(summary.affected_urls)}</strong></div><div className="metric"><small>Группы</small><strong>{fmt(summary.groups)}</strong></div><div className="metric"><small>Неизвестные</small><strong>{fmt(summary.counts.UNKNOWN)}</strong></div></div>
    <div className="nexus-issue-hero"><div className="nexus-issue-hero-title"><div><small>РАБОЧАЯ ОЧЕРЕДЬ</small><h3>Требуют решения</h3></div><strong>{fmt(overview?.actionable)}</strong></div>
      <p>Открытые и находящиеся в работе наблюдения. Согласованные исключения остаются техническими FAIL.</p>
      <div className="nexus-workflow-strip">{Object.entries(decisionLabel).map(([key,label])=><button key={key} aria-pressed={workflowState===key&&view==="findings"&&status==="FAIL"} onClick={()=>focusWorkflow(workflowState===key?"":key)}><span>{label}</span><b>{fmt(overview?.counts[key])}</b></button>)}</div>
      <div className="nexus-issue-hero-foot"><span>Высокая важность в рабочей очереди: <b>{fmt(overview?((overview.by_severity.high?.open??0)+(overview.by_severity.high?.in_progress??0)):undefined)}</b> · выбранный снимок</span><button className="nexus-quiet" onClick={()=>focusWorkflow("")}>Все находки</button></div>
    </div>
    <ErrorLine error={overviewError}/>
    <div className="severity-strip">{["high","medium","low","info"].map(key=>[key,summary.severity[key]] as const).map(([key,value])=><button key={key} className={"severity-filter "+key+(severity===key&&view==="findings"&&status==="FAIL"?" active":"")} aria-pressed={severity===key&&view==="findings"&&status==="FAIL"} onClick={()=>{setView("findings");setStatus("FAIL");setWorkflowState("");setSeverity(severity===key?"":key);reset();}}><span>{sevLabel[key]}</span><b>{fmt(value)}</b></button>)}</div>
    <p className="notice small">Находка — наблюдение или рекомендация, не всегда ошибка. Группы объединены по правилу и цели/значению; общий шаблон нужно подтвердить. Принятое исключение не меняет технический результат. UNKNOWN и NOT_RUN не считаются успешной проверкой.</p>
    <details><summary>Покрытие правил (PASS / FAIL / UNKNOWN / NOT_APPLICABLE / NOT_RUN)</summary><div className="table-wrap" tabIndex={0} role="region" aria-label="Таблица покрытия SEO-правил"><table><thead><tr><th>Правило</th>{["PASS","FAIL","UNKNOWN","NOT_APPLICABLE","NOT_RUN"].map(s=><th key={s}>{stateLabel[s]}</th>)}</tr></thead><tbody>{Object.entries(summary.by_rule).map(([id,values])=><tr key={id}><td><button className="link-button" onClick={()=>{setView("findings");setRuleId(id);setStatus("all");setWorkflowState("");setSeverity("");setGroup("");setCategory("");reset();}}>{rules[id]?.title||id}</button></td>{["PASS","FAIL","UNKNOWN","NOT_APPLICABLE","NOT_RUN"].map(s=><td key={s}>{fmt(values[s])}</td>)}</tr>)}</tbody></table></div></details>
    <LinkTargetReview key={analysis.id} analysisId={analysis.id}/>
    <div className="actions"><button className={view==="findings"?"primary":"secondary"} aria-pressed={view==="findings"} onClick={()=>{setView("findings");reset();}}>Находки</button><button className={view==="groups"?"primary":"secondary"} aria-pressed={view==="groups"} onClick={()=>{setView("groups");setWorkflowState("");setGroup("");reset();}}>Группы задач</button></div>
    <div className="filters findings-filters"><select aria-label="Категория правил" value={category} onChange={e=>{setCategory(e.target.value);setRuleId("");setGroup("");reset();}}><option value="">Все категории правил</option>{Object.entries(categoryLabel).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select><select aria-label="Правило" value={ruleId} onChange={e=>{setRuleId(e.target.value);setGroup("");reset();}}><option value="">Все правила</option>{Object.values(rules).filter(r=>!category||r.category===category).map(r=><option key={r.id} value={r.id}>{r.title}</option>)}</select>{view==="findings"&&<>
      <select aria-label="Результат правила" value={status} onChange={e=>{setStatus(e.target.value);setWorkflowState("");reset();}}>{Object.entries(stateLabel).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select><select aria-label="Важность" value={severity} onChange={e=>{setSeverity(e.target.value);reset();}}><option value="">Любая важность</option>{Object.entries(sevLabel).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select><select aria-label="Рабочий статус" disabled={status!=="FAIL"} value={workflowState} onChange={e=>{setWorkflowState(e.target.value);reset();}}><option value="">Все решения</option>{Object.entries(decisionLabel).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select><input aria-label="Поиск находок" placeholder="URL или цель" maxLength={512} value={query} onChange={e=>{setQuery(e.target.value);reset();}}/></>}{group&&<button className="secondary" onClick={()=>{setGroup("");reset();}}>Снять группу</button>}</div>
    <ErrorLine error={error}/>
    <div className="nexus-issue-result-meta"><span role="status">{loading?"Загрузка…":error?"Ошибка чтения":(view==="findings"?items.length:groups.length)+" записей · страница "+(previous.length+1)}</span><span role="status">Выбрано: {selection.length} находок · {selectedGroups.length} групп</span></div>
    {view==="findings"?<div ref={tableRegion} className="table-wrap" tabIndex={0} role="region" aria-label="Таблица SEO-находок" aria-busy={loading}><table><thead><tr><th scope="col"><span className="sr-only">Выбор</span></th><th>Правило</th><th>URL / цель</th><th>Важность</th><th>Результат</th><th>Решение</th></tr></thead><tbody>{items.map(row=><tr key={row.id}><td>{row.status==="FAIL"&&!needsSpider(row.rule_id)&&<input type="checkbox" aria-label={"Выбрать "+(rules[row.rule_id]?.title||row.rule_id)+" · "+row.url+(row.target?" → "+row.target:"")} disabled={busy} checked={selection.includes(row.id)} onChange={()=>toggle(row.id,selection,setSelection)}/>}</td><td><button ref={el=>{if(el)findingButtons.current.set(row.id,el);else findingButtons.current.delete(row.id);}} className="link-button" onClick={()=>openDetail(row)} aria-expanded={detail?.id===row.id} aria-controls={detail?.id===row.id?"finding-detail":undefined}>{rules[row.rule_id]?.title||row.rule_id}</button></td><td className="url">{row.url}{row.target&&<small className="target-line">→ {row.target}</small>}</td><td><span className={"priority "+row.severity}>{sevLabel[row.severity]}</span></td><td>{stateLabel[row.status]||row.status}</td><td>{row.status==="FAIL"?decisionLabel[row.workflow?.state||"open"]:"—"}</td></tr>)}</tbody></table>{!items.length&&!loading&&!error&&<p className="empty">По фильтру нет результатов.</p>}</div>:<div ref={tableRegion} className="table-wrap" tabIndex={0} role="region" aria-label="Таблица групп SEO-находок" aria-busy={loading}><table><thead><tr><th scope="col"><span className="sr-only">Выбор</span></th><th>Правило / цель</th><th>Важность</th><th>Находок</th><th>URL</th><th>Критерий приёмки</th></tr></thead><tbody>{groups.map(row=><tr key={row.group_id}><td>{!needsSpider(row.rule_id)&&<input type="checkbox" disabled={busy} aria-label={"Выбрать группу "+(rules[row.rule_id]?.title||row.rule_id)+(row.target?" · "+row.target:"")} checked={selectedGroups.includes(row.group_id)} onChange={()=>toggle(row.group_id,selectedGroups,setSelectedGroups)}/>}</td><td className="url"><button className="link-button" onClick={()=>{focusTable();setView("findings");setStatus("FAIL");setWorkflowState("");setSeverity("");setQuery("");setGroup(row.group_id);setRuleId(row.rule_id);reset();}}>{rules[row.rule_id]?.title||row.rule_id}</button>{row.target&&<small className="target-line">{row.target}</small>}</td><td><span className={"priority "+row.severity}>{sevLabel[row.severity]}</span></td><td>{fmt(row.findings)}</td><td>{fmt(row.urls)}</td><td>{rules[row.rule_id]?.acceptance}</td></tr>)}</tbody></table>{!groups.length&&!loading&&!error&&<p className="empty">Нет групп по фильтру.</p>}</div>}
    <div className="pager"><span className="muted">До 50 строк</span><button className="secondary" disabled={!previous.length||loading} onClick={()=>{focusTable();setCursor(previous[previous.length-1]);setPrevious(x=>x.slice(0,-1));}}>Назад</button><button className="secondary" disabled={!hasMore||loading} onClick={()=>{focusTable();setPrevious(x=>[...x,cursor]);setCursor(next);}}>Далее</button></div>
    <div className="actions"><button className="primary" disabled={busy||!selection.length&&!selectedGroups.length} onClick={()=>void recheck()}>Перепроверить выбранное ({selection.length+selectedGroups.length})</button><button className="secondary" disabled={busy} onClick={()=>{setSelection([]);setSelectedGroups([]);}}>Снять выбор</button></div>
    <p className="muted small">Выбор сохраняется между страницами и фильтрами. Для правил Sitemap и страниц-сирот необходим новый Spider-обход.</p>
    {detail&&<section id="finding-detail" ref={detailRef} tabIndex={-1} aria-labelledby="finding-detail-heading" className="detail nexus-issue-detail"><div className="panel-head"><h3 id="finding-detail-heading">Доказательство и задача</h3><button className="link-button" onClick={closeDetail}>Закрыть</button></div><RuleText rule={rules[detail.rule_id]?.version===detail.rule_version?rules[detail.rule_id]:undefined}/>{rules[detail.rule_id]?.version!==detail.rule_version&&<p className="notice small">Описание этой версии правила недоступно. Сохранённое доказательство ниже.</p>}<p className="muted break small">{detail.url}{detail.target?" → "+detail.target:""} · {stateLabel[detail.status]} · {detail.confidence}</p><EvidenceSummary row={detail}/>{needsSpider(detail.rule_id)&&<p className="notice small">Для подтверждения исправления нужен новый Spider-обход с соответствующим охватом.</p>}{detail.status==="FAIL"&&<><div className="form-grid"><label>Решение специалиста<select disabled={busy} value={decision} onChange={e=>setDecision(e.target.value)}>{Object.entries(decisionLabel).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label><label>Комментарий<textarea disabled={busy} rows={3} maxLength={4000} value={note} onChange={e=>setNote(e.target.value)} placeholder="Обоснование решения"/></label></div><button className="primary" disabled={busy||(["accepted","excluded"].includes(decision)&&!note.trim())} onClick={()=>void save()}>Сохранить решение</button></>}</section>}

  </section>;
}

export function ProfessionalExports({analysis}:{analysis:Analysis}){
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  return <><ErrorLine error={error}/>
    <div className="professional-export"><h3>Экспорт для работы и передачи</h3><p className="muted small">Полные файлы содержат URL и доказательства. Обезличенные файлы содержат только агрегированные показатели и общие рекомендации; в них нет адресов, данных страниц или заметок.</p><div className="actions">{[["analysis.xlsx","Excel · полный"],["developer.csv","Задачи разработчику CSV"],["findings.csv","Все находки CSV"],["client.pdf","PDF · обезличенный"],["share.xlsx","Excel · обезличенный"],["share.json","JSON · обезличенный"]].map(([filename,label])=>{const state=analysis.summary?.exports?.[filename];return <button key={filename} className="secondary" disabled={busy||state?.state!=="ready"} title={state?.error||""} onClick={()=>{setBusy(true);download("/analyses/"+analysis.id+"/download/"+filename,filename).catch(e=>setError(e.message)).finally(()=>setBusy(false));}}>{label}</button>;})}</div>{Object.entries(analysis.summary?.exports||{}).filter(([,v])=>v.state!=="ready").map(([k,v])=><p className="muted small" key={k}>{k}: {v.error||"недоступен"}</p>)}</div></>;
}
