import type { ReactNode } from "react";
import "./nexus.css";

type Fields = {
  title?: string | null;
  titles?: string[] | null;
  descriptions?: string[] | null;
  h1?: string[] | null;
  canonical?: string[] | null;
  noindex?: Record<string, boolean | null>;
};
type Evidence = {
  version: number;
  decision?:{strategy:string;action:string;reason:string}|null;
  replay_recovery?:{captured_pass:number;failed_pass:number;reason:string}|null;
  review_priorities?:Record<string,number>;
  http_status: number | null;
  render_status?: string | null;
  source?: {basis: string; fields: Fields} | null;
  dom?: {basis: string; fields: Fields} | null;
  dom_capture: {state:string; address_verification?:string; reason?:string|null; final_url?:string|null};
  dependency_coverage: string;
  diagnostics: {
    blocked_types?: Record<string,number>|null;
    denied_reasons?: Record<string,number>|null;
    error_types?: Record<string,number>|null;
    events_truncated?:boolean|null;
    event_log_version?:number|null;
    diagnostics_incomplete?:boolean;
  };
  changes?: Record<string,boolean|null>|null;
  field_observations?:Record<string,{source:string;dom:string;relation:string;basis:string}>;
  blocked_navigation?:{frame:string;url:string}[];
};
type Inspection = {url?:string;kind?:string;state?:string;http_status?:number|null;attempts?:number;reason?:string;render_evidence?:Evidence;};

const labels: Record<string,string>={
  complete:"Полный в изоляции",partial:"Частичный DOM",fallback:"Статический fallback",adaptive_dom_not_run:"DOM не запускался по выборочной стратегии",replay_recovered_partial:"Сохранён предыдущий проход DOM",
  not_run:"Не запускался",captured:"DOM получен",unavailable:"DOM недоступен",unknown:"Неизвестно",
  complete_within_isolation:"Полное в рамках изоляции",limited:"Ограниченное",
  document_url_changed:"Изменился адрес документа",document_navigation_blocked:"Переход основного документа заблокирован",document_size_limit:"Лимит размера DOM",
  document_empty:"Пустой DOM",rendered_parse_failure:"Ошибка разбора DOM",
  blocked_or_incomplete:"Заблокированы зависимости или неполные данные",
  isolated_replay:"Изолированное воспроизведение",rendered_document_unavailable:"DOM не получен",
  browser_timeout:"Тайм-аут браузера",out_of_scope:"Вне разрешённого origin",
  robots:"Запрещено robots.txt",http_status:"HTTP-ответ зависимости",asset_type:"Тип ресурса",
  asset_extension:"Расширение ресурса",script:"Скрипты",stylesheet:"Стили",image:"Изображения",
  xhr:"XHR",fetch:"Fetch",other:"Прочие",document:"Документы",javascript:"JavaScript",console:"Консоль",
  present:"Есть значение",blank:"Пустые значения",mixed:"Есть пустые значения",empty_collection:"Нет в наблюдении",
  isolated_complete:"Полное наблюдение в изоляции",isolated_partial:"Частичное наблюдение",source_only:"Только исходный HTML",
  main:"Основной документ",subframe:"Вложенный документ",document_capture_unverified:"Захват DOM не подтверждён",
  rendered_document_size_limit:"Лимит байтов DOM",
};
const local=(value:string|null|undefined)=>value?labels[value]??value:"Неизвестно";

function Values({value}:{value:unknown}) {
  if(value===null||value===undefined)return <span className="nexus-note">Не наблюдалось</span>;
  if(Array.isArray(value)){
    if(!value.length)return <span className="nexus-note">Нет в сохранённом наблюдении</span>;
    return <ul className="nexus-values">{value.map((item,i)=><li key={i}>{item===""?<em>Пустое значение</em>:String(item)}</li>)}</ul>;
  }
  if(typeof value==="boolean")return <>{value?"Да":"Нет"}</>;
  return <>{String(value)}</>;
}

function Counts({title,values}:{title:string;values:Record<string,number>|undefined|null}){
  return <div className="nexus-breakdown">
    <h4>{title}</h4>
    {values==null?<p className="nexus-note">Данные отсутствуют</p>:
      Object.keys(values).length===0?<p className="nexus-note">Не зарегистрировано</p>:
      <dl className="nexus-count-list">{Object.entries(values).sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0])).map(([key,n])=>
        <div key={key}><dt>{local(key)}</dt><dd>{n.toLocaleString("ru-RU")}</dd></div>)}</dl>}
  </div>;
}

function Fact({label,children}:{label:string;children:ReactNode}){
  return <div className="nexus-kpi"><span>{label}</span><b>{children}</b></div>;
}

