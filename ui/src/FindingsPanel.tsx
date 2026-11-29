import {useEffect,useState,useRef,useCallback} from "react";
import {api,requestId,download} from "./api";
import type {Analysis,Run,Comparison} from "./types";

type Rule={id:string;title:string;category:string;severity:string;confidence:string;action:string;acceptance:string;version:number};
type Finding={id:string;rule_id:string;rule_version:number;url:string;target:string|null;discriminator:unknown;status:string;severity:string;confidence:string;group_id:string;evidence:Record<string,unknown>;workflow?:{state:string;note:string}};
type Group={group_id:string;rule_id:string;target:string|null;findings:number;urls:number;severity:string};
type Page<T>={items:T[];has_more:boolean;next_after_id:string};
type Delta={id:string;status:string;reason:string;before:Finding|null;after:Finding|null};
export type FindingsSummary={ruleset_version:number;counts:Record<string,number>;severity:Record<string,number>;by_rule:Record<string,Record<string,number>>;affected_urls:number;groups:number};
const stateLabel:Record<string,string>={PASS:"Пройдено",FAIL:"Находка",UNKNOWN:"Неизвестно",NOT_APPLICABLE:"Неприменимо",NOT_RUN:"Не выполнялось",all:"Все"};
const sevLabel:Record<string,string>={high:"Высокая",medium:"Средняя",low:"Низкая",info:"Информация"};
const decisionLabel:Record<string,string>={open:"Открыта",in_progress:"В работе",accepted:"Согласована",excluded:"Исключение"};
const deltaLabel:Record<string,string>={new:"Новые",persists:"Сохраняются",resolved:"Подтверждено",not_rechecked:"Не перепроверены",regression:"Регрессии"};
const whyLabel:Record<string,string>={reobserved_fail:"Повторно обнаружено",reobserved_pass:"Повторная проверка пройдена",relation_removed_from_observed_html:"Ссылка удалена из проверенного HTML",canonical_relation_removed:"Связь canonical удалена",removed_from_reobserved_sitemaps:"Удалён из перепроверенных XML-карт",different_or_incomplete_scope:"Различие или неполнота охвата",no_observation:"Нет наблюдения",previously_passed:"Ранее проверка пройдена",first_detected:"Впервые обнаружено",older_observed_fail_then_pass_then_fail:"Ранее найдено, затем исправлено и снова обнаружено",incompatible_observation_profile:"Несопоставимый профиль наблюдений"};
const fmt=(x:number|undefined)=>x===undefined?"—":x.toLocaleString("ru-RU");
function useRules(){
  const [rules,setRules]=useState<Record<string,Rule>>({});
  useEffect(()=>{let active=true;api<{rules:Rule[]}>("/rules").then(r=>{if(active)setRules(Object.fromEntries(r.rules.map(v=>[v.id,v])));}).catch(()=>{});return()=>{active=false;};},[]);
  return rules;
}
function RuleText({rule}:{rule?:Rule}){
  return rule?<div className="rule-explain"><b>{rule.title}</b><p>{rule.action}</p><p><strong>Критерий приёмки:</strong> {rule.acceptance}</p></div>:null;
}
function ErrorLine({error}:{error:string}){return error?<p role="alert" className="error">{error}</p>:null;}

