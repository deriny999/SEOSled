import { useId } from "react";
import type { Progress, Run } from "../types";
import "./nexus.css";

const count = (value: number | undefined | null) =>
  typeof value === "number" && Number.isFinite(value) ? value.toLocaleString("ru-RU") : "—";
const duration = (value: number | null | undefined) =>
  typeof value !== "number" || !Number.isFinite(value) ? "—"
    : value < 60 ? Math.ceil(value) + " с"
    : value < 3600 ? Math.ceil(value / 60) + " мин"
    : (value / 3600).toLocaleString("ru-RU", {maximumFractionDigits: 1}) + " ч";

const kindNames: Record<string, string> = {
  page: "Страницы", asset: "Ресурсы", sitemap: "XML Sitemap", robots: "Robots.txt",
};
const phaseNames: Record<string, string> = {
  response_wait: "Ожидание HTTP-ответа", response_body: "Чтение тела ответа",
  dns: "DNS", connect: "Подключение", tls: "TLS", request_write: "Отправка запроса",
  local_pool: "Локальная очередь", budget: "Бюджет времени",
};
const stages = ["done", "failed", "skipped", "pending", "leased"] as const;
const stageLabels = {
  done: "Завершённые", failed: "Сбой задания", skipped: "Пропущенные",
  pending: "Ожидают", leased: "В обработке",
} as const;

function totalFor(row: Record<string,number>) {
  return stages.reduce((sum,key)=>sum+(row[key]??0),0);
}
function terminalFor(row: Record<string,number>) {
  return (row.done??0)+(row.failed??0)+(row.skipped??0);
}