export function URLInspector({detail}:{detail:unknown}) {
  const task=(detail&&typeof detail==="object"?detail:{}) as Inspection;
  const e=task.render_evidence;
  const fields:[keyof Fields,string][]=[["titles","Title"],["descriptions","Description"],["h1","H1"],["canonical","Canonical"]];
  const agents=Array.from(new Set([...Object.keys(e?.source?.fields.noindex??{}),...Object.keys(e?.dom?.fields.noindex??{})])).sort();
  return <div className="nexus-inspector">
    <div className="nexus-inspector-address"><span className="nexus-kicker">URL INSPECTOR</span><p>{task.url??"Неизвестный URL"}</p></div>
    <div className="nexus-kpis">
      <Fact label="HTTP">{task.http_status??"Нет кода"}</Fact>
      <Fact label="Попытки">{task.attempts??"—"}</Fact>
      <Fact label="Рендеринг">{local(e?.render_status)}</Fact>
      <Fact label="Получение DOM">{local(e?.dom_capture.state)}</Fact>
    </div>
    {e&&<>
      <p className="nexus-note">{e.dependency_coverage==="limited"
        ?"DOM или исходный HTML доступны как отдельные наблюдения. Ограничения не позволяют считать всю страницу проверенной и не подтверждают отсутствие SEO-проблем."
        :e.dependency_coverage==="complete_within_isolation"
        ?"Рендеринг завершён в рамках изолированного браузера; это не доказательство индексации или идентичности поисковому роботу."
        :"Представлены сохранённые исходные данные; полный JavaScript-рендеринг не выполнялся."}</p>
      <div className="nexus-capture"><span>Покрытие зависимостей: <b>{local(e.dependency_coverage)}</b></span>
        {e.dom_capture.reason&&<span>Диагностика: <b>{local(e.dom_capture.reason)}</b></span>}
        {e.dom_capture.final_url&&e.dom_capture.final_url!==task.url&&<span>Адрес после выполнения: <b>{e.dom_capture.final_url}</b></span>}
      </div>
      {e.dom_capture.address_verification==="legacy_unverified"&&<p className="notice small">Исторический DOM: конечный адрес захвата не подтверждён сохранённым журналом. Это наблюдение прежнего движка, а не новая проверка соответствия URL.</p>}
      {e.dom_capture.address_verification==="different_url"&&<p className="notice small">Адрес захваченного документа отличается от проверяемого URL. Его DOM не используется в этой карточке.</p>}
      {e.replay_recovery&&<p className="notice small">Сохранён DOM прохода {e.replay_recovery.captured_pass}; проход {e.replay_recovery.failed_pass} не завершился ({e.replay_recovery.reason}). Это промежуточное наблюдение, не итоговый полный DOM.</p>}
      {e.decision&&<p className="nexus-note">Стратегия: {e.decision.strategy==="adaptive"?"выборочный DOM":"полный DOM"} · {e.decision.action==="source_only"?"сохранён исходный HTML без запуска браузера":"назначен запуск браузера"} ({e.decision.reason}).</p>}
      {(e.source||e.dom)&&<>
        <h4>Исходный HTML и наблюдаемый DOM</h4>
        <div className="table-wrap" role="region" tabIndex={0} aria-label="Таблица SEO-доказательств"><table className="nexus-evidence-table">
          <thead><tr><th>Поле</th><th>Исходный HTML</th><th>Изолированный DOM</th><th>Изменение</th><th>Основание наблюдения</th></tr></thead>
          <tbody>{fields.map(([key,label])=><tr key={key}>
            <th scope="row">{label}</th>
            <td><Values value={e.source?.fields[key]}/>{e.field_observations?.[key]&&<small className="nexus-url-title">{local(e.field_observations[key].source)}</small>}</td>
            <td><Values value={e.dom?.fields[key]}/>{e.field_observations?.[key]&&<small className="nexus-url-title">{local(e.field_observations[key].dom)}</small>}</td>
            <td>{e.changes?.[key]===true?"Различаются":e.changes?.[key]===false?"Совпадают в наблюдениях":"—"}</td>
            <td>{local(e.field_observations?.[key]?.basis)}</td>
          </tr>)}
          {agents.map(agent=><tr key={"agent-"+agent}><th scope="row">noindex · {agent}</th><td><Values value={e.source?.fields.noindex?.[agent]}/></td><td><Values value={e.dom?.fields.noindex?.[agent]}/></td><td>—</td><td>{e.dom&&e.render_status==="partial"?"Частичный DOM; отсутствие директивы не подтверждено":"Сохранённое наблюдение"}</td></tr>)}</tbody>
        </table></div>
      </>}
      {!!e.blocked_navigation?.length&&<><h4>Заблокированные переходы</h4><p className="nexus-note">Зафиксированные браузером попытки. Не подтверждают HTTP-редирект или доступность цели.</p><div className="table-wrap" role="region" tabIndex={0} aria-label="Таблица заблокированных переходов"><table><thead><tr><th>Фрейм</th><th>Запрошенный URL</th></tr></thead><tbody>{e.blocked_navigation.map((x,i)=><tr key={i}><td>{local(x.frame)}</td><td className="url">{x.url}</td></tr>)}</tbody></table></div></>}
      {e.render_status!=="not_run"&&<><h4>Диагностика зависимостей</h4><div className="nexus-diagnostic-grid">
        <Counts title={e.replay_recovery?"Блокировки сохранённого промежуточного прохода":"Блокировки в финальном replay"} values={e.diagnostics.blocked_types}/>
        <Counts title="Причины отказа в загрузке" values={e.diagnostics.denied_reasons}/>
        <Counts title="Ошибки браузера" values={e.diagnostics.error_types}/>
      </div>{e.diagnostics.diagnostics_incomplete&&<p className="nexus-warning nexus-note">Часть диагностических данных отсутствует или некорректна.</p>}{e.diagnostics.events_truncated&&<p className="nexus-warning nexus-note">{e.render_status==="fallback"&&e.diagnostics.event_log_version!==2?"Исторический флаг ограничения мог обозначать сбой захвата DOM; полнота журнала неизвестна.":"Журнал событий ограничен; показанные числа не являются полным счётчиком."}</p>}</>}
    </>}
    <details className="nexus-raw"><summary>Исходные технические данные (JSON)</summary><pre>{JSON.stringify(detail,null,2)}</pre></details>
  </div>;
}