export function FindingsPanel({analysis,run,onRun}:{analysis:Analysis;run:Run;onRun:(r:Run)=>void}){
  const summary=analysis.summary?.findings;
  const rules=useRules();
  const [view,setView]=useState<"findings"|"groups">("findings");
  const [status,setStatus]=useState("FAIL"),[ruleId,setRuleId]=useState(""),[severity,setSeverity]=useState(""),[query,setQuery]=useState("");
  const [group,setGroup]=useState("");
  const [cursor,setCursor]=useState(""),[previous,setPrevious]=useState<string[]>([]);
  const [items,setItems]=useState<Finding[]>([]),[groups,setGroups]=useState<Group[]>([]);
  const [hasMore,setHasMore]=useState(false),[next,setNext]=useState("");
  const [selection,setSelection]=useState<string[]>([]),[selectedGroups,setSelectedGroups]=useState<string[]>([]);
  const [detail,setDetail]=useState<Finding|null>(null),[decision,setDecision]=useState("open"),[note,setNote]=useState("");
  const [error,setError]=useState(""),[busy,setBusy]=useState(false),[refresh,setRefresh]=useState(0);
  const recheckRequest=useRef<{key:string;id:string}|null>(null);
  const reset=()=>{setCursor("");setPrevious([]);setDetail(null);};
  useEffect(()=>{let active=true;if(!summary)return;
    const params=new URLSearchParams({after_id:cursor,limit:"50"});
    if(ruleId)params.set("rule_id",ruleId);
    if(view==="findings"){params.set("status",status);if(severity)params.set("severity",severity);if(query)params.set("query",query);if(group)params.set("group_id",group);}
    const endpoint="/analyses/"+analysis.id+(view==="findings"?"/findings?":"/groups?")+params;
    api<Page<Finding|Group>>(endpoint).then(r=>{if(active){if(view==="findings")setItems(r.items as Finding[]);else setGroups(r.items as Group[]);setHasMore(r.has_more);setNext(r.next_after_id);setError("");}}).catch(e=>{if(active)setError(e.message);});
    return()=>{active=false;};
  },[analysis.id,summary?.ruleset_version,view,status,ruleId,severity,query,group,cursor,refresh]);
  if(!summary)return <p className="notice">Эта версия анализа создана до появления реестра правил. Выбери «Пересчитать без обхода»; прежний отчёт сохранится.</p>;
  async function save(){
    if(!detail)return;setBusy(true);setError("");
    try{await api("/analyses/"+analysis.id+"/findings/"+detail.id+"/decision","POST",{state:decision,note});setDetail({...detail,workflow:{state:decision,note}});setRefresh(x=>x+1);}
    catch(e){setError(e instanceof Error?e.message:String(e));}finally{setBusy(false);}
  }
  function toggle(id:string,list:string[],set:(next:string[])=>void){set(list.includes(id)?list.filter(x=>x!==id):[...list,id]);}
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
  return <section className="panel">
    <div className="panel-head"><h2>Реестр SEO-находок</h2><span className="muted small">Версия правил {summary.ruleset_version}</span></div>
    <div className="metrics"><div className="metric"><small>Находки</small><strong>{fmt(summary.counts.FAIL)}</strong></div><div className="metric"><small>Затронутые URL</small><strong>{fmt(summary.affected_urls)}</strong></div><div className="metric"><small>Группы</small><strong>{fmt(summary.groups)}</strong></div><div className="metric"><small>Неизвестные</small><strong>{fmt(summary.counts.UNKNOWN)}</strong></div></div>
    <div className="severity-strip">{Object.entries(summary.severity).map(([key,value])=><button key={key} className={"severity-filter "+key+(severity===key?" active":"")} onClick={()=>{setView("findings");setStatus("FAIL");setSeverity(severity===key?"":key);reset();}}><span>{sevLabel[key]}</span><b>{fmt(value)}</b></button>)}</div>
    <p className="notice small">Находка — наблюдение или рекомендация, не всегда ошибка. Группы объединены по правилу и цели/значению; общий шаблон нужно подтвердить. Принятое исключение не меняет технический результат. UNKNOWN и NOT_RUN не считаются успешной проверкой.</p>
    <details><summary>Покрытие правил (PASS / FAIL / UNKNOWN / NOT_APPLICABLE / NOT_RUN)</summary><div className="table-wrap"><table><thead><tr><th>Правило</th>{["PASS","FAIL","UNKNOWN","NOT_APPLICABLE","NOT_RUN"].map(s=><th key={s}>{stateLabel[s]}</th>)}</tr></thead><tbody>{Object.entries(summary.by_rule).map(([id,values])=><tr key={id}><td><button className="link-button" onClick={()=>{setView("findings");setRuleId(id);setStatus("all");setSeverity("");setGroup("");reset();}}>{rules[id]?.title||id}</button></td>{["PASS","FAIL","UNKNOWN","NOT_APPLICABLE","NOT_RUN"].map(s=><td key={s}>{fmt(values[s])}</td>)}</tr>)}</tbody></table></div></details>
    <div className="actions"><button className={view==="findings"?"primary":"secondary"} onClick={()=>{setView("findings");reset();}}>Находки</button><button className={view==="groups"?"primary":"secondary"} onClick={()=>{setView("groups");reset();}}>Группы задач</button></div>
    <div className="filters findings-filters"><select aria-label="Правило" value={ruleId} onChange={e=>{setRuleId(e.target.value);reset();}}><option value="">Все правила</option>{Object.values(rules).map(r=><option key={r.id} value={r.id}>{r.title}</option>)}</select>{view==="findings"&&<>
      <select aria-label="Результат правила" value={status} onChange={e=>{setStatus(e.target.value);reset();}}>{Object.entries(stateLabel).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select><select aria-label="Важность" value={severity} onChange={e=>{setSeverity(e.target.value);reset();}}><option value="">Любая важность</option>{Object.entries(sevLabel).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select><input aria-label="Поиск находок" placeholder="URL или цель" value={query} onChange={e=>{setQuery(e.target.value);reset();}}/></>}{group&&<button className="secondary" onClick={()=>{setGroup("");reset();}}>Снять группу</button>}</div>
    <ErrorLine error={error}/>
    {view==="findings"?<div className="table-wrap"><table><thead><tr><th></th><th>Правило</th><th>URL / цель</th><th>Важность</th><th>Результат</th><th>Решение</th></tr></thead><tbody>{items.map(row=><tr key={row.id}><td>{row.status==="FAIL"&&<input type="checkbox" aria-label={"Выбрать "+row.id} checked={selection.includes(row.id)} onChange={()=>toggle(row.id,selection,setSelection)}/>}</td><td><button className="link-button" onClick={()=>{setDetail(row);setDecision(row.workflow?.state||"open");setNote(row.workflow?.note||"");}}>{rules[row.rule_id]?.title||row.rule_id}</button></td><td className="url">{row.url}{row.target&&<small className="target-line">→ {row.target}</small>}</td><td><span className={"priority "+row.severity}>{sevLabel[row.severity]}</span></td><td>{stateLabel[row.status]||row.status}</td><td>{row.status==="FAIL"?decisionLabel[row.workflow?.state||"open"]:"—"}</td></tr>)}</tbody></table>{!items.length&&<p className="empty">По фильтру нет результатов.</p>}</div>:<div className="table-wrap"><table><thead><tr><th></th><th>Правило / цель</th><th>Важность</th><th>Находок</th><th>URL</th><th>Критерий приёмки</th></tr></thead><tbody>{groups.map(row=><tr key={row.group_id}><td><input type="checkbox" aria-label={"Выбрать группу "+row.group_id} checked={selectedGroups.includes(row.group_id)} onChange={()=>toggle(row.group_id,selectedGroups,setSelectedGroups)}/></td><td className="url"><button className="link-button" onClick={()=>{setView("findings");setStatus("FAIL");setSeverity("");setQuery("");setGroup(row.group_id);setRuleId(row.rule_id);reset();}}>{rules[row.rule_id]?.title||row.rule_id}</button>{row.target&&<small className="target-line">{row.target}</small>}</td><td><span className={"priority "+row.severity}>{sevLabel[row.severity]}</span></td><td>{fmt(row.findings)}</td><td>{fmt(row.urls)}</td><td>{rules[row.rule_id]?.acceptance}</td></tr>)}</tbody></table>{!groups.length&&<p className="empty">Нет групп по фильтру.</p>}</div>}
    <div className="pager"><span className="muted">До 50 строк</span><button className="secondary" disabled={!previous.length} onClick={()=>{setCursor(previous[previous.length-1]);setPrevious(x=>x.slice(0,-1));}}>Назад</button><button className="secondary" disabled={!hasMore} onClick={()=>{setPrevious(x=>[...x,cursor]);setCursor(next);}}>Далее</button></div>
    <div className="actions"><button className="primary" disabled={busy||!selection.length&&!selectedGroups.length} onClick={()=>void recheck()}>Перепроверить выбранное ({selection.length+selectedGroups.length})</button><button className="secondary" disabled={busy} onClick={()=>{setSelection([]);setSelectedGroups([]);}}>Снять выбор</button></div>
    {detail&&<div className="detail"><div className="panel-head"><h3>Доказательство и задача</h3><button className="link-button" onClick={()=>setDetail(null)}>Закрыть</button></div><RuleText rule={rules[detail.rule_id]}/><p className="muted break small">{detail.url}{detail.target?" → "+detail.target:""} · {stateLabel[detail.status]} · {detail.confidence}</p><pre>{JSON.stringify(detail.evidence,null,2)}</pre>{detail.status==="FAIL"&&<><div className="form-grid"><label>Решение специалиста<select value={decision} onChange={e=>setDecision(e.target.value)}>{Object.entries(decisionLabel).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label><label>Комментарий<textarea rows={2} value={note} onChange={e=>setNote(e.target.value)} placeholder="Обоснование решения"/></label></div><button className="primary" disabled={busy} onClick={()=>void save()}>Сохранить решение</button></>}</div>}
    <div className="professional-export"><h3>Экспорт для работы и передачи</h3><p className="muted small">Полные файлы содержат URL и доказательства. Обезличенные файлы содержат только агрегированные показатели и общие рекомендации; в них нет адресов, данных страниц или заметок.</p><div className="actions">{[["analysis.xlsx","Excel · полный"],["developer.csv","Задачи разработчику CSV"],["findings.csv","Все находки CSV"],["client.pdf","PDF · обезличенный"],["share.xlsx","Excel · обезличенный"],["share.json","JSON · обезличенный"]].map(([filename,label])=>{const state=analysis.summary?.exports?.[filename];return <button key={filename} className="secondary" disabled={busy||state?.state!=="ready"} title={state?.error||""} onClick={()=>{setBusy(true);download("/analyses/"+analysis.id+"/download/"+filename,filename).catch(e=>setError(e.message)).finally(()=>setBusy(false));}}>{label}</button>;})}</div>{Object.entries(analysis.summary?.exports||{}).filter(([,v])=>v.state!=="ready").map(([k,v])=><p className="muted small" key={k}>{k}: {v.error||"недоступен"}</p>)}</div>
  </section>;
}

export function ComparisonFindings({comparison}:{comparison:Comparison}){
  const rules=useRules();
  const [status,setStatus]=useState("all"),[cursor,setCursor]=useState(""),[previous,setPrevious]=useState<string[]>([]);
  const [page,setPage]=useState<Page<Delta>>({items:[],has_more:false,next_after_id:""}),[open,setOpen]=useState(false),[error,setError]=useState("");
  const counts=comparison.summary?.findings;
  useEffect(()=>{if(!open||!counts)return;let active=true;
    api<Page<Delta>>("/comparisons/"+comparison.id+"/findings?"+new URLSearchParams({status,after_id:cursor,limit:"50"})).then(x=>{if(active){setPage(x);setError("");}}).catch(e=>{if(active)setError(e.message);});
    return()=>{active=false;};
  },[comparison.id,open,status,cursor,!!counts]);
  if(!counts)return <p className="muted small">Для старого сравнения реестр не рассчитан. Создай сравнение в текущей версии.</p>;
  return <div className="delta-panel"><h3>Динамика конкретных находок</h3><div className="metrics">{Object.entries(deltaLabel).map(([key,label])=><div className="metric" key={key}><small>{label}</small><strong>{fmt(counts[key])}</strong></div>)}</div><p className="muted small">«Новые» — впервые обнаруженные, не обязательно возникшие после предыдущего обхода. «Подтверждено» относится только к конкретному правилу или удалённой связи.</p><button className="secondary" onClick={()=>setOpen(x=>!x)}>{open?"Скрыть детализацию":"Открыть детализацию"}</button>{open&&<><div className="filters"><select aria-label="Статус изменения" value={status} onChange={e=>{setStatus(e.target.value);setCursor("");setPrevious([]);}}><option value="all">Все изменения</option>{Object.entries(deltaLabel).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></div><ErrorLine error={error}/><div className="table-wrap"><table><thead><tr><th>Правило</th><th>URL / цель</th><th>Статус</th><th>Основание</th></tr></thead><tbody>{page.items.map(d=>{const row=(d.after||d.before)!;return <tr key={d.id}><td>{rules[row.rule_id]?.title||row.rule_id}</td><td className="url">{row.url}{row.target&&<small className="target-line">→ {row.target}</small>}</td><td>{deltaLabel[d.status]}</td><td>{whyLabel[d.reason]||stateLabel[d.reason]||d.reason}</td></tr>;})}</tbody></table></div><div className="pager"><button className="secondary" disabled={!previous.length} onClick={()=>{setCursor(previous[previous.length-1]);setPrevious(x=>x.slice(0,-1));}}>Назад</button><button className="secondary" disabled={!page.has_more} onClick={()=>{setPrevious(x=>[...x,cursor]);setCursor(page.next_after_id);}}>Далее</button></div></>}</div>;
}
