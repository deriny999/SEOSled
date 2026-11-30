"""Build a self-contained, read-only HTML view of a saved crawl and audit.

The caller supplies both documents. No network access, JavaScript, external
assets, or links are required to open the resulting file.
"""

from __future__ import annotations

from collections import Counter
from html import escape
from typing import Any


_MAX_ROWS = 50

_CSS = """
:root {
  color-scheme: light;
  --ground: #f4f5f0;
  --paper: #fffefa;
  --ink: #172c27;
  --muted: #4c5e57;
  --line: #d2dbd3;
  --accent: #175a4b;
  --accent-soft: #e4f0e9;
  --notice: #59420d;
  --notice-bg: #fff3d7;
  --radius: 10px;
  --space-1: 4px;
  --space-2: 8px;
  --space-3: 12px;
  --space-4: 16px;
  --space-5: 24px;
  --space-6: 32px;
  --space-7: 48px;
  --font: system-ui, -apple-system, 'Segoe UI', sans-serif;
}
* { box-sizing: border-box; }
html { background: var(--ground); color: var(--ink); font-family: var(--font); }
body { margin: 0; font-size: 16px; line-height: 1.5; }
::selection { background: var(--accent-soft); color: var(--ink); }
main { max-width: 1160px; padding: var(--space-7) var(--space-6); margin: 0 auto; }
header { display: flex; justify-content: space-between; align-items: end; gap: var(--space-5); padding-bottom: var(--space-6); }
.brand { color: var(--accent); font-weight: 700; font-size: 14px; margin: 0 0 var(--space-2); }
h1, h2, h3, p, dl { margin: 0; }
h1 { font-size: clamp(30px, 4vw, 42px); line-height: 1.1; letter-spacing: -.025em; }
h2 { font-size: 22px; line-height: 1.25; letter-spacing: -.01em; }
h3 { font-size: 17px; line-height: 1.3; }
.subtle, .note { color: var(--muted); }
.subtle { margin-top: var(--space-3); max-width: 72ch; overflow-wrap: anywhere; }
.meta { color: var(--muted); font-size: 14px; text-align: right; white-space: nowrap; }
.coverage { border: 1px solid var(--line); border-radius: var(--radius); background: var(--paper); padding: var(--space-5); }
.coverage h2 { font-size: 20px; }
.coverage p { margin-top: var(--space-2); }
.state { display: inline-block; padding: var(--space-1) var(--space-2); margin-bottom: var(--space-3); border-radius: var(--space-1); background: var(--accent-soft); color: var(--accent); font-size: 13px; font-weight: 700; }
.state.caution { background: var(--notice-bg); color: var(--notice); }
.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--space-5); padding: var(--space-6) 0; border-bottom: 1px solid var(--line); }
.metrics dt { color: var(--muted); font-size: 14px; }
.metrics dd { margin: var(--space-1) 0 0; font-size: 30px; font-weight: 700; line-height: 1.15; font-variant-numeric: tabular-nums; }
section.block { padding-top: var(--space-7); }
.section-head { display: flex; justify-content: space-between; align-items: baseline; gap: var(--space-4); margin-bottom: var(--space-4); }
.section-head .note { font-size: 14px; }
.section-intro { max-width: 80ch; margin-bottom: var(--space-4); }
.stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }
.stats div { padding: var(--space-4) var(--space-4) var(--space-4) 0; }
.stats dt { color: var(--muted); font-size: 14px; }
.stats dd { margin: var(--space-1) 0 0; font-weight: 700; font-size: 22px; font-variant-numeric: tabular-nums; }
.table-wrap { overflow-x: auto; border-top: 1px solid var(--line); }
table { width: 100%; border-collapse: collapse; text-align: left; }
th, td { border-bottom: 1px solid var(--line); padding: var(--space-3) var(--space-3) var(--space-3) 0; vertical-align: top; }
th { color: var(--muted); font-size: 13px; font-weight: 650; }
td { font-size: 14px; overflow-wrap: anywhere; }
.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.cell-label { display: none; }
.secondary { display: block; color: var(--muted); font-size: 13px; margin-top: var(--space-1); }
.empty { padding: var(--space-4) 0; color: var(--muted); border-top: 1px solid var(--line); }
.subsection { margin-top: var(--space-6); }
.subsection h3 { margin-bottom: var(--space-2); }
.subsection > .note { margin-bottom: var(--space-3); font-size: 14px; }
footer { margin-top: var(--space-7); padding-top: var(--space-5); border-top: 1px solid var(--line); color: var(--muted); font-size: 14px; }
footer p + p { margin-top: var(--space-2); }
@media (max-width: 700px) {
  main { padding: var(--space-6) var(--space-4); }
  header { display: block; }
  .meta { text-align: left; margin-top: var(--space-4); }
  .metrics, .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-4); }
  .metrics { padding: var(--space-5) 0; }
  .metrics dd { font-size: 26px; }
  .stats div { padding: var(--space-3) 0; }
  .section-head { display: block; }
  .section-head .note { display: block; margin-top: var(--space-1); }
  .responsive thead { display: none; }
  .responsive, .responsive tbody, .responsive tr, .responsive td { display: block; width: 100%; }
  .responsive tr { padding: var(--space-3) 0; border-bottom: 1px solid var(--line); }
  .responsive td { display: grid; grid-template-columns: minmax(92px, 35%) minmax(0, 1fr); gap: var(--space-3); border: 0; padding: var(--space-1) 0; }
  .responsive .cell-label { display: block; color: var(--muted); font-size: 13px; }
  .responsive .num { text-align: left; white-space: normal; }
  .responsive .secondary { grid-column: 2; }
}
@media print {
  html { background: white; }
  main { max-width: none; padding: 0; }
  section, tr { break-inside: avoid; }
}
"""


