"""Browser integration against a local UI and injected synthetic crawler."""
import importlib.util
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from workspace_app.config import SOURCE

_ENABLED=(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1"
          and importlib.util.find_spec("fastapi") is not None
          and importlib.util.find_spec("playwright") is not None
          and (SOURCE/"ui"/"dist"/"index.html").is_file())


@unittest.skipUnless(_ENABLED,"build UI and enable optional browser tests")
class WorkspaceBrowserTests(unittest.TestCase):
    def test_browser_workflow_and_closed_tab(self):
        import uvicorn
        from playwright.sync_api import sync_playwright, expect
        from render_check import _browser_executable
        from test_workspace import factory
        from workspace_app.api import create_app
        from workspace_app.catalog import Workspace
        from workspace_app.worker import process_one
        from concurrent.futures import ThreadPoolExecutor
        def execute_job(workspace,fetch_factory):
            with ThreadPoolExecutor(max_workers=1) as worker:
                return worker.submit(process_one,workspace,fetch_factory=fetch_factory).result(timeout=30)
        executable=_browser_executable(None)
        if not executable:
            self.skipTest("no configured Chrome/Edge")
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(Path(folder)/"data")
            token="synthetic-test-session"
            listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
            listener.bind(("127.0.0.1",0))
            listener.listen(32)
            port=listener.getsockname()[1]
            app=create_app(ws,token,port,start_scheduler=False)
            config=uvicorn.Config(app,host="127.0.0.1",port=port,access_log=False,proxy_headers=False,log_level="error")
            server=uvicorn.Server(config)
            thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True)
            thread.start()
            try:
                deadline=time.monotonic()+10
                while not server.started and time.monotonic()<deadline:
                    time.sleep(.05)
                self.assertTrue(server.started)
                with sync_playwright() as playwright:
                    browser=playwright.chromium.launch(executable_path=executable,headless=True)
                    context=browser.new_context(viewport={"width":1440,"height":900})
                    context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(f"http://127.0.0.1:{port}/") else route.abort())
                    page=context.new_page()
                    errors=[]
                    page.on("pageerror",lambda exc:errors.append(str(exc)))
                    url=f"http://127.0.0.1:{port}/#session={token}"
                    page.goto(url)
                    expect(page.get_by_role("heading",name="Обзор",exact=True)).to_be_visible()
                    expect(page.locator(".visual-stat-grid")).to_be_visible()
                    page.keyboard.press("Tab")
                    expect(page.get_by_role("link",name="Перейти к основному содержимому")).to_be_focused()
                    page.keyboard.press("Enter")
                    expect(page.locator("#workspace-main")).to_be_focused()
                    sidebar=page.get_by_label("Свернуть или развернуть боковую панель")
                    sidebar.click()
                    expect(page.locator(".shell")).to_have_class("shell pro-sidebar-collapsed")
                    sidebar.click()
                    expect(page.locator(".shell")).to_have_class("shell ")
                    page.keyboard.press("Control+k")
                    expect(page.get_by_role("dialog",name="Быстрые действия")).to_be_visible()
                    command=page.get_by_role("combobox",name="Поиск команды")
                    expect(command).to_be_focused()
                    expect(command).to_have_attribute("aria-expanded","true")
                    expect(command).to_have_attribute("aria-controls","pro-command-options")
                    expect(command).to_have_attribute("aria-activedescendant","pro-command-option-overview")
                    page.keyboard.press("ArrowDown")
                    expect(command).to_have_attribute("aria-activedescendant","pro-command-option-projects")
                    expect(page.locator("#pro-command-option-projects")).to_have_attribute("aria-selected","true")
                    expect(page.locator('[role="option"][aria-selected="true"]')).to_have_count(1)
                    command.fill("NoMatchingCommandZ9")
                    expect(page.get_by_text("Нет подходящих команд.")).to_be_visible()
                    self.assertIsNone(command.get_attribute("aria-activedescendant"))
                    page.keyboard.press("Enter")
                    expect(command).to_be_focused()
                    page.keyboard.press("Escape")
                    expect(page.get_by_role("dialog",name="Быстрые действия")).to_be_hidden()
                    expect(sidebar).to_be_focused()
                    page.keyboard.press("Control+k")
                    expect(command).to_be_focused()
                    # A queued native close notification from the preceding
                    # modal must not close its newly opened successor.
                    page.locator("dialog.pro-command-dialog").evaluate(
                        "(el)=>el.dispatchEvent(new Event('close'))")
                    page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                    expect(command).to_be_focused()
                    expect(command).to_have_attribute("aria-expanded","true")
                    for _ in range(5):
                        page.keyboard.press("Escape")
                        expect(page.get_by_role("dialog",name="Быстрые действия")).to_be_hidden()
                        expect(sidebar).to_be_focused()
                        page.keyboard.press("Control+k")
                        expect(command).to_be_focused()
                    command.fill("Настройки")
                    page.keyboard.press("Enter")
                    expect(page.get_by_role("heading",name="Настройки",exact=True)).to_be_visible()
                    page.get_by_label("Цветовая тема").select_option("dark")
                    expect(page.locator("html")).to_have_attribute("data-theme","dark")
                    page.get_by_label("Плотность данных").select_option("comfortable")
                    expect(page.locator("html")).to_have_attribute("data-density","comfortable")
                    page.reload()
                    expect(page.locator("html")).to_have_attribute("data-theme","dark")
                    expect(page.locator("html")).to_have_attribute("data-density","comfortable")
                    page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Настройки",exact=True).click()
                    page.get_by_role("button",name="Восстановить настройки интерфейса").click()
                    expect(page.locator("html")).to_have_attribute("data-theme","light")
                    expect(page.locator("html")).to_have_attribute("data-density","compact")
                    page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Проекты",exact=True).click()
                    expect(page.get_by_role("heading",name="Проекты",exact=True).first).to_be_visible()
                    expect(page.get_by_text("Рабочее пространство пустое.",exact=False)).to_be_visible()
                    page.get_by_label("Название проекта").fill("Fixture project")
                    page.get_by_role("button",name="Создать",exact=True).click()
                    page.get_by_label("Название сайта").fill("Main")
                    page.get_by_label("Стартовый URL").fill("https://fixture.test/")
                    page.get_by_role("button",name="Добавить сайт",exact=True).click()
                    expect(page.get_by_role("button",name="Запустить новый обход",exact=True)).to_be_visible()
                    page.get_by_label("Рендеринг",exact=True).select_option("javascript")
                    expect(page.get_by_label("Параллельные HTTP-задания").locator("option")).to_have_count(2)
                    expect(page.get_by_label("Стратегия JavaScript")).to_have_value("full")
                    page.get_by_label("Стратегия JavaScript").select_option("adaptive")
                    expect(page.get_by_text("Страницы без обнаруженных сигналов выполнения",exact=False)).to_be_visible()
                    page.get_by_label("Стратегия JavaScript").select_option("full")
                    page.get_by_label("Параллельные HTTP-задания").select_option("2")
                    page.get_by_label("Рендеринг",exact=True).select_option("static")
                    page.get_by_label("Параллельные HTTP-задания").select_option("3")
                    limit=page.get_by_label("Лимит HTML-документа")
                    expect(limit).to_have_value("2097152")
                    limit.select_option("8388608")
                    expect(page.get_by_label("Параллельные HTTP-задания").locator("option")).to_have_count(2)
                    expect(page.get_by_label("Параллельные HTTP-задания")).to_have_value("2")
                    page.get_by_label("Рендеринг",exact=True).select_option("javascript")
                    expect(limit).to_be_disabled()
                    expect(limit).to_have_value("2097152")
                    page.get_by_label("Рендеринг",exact=True).select_option("static")
                    expect(limit).to_be_enabled()
                    page.get_by_label("Параллельные HTTP-задания").select_option("3")
                    page.get_by_label("Интервал, секунд").fill("0.1")
                    page.get_by_label("Искать sitemap.xml").uncheck()
                    page.get_by_label("Профиль анализа").select_option("quick")
                    page.get_by_role("button",name="Запустить новый обход").click()
                    expect(page.get_by_role("heading",name="Результаты",exact=True)).to_be_visible()
                    expect(page.get_by_text("Обход добавлен в очередь.",exact=True)).to_be_visible()
                    expect(page.get_by_role("button",name="Закрыть уведомление")).to_be_visible()
                    first=ws.projects()[0]["sites"][0]["last_run_id"]
                    self.assertEqual(ws.get("run",first)["config"]["concurrency"],3)
                    page.close()
                    # Browser is absent; separate job execution is independent.
                    self.assertTrue(execute_job(ws,fetch_factory=factory()))
                    self.assertTrue(execute_job(ws,fetch_factory=factory()))
                    page=context.new_page()
                    page.on("pageerror",lambda exc:errors.append(str(exc)))
                    page.goto(url)
                    expect(page.get_by_role("heading",name="Обзор",exact=True)).to_be_visible()
                    page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Проекты",exact=True).click()
                    expect(page.get_by_role("button",name="Открыть",exact=True)).to_be_visible(timeout=10000)
                    page.get_by_role("button",name="Открыть",exact=True).click()
                    nav=page.get_by_role("navigation",name="Разделы результатов")
                    expect(nav).to_be_visible()
                    nav.get_by_role("button",name="URL",exact=True).click()
                    expect(page.locator("#result-explorer")).to_be_focused()
                    nav.get_by_role("button",name="Обход",exact=True).click()
                    expect(page.locator("#result-overview")).to_be_focused()
                    expect(page.get_by_text("Браузерный рендеринг не выполнялся",exact=True)).to_be_visible()
                    expect(page.get_by_text("Конкурентный HTML · эксперимент",exact=True)).to_be_visible()
                    nav.get_by_role("button",name="Отчёты",exact=True).click()
                    expect(page.get_by_role("button",name="pages.csv",exact=True)).to_be_visible()
                    nav.get_by_role("button",name="SEO Health",exact=True).click()
                    expect(page.get_by_role("heading",name="Техническое состояние сайта",exact=True)).to_be_visible()
                    expect(page.locator("#result-overview")).to_be_hidden()
                    expect(page.get_by_role("heading",name="Карта SEO-проверок по категориям")).to_be_visible()
                    metric=page.get_by_role("button",name="HTTP-ответы · 2xx · успех",exact=True)
                    metric.click()
                    expect(metric).to_have_attribute("aria-pressed","true")
                    expect(page.locator(".visual-chart-selection").first).to_contain_text("2xx · успех:")
                    metric.click()
                    expect(metric).to_have_attribute("aria-pressed","false")
                    page.get_by_role("button",name="HTTP-ответы · 4xx · клиентские",exact=True).click()
                    page.get_by_role("button",name="Открыть HTTP-фильтр в URL",exact=True).click()
                    expect(page.get_by_label("HTTP-статус",exact=True)).to_have_value("4xx")
                    expect(page.locator(".nexus-url-table tbody tr")).to_have_count(1)
                    nav.get_by_role("button",name="SEO Health",exact=True).click()
                    expect(page.locator(".nexus-health-hero")).to_contain_text("URL страниц в анализе")
                    expect(page.get_by_role("heading",name="Наблюдаемая глубина страниц",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Внутренние ссылки · Находки",exact=True).click()
                    expect(page.get_by_role("heading",name="Реестр SEO-находок",exact=True)).to_be_visible()
                    expect(page.locator(".severity-strip button").first).to_contain_text("Высокая")
                    expect(page.locator(".severity-strip button").nth(1)).to_contain_text("Средняя")
                    expect(page.get_by_label("Категория правил",exact=True)).to_have_value("links")
                    expect(page.get_by_label("Результат правила",exact=True)).to_have_value("FAIL")
                    expect(page.locator(".nexus-issue-center tbody").last).to_contain_text("Проблемная внутренняя ссылка")
                    page.get_by_role("button",name="Группы задач",exact=True).click()
                    page.get_by_label("Правило",exact=True).select_option("link.target")
                    expect(page.get_by_role("button",name="Проблемная внутренняя ссылка",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Проблемная внутренняя ссылка",exact=True).click()
                    page.get_by_role("button",name="Проблемная внутренняя ссылка",exact=True).click()
                    expect(page.get_by_role("heading",name="Доказательство и задача")).to_be_visible()
                    page.get_by_label("Решение специалиста").select_option("in_progress")
                    page.get_by_label("Комментарий",exact=True).fill("Synthetic workflow note")
                    page.get_by_role("button",name="Сохранить решение",exact=True).click()
                    expect(page.get_by_role("cell",name="В работе",exact=True)).to_be_visible()
                    # The row was replaced by the post-save reload. Close
                    # must resolve its current identity, not a stale node.
                    page.locator("#finding-detail").get_by_role("button",name="Закрыть",exact=True).click()
                    expect(page.get_by_role("button",name="Проблемная внутренняя ссылка",exact=True)).to_be_focused()
                    expect(page.locator(".nexus-issue-hero")).to_contain_text("Требуют решения")
                    page.get_by_label("Рабочий статус",exact=True).select_option("in_progress")
                    expect(page.locator(".nexus-issue-center tbody").last).to_contain_text("В работе")
                    expect(page.get_by_label("Рабочий статус",exact=True)).to_have_value("in_progress")
                    page.get_by_label("Рабочий статус",exact=True).select_option("")
                    # Actual browser download, not merely an API status.
                    nav.get_by_role("button",name="Отчёты",exact=True).click()
                    with page.expect_download() as download_event:
                        page.get_by_role("button",name="JSON · обезличенный",exact=True).click()
                    downloaded=download_event.value
                    saved=Path(folder)/"share.json"
                    downloaded.save_as(saved)
                    self.assertNotIn("fixture.test",saved.read_text(encoding="utf-8"))
                    nav.get_by_role("button",name="Находки",exact=True).click()
                    page.get_by_role("button",name="Проблемная внутренняя ссылка",exact=True).click()
                    expect(page.get_by_role("heading",name="Доказательство и задача")).to_be_visible()
                    page.get_by_role("button",name="Закрыть",exact=True).click()
                    nav.get_by_role("button",name="URL",exact=True).click()
                    page.get_by_role("button",name="Все страницы",exact=True).click()
                    expect(page.get_by_role("button",name="https://fixture.test/item",exact=True)).to_be_visible()
                    page.get_by_label("Сортировка URL").select_option("http:desc")
                    expect(page.locator(".nexus-url-table tbody tr").first).to_contain_text("404")
                    page.get_by_label("Сортировка URL").select_option("id:asc")
                    page.get_by_role("button",name="4xx",exact=True).click()
                    expect(page.locator(".nexus-url-table tbody tr")).to_have_count(1)
                    page.get_by_label("Размер страницы").select_option("50")
                    page.get_by_role("button",name="Сохранить вид",exact=True).click()
                    page.get_by_label("Название представления").fill("Ошибки")
                    page.get_by_role("dialog",name="Сохранить представление").get_by_role("button",name="Сохранить",exact=True).click()
                    page.get_by_role("button",name="Все страницы",exact=True).click()
                    page.get_by_label("Область поиска").select_option("title")
                    page.get_by_label("Поиск URL",exact=True).fill("Item 0")
                    expect(page.locator(".nexus-url-table tbody tr")).to_have_count(1)
                    expect(page.locator(".nexus-url-table tbody")).to_contain_text("https://fixture.test/item")
                    page.get_by_role("button",name="Сохранить вид",exact=True).click()
                    page.get_by_label("Название представления").fill("По заголовку")
                    page.get_by_role("dialog",name="Сохранить представление").get_by_role("button",name="Сохранить",exact=True).click()
                    page.get_by_label("Сохранённое представление").select_option(label="Ошибки")
                    expect(page.get_by_label("HTTP-статус",exact=True)).to_have_value("4xx")
                    expect(page.get_by_label("Размер страницы")).to_have_value("50")
                    page.get_by_label("Сохранённое представление").select_option(label="По заголовку")
                    expect(page.get_by_label("Область поиска")).to_have_value("title")
                    expect(page.get_by_label("Поиск URL",exact=True)).to_have_value("Item 0")
                    page.get_by_role("button",name="Все страницы",exact=True).click()
                    page.get_by_text("Столбцы и вид",exact=True).click()
                    page.get_by_label("Причина",exact=True).uncheck()
                    expect(page.get_by_role("button",name="Сортировать Причина",exact=True)).to_have_count(0)
                    page.get_by_label("Причина",exact=True).check()
                    page.get_by_role("button",name="Выше: HTTP",exact=True).click()
                    expect(page.locator(".nexus-url-table thead th").nth(2)).to_contain_text("HTTP")
                    page.get_by_label("Ширина: Title",exact=True).fill("320")
                    self.assertEqual(page.locator(".nexus-url-table col").nth(2).evaluate("(e)=>e.style.width"),"80px")
                    self.assertIn("320px",page.locator(".nexus-url-table col").evaluate_all("(els)=>els.map(e=>e.style.width)"))
                    page.get_by_text("Столбцы и вид",exact=True).click()
                    page.get_by_label("Выбрать https://fixture.test/item",exact=True).check()
                    self.assertTrue(page.get_by_label("Выбрать URL на странице",exact=True).evaluate("(e)=>e.indeterminate"))
                    with page.expect_download() as selected_download:
                        page.get_by_role("button",name="Скачать TXT",exact=True).click()
                    selected_path=Path(folder)/"selected-urls.txt"
                    selected_download.value.save_as(selected_path)
                    self.assertEqual(selected_path.read_text(encoding="utf-8"),"https://fixture.test/item\n")
                    page.get_by_role("button",name="Снять выбор",exact=True).click()
                    row=page.get_by_role("button",name="https://fixture.test/item",exact=True)
                    row.focus()
                    page.keyboard.press("Home")
                    expect(page.locator(".nexus-url-table tbody .link-button").first).to_be_focused()
                    page.keyboard.press("ArrowDown")
                    expect(page.locator(".nexus-url-table tbody .link-button").nth(1)).to_be_focused()
                    page.get_by_role("button",name="https://fixture.test/item",exact=True).click()
                    expect(page.get_by_role("heading",name="Карточка URL · сохранённые данные")).to_be_visible()
                    expect(page.locator("#result-explorer-detail")).to_be_focused()
                    expect(page.get_by_role("heading",name="Исходный HTML и наблюдаемый DOM")).to_be_visible()
                    expect(page.locator(".nexus-evidence-table").get_by_role("row").filter(has_text="Item 0").first).to_be_visible()
                    expect(page.get_by_role("heading",name="Связи выбранного URL")).to_be_visible()
                    expect(page.get_by_role("group",name="Интерактивная схема непосредственных связей URL")).to_be_visible()
                    page.get_by_role("button",name="Узел схемы https://fixture.test/",exact=True).first.focus()
                    page.keyboard.press("Enter")
                    expect(page.get_by_role("button",name="Открыть узел https://fixture.test/missing",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Открыть узел https://fixture.test/missing",exact=True).click()
                    expect(page.locator(".nexus-center-card")).to_contain_text("404")
                    expect(page.locator("#result-explorer-detail")).to_be_focused()
                    page.locator("#result-explorer-detail").get_by_role("button",name="Закрыть",exact=True).click()
                    expect(row).to_be_focused()
                    page.get_by_label("HTTP-статус",exact=True).select_option("404")
                    expect(page.locator(".nexus-url-table tbody tr")).to_have_count(1)
                    expect(page.locator(".nexus-url-table tbody")).to_contain_text("https://fixture.test/missing")
                    page.get_by_label("HTTP-статус",exact=True).select_option("all")
                    page.get_by_role("button",name="https://fixture.test/item",exact=True).click()
                    expect(page.locator(".nexus-evidence-table").get_by_role("row").filter(has_text="Item 0").first).to_be_visible()
                    page.get_by_text("Исходные технические данные (JSON)",exact=True).click()
                    expect(page.get_by_text('"title": "Item 0"',exact=False).first).to_be_visible()
                    nav.get_by_role("button",name="Site Graph",exact=True).click()
                    expect(page.get_by_role("group",name="Кластеры URL и наблюдаемые связи")).to_be_visible()
                    with page.expect_response(lambda r:"/graph-studio?" in r.url and "limit=100000" in r.url and r.status==200):
                        page.get_by_label("Объём выборки").select_option("100000")
                    expect(page.get_by_role("group",name="Кластеры URL и наблюдаемые связи")).to_be_visible()
                    from unittest.mock import patch
                    graph_mode=page.get_by_label("Подсчёт связей",exact=True)
                    with page.expect_response(lambda r:"/graph-studio?" in r.url and "aggregation=full" in r.url and r.status==200) as received:
                        graph_mode.select_option("full")
                    full=received.value.json()
                    self.assertEqual(full["aggregation"],"full")
                    self.assertFalse(full["edges_truncated"])
                    expect(page.get_by_text("Учтены все сохранённые вхождения выбранной связи",exact=False)).to_be_visible()
                    with patch("workspace_app.graph_studio.FULL_EDGE_LIMIT",1):
                        with page.expect_response(lambda r:"/graph-studio?" in r.url and "aggregation=full" in r.url and r.status==400):
                            page.get_by_role("button",name="Обновить граф",exact=True).click()
                        expect(page.get_by_text("Полный подсчёт не получен.",exact=False)).to_be_visible()
                        expect(page.locator(".pro-graph-canvas")).to_have_count(0)
                    with page.expect_response(lambda r:"/graph-studio?" in r.url and "aggregation=sample" in r.url and r.status==200):
                        graph_mode.select_option("sample")
                    expect(page.get_by_role("group",name="Кластеры URL и наблюдаемые связи")).to_be_visible()
                    expect(page.get_by_text("Полный подсчёт не получен.",exact=False)).to_have_count(0)
                    with page.expect_response(lambda r:"/graph-studio?" in r.url and "aggregation=full" in r.url and r.status==200):
                        graph_mode.select_option("full")
                    expect(page.get_by_text("Учтены все сохранённые вхождения выбранной связи",exact=False)).to_be_visible()
                    page.locator(".pro-graph-node").first.focus()
                    page.keyboard.press("Enter")
                    expect(page.locator(".pro-graph-example").first).to_be_visible()
                    page.locator(".pro-graph-example").first.click()
                    expect(page.locator("#result-explorer-detail")).to_be_focused()
                    page.locator("#result-explorer-detail").get_by_role("button",name="Закрыть",exact=True).click()
                    expect(page.get_by_role("region",name="Таблица наблюдений URL")).to_be_focused()
                    nav.get_by_role("button",name="Обход",exact=True).click()
                    page.get_by_role("button",name="Повторить обход",exact=True).click()
                    expect(page.get_by_text("Обход добавлен в очередь.",exact=True)).to_be_visible()
                    second=ws.projects()[0]["sites"][0]["last_run_id"]
                    self.assertNotEqual(first,second)
                    execute_job(ws,fetch_factory=factory(1))
                    execute_job(ws,fetch_factory=factory(1))
                    page.get_by_role("button",name="Сравнение",exact=True).click()
                    expect(page.get_by_label("Было",exact=True)).to_be_visible()
                    page.get_by_label("Было",exact=True).select_option(first)
                    page.get_by_label("Стало",exact=True).select_option(second)
                    page.get_by_role("button",name="Сравнить снимки").click()
                    expect(page.get_by_text("Сравнение добавлено в очередь.",exact=True)).to_be_visible()
                    execute_job(ws,fetch_factory=factory(1))
                    expect(page.get_by_role("button",name="Скачать сравнение JSON")).to_be_visible(timeout=10000)
                    expect(page.get_by_role("heading",name="Динамика конкретных находок")).to_be_visible()
                    page.get_by_role("button",name="Открыть детализацию",exact=True).click()
                    page.get_by_label("Статус изменения",exact=True).select_option("resolved")
                    expect(page.get_by_text("Повторная проверка пройдена",exact=True).first).to_be_visible()
                    page.get_by_label("Категория сравнения",exact=True).select_option("links")
                    page.get_by_label("Поиск в сравнении",exact=True).fill("/missing")
                    page.get_by_role("button",name="Проблемная внутренняя ссылка",exact=True).click()
                    expect(page.get_by_role("heading",name="Доказательства изменения",exact=True)).to_be_visible()
                    evidence=page.locator(".nexus-compare-detail .nexus-compare-evidence")
                    expect(evidence.nth(0)).to_contain_text("404")
                    expect(evidence.nth(1)).to_contain_text("200")
                    page.get_by_role("button",name="Изменения URL",exact=True).click()
                    page.get_by_label("Поиск в сравнении",exact=True).fill("/missing")
                    page.get_by_role("button",name="https://fixture.test/missing",exact=True).click()
                    expect(page.get_by_role("heading",name="Различия URL",exact=True)).to_be_visible()
                    detail=page.locator(".nexus-compare-detail")
                    expect(detail.get_by_role("row").filter(has_text="HTTP-статус")).to_contain_text("404")
                    expect(detail.get_by_role("row").filter(has_text="HTTP-статус")).to_contain_text("200")
                    page.get_by_label("Тип изменения URL",exact=True).select_option("graph_targets")
                    expect(page.locator(".nexus-compare-browser")).to_contain_text("Нет результатов по фильтру.")
                    page.get_by_role("button",name="Настройки",exact=True).click()
                    page.get_by_role("button",name="Создать копию").click()
                    expect(page.get_by_role("button",name="Скачать ZIP")).to_be_visible(timeout=15000)
                    # Add a synthetic historical JS snapshot to exercise the
                    # read-only diagnostics and direct URL Inspector navigation.
                    import json
                    from workspace_app.artifacts import import_snapshot
                    from workspace_app.catalog import sha256
                    report=json.loads(ws.snapshot(second,verify=True).read_text(encoding="utf-8"))
                    report["rendering"]="isolated_javascript"
                    report["profile"]["rendering"]="javascript"
                    html=[r for r in report["tasks"] if r["kind"]=="page" and r["reason"]=="html"]
                    for r in html:
                        observation=r["observation"]
                        initial={k:observation[k] for k in ("title","titles","descriptions","h1","canonical","robots_evidence") if k in observation}
                        observation["rendering"]={"status":"partial","basis":"rendered_html","initial":initial,
                            "capture":{"reason":"captured","final_url":r["url"]},"reason":"blocked_or_incomplete",
                            "event_log_version":2,"events_truncated":False,"denied":[],"errors":[],
                            "blocked_resources":[{"type":"script","url":"https://outside.test/tag.js"}]}
                    report["rendering_counts"]={"partial":len(html)}
                    report["complete"]=False
                    report["ready_for_analysis"]=False
                    report["coverage"]["limited"]=True
                    source=Path(folder)/"js-history.json"
                    source.write_text(json.dumps(report),encoding="utf-8")
                    site=ws.projects()[0]["sites"][0]
                    imported=import_snapshot(ws,site["id"],source)
                    frozen=sha256(ws.snapshot(imported))
                    # Select the imported historical row, not a new crawl.
                    page.get_by_role("button",name="Проекты",exact=True).click()
                    historical=page.get_by_role("row").filter(has=page.get_by_role("cell",name="Импорт",exact=True))
                    historical.get_by_role("button",name="Открыть",exact=True).click()
                    page.get_by_role("navigation",name="Разделы результатов").get_by_role("button",name="URL",exact=True).click()
                    page.get_by_role("button",name="Показать диагностику",exact=True).click()
                    diag=page.get_by_role("region",name="Диагностика JavaScript")
                    expect(diag).to_contain_text("https://outside.test/tag.js")
                    expect(diag).to_contain_text("SEO-поля в частичном DOM")
                    expect(diag).to_contain_text("Приоритет ручной перепроверки")
                    with page.expect_download() as recheck_download:
                        diag.get_by_role("button",name="Скачать TXT",exact=True).first.click()
                    recheck_path=Path(folder)/"render-recheck.txt"
                    recheck_download.value.save_as(recheck_path)
                    self.assertTrue(recheck_path.read_text(encoding="utf-8").startswith("https://fixture.test/"))
                    diag.get_by_role("button",name="Открыть пример",exact=True).click()
                    expect(page.locator("#result-explorer-detail")).to_be_focused()
                    expect(page.locator(".nexus-inspector")).to_contain_text("Частичное наблюдение")
                    self.assertEqual(sha256(ws.snapshot(imported)),frozen)
                    page.reload()
                    expect(page.get_by_role("heading",name="Обзор",exact=True)).to_be_visible()
                    page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Проекты",exact=True).click()
                    page.get_by_role("button",name="Открыть",exact=True).first.click()
                    page.get_by_role("navigation",name="Разделы результатов").get_by_role("button",name="URL",exact=True).click()
                    expect(page.get_by_label("Сохранённое представление").locator("option")).to_have_count(3)
                    page.get_by_label("Сохранённое представление").select_option(label="Ошибки")
                    expect(page.get_by_label("HTTP-статус",exact=True)).to_have_value("4xx")
                    self.assertEqual(errors,[])
                    context.close()
                    browser.close()
            finally:
                server.should_exit=True
                thread.join(10)
                listener.close()


if __name__=="__main__":
    unittest.main()
