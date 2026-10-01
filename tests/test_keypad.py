"""Can ClankerTV be driven on a board with no touchscreen?

MicroPythonOS keypad and joystick boards (odroid_go, m5stack_fire,
lilygo_t4, fri3d_2024 ...) move focus with the arrow keys, press with ENTER
and go back with ESC. Anything that is not in the focus group can never be
reached, and LVGL only scrolls to the widget that holds focus.

This is a graphical test for the MicroPythonOS desktop build. From a
MicroPythonOS checkout, with the app linked in:

    ln -s /path/to/org.zaptv.clankertv internal_filesystem/apps/
    ./scripts/test_runner.py /path/to/tests/test_keypad.py
"""
import unittest

try:
    import lvgl as lv
except ImportError:
    raise unittest.SkipTest("needs the MicroPythonOS desktop build")

import mpos
from mpos import Intent
from mpos.ui.view import screen_stack
from mpos.ui.testing import wait_for_render


def _top():
    return screen_stack[-1][0]


def _app():
    if type(_top()).__name__ != "ClankerTV":
        mpos.AppManager.start_app("org.zaptv.clankertv")
        wait_for_render(40)
    app = _top()
    app._demo_clicked()          # three providers: an overview + three pages
    wait_for_render(20)
    return app


def _cards(app):
    """The cards on the current page that a keypad can reach."""
    body = app._body
    cards = [body.get_child(i) for i in range(body.get_child_count())]
    # get_group() returns a new wrapper each call, so test membership, not identity
    return [c for c in cards if c.get_group() is not None]


class TestKeypad(unittest.TestCase):

    def _show(self, app, page):
        app._page = page
        app._render()
        wait_for_render(20)

    def test_overview_cards_open_their_page(self):
        app = _app()
        self._show(app, 0)
        cards = _cards(app)
        self.assertEqual(len(cards), 3, "overview cards are not all keypad-reachable")
        # ENTER on a focused card is a click: the second row opens page 2
        lv.group_focus_obj(cards[1])
        cards[1].send_event(lv.EVENT.CLICKED, None)
        wait_for_render(10)
        self.assertEqual(app._page, 2)

    def test_arrow_keys_turn_pages_from_any_focus(self):
        app = _app()
        self._show(app, 0)
        group = lv.group_get_default()
        lv.group_focus_obj(_cards(app)[0])
        group.send_data(lv.KEY.RIGHT)     # delivered to the focused card
        wait_for_render(10)
        self.assertEqual(app._page, 1)
        lv.group_focus_obj(app._settings_btn)
        group.send_data(lv.KEY.LEFT)      # ... or to a footer button
        wait_for_render(10)
        self.assertEqual(app._page, 0)
        group.send_data(lv.KEY.LEFT)      # wraps to the last page
        wait_for_render(10)
        self.assertEqual(app._page, app._page_count() - 1)

    def test_every_meter_card_is_a_focus_stop(self):
        # Claude's page has three meters; the third sits below the footer and
        # is only readable if focus (and so LVGL's scroll) can land on it.
        app = _app()
        self._show(app, 1)
        self.assertEqual(len(_cards(app)), 3)

    def test_help_text_can_be_read_to_the_end(self):
        import clankertv_settings as ks
        for cls, text in ((ks.HelpActivity, ks.HELP_TEXT),
                          (ks.WorksWithActivity, ks.WORKS_WITH_TEXT)):
            _app().startActivity(Intent(activity_class=cls))
            wait_for_render(20)
            labels = []

            def walk(o):
                for i in range(o.get_child_count()):
                    c = o.get_child(i)
                    if isinstance(c, lv.label) and c.get_group() is not None:
                        labels.append(c.get_text())
                    walk(c)
            walk(lv.screen_active())
            paragraphs = text.split("\n\n")
            # the last paragraph must be a focus stop, or a keypad never gets there
            self.assertTrue(paragraphs[-1] in labels, cls.__name__ + ": last paragraph unreachable")
            self.assertTrue(len(labels) >= len(paragraphs), cls.__name__)
            _top().finish()
            wait_for_render(10)


if __name__ == "__main__":
    unittest.main()