def _object(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list | None:
    return value if isinstance(value, list) else None


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _size(value: Any) -> int | None:
    return len(value) if isinstance(value, list) else None


def _number(value: Any) -> str:
    value = _count(value)
    return str(value) if value is not None else "—"


def _text(value: Any, fallback: str = "—") -> str:
    if not isinstance(value, str) or not value:
        return fallback
    # Text is placed only in element content, never in a URL or executable code.
    value = "".join(char if char in "\n\t" or ord(char) >= 32 else " " for char in value)
    if len(value) > 2048:
        value = value[:2048] + "…"
    return escape(value, quote=True)


def _stat(label: str, value: Any) -> str:
    return f"<div><dt>{escape(label)}</dt><dd>{_number(value)}</dd></div>"


def _cell(label: str, value: str, *, numeric: bool = False) -> str:
    cls = ' class="num"' if numeric else ""
    return f'<td{cls}><span class="cell-label">{escape(label)}</span><span>{value}</span></td>'


def _http_status(value: Any) -> int | None:
    value = _count(value)
    return value if value is not None and 100 <= value <= 599 else None


def _observed(task: dict) -> bool:
    return task.get("state") in {"done", "failed"} and _http_status(task.get("http_status")) is not None


def _coverage(audit: dict) -> tuple[str, str, list[str], bool]:
    data = _object(audit.get("coverage"))
    status = data.get("status") if isinstance(data.get("status"), str) else "unknown"
    labels = {
        "complete_within_crawl": ("Завершён в заданных границах", "Завершённый обход не доказывает охват всех страниц сайта."),
        "limited": ("Обход ограничен", "Часть страниц могла остаться непроверенной из-за установленного лимита."),
        "incomplete": ("Обход не завершён", "В результатах есть незавершённые задания или другие пробелы."),
        "unavailable": ("Недостаточно данных", "Сохранённых данных недостаточно для полноценного анализа."),
        "unknown": ("Полнота не установлена", "В отчёте недостаточно сведений для оценки полноты обхода."),
    }
    title, description = labels.get(status, labels["unknown"])
    if data.get("scope_mode") == "list":
        description += " Режим списка URL: результаты относятся только к выбранным адресам и зависимостям."
    reasons = _list(data.get("limit_reasons")) or []
    reason_labels = {
        "discovery_budget": "достигнут лимит обнаруженных URL",
        "request_budget": "достигнут лимит запросов",
        "time_budget": "достигнут лимит времени",
        "interrupted": "работа прервана",
        "outage_probe_budget": "исчерпаны попытки восстановления связи",
    }
    rendered = [reason_labels.get(reason, reason) for reason in reasons if isinstance(reason, str)]
    return title, description, rendered, status != "complete_within_crawl"


def _status_table(tasks: list[dict] | None) -> str:
    if tasks is None:
        return '<p class="empty">Нет сохранённого списка страниц.</p>'
    codes = Counter(_http_status(task.get("http_status")) // 100 for task in tasks if _observed(task))
    labels = ((1, "1xx", "Информационные"), (2, "2xx", "Успешные"),
              (3, "3xx", "Перенаправления"), (4, "4xx", "Ошибки клиента"),
              (5, "5xx", "Ошибки сервера"))
    rows = "".join(
        "<tr>" + _cell("Класс", code) + _cell("Тип", description)
        + _cell("Страниц", _number(codes[number]), numeric=True) + "</tr>"
        for number, code, description in labels
    )
    return ('<div class="table-wrap"><table class="responsive"><thead><tr><th scope="col">Класс</th>'
            '<th scope="col">Тип ответа</th><th class="num" scope="col">Страниц</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>')


def _redirect_result(value: Any) -> str:
    redirect = _object(value)
    outcome = redirect.get("outcome") if isinstance(redirect.get("outcome"), str) else None
    labels = {
        "final_http": "Конечный ответ",
        "loop": "Цикл",
        "unobserved": "Цель не проверена",
        "ambiguous_location": "Неоднозначная цель",
        "invalid_location": "Некорректная цель",
        "unobserved_location": "Цель неизвестна",
    }
    label = labels.get(outcome, "Нет данных")
    status = _http_status(redirect.get("final_http_status"))
    return f"{label}: {status}" if outcome == "final_http" and status is not None else label


def _link_table(groups: Any, *, redirects: bool) -> str:
    values = _list(groups)
    if values is None:
        return '<p class="empty">Данные о ссылках недоступны.</p>'
    if not values:
        return '<p class="empty">В сохранённых данных такие ссылки не обнаружены.</p>'
    rows = []
    for item in values[:_MAX_ROWS]:
        group = _object(item)
        occurrences = _list(group.get("occurrences")) or []
        first = _object(occurrences[0]) if occurrences else {}
        location = _object(group.get("location"))
        region = _text(location.get("region"))
        container = _text(location.get("container"))
        location_text = region if container == "—" else f"{region}<span class=\"secondary\">{container}</span>"
        result = _redirect_result(group.get("redirect")) if redirects else _number(group.get("http_status"))
        rows.append("<tr>" + _cell("Цель", _text(group.get("target")))
                    + _cell("Результат", result)
                    + _cell("Источник", _text(first.get("source")))
                    + _cell("Расположение", location_text)
                    + _cell("Вхождений", _number(group.get("occurrences_count")), numeric=True) + "</tr>")
    tail = f'<p class="note">Показано {min(len(values), _MAX_ROWS)} из {len(values)} групп.</p>' if len(values) > _MAX_ROWS else ""
    return ('<div class="table-wrap"><table class="responsive"><thead><tr><th scope="col">Цель</th>'
            '<th scope="col">Результат</th><th scope="col">Первый источник</th>'
            '<th scope="col">Расположение</th><th class="num" scope="col">Вхождений</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>{tail}')


def _sections_table(value: Any) -> str:
    sections = _list(value)
    if sections is None:
        return '<p class="empty">Данные по разделам недоступны.</p>'
    if not sections:
        return '<p class="empty">В сохранённых данных нет разделов.</p>'
    rows = []
    for item in sections[:_MAX_ROWS]:
        section = _object(item)
        raw_statuses = section.get("indexability")
        statuses = raw_statuses if isinstance(raw_statuses, dict) else None
        rows.append("<tr>" + _cell("Раздел", _text(section.get("path_prefix")))
                    + _cell("URL", _number(section.get("url_count")), numeric=True)
                    + _cell("Допускается", _number(statuses.get("eligible", 0) if statuses is not None else None), numeric=True)
                    + _cell("Недостаточно данных", _number(statuses.get("unknown", 0) if statuses is not None else None), numeric=True) + "</tr>")
    tail = f'<p class="note">Показано {min(len(sections), _MAX_ROWS)} из {len(sections)} разделов.</p>' if len(sections) > _MAX_ROWS else ""
    return ('<div class="table-wrap"><table class="responsive"><thead><tr><th scope="col">Раздел</th>'
            '<th class="num" scope="col">URL</th><th class="num" scope="col">Допускается</th>'
            '<th class="num" scope="col">Недостаточно данных</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>{tail}')


def _indexability(site: dict) -> list[int | None]:
    pages = _list(site.get("pages"))
    if pages is None:
        return [None, None, None, None, None, None]
    raw_statuses = (_object(_object(page).get("indexability")).get("status") for page in pages)
    statuses = Counter(value if isinstance(value, str) else "unknown" for value in raw_statuses)
    known = {"eligible", "ineligible", "blocked", "unknown", "alternate", "conditional"}
    unknown = statuses["unknown"] + sum(number for key, number in statuses.items() if key not in known)
    return [statuses["eligible"], statuses["ineligible"], statuses["blocked"], unknown, statuses["alternate"], statuses["conditional"]]


def _content_stats(value: Any) -> tuple[list[int | None], str]:
    if not isinstance(value, dict):
        return [None, None, None, None], "Данные о содержимом отсутствуют в этом отчёте."
    pages, unknown = _list(value.get("pages")), _list(value.get("unknown"))
    has_data = pages is not None and (bool(pages) or not unknown)
    duplicates = _size(value.get("exact_duplicates")) if has_data else None
    similar = _size(value.get("similarity_candidates")) if has_data else None
    coverage = _object(value.get("similarity_coverage"))
    note = "Точные и похожие тексты рассчитаны только по сохранённым данным."
    if coverage.get("partial") is True:
        note += " Сравнение похожих текстов охватывает не все подходящие страницы."
    return [_size(pages), duplicates, similar, _size(unknown)], note


def _markup_stats(value: Any) -> tuple[list[int | None], str]:
    if not isinstance(value, dict):
        return [None, None, None, None], "Данные разметки отсутствуют в этом отчёте."
    ld = _object(value.get("json_ld"))
    pages = _list(ld.get("pages"))
    coverage = _object(value.get("coverage"))
    unavailable = _list(coverage.get("json_ld_unavailable"))
    errors = None
    if pages is not None and (pages or (unavailable is not None and not unavailable)):
        errors = sum(1 for item in pages if (_count(_object(item).get("invalid_json_count")) or 0) > 0)
    hreflang = _object(value.get("hreflang"))
    hpages = _list(hreflang.get("pages"))
    hunavailable = _list(coverage.get("hreflang_unavailable"))
    annotated = None
    if hpages is not None and (any(_object(item).get("html_markup_available") is True for item in hpages)
                               or any(_list(_object(item).get("annotations")) for item in hpages)
                               or (hunavailable is not None and not hunavailable)):
        annotated = sum(1 for item in hpages if _list(_object(item).get("annotations")))
    return [_size(pages), errors, annotated, _size(unavailable)], (
        "JSON-LD проверяется на синтаксис; проверка Schema.org и расширенных результатов здесь не выполняется."
    )


def build_dashboard(report: dict, audit: dict) -> str:
    """Return UTF-8-ready static HTML for already saved data, without I/O."""
    if not isinstance(report, dict) or not isinstance(audit, dict):
        raise TypeError("report and audit must be dictionaries")

    tasks_raw = _list(report.get("tasks"))
    tasks = ([task for task in tasks_raw if isinstance(task, dict) and task.get("kind") == "page"]
             if tasks_raw is not None else None)
    observed = [task for task in tasks if _observed(task)] if tasks is not None else None
    html_count = sum(task.get("reason") == "html" for task in observed) if observed is not None else None
    pending = len(tasks) - len(observed) if tasks is not None and observed is not None else None
    status, explanation, reasons, caution = _coverage(audit)
    reason_html = ("<p class=\"note\">Причины: " + "; ".join(_text(reason) for reason in reasons) + ".</p>") if reasons else ""
    profile = _object(report.get("profile"))
    version = _text(report.get("crawler_version"), "не указана")
    analysis_profile = _text(audit.get("analysis_profile"), "не указан")
    rendering = report.get("rendering","static_html")
    render_counts = _object(report.get("rendering_counts"))
    render_note = ("Изолированный JavaScript; полный DOM: "+str(render_counts.get("complete",0))+
                   "; частичный DOM: "+str(render_counts.get("partial",0))+"; fallback: "+str(render_counts.get("fallback",0))
                   + ("; DOM не запускался: "+str(render_counts["source_only"]) if "source_only" in render_counts else "")
                   if rendering=="isolated_javascript" else "Статический HTML")
    links = _object(audit.get("links"))
    broken, redirects = links.get("broken_404"), links.get("redirects")
    extra_links = "".join(
        f'<div class="subsection"><h3>{escape(label)}</h3>{_link_table(links.get(key), redirects=False)}</div>'
        for key, label in (("gone_410", "Ссылки на 410"), ("access_errors", "Ограничения доступа / частоты запросов"),
                           ("other_client_errors", "Прочие 4xx"), ("server_errors", "Ответы 5xx"),
                           ("network_errors", "Сетевые ошибки без HTTP-ответа")) if key in links
    )
    site = _object(audit.get("site"))
    sitemaps = _object(site.get("sitemaps"))
    index = _indexability(site)
    content, content_note = _content_stats(audit.get("content"))
    markup, markup_note = _markup_stats(audit.get("markup"))

    overview = "".join((_stat("URL страниц в отчёте", _size(tasks)), _stat("Завершённые ответы", _size(observed)),
                        _stat("Разобранные HTML", html_count), _stat("Без завершённого ответа", pending)))
    index_stats = "".join(_stat(label, count) for label, count in zip(
        ("Допускается по признакам", "Есть ограничение", "Заблокировано robots.txt", "Недостаточно данных", "Предпочтителен другой canonical", "Ограничение для отдельных роботов"), index))
    sitemap_stats = "".join(_stat(label, count) for label, count in zip(
        ("Прочитано карт URL", "Адресов в картах", "Кандидаты без пути по ссылкам", "Допустимые вне прочитанных карт"),
        (_size(sitemaps.get("urlsets")), _size(sitemaps.get("entries")),
         _size(sitemaps.get("unreachable_listed_candidates")),
         _size(sitemaps.get("eligible_pages_outside_observed_sitemaps")))))
    content_stats = "".join(_stat(label, count) for label, count in zip(
        ("Страниц с данными", "Точные дубли: групп", "Похожие тексты: пар", "Без части данных"), content))
    markup_stats = "".join(_stat(label, count) for label, count in zip(
        ("Страниц с данными JSON-LD", "Страниц с ошибкой JSON", "URL с hreflang", "JSON-LD недоступен"), markup))
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
        '<meta name="referrer" content="no-referrer"><title>Сводка SEO-обхода</title>'
        f'<style>{_CSS}</style></head><body><main>'
        '<header><div><p class="brand">SEO-краулер · сохранённый отчёт</p><h1>Сводка обхода</h1>'
        f'<p class="subtle">Стартовый адрес: {_text(profile.get("seed"), "не указан")}</p></div>'
        f'<p class="meta">Версия краулера: {version}; профиль анализа: {analysis_profile}<br>{escape(render_note)}</p></header>'
        f'<section class="coverage" aria-labelledby="coverage-title"><span class="state{" caution" if caution else ""}">Охват</span>'
        f'<h2 id="coverage-title">{escape(status)}</h2><p class="note">{escape(explanation)}</p>{reason_html}</section>'
        f'<dl class="metrics">{overview}</dl>'
        '<section class="block"><div class="section-head"><h2>HTTP-ответы</h2>'
        '<span class="note">Только завершённые задания страниц</span></div>'
        f'{_status_table(tasks)}</section>'
        '<section class="block"><div class="section-head"><h2>Ссылки для проверки</h2></div>'
        '<p class="section-intro note">Показаны группы ссылок из сохранённого HTML на наблюдавшиеся ответы. '
        'Перенаправление само по себе не обязательно является ошибкой.</p>'
        f'<dl class="stats">{_stat("Групп со статусом 404", _size(broken))}{_stat("Групп с перенаправлением", _size(redirects))}</dl>'
        '<div class="subsection"><h3>Ссылки на 404</h3><p class="note">Источник указан по первому сохранённому вхождению.</p>'
        f'{_link_table(broken, redirects=False)}</div>'
        '<div class="subsection"><h3>Ссылки с перенаправлением</h3><p class="note">Итог цепочки известен только по наблюдавшимся ответам.</p>'
        f'{_link_table(redirects, redirects=True)}</div>{extra_links}</section>'
        '<section class="block"><div class="section-head"><h2>Индексация по признакам</h2></div>'
        '<p class="section-intro note">Оценка основана на сохранённых ответах, robots и директивах; она не подтверждает присутствие URL в поиске.</p>'
        f'<dl class="stats">{index_stats}</dl><div class="subsection"><h3>Разделы сайта</h3>'
        f'{_sections_table(site.get("sections"))}</div></section>'
        '<section class="block"><div class="section-head"><h2>Карты сайта</h2></div>'
        '<p class="section-intro note">Кандидаты определяются только по наблюдавшимся картам и сохранённым ссылкам.</p>'
        f'<dl class="stats">{sitemap_stats}</dl></section>'
        '<section class="block"><div class="section-head"><h2>Содержимое</h2></div>'
        f'<p class="section-intro note">{escape(content_note)}</p><dl class="stats">{content_stats}</dl></section>'
        '<section class="block"><div class="section-head"><h2>Разметка</h2></div>'
        f'<p class="section-intro note">{escape(markup_note)}</p><dl class="stats">{markup_stats}</dl></section>'
        '<footer><p><strong>Границы отчёта.</strong> Используются только переданные сохранённые данные. '
        'Изолированный DOM может отличаться от обычного браузера. Неполный рендеринг не доказывает отсутствие проблемы.</p>'
        '<p>Тире означает отсутствие или недоступность данных. Ссылки и адреса приведены как текст.</p></footer>'
        '</main></body></html>'
    )
