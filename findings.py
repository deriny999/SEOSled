"""Versioned SEO rule registry. Observations are not search-engine index facts."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import hashlib
import json
import re
import unicodedata

from compare import _report_parts
from crawler import REDIRECTS, origin
from seo_evidence import has_complete_html, has_final_http
from content_audit import MIN_EXACT_DUPLICATE_WORDS, _valid_text

RULESET_VERSION = 4
PASS, FAIL, UNKNOWN, NA, NOT_RUN = "PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE", "NOT_RUN"
STATES = (PASS, FAIL, UNKNOWN, NA, NOT_RUN)
SEVERITIES = ("high", "medium", "low", "info")


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    category: str
    severity: str
    confidence: str
    action: str
    acceptance: str
    version: int = 1


def rule(id, title, category, severity, action, acceptance, confidence="observed"):
    return Rule(id,title,category,severity,confidence,action,acceptance)


RULES = {r.id:r for r in (
    rule("render.incomplete","Неполный JavaScript-рендеринг","rendering","medium","Проверить браузерный компонент, разрешённые зависимости и бюджет рендеринга. Это ограничение наблюдений, не доказанная ошибка сайта.","В повторном обходе с тем же режимом DOM обработан без зарегистрированных ограничений.","review"),
    rule("http.page","HTTP-статус страницы","http","high","Проверить доступность URL и назначение ответа; для удалённых страниц исправить входящие ссылки.","Повторно получен ожидаемый ответ 2xx либо согласовано исключение."),
    rule("http.soft404_candidate","Признаки возможного soft 404","http","medium","Проверить фактическое существование страницы и её полный DOM. Если ресурс удалён и замены нет, вернуть 404 или 410. Не менять HTTP-код только из-за noindex или пустого поиска.","Повторная проверка не выявляет эту комбинацию признаков либо подтверждает 404/410; это эвристика, а не статус индексации Google.","review"),
    rule("http.redirect_chain","Проблемная цепочка HTTP-редиректов","http","high","Проверить сохранённые переходы, устранить цикл или некорректный Location, направить на доступную конечную страницу. Непроверенные цели не считать ошибкой.","Повторно наблюдается успешный HTTP-ответ без редиректа либо цепочка с подтверждённым конечным 2xx."),
    rule("http.network","Нет HTTP-ответа","http","medium","Проверить DNS, TLS, сеть и доступность сервера.","Получен HTTP-ответ; его статус оценивается отдельно."),
    rule("robots.blocked","Обход запрещён robots.txt","indexing","low","Проверить, намеренно ли закрыт URL для выбранного краулера.","Разрешение подтверждено повторной проверкой либо запрет согласован."),
    rule("index.noindex","Обнаружен noindex","indexing","medium","Сверить назначение страницы с планом индексации; удалить директиву только там, где нужна индексация.","Для целевого поискового агента подтверждено отсутствие запрещающей директивы.", "review"),
    rule("meta.title.missing","Отсутствует Title","metadata","high","Добавить уникальный содержательный title в head.","В повторно проверенном HTML присутствует непустой title."),
    rule("meta.title.empty","Пустой Title","metadata","high","Заполнить title релевантным текстом.","В HTML нет пустых элементов title."),
    rule("meta.title.multiple","Несколько Title","metadata","medium","Оставить один основной title в head.","Подтверждён один title."),
    rule("meta.description.missing","Отсутствует Description","metadata","medium","Подготовить описание согласно интенту, если страница предназначена для поиска.","В HTML есть meta description либо согласовано исключение.", "review"),
    rule("meta.description.empty","Пустой Description","metadata","medium","Заполнить description или согласовать его отсутствие.","В HTML нет пустых description.", "review"),
    rule("meta.description.multiple","Несколько Description","metadata","medium","Устранить дублирующие meta description.","Подтверждена единственная description."),
    rule("meta.h1.missing","Отсутствует H1","metadata","medium","Проверить основной заголовок в контексте шаблона и интента.","Основной заголовок обнаружен либо исключение согласовано.", "review"),
    rule("meta.h1.empty","Пустой H1","metadata","medium","Заполнить пустой заголовок.","В HTML нет пустых H1.", "review"),
    rule("meta.h1.multiple","Несколько H1","metadata","low","Проверить семантическую структуру; несколько H1 не являются ошибкой сами по себе.","Структура проверена; при необходимости исправлена.", "review"),
    rule("canonical.missing","Нет явного canonical","canonical","info","Проверить необходимость явного canonical для данного типа страницы.","При необходимости установлен корректный canonical; отсутствие само по себе не ошибка.", "review"),
    rule("canonical.invalid","Некорректный canonical","canonical","high","Исправить пустой/невалидный href, размещение и контекст HTTP Link.","Повторно извлечён валидный применимый canonical без прежней проблемы."),
    rule("canonical.conflict","Конфликт целей canonical","canonical","high","Устранить противоречия между применимыми canonical.","Все применимые canonical указывают на одну цель."),
    rule("canonical.target","Проблемная цель canonical","canonical","high","Проверить назначение, HTTP-код, редиректы и noindex целевой страницы.","Цель повторно наблюдается как доступная, без редиректа и подтверждённого noindex, либо исходная связь удалена."),
    rule("canonical.cycle","Цикл canonical","canonical","high","Выбрать устойчивую предпочтительную страницу; устранить цикл.","Повторно наблюдаемая цепочка заканчивается на допустимой самоссылке или странице без canonical."),
    rule("link.target","Проблемная внутренняя ссылка","links","high","Исправить ссылку в исходном HTML или общий шаблон; проверить назначение.","На том же источнике ссылка удалена либо её цель повторно вернула 2xx."),
    rule("link.network","Не получен ответ цели ссылки","links","medium","Повторно проверить доступность цели и сетевые ошибки; не считать её битой без HTTP.","Получен ответ цели либо ссылка удалена на перепроверенном источнике."),
    rule("dup.title","Повторяющийся Title","duplicates","medium","Проверить интенты и шаблоны; развести title самостоятельных страниц.","Повтор не выявлен в сопоставимом охвате с полными данными.", "review"),
    rule("dup.description","Повторяющийся Description","duplicates","low","Проверить целесообразность уникальных описаний самостоятельных страниц.","Повтор не выявлен в сопоставимом охвате.", "review"),
    rule("dup.text","Совпадение текстового отпечатка","duplicates","medium","Проверить назначение страниц и повторяющийся основной контент.","Совпадение отпечатков не наблюдается в сопоставимом охвате.", "review"),
    rule("dup.similar","Кандидаты на близкие дубли","duplicates","low","Проверить смысловую близость и необходимость самостоятельных страниц.","Кандидат проверен вручную; оценка сходства не доказывает дубль.", "review"),
    rule("image.alt","Изображения без атрибута alt","content","medium","Добавить осмысленный alt информативным изображениям; декоративным разрешён alt=\"\".","У изображений больше нет отсутствующего атрибута alt.", "review"),
    rule("markup.jsonld","Некорректный JSON-LD","markup","medium","Исправить синтаксис JSON-LD и отдельно проверить применимость Schema.org.","Сохранённые JSON-LD скрипты разбираются без синтаксических ошибок."),
    rule("markup.hreflang.conflict","Конфликт языковых целей","markup","high","Устранить несколько разных целей для одного языка.","В наблюдаемом наборе аннотаций нет конфликтов.", "review"),
    rule("markup.hreflang.return","Не наблюдается обратная hreflang","markup","medium","Проверить взаимность для наблюдаемых вариантов языка/региона.","На цели наблюдается обратная аннотация; внешние и недоступные цели остаются неизвестными.", "review"),
    rule("resource.http","Проблемный HTTP-ответ ресурса","resources","medium","Проверить доступность CSS/JS/изображения и источники его подключения.","Ресурс повторно возвращает успешный HTTP-ответ."),
    rule("sitemap.target","Проблемный URL из sitemap","sitemap","high","Оставить в sitemap предпочтительные доступные URL; проверить директивы и намеренные исключения.","Повторно получен допустимый URL либо проверенная карта больше его не содержит."),
    rule("sitemap.invalid","Некорректные записи sitemap","sitemap","medium","Исправить недопустимые адреса в XML-карте.","Повторный разбор карты не выявляет некорректных записей."),
    rule("graph.orphan","Кандидат в страницы-сироты","graph","low","Проверить внутренние пути к странице из важных разделов сайта.","Путь подтверждён сопоставимым обходом; неполный граф не доказывает отсутствие ссылок.", "review"),
)}


def registry():
    return {"version":RULESET_VERSION,"rules":[asdict(r) for r in RULES.values()]}


def _digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(",",":"),sort_keys=True).encode()).hexdigest()


def _row(rule_id, url, status, *, target=None, discriminator=None, evidence=None, severity=None, group=None):
    r=RULES[rule_id]
    return {"id":_digest([rule_id,url,target,discriminator]),"rule_id":rule_id,"rule_version":r.version,
            "url":url,"target":target,"discriminator":discriminator,"status":status,
            "severity":severity or r.severity,"confidence":r.confidence,
            "group_id":_digest([rule_id,group if group is not None else target]),
            "evidence":evidence or {}}


def _obj(value):
    return value if isinstance(value,dict) else {}


def _array(value):
    return value if isinstance(value,list) and all(isinstance(item,str) for item in value) else None


def _canonical(task):
    data=_obj(task.get("observation")) if task else {}
    if not has_complete_html(task) or not isinstance(data.get("canonical_evidence"),list) or data.get("canonical_header_warnings"):
        return None
    from seo_evidence import canonical_placement_uncertain
    if canonical_placement_uncertain(data):return None
    return _array(data.get("canonical"))


def _link_source_basis(task):
    """Evidence of an existing recorded occurrence, not complete link coverage."""
    if has_complete_html(task):return "complete_observation"
    if not has_final_http(task) or task.get("http_status")!=200 or task.get("state")!="done" or task.get("reason")!="html":
        return None
    data=_obj(task.get("observation"));render=_obj(data.get("rendering"))
    status=render.get("status")
    if status in ("fallback","source_only") and render.get("basis")=="static_html":
        return "source_only"
    capture=_obj(render.get("capture"))
    if status=="partial" and render.get("basis")=="rendered_html" and capture.get("reason")=="captured" and capture.get("final_url")==task.get("url"):
        return "isolated_partial"
    return None


def _observed_http_canonical_targets(task):
    """Positive header evidence does not depend on JavaScript completion.
    Never infer absence or validity of DOM canonicals from this projection."""
    if not has_final_http(task) or task.get("http_status")!=200 or task.get("state")!="done" or task.get("reason")!="html":
        return []
    data=_obj(task.get("observation"))
    if data.get("canonical_header_warnings")!=[] or not isinstance(data.get("canonical_evidence"),list):
        return []
    return list(dict.fromkeys(x["target"] for x in data["canonical_evidence"]
        if isinstance(x,dict) and x.get("source")=="http_link" and x.get("applicable") is True
        and x.get("issues")==[] and isinstance(x.get("target"),str) and origin(x["target"]) is not None))


def _http(task):
    return task["http_status"] if has_final_http(task) else None


def _network(task):
    return bool(task and task.get("state")=="failed" and task.get("http_status") is None
                and task.get("reason") in {"transport_error","request_timeout","deadline_exceeded","dns_failure","http_failure","network_error"})


def _html_state(task):
    if has_complete_html(task):
        return PASS
    if has_final_http(task) and (_http(task)!=200 or (task.get("state")=="done" and task.get("reason")!="html")):
        return NA
    return UNKNOWN


def _truth(value):
    return FAIL if value is True else PASS if value is False else UNKNOWN



# Exact error labels, not substring matches. Restrict the initial heuristic
# to explicit English/German/Russian missing-resource templates. The versioned
# rule is a review candidate, not an assertion of search-engine soft 404.
_MISSING_LABELS = {
    "not found": "generic", "page not found": "generic", "404": "generic",
    "404 not found": "generic", "404 page not found": "generic",
    "product not found": "product", "item not found": "product",
    "seite nicht gefunden": "generic", "nicht gefunden": "generic",
    "404 seite nicht gefunden": "generic", "produkt nicht gefunden": "product",
    "страница не найдена": "generic", "не найдено": "generic",
    "404 страница не найдена": "generic", "товар не найден": "product",
}
_TITLE_BOUNDARY = re.compile(r"\s*[|]\s*|\s+[-–—]\s+")
_MAX_ERROR_WORDS = 80


def _missing_label(value, *, title=False):
    if not isinstance(value, str) or not value.strip() or len(value) > 1024:
        return None
    text = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    # Remove a site-name suffix only at a clear separator. Do not match
    # an article such as "How to fix product not found errors".
    if title:
        text = _TITLE_BOUNDARY.split(text, maxsplit=1)[0].strip()
    text = text.rstrip(".!:").strip()
    return _MISSING_LABELS.get(text)


def _soft404_candidate(task, data):
    status = _http(task)
    detail = {"http_status": status, "method": "explicit_missing_template_v1",
              "search_index_verified": False}
    if status in {404, 410}:
        return PASS, {**detail, "reason": "explicit_missing_http_status"}
    if status is None:
        return UNKNOWN, detail
    if status != 200:
        return NA, detail
    if _html_state(task) != PASS:
        return _html_state(task), {**detail, "reason": "html_not_complete"}
    titles, headings = _array(data.get("titles")), _array(data.get("h1"))
    content = _obj(data.get("content"))
    text = content.get("text")
    if (len(titles or []) != 1 or not titles[0].strip()
            or headings is None or content.get("version") != 1 or not _valid_text(text)):
        return UNKNOWN, {**detail, "reason": "missing_or_ambiguous_evidence"}
    words = text["word_count"]
    label = _missing_label(titles[0], title=True)
    head_label = _missing_label(headings[0]) if len(headings) == 1 else None
    detail.update(title_label=label, h1_label=head_label, h1_count=len(headings),
                  main_text_words=words, text_source=text["source"],
                  noindex=data.get("noindex") if type(data.get("noindex")) is bool else None)
    if label is None:
        return PASS, {**detail, "reason": "no_explicit_missing_title_label"}
    # A missing H1 and zero words alone are common for JS shells.
    # Require explicit error title AND a corroborating generic noindex.
    if not headings and words == 0 and text["source"] == "none" and data.get("noindex") is True:
        return FAIL, {**detail, "reason": "missing_title_noindex_empty_content"}
    # A generic H1 projection alone does not establish heading placement.
    # Require the primary text fingerprint to equal the normalized error
    # heading itself. This is intentionally a narrow, high-evidence template,
    # and does not infer a candidate from arbitrary short content.
    if (head_label is not None and (head_label == label or head_label == "generic")
            and 0 < words <= _MAX_ERROR_WORDS and text["source"] in {"main", "article"}):
        heading = " ".join(unicodedata.normalize("NFKC", headings[0]).casefold().split())
        if hashlib.sha256(heading.encode("utf-8")).hexdigest() == text["fingerprint_sha256"]:
            return FAIL, {**detail, "reason": "missing_title_matching_primary_text"}
    # Do not resolve a former candidate from an ambiguous or changed shell.
    return UNKNOWN, {**detail, "reason": "error_title_without_corroboration"}


def _scope_complete(report,audit):
    # Complete-within-crawl is not proof of universal site coverage; absence
    # checks are additionally guarded by per-rule evidence in comparisons.
    return (report.get("complete") is True and _obj(report.get("profile")).get("mode","spider")=="spider"
            and _obj(audit.get("site")).get("graph_status")=="complete_within_static_scope")


def iter_results(report, audit):
    pages, edges=_report_parts(report,"snapshot")
    from audit import redirect_outcomes
    redirect_results=redirect_outcomes(pages,edges)
    tasks={(task["kind"],task["url"]):task for task in report["tasks"]}
    site=_obj(audit.get("site"))
    content=audit.get("content")
    markup=audit.get("markup")
    resource=audit.get("resources")
    content_pages={x["url"]:x for x in _obj(content).get("pages",[])}
    ld={x["url"]:x for x in _obj(_obj(markup).get("json_ld")).get("pages",[])}
    hreflang={x["url"]:x for x in _obj(_obj(markup).get("hreflang")).get("pages",[])}
    sitemap_entries=_obj(site.get("sitemaps")).get("entries",[])
    index_rows={x["url"]:x for x in site.get("pages",[])}
    orphan=set(_obj(site.get("orphans")).get("unreachable_listed_candidates") or [])
    # Existing site module exposes orphan candidates under its findings object.
    for value in site.values():
        if isinstance(value,dict) and "unreachable_listed_candidates" in value:
            orphan.update(value.get("unreachable_listed_candidates") or [])
    complete=_scope_complete(report,audit)
    duplicates={}
    for key,rid in (("title","dup.title"),("description","dup.description")):
        groups=_obj(_obj(audit.get("seo")).get("duplicates")).get(key,[])
        duplicates[rid]={}
        for g in groups:
            # Group by observed normalized value, not by the changing members.
            item={"group_key":_digest(g["value"]),"count":g["pages_count"]}
            for u in g["urls"]:
                duplicates[rid][u]=item
    duplicates["dup.text"]={}
    for g in _obj(content).get("exact_duplicates",[]):
        item={"group_key":g["fingerprint_sha256"],"count":g["pages_count"]}
        for u in g["urls"]:
            duplicates["dup.text"][u]=item
    html_urls=[u for u,t in pages.items() if has_complete_html(t)]
    duplicate_complete={
        "dup.title":complete and all(_array(_obj(pages[u].get("observation")).get("titles")) is not None for u in html_urls),
        "dup.description":complete and all(_array(_obj(pages[u].get("observation")).get("descriptions")) is not None for u in html_urls),
        "dup.text":complete and content is not None and all(isinstance(content_pages.get(u,{}).get("text"),dict) for u in html_urls),
    }
    # O(number of canonical edges), including path memoization.
    canonical={u:_canonical(t) for u,t in pages.items()}
    successor={u:v[0] for u,v in canonical.items() if v and len(set(v))==1 and v[0]!=u}
    cycle_state={}
    for url in pages:
        if url in cycle_state:
            continue
        path=[]; positions={}; current=url
        while current not in cycle_state and current not in positions and current in successor:
            positions[current]=len(path);path.append(current);current=successor[current]
        if current in positions:
            outcome=FAIL
        elif current in cycle_state:
            outcome=cycle_state[current]
        elif current not in canonical or canonical[current] is None or (canonical[current] and len(set(canonical[current]))>1):
            outcome=UNKNOWN
        else:
            outcome=PASS
        for item in path:
            cycle_state[item]=outcome
        if url not in cycle_state:
            cycle_state[url]=outcome

    for url,task in pages.items():
        status=_http(task); html=_html_state(task);data=_obj(task.get("observation"))
        base={"http_status":status,"state":task.get("state"),"reason":task.get("reason")}
        rendering=_obj(data.get("rendering"))
        if _obj(report.get("profile")).get("rendering")!="javascript":
            rendering_status=NOT_RUN
        elif task.get("reason")!="html":
            rendering_status=NA if has_final_http(task) else UNKNOWN
        else:
            decision=_obj(rendering.get("decision"))
            intentionally_skipped=(_obj(report.get("profile")).get("render_strategy")=="adaptive" and rendering.get("status")=="source_only"
                                   and rendering.get("basis")=="static_html" and decision.get("strategy")=="adaptive"
                                   and decision.get("action")=="source_only")
            rendering_status=NOT_RUN if intentionally_skipped else PASS if rendering.get("status")=="complete" else FAIL if rendering.get("status") in {"partial","fallback"} else UNKNOWN
        yield _row("render.incomplete",url,rendering_status,evidence={"status":rendering.get("status"),
                   "basis":rendering.get("basis"),"reason":rendering.get("reason"),"decision":rendering.get("decision"),
                   "blocked_count":len(rendering["blocked_resources"]) if isinstance(rendering.get("blocked_resources"),list) else 0,
                   "error_count":len(rendering["errors"]) if isinstance(rendering.get("errors"),list) else 0})
        yield _row("http.page",url,UNKNOWN if status is None else FAIL if status>=400 else PASS if 200<=status<300 else NA,
                   evidence=base,severity="medium" if status in {401,403,407,429} else None)
        chain = redirect_results.get(url)
        if chain is not None:
            outcome = chain["outcome"]
            final = chain.get("final_http_status")
            chain_state = (FAIL if outcome in {"loop", "invalid_location", "ambiguous_location"}
                           or outcome == "final_http" and final >= 400
                           else PASS if outcome == "final_http" and 200 <= final < 300 else UNKNOWN)
            group = chain.get("cycle_key") or chain.get("terminal_redirect") or chain.get("final_url") or url
            yield _row("http.redirect_chain",url,chain_state,evidence=chain,group=group)
        else:
            # A fresh direct 2xx can resolve a prior redirect-specific issue;
            # an absent observation or a direct error must not resolve it.
            yield _row("http.redirect_chain",url,
                       UNKNOWN if status is None else PASS if 200<=status<300 else NA,
                       evidence={"http_status":status,"outcome":"no_observed_redirect"})
        soft_status, soft_detail = _soft404_candidate(task, data)
        yield _row("http.soft404_candidate",url,soft_status,evidence=soft_detail)
        yield _row("http.network",url,FAIL if _network(task) else PASS if status is not None else UNKNOWN,evidence=base)
        blocked=task.get("state")=="skipped" and task.get("reason")=="robots"
        yield _row("robots.blocked",url,FAIL if blocked else PASS if has_final_http(task) else UNKNOWN,evidence=base)
        robots=_obj(_obj(data.get("robots_evidence")).get("noindex_by_agent"))
        for agent in ("*","googlebot","bingbot","yandex","yandexbot"):
            value=robots.get(agent)
            if agent=="*" and value is None and isinstance(data.get("noindex"),bool):
                value=data["noindex"]
            # Generic noindex is one actionable finding, not five copies.
            result=_truth(value) if has_final_http(task) else UNKNOWN
            if result==PASS and task.get("reason")=="html" and not has_complete_html(task):
                result=UNKNOWN
            if agent!="*" and robots.get("*") is True:
                result=NA
            yield _row("index.noindex",url,result,
                       discriminator=agent,evidence={"agent":agent,"noindex":value})
        for name,field in (("title","titles"),("description","descriptions"),("h1","h1")):
            arr=_array(data.get(field))
            checks={"missing":not arr if arr is not None else None,
                    "empty":any(not x.strip() for x in arr) if arr is not None else None,
                    "multiple":len(arr)>1 if arr is not None else None}
            for check,value in checks.items():
                result=html if html!=PASS else _truth(value)
                # Empty/multiple are not separately applicable to an absent element.
                if html==PASS and arr==[] and check!="missing":
                    result=NA
                yield _row(f"meta.{name}.{check}",url,result,evidence={"values":arr,"field":field})
        targets=canonical[url]
        http_targets=_observed_http_canonical_targets(task)
        evidence=data.get("canonical_evidence")
        invalid=None
        if isinstance(evidence,list) and targets is not None:
            invalid=any(not isinstance(x,dict) or not x.get("applicable") or not x.get("target")
                        or origin(x["target"]) is None for x in evidence)
        for rid,value in (("canonical.missing",None if targets is None else not targets),
                          ("canonical.invalid",invalid),
                          ("canonical.conflict",None if targets is None else len(set(targets))>1)):
            result=html if html!=PASS else _truth(value)
            detail={"targets":targets,"annotations":evidence}
            # Two independently observed applicable HTTP Link canonicals
            # already conflict. Missing DOM cannot remove this evidence.
            if rid=="canonical.conflict" and result==UNKNOWN and len(http_targets)>1:
                result=FAIL
                detail.update(basis="http_link",targets=http_targets,dom_coverage="limited")
            yield _row(rid,url,result,evidence=detail)
        yield _row("canonical.cycle",url,html if html!=PASS else cycle_state[url] if targets else PASS if targets==[] else UNKNOWN,
                   evidence={"targets":targets})
        for target in dict.fromkeys(targets if targets is not None else http_targets):
            dest=pages.get(target); code=_http(dest); dest_data=_obj(dest.get("observation") if dest else {})
            noindex=dest_data.get("noindex")
            scoped=_obj(_obj(dest_data.get("robots_evidence")).get("noindex_by_agent"))
            blocked=any(scoped.get(agent) is True for agent in ("googlebot","bingbot","yandex","yandexbot"))
            complete_agents=all(scoped.get(agent) is False for agent in ("googlebot","bingbot","yandex","yandexbot"))
            value=FAIL if code is not None and (code>=400 or code in REDIRECTS or noindex is True or blocked) else PASS if targets is not None and code==200 and noindex is False and complete_agents and has_complete_html(dest) else UNKNOWN
            target_detail={"http_status":code,"noindex":noindex,"scoped_noindex":scoped,"target_observed":code is not None}
            if targets is None:target_detail.update(basis="http_link",dom_coverage="limited")
            yield _row("canonical.target",url,value,target=target,evidence=target_detail)
        for rid,field in (("dup.title","titles"),("dup.description","descriptions"),("dup.text","text")):
            if rid=="dup.text" and content is None:
                result=NOT_RUN
            elif html!=PASS:
                result=html
            elif url in duplicates[rid]:
                result=FAIL
            elif rid=="dup.text":
                # Exact duplicate eligibility is bounded by the content module.
                text=_obj(content_pages.get(url,{}).get("text"))
                if not text or not duplicate_complete[rid]:
                    result=UNKNOWN
                else:
                    result=PASS if text.get("fingerprint_sha256") and text.get("word_count",0)>=MIN_EXACT_DUPLICATE_WORDS else NA
            else:
                arr=_array(data.get(field))
                result=PASS if duplicate_complete[rid] and arr is not None and len(arr)==1 and arr[0].strip() else UNKNOWN if arr is None or not duplicate_complete[rid] else NA
            info=duplicates[rid].get(url,{})
            yield _row(rid,url,result,evidence=info,group=info.get("group_key"))
        images=_obj(content_pages.get(url,{}).get("images"))
        alt=images.get("alt_missing")
        result=NOT_RUN if content is None else html if html!=PASS else _truth(alt>0 if type(alt) is int else None) if images.get("count") else NA if images else UNKNOWN
        yield _row("image.alt",url,result,evidence={"image_count":images.get("count"),"missing":alt,
                                                    "examples":[{"src":i.get("src"),"locator":i.get("html_locator")} for i in images.get("items",[]) if i.get("alt_status")=="missing"][:20]})
        l=ld.get(url)
        result=NOT_RUN if markup is None else html if html!=PASS else UNKNOWN if l is None else FAIL if l.get("invalid_json_count",0)>0 else PASS if l.get("script_count",0)>0 else NA
        yield _row("markup.jsonld",url,result,evidence={"scripts":l.get("script_count") if l else None,"invalid":l.get("invalid_json_count") if l else None})
        h=hreflang.get(url)
        result=NOT_RUN if markup is None else html if html!=PASS else FAIL if h and h.get("conflicts") else PASS if h and h.get("html_and_http_complete") and h.get("annotations") else NA if h and h.get("html_and_http_complete") else UNKNOWN
        yield _row("markup.hreflang.conflict",url,result,evidence={"conflicts":h.get("conflicts") if h else None})
        if h:
            for annotation in h.get("annotations",[]):
                target=annotation.get("target")
                if not isinstance(target,str) or target==url or annotation.get("source")=="sitemap":
                    continue
                # Only one row per language/target/method; negative observations
                # remain recommendations because alternate sources may exist.
                state=annotation.get("reciprocity")
                yield _row("markup.hreflang.return",url,PASS if state=="observed" else FAIL if state=="not_observed" else UNKNOWN,
                           target=target,discriminator=[annotation.get("language"),annotation.get("source")],
                           evidence={"reciprocity":state})
        indexed=index_rows.get(url,{})
        if url in orphan:
            result=FAIL if complete else UNKNOWN
        elif html!=PASS:
            result=html
        elif complete and indexed.get("listed_in_sitemap") is True:
            result=PASS if indexed.get("depth") is not None else UNKNOWN
        else:
            result=NA if complete else UNKNOWN
        yield _row("graph.orphan",url,result,evidence={"depth":indexed.get("depth"),"listed_in_sitemap":indexed.get("listed_in_sitemap"),
                                                        "candidate":url in orphan,"graph_complete":complete})
        sim=_obj(content_pages.get(url,{}).get("text")).get("similarity_status")
        # The similarity module uses a bounded sample. The absence of a
        # reported pair is not proof of a unique page.
        sim_status=(NOT_RUN if content is None or _obj(_obj(content).get("similarity_coverage")).get("status")=="not_run"
                    else html if html!=PASS else NA if sim in {"no_text","too_short","too_few_distinct_shingles"} else UNKNOWN)
        yield _row("dup.similar",url,sim_status,evidence={"similarity_status":sim})

    # Collapse repeated link occurrences, retain coordinates and anchor as evidence,
    # not as the historical identity of the source-target pair.
    link_pairs={}
    for edge in edges:
        source,target=edge["source"],edge["target"]
        if edge.get("source_kind","page")!="page" or edge.get("relation")!="link":
            continue
        source_basis=_link_source_basis(pages.get(source))
        if source_basis is None:continue
        if edge.get("in_scope") is not True:
            continue
        context=_obj(edge.get("context"))
        entry=link_pairs.setdefault((source,target),{"count":0,"examples":[],"source_basis":source_basis})
        entry["count"]+=1
        if len(entry["examples"])<20:
            entry["examples"].append({"href":edge.get("raw"),"anchor":context.get("anchor"),"region":context.get("region"),
                                      "container":context.get("container"),"line":context.get("html_line"),"column":context.get("html_column"),
                                      "observation_basis":context.get("observation_basis","rendered_html" if source_basis=="isolated_partial" else "static_html")})
    for (source,target),entry in link_pairs.items():
        task=pages.get(target);code=_http(task);network=_network(task)
        result=UNKNOWN if code is None else PASS if 200<=code<300 else FAIL if code>=400 or code in REDIRECTS else UNKNOWN
        severity="low" if code in REDIRECTS else "medium" if code in {401,403,407,429} else "high"
        evidence={"count":entry["count"],"http_status":code,"target_reason":task.get("reason") if task else None}
        network_result=FAIL if network else PASS if code is not None else UNKNOWN
        if entry["source_basis"]!="complete_observation":
            evidence.update(source_basis=entry["source_basis"],source_coverage="limited")
            # Positive recorded link + observed error survives incomplete
            # DOM. Do not create successful link conclusions from this path.
            if result==PASS:result=UNKNOWN
            if network_result==PASS:network_result=UNKNOWN
        if result!=PASS or network:
            evidence["examples"]=entry["examples"]
        yield _row("link.target",source,result,target=target,evidence=evidence,severity=severity)
        yield _row("link.network",source,network_result,target=target,evidence=evidence)
    if resource is None:
        for (kind,url),task in tasks.items():
            if kind=="asset":
                yield _row("resource.http",url,NOT_RUN)
    for item in _obj(resource).get("resources",[]):
        url=item["url"];task=tasks.get(("asset",url));code=_http(task)
        result=UNKNOWN if code is None else FAIL if code>=400 else PASS if 200<=code<300 else NA
        yield _row("resource.http",url,result,evidence={"http_status":code,"roles":item.get("roles"),"occurrences":item.get("occurrences",[])[:20]})
    for entry in sitemap_entries:
        url=entry["url"];indexability=_obj(entry.get("indexability"));status=indexability.get("status")
        result=PASS if status=="eligible" else FAIL if status in {"ineligible","blocked","alternate","conditional"} else UNKNOWN
        yield _row("sitemap.target",url,result,evidence={"indexability":indexability,"sitemaps":entry.get("sitemaps",[])})
    for (kind,url),task in tasks.items():
        if kind!="sitemap" or task.get("reason")=="sitemap_probe_absent":
            continue
        diagnostic=_obj(_obj(task.get("observation")).get("sitemap_diagnostics"))
        count=diagnostic.get("invalid_locations")
        result=_truth(count>0 if type(count) is int else None)
        yield _row("sitemap.invalid",url,result,evidence=diagnostic)
    for pair in _obj(content).get("similarity_candidates") or []:
        urls=sorted(pair["urls"])
        if len(urls)==2:
            yield _row("dup.similar",urls[0],FAIL,target=urls[1],evidence={"estimated_jaccard":pair.get("estimated_jaccard"),"sample_size":pair.get("sample_size")})


def collect(report,audit):
    """Deduplicate stable identities. FAIL dominates conflicting evidence."""
    result={}
    weight={FAIL:5,UNKNOWN:4,PASS:3,NA:2,NOT_RUN:1}
    for row in iter_results(report,audit):
        old=result.get(row["id"])
        if old is None or weight[row["status"]]>weight[old["status"]]:
            result[row["id"]]=row
    return result


def summarize(rows):
    counts=Counter(row["status"] for row in rows.values())
    severities=Counter(row["severity"] for row in rows.values() if row["status"]==FAIL)
    rules={key:dict.fromkeys(STATES,0) for key in RULES}
    for row in rows.values():
        rules[row["rule_id"]][row["status"]]+=1
    # Zero evaluated subjects is not a PASS; the selected profile and module
    # availability are separately reported by the analysis manifest.
    return {"ruleset_version":RULESET_VERSION,"counts":{s:counts[s] for s in STATES},
            "severity":{s:severities[s] for s in SEVERITIES},"by_rule":rules,
            "affected_urls":len({r["url"] for r in rows.values() if r["status"]==FAIL}),
            "groups":len({r["group_id"] for r in rows.values() if r["status"]==FAIL})}


def _pair_removed(row, report, pages, edges):
    rid=row["rule_id"];url=row["url"];target=row.get("target")
    if not has_complete_html(pages.get(url)):
        return False
    if rid in {"link.target","link.network"}:
        return not any(e.get("relation")=="link" and e.get("source_kind","page")=="page" and e["source"]==url and e["target"]==target for e in edges)
    if rid=="canonical.target":
        values=_canonical(pages[url])
        return values is not None and target not in values
    return False


def compare_findings(before, after, old_rows, new_rows, *, comparable_global=False):
    """Only explicitly reobserved PASS (or removed relation) resolves a finding."""
    before_pages,_=_report_parts(before,"before")
    after_pages,after_edges=_report_parts(after,"after")
    left_profile=_obj(before.get("profile"));right_profile=_obj(after.get("profile"))
    local_comparable=(bool(left_profile.get("product_token"))
                      and left_profile.get("product_token")==right_profile.get("product_token")
                      and left_profile.get("seed")==right_profile.get("seed")
                      and before.get("rendering","static_html")==after.get("rendering","static_html")
                      and all(left_profile.get(key,default)==right_profile.get(key,default)
                              for key,default in (("rendering","static"),("render_strategy","full"),("render_timeout",60.0),("render_wait",1.0),
                                                  ("render_max_requests",40),("render_data_urls",[]),("render_script_data_urls",[]),("render_svg_data_urls",[]),("max_document_bytes",2*1024*1024))))
    # Even two completed spiders can discover different page sets. A missing
    # former member cannot prove a global duplicate or graph issue was fixed.
    comparable_global=(comparable_global and local_comparable
                       and {u for u,t in before_pages.items() if has_complete_html(t)}
                       <= {u for u,t in after_pages.items() if has_complete_html(t)})
    old_fails={k:v for k,v in old_rows.items() if v["status"]==FAIL}
    new_fails={k:v for k,v in new_rows.items() if v["status"]==FAIL}
    result=[]
    # Build relation membership once, not once per disappeared link.
    relations={(e["source"],e["target"]) for e in after_edges if e.get("relation")=="link" and e.get("source_kind","page")=="page"}
    source_relations={(e["source"],e["target"]) for e in after_edges
                      if e.get("relation")=="static_link" and e.get("source_kind","page")=="page"}
    maps={t["url"]:t for t in after["tasks"] if t["kind"]=="sitemap"}
    listed={(e["source"],e["target"]) for e in after_edges if e.get("relation")=="sitemap_entry" and e.get("source_kind")=="sitemap"}
    global_rules={"dup.title","dup.description","dup.text","dup.similar","graph.orphan","markup.hreflang.conflict"}
    for identifier,old in old_fails.items():
        new=new_rows.get(identifier)
        if identifier in new_fails and new["rule_version"]==old["rule_version"]:
            state,why="persists","reobserved_fail"
        elif not local_comparable:
            state,why="not_rechecked","incompatible_observation_profile"
        elif old["rule_id"] in global_rules and not comparable_global:
            state,why="not_rechecked","different_or_incomplete_scope"
        elif new and new["status"]==PASS and new["rule_version"]==old["rule_version"]:
            state,why="resolved","reobserved_pass"
        elif old["rule_id"] in {"link.target","link.network"} and has_complete_html(after_pages.get(old["url"])) and (old["url"],old["target"]) not in relations:
            if _obj(old.get("evidence")).get("source_basis")=="source_only" and (old["url"],old["target"]) in source_relations:
                state,why="not_rechecked","source_link_still_observed"
            else:
                state,why="resolved","relation_removed_from_observed_html"
        elif old["rule_id"]=="canonical.target" and _pair_removed(old,after,after_pages,after_edges):
            state,why="resolved","canonical_relation_removed"
        elif old["rule_id"]=="sitemap.target" and new is None and old["evidence"].get("sitemaps") and all(
            (maps.get(source) or {}).get("state")=="done"
            and (maps.get(source) or {}).get("reason")=="urlset"
            and _obj(_obj(maps[source].get("observation")).get("sitemap_diagnostics")).get("invalid_locations")==0
            and (source,old["url"]) not in listed for source in old["evidence"]["sitemaps"]
        ):
            state,why="resolved","removed_from_reobserved_sitemaps"
        else:
            state,why="not_rechecked",new["status"] if new else "no_observation"
        result.append({"id":identifier,"status":state,"reason":why,"before":old,"after":new})
    for identifier,new in new_fails.items():
        if identifier in old_fails:
            continue
        previous=old_rows.get(identifier)
        # A failure on a newly observed URL is newly detected, not necessarily
        # introduced since the earlier date.
        reason="previously_passed" if local_comparable and previous and previous["status"]==PASS and previous["rule_version"]==new["rule_version"] else "first_detected"
        result.append({"id":identifier,"status":"new","reason":reason,"before":previous,"after":new})
    result.sort(key=lambda x:(x["status"],(x["after"] or x["before"])["rule_id"],x["id"]))
    counts=Counter(x["status"] for x in result)
    return {"ruleset_version":RULESET_VERSION,"counts":{k:counts[k] for k in ("new","persists","resolved","not_rechecked","regression")},"items":result,
            "interpretation":"Resolved означает подтверждённое исчезновение конкретного нарушения, а не отсутствие всех проблем у URL."}
