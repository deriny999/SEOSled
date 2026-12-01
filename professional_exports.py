"""Local professional exports from a persisted findings index."""
from __future__ import annotations

import csv
import json
import os
from collections import Counter
from pathlib import Path

from findings import RULES, SEVERITIES, STATES, FAIL
from url_resolution import visible_controls

SEVERITY_LABEL={"high":"Высокая","medium":"Средняя","low":"Низкая","info":"Информация"}
STATUS_LABEL={"PASS":"Пройдено","FAIL":"Находка","UNKNOWN":"Недостаточно данных","NOT_APPLICABLE":"Неприменимо","NOT_RUN":"Не выполнялось"}


def safe_cell(value):
    if isinstance(value,(dict,list)):
        value=json.dumps(value,ensure_ascii=False,separators=(",",":"))
    if isinstance(value,str):
        value=visible_controls(value)
        if value.lstrip("\ufeff \t\r\n").startswith(("=","+","-","@")) or value.startswith(("\t","\r","\n")):
            value="'"+value
        if len(value)>32000:
            value=value[:31950]+" … [сокращено; полные данные в JSON/SQLite]"
    return value


def _csv_cell(value):
    # CSV has no Excel cell-length restriction; retain full evidence.
    if isinstance(value,(dict,list)):
        value=json.dumps(value,ensure_ascii=False,separators=(",",":"))
    if isinstance(value,str):value=visible_controls(value)
    if isinstance(value,str) and (value.lstrip("\ufeff \t\r\n").startswith(("=","+","-","@")) or value.startswith(("\t","\r","\n"))):
        return "'"+value
    return value


def _numeric(value):
    return value if type(value) is int and value>=0 else 0


def public_summary(summary,coverage):
    """Strict allowlist: no target strings, paths, dates, IDs, URLs or notes."""
    return {
        "ruleset_version":_numeric(summary.get("ruleset_version")),
        "counts":{k:_numeric(summary.get("counts",{}).get(k)) for k in STATES},
        "severity":{k:_numeric(summary.get("severity",{}).get(k)) for k in SEVERITIES},
        "affected_urls":_numeric(summary.get("affected_urls")),
        "groups":_numeric(summary.get("groups")),
        "by_rule":{rid:{s:_numeric(summary.get("by_rule",{}).get(rid,{}).get(s)) for s in STATES} for rid in RULES},
        "coverage":{"complete":coverage.get("complete") is True,
                    "scope_mode":"list" if coverage.get("scope_mode")=="list" else "spider",
                    "html_pages":_numeric(coverage.get("html_pages"))}
    }


def summary_rows(summary):
    yield ("Правило","Категория","Важность по умолчанию",*STATES)
    for rid,rule in RULES.items():
        counts=summary["by_rule"].get(rid,{})
        yield (rule.title,rule.category,SEVERITY_LABEL[rule.severity],*(_numeric(counts.get(s)) for s in STATES))


def _group_rows(db):
    yield ("Группа","Правило","Важность","Цель","Находок","URL","Рекомендация","Критерий приёмки")
    for row in db.execute("""SELECT group_id,rule_id,MAX(target) AS target,COUNT(*) AS n,COUNT(DISTINCT url) AS urls,
                   MAX(CASE severity WHEN 'high' THEN 3 WHEN 'medium' THEN 2 WHEN 'low' THEN 1 ELSE 0 END) AS rank
                   FROM result WHERE status='FAIL' GROUP BY group_id,rule_id ORDER BY rank DESC,n DESC,group_id"""):
        rule=RULES[row["rule_id"]]
        yield (row["group_id"],rule.title,SEVERITY_LABEL[("info","low","medium","high")[row["rank"]]],
               row["target"],row["n"],row["urls"],rule.action,rule.acceptance)


def _finding_rows(db):
    yield ("ID","Правило","Версия","Важность","Уверенность","URL","Цель","Доказательство","Группа","Рекомендация","Критерий приёмки")
    for row in db.execute("SELECT * FROM result WHERE status='FAIL' ORDER BY rule_id,id"):
        rule=RULES[row["rule_id"]]
        yield (row["id"],rule.title,row["rule_version"],SEVERITY_LABEL[row["severity"]],row["confidence"],row["url"],row["target"],
               row["evidence"],row["group_id"],rule.action,rule.acceptance)


