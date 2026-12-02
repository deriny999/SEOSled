import {useEffect,useState} from "react";
import {api,saveBlob} from "../api";
import "./nexus.css";

type Counts=Record<string,number>;
type Report={run_id:string;html_pages:number;scanned_pages:number;scan_complete:boolean;status_counts:Counts;capture_counts:Counts;capture_address_counts?:Counts;log_counts:Counts;fallback_reasons:Counts;blocked_type_pages:Counts;denied_reason_pages:Counts;error_type_pages:Counts;blocked_scope_pages:Counts;navigation_frame_pages:Counts;partial_fields:Record<string,{dom:Counts;relation:Counts}>;top_blocked:{type:string;url:string;pages:number;sample_task_id:number;sample_page_url:string;review_priority?:string;hint?:string|null}[];review_priority_pages?:Counts;review_buckets?:Counts;decision_reasons?:Counts;replay_recovery_reasons?:Counts;recheck_samples?:Record<string,{task_id:number;url:string}[]>;recheck_sample_limit?:number;resource_identity_limit_reached:boolean;top_limit:number};
const labels:Record<string,string>={titles:"Title",descriptions:"Description",h1:"H1",canonical:"Canonical",
  complete:"Полный DOM в изоляции",partial:"Частичный DOM",fallback:"Fallback",unrecorded:"Нет записи",unknown:"Неизвестно",
  captured:"DOM получен",not_run:"Не запускался",dom_not_run:"DOM не запускался",capture_failed:"Не получен DOM",replay_interrupted:"Сбой после промежуточного DOM",verified_same_url:"Конечный URL подтверждён",legacy_unverified:"Исторический DOM без подтверждения URL",different_url:"Адрес не совпадает",execution_or_data:"Выполнение JS / данные",navigation:"Навигация",presentation_or_content:"Стили / контент / медиа",icon_candidate:"Возможная иконка",icon_only_candidate:"Только возможные иконки",insufficient_evidence:"Недостаточно доказательств",tag_manager_candidate:"Похож на GTM (не подтверждена безвредность)",no_execution_signal:"Не обнаружены сигналы выполнения",full_requested:"Запрошен полный DOM",unavailable:"DOM недоступен",recorded:"Журнал сохранён без отметки об усечении",truncated:"Журнал ограничен",legacy_ambiguous:"Старый флаг: сбой захвата или ограничение журнала",other_labels:"Прочие категории",
  script:"Скрипты",stylesheet:"Стили",image:"Изображения",font:"Шрифты",media:"Медиа",other:"Прочие",document:"Документы",xhr:"XHR",fetch:"Fetch",websocket:"WebSocket",
  javascript:"JavaScript",console:"Консоль",same_origin:"В рамках origin",outside_origin:"Вне origin",
  document_url_changed:"Изменился адрес документа",document_navigation_blocked:"Переход основного документа заблокирован",document_size_limit:"Лимит размера DOM",document_empty:"Пустой DOM",document_capture_unverified:"Захват DOM не подтверждён",rendered_document_unavailable:"DOM не получен",rendered_document_size_limit:"Лимит байтов DOM",rendered_parse_failure:"Ошибка разбора DOM",browser_timeout:"Тайм-аут браузера",
  out_of_scope:"Вне разрешённого origin",robots:"Запрет robots.txt",asset_type:"Тип ресурса",asset_extension:"Расширение",http_status:"HTTP-ответ зависимости",
  main:"Основной документ",subframe:"Вложенный документ",present:"Есть значение",blank:"Пустые значения",mixed:"Смешанные значения",
  empty_collection:"Нет в захваченном DOM",same:"Совпадает",different:"Различается",source_only:"Только исходный HTML / DOM не запускался",dom_only:"Только DOM"};
