"""The shared side panel (data-zside in zeus_ui.js) and the translator that must come to rest (zeus.js)."""
import pathlib
import re

STATIC = pathlib.Path(__file__).resolve().parents[1] / "zeus" / "options_analyzer" / "static"
UI_JS = (STATIC / "zeus_ui.js").read_text(encoding="utf-8")
UI_CSS = (STATIC / "zeus_ui.css").read_text(encoding="utf-8")
ZEUS_JS = (STATIC / "zeus.js").read_text(encoding="utf-8")


def test_translator_writes_an_attribute_only_when_it_changed():
    # A tooltip with a Chinese headline in it never becomes all English. Writing the same text back
    # was a new change for the observer, so the page translated it again on every frame, for good.
    body = ZEUS_JS[ZEUS_JS.index("function enNode"):ZEUS_JS.index("function biLabel")]
    assert re.search(r"if \(t !== a\) el\.setAttribute\(ATTRS\[j\], t\)", body)
    assert body.count("setAttribute") == 1


def test_translator_ignores_its_own_changes():
    flush = ZEUS_JS[ZEUS_JS.index("function flush()"):ZEUS_JS.index("function queue(")]
    assert flush.index("handler(list[i])") < flush.index("watch.takeRecords()")
    assert "watch = new MutationObserver" in ZEUS_JS and "watch.observe(document.body" in ZEUS_JS


def test_side_panel_remembers_width_place_and_state():
    assert "JSON.stringify({ w: this.w, side: this.side, hidden: this.hidden })" in UI_JS
    assert "localStorage.getItem(KEY + s.id)" in UI_JS


def test_side_panel_keys_do_not_fire_while_typing():
    keys = UI_JS[UI_JS.index("document.addEventListener('keydown'"):]
    assert "INPUT|TEXTAREA|SELECT" in keys and "isContentEditable" in keys


def test_every_class_the_script_sets_has_a_style():
    for name in ("zside-row", "zside-off", "zside-bar", "zside-drag"):
        assert name in UI_JS and "." + name in UI_CSS, name
    assert ".zside-drag iframe { pointer-events: none" in UI_CSS      # a frame would swallow the drag


def test_width_does_not_come_from_measuring_a_hidden_tab():
    # A page's row has no width until its tab is shown; a panel built then stayed at its smallest width.
    apply = UI_JS[UI_JS.index("    apply: function () {"):UI_JS.index("    drag: function (e) {")]
    flex = next(line for line in apply.splitlines() if "s.el.style.flex =" in line)
    assert "fit(" not in flex and "clientWidth" not in flex
    assert "s.row.clientWidth || Infinity" in UI_JS


def test_two_panels_leave_room_for_the_page():
    assert ".zside-row > :not(.zside):not(.zside-bar) { flex: 1 1 0; min-width: min(320px, 40%); }" in UI_CSS
    assert "--zside-n" in UI_JS


def test_a_row_the_page_hides_stays_hidden():
    # "display: flex !important" on the row showed the detail page of Positions under the list.
    rule = next(line for line in UI_CSS.splitlines() if line.startswith(":is(#zs_") and ".zside-row" in line)
    assert ":not([hidden])" in rule and "!important" not in rule
