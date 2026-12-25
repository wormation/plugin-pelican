"""Playwright checks for installed.py --ui. Serve built assets at the test tenant origin."""

from urllib.parse import urlsplit

import cutover
from playwright.sync_api import expect, sync_playwright


def check(url, flow, dist, calls):
    dist = dist.resolve()
    assert (dist / "index.html").is_file()
    before = len(calls)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 920})
        page.set_default_timeout(10000)

        def asset(route):
            if not route.request.url.startswith(url + "/"):
                return route.abort()
            path = urlsplit(route.request.url).path
            if route.request.method != "GET" or path.startswith("/wormation."):
                return route.continue_()
            file = (dist / path.lstrip("/")).resolve()
            if not file.is_relative_to(dist):
                return route.abort()
            return route.fulfill(path=file if file.is_file() else dist / "index.html")

        page.route("**/*", asset)
        page.goto(url + "/flows/" + flow)
        page.get_by_label("Email", exact=True).fill(cutover.EMAIL)
        page.get_by_label("Password", exact=True).fill(cutover.PASSWORD)

        def button(name):
            return page.get_by_role("button", name=name, exact=True)

        def choose(field, term):
            button(field).press("Enter")
            search = page.get_by_label("Search " + field, exact=True)
            search.fill(term)
            search.press("Enter")

        button("Sign in").click()
        node = page.locator(".rm-node").filter(has_text="Pelican").locator(".node-tile")
        expect(node.locator('svg[viewBox="0 0 64 64"]')).to_be_visible()
        node.dblclick()
        operation = button("Operation")
        picker = page.get_by_role("combobox", name="Pelican Client API")
        server = page.get_by_role("textbox", name="Server UUID", exact=True)
        expect(picker).to_contain_text("Fixture client")
        mode = page.get_by_role("group", name="Server UUID value mode")
        expect(mode.get_by_role("button", name="Expression")).to_have_attribute(
            "aria-pressed", "true"
        )
        mode.get_by_role("button", name="Plain").click()
        if button("Keep as text").count():
            button("Keep as text").click()
        button("Resource").press("Tab")
        expect(operation).to_be_focused()
        choose("Resource", "Backup")
        expect(operation).to_have_text("Select…")
        choose("Operation", "Restore")
        backup = page.get_by_role("textbox", name="Backup UUID", exact=True)
        expect(backup).to_be_visible()
        button("Expand node details").click()
        confirm = page.get_by_role(
            "switch", name="Confirm: Backup · Restore per item", exact=True
        )
        confirm.click()
        choose("Operation", "List")
        expect(backup).to_have_count(0)
        choose("Operation", "Restore")
        expect(confirm).not_to_be_checked()
        expect(picker).to_contain_text("Fixture client")
        assert len(calls) == before
        server.fill("10d7ae03-8fe1-4bdb-93a4-f822c9639c3d")
        # Delay the first real response until its server is no longer selected.
        pending = []
        page.route(
            "**/LookupPluginChoices", lambda route: pending.append(route), times=1
        )
        with page.expect_request("**/LookupPluginChoices"):
            button("Look up Backup UUID").click()
        delayed = pending.pop()
        first = delayed.fetch()
        server.fill("10d7ae03-8fe1-4bdb-93a4-f822c9639c3e")
        delayed.fulfill(response=first)
        expect(page.get_by_role("button", name="Game")).to_have_count(0)
        expect(backup).to_have_value("")
        button("Look up Backup UUID").click()
        page.get_by_role("button", name="Game").first.click()
        expect(backup).to_have_value("10d7ae03-8fe1-4bdb-93a4-f822c9639c3d")
        server.fill("10d7ae03-8fe1-4bdb-93a4-f822c9639c3f")
        expect(
            page.get_by_text("Check this value against the new selection.").first
        ).to_be_visible()
        backup.fill("10d7ae03-8fe1-4bdb-93a4-f822c9639c30")
        button("Restore sidebar").click()
        button("Save draft*").click()
        expect(button("Save draft")).to_be_visible()
        page.reload()
        node.dblclick()
        expect(backup).to_have_value("10d7ae03-8fe1-4bdb-93a4-f822c9639c30")
        expect(operation).to_have_text("Restore")
        assert len(calls) == before + 2
        browser.close()
        print(
            "Both inspectors: keyboard, mappings, dependent actions, confirmation, parent changes and reopen passed"
        )
