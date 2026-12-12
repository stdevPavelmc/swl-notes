# SPDX-License-Identifier: GPL-3.0-or-later
"""Search for it (IDEA.md §4.3): the text of the web search and the button."""

from urllib.parse import parse_qs, urlsplit

from swl_notes.domain import web_search
from swl_notes.domain.bands import band_for
from tests.test_ui import env, fill  # noqa: F401


def text(khz, mode="AM", language=""):
    hz = round(khz * 1000)
    return web_search.search_text(hz, band_for(hz, "extended"), mode, language)


def test_search_text():
    assert text(820, "AM", "english") == "radio station on 820 khz in English MW"  # the example
    assert text(9610) == "radio station on 9610 khz 31m"  # no language: left out
    assert text(5024.8, "AM", "Español?") == "radio station on 5024.8 khz in Español 60m"
    assert text(14200, "usb", "") == "radio station on 14200 khz 20m ham USB"  # other modes go in
    assert web_search.search_text(820_000, None) == "radio station on 820 khz"


def test_search_url():
    url = web_search.search_url("radio station on 820 khz in English MW")
    parts = urlsplit(url)
    assert parts.scheme == "https" and parts.netloc == "www.google.com" and parts.path == "/search"
    assert parse_qs(parts.query) == {"q": ["radio station on 820 khz in English MW"]}


def test_search_button_uses_xdg_open(env, monkeypatch):  # noqa: F811
    window, *_ = env
    started, opened = [], []
    monkeypatch.setattr(window, "start_detached", lambda argv: started.append(argv) or True)
    monkeypatch.setattr(window, "open_url", lambda url: opened.append(url) or True)
    monkeypatch.setattr("swl_notes.ui.main_window.shutil.which", lambda name: "/usr/bin/" + name)
    panel = window.panel
    assert panel.search_button.text().endswith("Search for it")
    assert panel.search_button.height() == panel.attachments.record_button.height()  # aligned
    fill(window, "820")
    panel.language.set_value("English")
    panel.search_button.click()
    (argv,) = started
    assert argv[0] == "xdg-open" and parse_qs(urlsplit(argv[1]).query)["q"] == [
        "radio station on 820 khz in English MW"]
    assert opened == []
    monkeypatch.setattr("swl_notes.ui.main_window.shutil.which", lambda name: None)  # no xdg-open
    assert window.search_for_it() and len(opened) == 1 and len(started) == 1