def _atomic(path,writer):
    if path.exists():
        return
    temporary=path.with_name("."+path.stem+"-pending"+path.suffix)
    try:
        writer(temporary)
        if not path.exists():
            os.rename(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


def csv_export(path,rows):
    def write(target):
        with target.open("w",encoding="utf-8-sig",newline="") as stream:
            writer=csv.writer(stream,lineterminator="\r\n")
            for row in rows:
                writer.writerow(_csv_cell(x) for x in row)
    _atomic(path,write)


def xlsx_export(path,summary,db=None):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    def write(target):
        wb=Workbook(write_only=True)
        wb.properties.creator="SEOSled"
        wb.properties.title="SEO — анализ наблюдений"
        wb.properties.description="Локальный отчёт, не доказательство поисковой индексации"
        # Style objects are immutable after assignment. Reuse four variants
        # rather than constructing an Alignment for every streamed cell.
        header_fill=PatternFill("solid",fgColor="163B4C")
        header_font=Font(bold=True,color="FFFFFF")
        wrapped=Alignment(vertical="top",wrap_text=True)
        plain=Alignment(vertical="top",wrap_text=False)
        def sheet(name,rows,widths):
            ws=wb.create_sheet(name)
            ws.freeze_panes="A2"
            for number,width in enumerate(widths,1):
                ws.column_dimensions[get_column_letter(number)].width=width
            count=0
            for count,row in enumerate(rows,1):
                if count>1048576:
                    raise ValueError("Excel sheet row limit exceeded; use CSV")
                cells=[]
                for value in row:
                    cell=WriteOnlyCell(ws,value=safe_cell(value))
                    if count==1:
                        cell.fill=header_fill
                        cell.font=header_font
                    else:
                        cell.alignment=wrapped if isinstance(value,str) else plain
                    cells.append(cell)
                ws.append(cells)
            if count:
                ws.auto_filter.ref=f"A1:{get_column_letter(len(widths))}{count}"
        info=[("Показатель","Значение"),("Версия правил",summary["ruleset_version"]),
              ("Затронутые URL",summary["affected_urls"]),("Группы находок",summary["groups"])]
        info.extend((STATUS_LABEL[s],summary["counts"][s]) for s in STATES)
        info.extend(("Важность: "+SEVERITY_LABEL[s],summary["severity"][s]) for s in SEVERITIES)
        info.extend([("Полнота в заданной области","Подтверждена" if summary["coverage"]["complete"] else "Не подтверждена"),
                     ("Режим",summary["coverage"]["scope_mode"]),("HTML-страниц",summary["coverage"]["html_pages"]),
                     ("Ограничения","Статические наблюдения; FAIL может быть рекомендацией, UNKNOWN не является ошибкой.")])
        sheet("Сводка",info,[38,68])
        sheet("Покрытие правил",summary_rows(summary),[42,19,23,14,14,14,20,15])
        if db is not None:
            sheet("Задачи разработчику",_group_rows(db),[20,40,16,52,13,13,65,65])
            sheet("Находки",_finding_rows(db),[20,40,10,16,17,56,56,68,20,65,65])
        wb.save(target)
    _atomic(path,write)


def _font():
    candidates=[]
    windir=os.environ.get("WINDIR")
    if windir:
        candidates.append(Path(windir)/"Fonts"/"arial.ttf")
    candidates.extend(Path(p) for p in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf"))
    for path in candidates:
        if path.is_file():
            return path
    raise ValueError("install a Cyrillic-capable system font (Arial or DejaVu Sans) for PDF export")


def pdf_export(path,summary):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    pdfmetrics.registerFont(TTFont("SEOSledLocal",str(_font())))
    def write(target):
        doc=SimpleDocTemplate(str(target),pagesize=A4,rightMargin=42,leftMargin=42,topMargin=42,bottomMargin=42,
                              title="SEOSled — технический SEO-аудит",author="SEOSled",subject="Обезличенная сводка")
        heading=ParagraphStyle("heading",fontName="SEOSledLocal",fontSize=23,leading=28,textColor=colors.HexColor("#163B4C"),spaceAfter=12)
        subtitle=ParagraphStyle("subtitle",fontName="SEOSledLocal",fontSize=13,leading=18,textColor=colors.HexColor("#167B72"),spaceBefore=13,spaceAfter=7)
        normal=ParagraphStyle("body",fontName="SEOSledLocal",fontSize=9.5,leading=14,textColor=colors.HexColor("#263A46"),spaceAfter=7)
        small=ParagraphStyle("small",parent=normal,fontSize=8,leading=11,spaceAfter=0)
        p=lambda value,style=normal: Paragraph(escape(str(value)),style)
        story=[p("SEOSled",heading),p("Технический SEO-аудит · обезличенная сводка",subtitle),
               p("Отчёт сформирован из сохранённых наблюдений. Адреса, метаданные страниц и приватные заметки намеренно не включены."),
               p("Охват: "+("завершён в заданной области" if summary["coverage"]["complete"] else "неполный или не подтверждён")+
                 " · режим "+summary["coverage"]["scope_mode"]+" · HTML-страниц "+str(summary["coverage"]["html_pages"])),
               p("Основные показатели",subtitle)]
        def table(rows,widths):
            t=Table(rows,colWidths=widths,repeatRows=1,hAlign="LEFT")
            t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#E4F0EF")),
                                   ("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),6),
                                   ("TOPPADDING",(0,0),(-1,-1),6),("LINEBELOW",(0,0),(-1,-1),.35,colors.HexColor("#D9E3E8"))]))
            return t
        story.append(table([[p("Показатель",small),p("Количество",small)],
                           [p("Затронутые URL",small),p(summary["affected_urls"],small)],
                           [p("Группы находок",small),p(summary["groups"],small)]]+
                          [[p(SEVERITY_LABEL[s],small),p(summary["severity"][s],small)] for s in SEVERITIES],[390,108]))
        story.append(p("Основные направления исправлений",subtitle))
        ranked=sorted(((rid,v[FAIL]) for rid,v in summary["by_rule"].items() if v[FAIL]),key=lambda x:(-("info","low","medium","high").index(RULES[x[0]].severity),-x[1],x[0]))
        rows=[[p("Правило / рекомендация",small),p("Находок",small)]]
        for rid,count in ranked[:12]:
            r=RULES[rid]
            rows.append([p(r.title+". "+r.action,small),p(count,small)])
        if not ranked:
            rows.append([p("В выполненных проверках нет наблюдавшихся находок.",small),p("0",small)])
        story.append(table(rows,[420,78]))
        if len(ranked)>12:
            story.append(p("Показаны 12 направлений; полный реестр доступен в XLSX и интерфейсе."))
        story.extend([p("Ограничения анализа",subtitle),
                      p("PASS: "+str(summary["counts"]["PASS"])+"; UNKNOWN: "+str(summary["counts"]["UNKNOWN"])+"; NOT_RUN: "+str(summary["counts"]["NOT_RUN"])+". Неизвестные и невыполненные проверки не приравниваются к отсутствию проблем."),
                      p("Важность зависит от назначения страниц; отдельные находки требуют экспертной проверки. Результаты не доказывают фактическую индексацию и не прогнозируют рост позиций.")])
        def footer(canvas,document):
            canvas.saveState();canvas.setFont("SEOSledLocal",8)
            canvas.setFillColor(colors.HexColor("#687A86"))
            canvas.drawString(42,25,"SEOSled · версия правил "+str(summary["ruleset_version"]))
            canvas.drawRightString(A4[0]-42,25,str(document.page))
            canvas.restoreState()
        doc.build(story,onFirstPage=footer,onLaterPages=footer)
    _atomic(path,write)


def export_all(directory,summary,coverage,db):
    """Each export is independent; missing optional packages never invalidate audit."""
    sanitized=public_summary(summary,coverage)
    work={
        "findings.csv":lambda p:csv_export(p,_finding_rows(db)),
        "developer.csv":lambda p:csv_export(p,_group_rows(db)),
        "analysis.xlsx":lambda p:xlsx_export(p,sanitized,db),
        "share.xlsx":lambda p:xlsx_export(p,sanitized),
        "client.pdf":lambda p:pdf_export(p,sanitized),
        "share.json":lambda p:_atomic(p,lambda t:t.write_text(json.dumps(sanitized,ensure_ascii=False,indent=2),encoding="utf-8")),
    }
    result={}
    for name,fn in work.items():
        try:
            fn(directory/name)
            result[name]={"state":"ready"}
        except Exception as exc:
            result[name]={"state":"unavailable","error":type(exc).__name__+": "+str(exc)[:250]}
    return result
