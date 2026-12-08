"""Light / dark look: theme.js is served and every page loads it before painting."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server  # noqa: E402

PUBLIC = os.path.join(ROOT, "public")
PAGES = ["board.html", "host.html", "editor.html", "setup.html"]


class ThemeTests(unittest.TestCase):
    def test_theme_js_is_served_as_static(self):
        self.assertIn("theme.js", server.STATIC)
        self.assertTrue(os.path.exists(os.path.join(PUBLIC, "theme.js")))

    def test_every_page_loads_theme_in_head_and_has_light_rules(self):
        for page in PAGES:
            with open(os.path.join(PUBLIC, page), encoding="utf-8") as f:
                html = f.read()
            head = html[:html.index("</head>")]
            self.assertIn('<script src="/static/theme.js"></script>', head, page)
            self.assertIn("html[data-theme=light]", html, page)
            self.assertTrue("data-theme-toggle" in html or "data-theme-select" in html, page)

    def test_dark_stays_the_default(self):
        with open(os.path.join(PUBLIC, "theme.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn(': "dark";', js)
        with open(os.path.join(PUBLIC, "theme.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn("html[data-theme=light]{", css)


if __name__ == "__main__":
    unittest.main()