const local=(key:string)=>labels[key]??key;
const fmt=(value:number|undefined)=>typeof value==="number"?value.toLocaleString("ru-RU"):"—";
function CountsPanel({title,counts}:{title:string;counts:Counts}){
  return <div className="nexus-breakdown"><h4>{title}</h4>
    {Object.keys(counts).length?<dl className="nexus-count-list">{Object.entries(counts).sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0])).map(([k,n])=><div key={k}><dt>{local(k)}</dt><dd>{fmt(n)}</dd></div>)}</dl>:<p className="nexus-note">В прочитанных записях не зарегистрировано.</p>}
  </div>;
}
export function RenderDiagnostics({runId,onOpenTask}:{runId:string;onOpenTask:(id:number)=>void}){
  const [expanded,setExpanded]=useState(false),[report,setReport]=useState<Report|null>(null),[loading,setLoading]=useState(false),[error,setError]=useState(""),[revision,setRevision]=useState(0);
  useEffect(()=>{if(!expanded)return;let active=true;setLoading(true);setError("");setReport(null);
    api<Report>("/runs/"+runId+"/render-diagnostics").then(x=>{if(x.run_id!==runId)throw new Error("Несовпадение снимка");if(active)setReport(x);}).catch(e=>{if(active)setError(e instanceof Error?e.message:String(e));}).finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;};
  },[expanded,runId,revision]);
  return <section className="nexus-render-diagnostics" aria-label="Диагностика JavaScript">
    <div className="panel-head"><div><span className="nexus-kicker nexus-light-kicker">RENDER DIAGNOSTICS</span><h3>Диагностика JavaScript</h3></div><button type="button" className="secondary" aria-expanded={expanded} onClick={()=>setExpanded(x=>!x)}>{expanded?"Скрыть диагностику":"Показать диагностику"}</button></div>
    <p className="nexus-note">Сводка сохранённого снимка: захват DOM, ограничения зависимостей и наблюдения отдельных SEO-полей. Не запускает повторный обход.</p>
    {expanded&&<>
      {loading&&<p role="status" className="nexus-note">Чтение журналов…</p>}
      {error&&<p role="alert" className="error">{error}</p>}
      {report&&<>
        <p className="nexus-note">Прочитано {fmt(report.scanned_pages)} из {fmt(report.html_pages)} HTML-страниц. {!report.scan_complete?"Выборка ограничена бюджетом локального чтения. ":""}Числа в категориях могут пересекаться.</p>
        <div className="nexus-render-diag-grid"><CountsPanel title="Результат рендеринга" counts={report.status_counts}/><CountsPanel title="Захват DOM" counts={report.capture_counts}/>{report.capture_address_counts&&<CountsPanel title="Подтверждение адреса захвата" counts={report.capture_address_counts}/>}<CountsPanel title="Состояние журналов" counts={report.log_counts}/><CountsPanel title="Причины fallback" counts={report.fallback_reasons}/><CountsPanel title="Типы блокировок" counts={report.blocked_type_pages}/><CountsPanel title="Причины отказов" counts={report.denied_reason_pages}/><CountsPanel title="Ошибки браузера" counts={report.error_type_pages}/><CountsPanel title="Область блокировок" counts={report.blocked_scope_pages}/></div>
        {report.review_buckets&&<><h4>Приоритет ручной перепроверки</h4><p className="notice small">Классификация по сохранённым типам и признакам ресурсов, не оценка фактического влияния на SEO. Статусы PASS / FAIL / UNKNOWN не меняются. GTM остаётся скриптом исполнения; возможная иконка не считается доказанно безвредной.</p><div className="nexus-render-diag-grid"><CountsPanel title="Категории блокировок (могут пересекаться)" counts={report.review_priority_pages??{}}/><CountsPanel title="Распределение неполных наблюдений" counts={report.review_buckets}/>{report.decision_reasons&&<CountsPanel title="Почему выбран или пропущен DOM" counts={report.decision_reasons}/>} {!!Object.keys(report.replay_recovery_reasons??{}).length&&<CountsPanel title="Сохранён промежуточный DOM после сбоя" counts={report.replay_recovery_reasons??{}}/>}</div>
        <div className="table-wrap" tabIndex={0} aria-label="Выборки для перепроверки"><table><thead><tr><th scope="col">Категория</th><th scope="col">Страниц</th><th scope="col">Примеры</th><th scope="col">Действие</th></tr></thead><tbody>{Object.entries(report.review_buckets).map(([k,n])=>{const sample=report.recheck_samples?.[k]??[];return <tr key={k}><td>{local(k)}</td><td>{fmt(n)}</td><td>{sample.length}</td><td>{sample.length>0&&<div className="actions"><button type="button" className="link-button" onClick={()=>onOpenTask(sample[0].task_id)}>Открыть URL</button><button type="button" className="secondary" onClick={()=>saveBlob(new Blob([sample.map(x=>x.url).join("\n")+"\n"],{type:"text/plain;charset=utf-8"}),"render-recheck-"+k+".txt")}>Скачать TXT</button></div>}</td></tr>;})}</tbody></table></div><p className="nexus-note">До {report.recheck_sample_limit??50} сохранённых URL на категорию, в порядке обхода. TXT не запускает запросы автоматически.</p></>}
        <h4>Наиболее частые зарегистрированные блокировки</h4>
        <p className="nexus-note">Один ресурс учитывается не более одного раза на страницу. Это не оценка безвредности ресурса и не полный список зависимостей.</p>
        {report.resource_identity_limit_reached&&<p className="notice small">Достигнут лимит уникальных ресурсов. Ранжирование ограничено сохранёнными группами.</p>}
        {report.top_blocked.length?<div className="table-wrap"><table><thead><tr><th>Ресурс</th><th>Тип / приоритет</th><th>Страниц</th><th>Пример</th></tr></thead><tbody>{report.top_blocked.map(x=><tr key={x.type+"\u0000"+x.url}><td className="url">{x.url}</td><td>{local(x.type)}{x.review_priority&&<small className="nexus-url-title">{local(x.review_priority)}</small>}{x.hint&&<small className="nexus-url-title">{local(x.hint)}</small>}</td><td>{fmt(x.pages)}</td><td><button type="button" className="link-button" title={x.sample_page_url} onClick={()=>onOpenTask(x.sample_task_id)}>Открыть пример</button></td></tr>)}</tbody></table></div>:<p className="nexus-note">В прочитанных записях нет блокировок с сохранённым URL.</p>}
        <h4>SEO-поля в частичном DOM</h4>
        <p className="nexus-note">Совпадение с исходным HTML относится только к двум наблюдениям. Пустое поле в частичном DOM не доказывает отсутствия элемента после полной загрузки.</p>
        <div className="table-wrap"><table><thead><tr><th>Поле</th><th>Есть значение</th><th>Пустые / смешанные</th><th>Пустая коллекция</th><th>Недоступно</th><th>Совпадает с HTML</th><th>Изменилось</th></tr></thead><tbody>{Object.entries(report.partial_fields).map(([k,x])=><tr key={k}><th scope="row">{local(k)}</th><td>{fmt(x.dom.present??0)}</td><td>{fmt((x.dom.blank??0)+(x.dom.mixed??0))}</td><td>{fmt(x.dom.empty_collection??0)}</td><td>{fmt(x.dom.unavailable??0)}</td><td>{fmt(x.relation.same??0)}</td><td>{fmt(x.relation.different??0)}</td></tr>)}</tbody></table></div>
        {!!Object.keys(report.navigation_frame_pages).length&&<CountsPanel title="Заблокированные переходы по типу фрейма" counts={report.navigation_frame_pages}/>}
        <p className="notice small">Технические PASS / FAIL / UNKNOWN и покрытие графа не меняются при чтении этой диагностики.</p>
      </>}
      <button type="button" className="secondary" disabled={loading} onClick={()=>setRevision(x=>x+1)}>Обновить диагностику</button>
    </>}
  </section>;
}