export function MissionControl({run}: {run: Run}) {
  const id = useId();
  const p: Progress = run.progress ?? {};
  const total=p.known_tasks;
  const terminal=p.terminal_tasks;
  const hasProgress=typeof total==="number"&&typeof terminal==="number";
  const percent=hasProgress&&total!>0?Math.max(0,Math.min(100,terminal!/total!*100)):null;
  const running=["running","pause_requested","stop_requested"].includes(run.state);
  const recovery=p.recovery_state;
  const recoveryText=recovery==="normal"?"Обычный режим"
    :recovery==="paused"?"Ожидание контрольного запроса"
    :recovery==="exhausted"?"Исчерпан лимит восстановления":"Не определено";
  const kinds=Object.entries(p.by_kind??{}).sort(([a],[b])=>
    (["page","asset","sitemap","robots"].indexOf(a)+5)%5
      -(["page","asset","sitemap","robots"].indexOf(b)+5)%5 || a.localeCompare(b));
  const eta=running&&recovery==="normal"?duration(p.known_queue_eta_seconds):"—";
  const rate=running&&typeof p.recent_tasks_per_second==="number"&&Number.isFinite(p.recent_tasks_per_second)
    ?p.recent_tasks_per_second.toLocaleString("ru-RU",{maximumFractionDigits:2})+" /с":"—";
  const renderCounts=run.coverage?.rendering_counts;
  const jsMode=run.coverage?.rendering==="isolated_javascript"||(!run.imported&&run.config.rendering==="javascript");
  const staticMode=!run.imported&&!jsMode;
  const activeTasks=p.active_tasks??(p.active_task?[p.active_task]:[]);
  const concurrency=run.config.concurrency??1;
  return <section className="nexus-mission" aria-labelledby={id}>
    <div className="nexus-mission-hero">
      <div className="nexus-hero-head">
        <div><span className="nexus-kicker">MISSION CONTROL</span><h3 id={id}>Мониторинг обхода</h3></div>
        <span className={"nexus-mode "+(recovery==="normal"?"normal":recovery==="paused"||recovery==="exhausted"?"warning":"")}>
          <span aria-hidden="true" className="nexus-dot"/>{recoveryText}
        </span>
      </div>
      <div className="nexus-completion">
        <strong>{percent===null?"—":percent.toLocaleString("ru-RU",{maximumFractionDigits:1})+"%"}</strong>
        <div><span>Обработано из известных задач</span><b>{count(terminal)} / {count(total)}</b></div>
      </div>
      <progress aria-label="Прогресс известной очереди" value={hasProgress?Math.min(terminal!,total!):undefined} max={total&&total>0?total:1}/>
      <div className="nexus-hero-foot"><span>Очередь может расти при обнаружении URL</span><span>Оценка очереди: <b>{eta}</b></span></div>
      <div className="nexus-execution"><span>{run.imported?"Исторический снимок":concurrency>1?(run.config.rendering==="javascript"?"Chromium Pool · эксперимент":"Конкурентный HTML · эксперимент"):"Последовательный режим"}</span><span>{run.imported?"Не возобновляется":<>Активные задания: <b>{p.counts?.leased===undefined?"—":count(p.counts.leased)} / {concurrency}</b></>}</span></div>
    </div>
    <div className="nexus-kpis">
      {[["В очереди",count(p.pending_tasks)],[run.imported&&p.network_attempts_scope!=="all_recorded"?"Основные сетевые попытки":"Сетевые попытки",count(p.network_attempts)],
        ["Из них рендеринг",count(p.render_network_attempts)],["Темп обработки",rate]].map(([label,value])=>
        <div className="nexus-kpi" key={label}><span>{label}</span><strong>{value}</strong></div>)}
    </div>
    <div className="nexus-mission-details">
      <div className="nexus-breakdown">
        <div className="nexus-subhead"><h4>Состав очереди</h4><span>Задания, не уникальные HTML</span></div>
        {kinds.length?kinds.map(([kind,row])=><div className="nexus-kind-row" key={kind}>
          <span>{kindNames[kind]??kind}</span>
          <progress aria-label={"Обработка: "+(kindNames[kind]??kind)} value={terminalFor(row)} max={totalFor(row)||1}/>
          <b>{count(terminalFor(row))} / {count(totalFor(row))}</b>
        </div>):<p className="nexus-note">Детализация очереди пока недоступна.</p>}
      </div>
      <div className="nexus-breakdown">
        <div className="nexus-subhead"><h4>Состояние задач</h4></div>
        <div className="nexus-outcomes">{stages.map(state=><div key={state}>
          <span><i className={"nexus-outcome-dot "+state}/>{stageLabels[state]}</span>
          <b>{count(p.counts?.[state])}</b>
        </div>)}</div>
        <p className="nexus-note">Завершённое задание не обязательно означает HTTP 200.</p>
      </div>
    </div>
    {jsMode&&renderCounts&&(Object.keys(renderCounts).length>0||run.coverage?.html_pages===0)?<div className="nexus-render-summary">
      <h4>Покрытие рендеринга</h4><span>Полный DOM: <b>{count(renderCounts.complete??0)}</b></span>
      <span>Частичный: <b>{count(renderCounts.partial??0)}</b></span><span>Fallback: <b>{count(renderCounts.fallback??0)}</b></span>{renderCounts.source_only!==undefined&&<span>DOM не запускался: <b>{count(renderCounts.source_only)}</b></span>}
    </div>:<div className="nexus-render-summary"><h4>JavaScript</h4><span>{staticMode?"Браузерный рендеринг не выполнялся":jsMode?"Итоговая сводка DOM пока недоступна":"Режим исторического снимка не подтверждён"}</span></div>}
    <div className="nexus-diagnostics">
      {running&&activeTasks.length>0&&<div className="nexus-active-list"><b>Активные задания</b>{activeTasks.map((task,i)=><p key={task.kind+":"+task.url+":"+i}>{kindNames[task.kind]??task.kind} · {task.url}</p>)}</div>}
      {p.dispatch_summary&&((!run.imported&&concurrency>1)||Object.keys(p.dispatch_summary).length>0)&&<p><b>Резервирование:</b> завершено {count(p.dispatch_summary.finished??0)} · активно {count(p.dispatch_summary.reserved??0)} · прервано {count(p.dispatch_summary.abandoned??0)}. Прерванная резервация не подтверждает HTTP-запрос.</p>}
      {!!p.render_unfinished_reservations&&<p><b>Зависимости без результата:</b> {count(p.render_unfinished_reservations)}. Не включены в завершённые сетевые попытки.</p>}
      {p.last_transport_error&&<p><b>Последняя транспортная ошибка:</b> {phaseNames[p.last_transport_error.failure_stage??""]??p.last_transport_error.error} · {p.last_transport_error.url}</p>}
      {p.recovery_probe&&recovery&&recovery!=="normal"&&<p className="nexus-warning"><b>Контрольный URL:</b> {p.recovery_probe.url}{p.recovery_pause_until?" · повтор не ранее "+new Date(p.recovery_pause_until*1000).toLocaleTimeString("ru-RU"):""}</p>}
      {p.deferred_tasks? <p><b>Отложено по лимиту:</b> {count(p.deferred_tasks)}</p>:null}
    </div>
  </section>;
}
