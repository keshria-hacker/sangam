"""Run on a disposable, empty no-model backend with --port PORT.

Creates one test account, a document and a paused manual workflow. Never
point this at a personal installation. Use a fresh data directory per run.
"""
import argparse
import secrets
import shutil
from io import BytesIO

from docx import Document
from playwright.sync_api import Page, expect, sync_playwright


def join(page: Page, port: int):
    page.goto(f"http://127.0.0.1:{port}")
    expect(page.locator("#authBegin")).to_be_visible()
    expect(page.locator("#authUsername")).to_be_hidden()
    expect(page.locator("body")).to_contain_text("Namaste")
    page.keyboard.press("Enter")
    expect(page.locator("#authConfirmPassword")).to_be_visible()
    password = "Aa9!" + secrets.token_hex(12)
    page.fill("#authUsername", "JourneyTester")
    page.fill("#authPassword", password)
    page.fill("#authConfirmPassword", password + "x")
    page.click("#authSubmit")
    expect(page.get_by_text("Passwords do not match.", exact=True)).to_be_visible()
    page.fill("#authConfirmPassword", password)
    page.click("#authSubmit")
    page.click("#setupSkipLink")
    expect(page.locator("#modelSelectorBtn")).to_contain_text("No model yet")


def chat_and_settings(page: Page):
    box = page.locator("#messageInput")
    expect(page.locator("#setupBanner")).to_contain_text("10 + 5")
    box.fill("10 + 5")
    page.click("#sendBtn")
    reply = page.locator("#messages .msg.assistant").last
    expect(reply).to_contain_text("10 + 5 = 15")
    expect(reply.locator(".msg-author")).to_have_text("Sangam")
    expect(reply.locator(".msg-provider-tag")).to_have_count(0)
    expect(box).to_have_value("")
    draft = "Help me plan a quiet study day"
    box.fill(draft)
    page.click("#sendBtn")
    expect(page.get_by_text("Connect a model first", exact=True)).to_be_visible()
    page.reload()
    expect(box).to_have_value(draft)
    page.click("#profileSection")
    page.click("#preferencesBtn")
    page.fill("#spSearchInput", "sounds")
    expect(page.locator("#spList [data-key=notificationSound]")).to_have_count(1)
    page.get_by_role("tab", name="Chat", exact=True).click()
    expect(box).to_have_value(draft)
    box.fill("open calendar")
    page.click("#sendBtn")
    expect(page.get_by_role("tab", name="Calendar", exact=True)).to_be_visible()


def document(page: Page):
    def documents():
        page.click("#tabAdd")
        page.get_by_text("Documents", exact=True).filter(visible=True).first.click()

    documents()
    page.get_by_text("Notice", exact=True).first.click()
    page.get_by_text("Create Document", exact=True).first.click()
    content = "# Agenda\n\nMeet at noon."
    page.fill("#ceTitle", "Community meeting")
    page.fill("#ceContent", content)
    page.click("#ceSave")
    expect(page.get_by_text("Version 2", exact=True).first).to_be_visible()
    page.click("#ceExport")
    with page.expect_download() as download:
        page.get_by_text("Word (.docx)", exact=True).first.click()
    doc = Document(BytesIO(download.value.path().read_bytes()))
    assert [p.text for p in doc.paragraphs] == ["Agenda", "Meet at noon."]
    page.click("#ceVersions")
    for version in (1, 2):
        item = page.locator(f'#ceVersionsMenu [data-ver="{version}"]')
        expect(item).to_be_visible()
        expect(item).to_contain_text(f"v{version}")
    page.reload()
    expect(page.locator("#messageInput")).to_be_visible()
    documents()
    page.click("#createSeeArtifacts")
    page.get_by_text("Open in Documents", exact=True).first.click()
    expect(page.locator("#ceContent")).to_have_value(content)
    expect(page.locator("#ceTitle")).to_have_value("Community meeting")


def workflow(page: Page):
    def enter():
        page.click("#tabAdd")
        page.click('[data-picker-start="work.automations"]')
        page.get_by_role("tab", name="Workflows", exact=True).click()

    enter()
    page.click("[data-template=greet-and-shout]")
    version = page.locator(".wf-canvas-title [data-wf-version]")
    expect(version).to_have_text("Version 1")
    page.fill('input[placeholder^="Search steps"]', "condition")
    expect(page.locator("body")).to_contain_text("1 step matches")
    template = page.locator("[data-wf-field=template]")
    template.fill("Welcome {{input.name}}")
    page.click("#wfCanvasSaveBtn")
    expect(version).to_have_text("Version 2")
    page.fill(".wf-run-input", '{"name":"Mira"}')
    # H4: a template starts switched off and Run stays disabled
    # until the owner switches it on.
    expect(page.locator(".wf-run-btn")).to_be_disabled()
    page.click(".wf-toggle")
    expect(page.locator(".wf-run-btn")).to_be_enabled()
    page.click(".wf-run-btn")
    expect(page.locator("#wfRuns")).to_contain_text("2 completed · 0 failed · 0 skipped")
    page.reload()
    enter()
    page.get_by_role("button", name="Open canvas for ").click()
    expect(template).to_have_value("Welcome {{input.name}}")
    expect(version).to_have_text("Version 2")
    page.select_option("#wfEdFrom", "shout")
    page.select_option("#wfEdTo", "greet")
    page.get_by_text("Add wire", exact=True).click()
    page.click("#wfCanvasSaveBtn")
    expect(page.locator("#wfCanvasStatus")).to_contain_text("Save failed: These steps loop")
    expect(version).to_have_text("Version 2")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1366, "height": 860})
        page.set_default_timeout(20000)
        expect.set_options(timeout=20000)
        errors = []

        # Named handler, not bare errors.append: Playwright sets
        # attributes on handlers, which builtin bound methods refuse.
        def _record_error(err):
            errors.append(err)

        page.on("pageerror", _record_error)
        join(page, args.port)
        for journey in (chat_and_settings, document, workflow):
            journey(page)
            assert not errors, errors
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print(journey.__name__, "passed", flush=True)
        browser.close()
