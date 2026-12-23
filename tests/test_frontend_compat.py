"""Static checks for the Safari 12 frontend compatibility target."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / 'static' / 'app.js').read_text(encoding='utf-8')
STYLE_CSS = (ROOT / 'static' / 'style.css').read_text(encoding='utf-8')
README = (ROOT / 'README.md').read_text(encoding='utf-8')
SERVER = (ROOT / 'server.py').read_text(encoding='utf-8')
INDEX_HTML = (ROOT / 'static' / 'index.html').read_text(encoding='utf-8')


class FrontendCompatibilityTests(unittest.TestCase):
    def test_unsupported_javascript_apis_are_not_used(self):
        for token in ('?.', '??', 'replaceChildren(', 'Object.fromEntries(', '.append('):
            with self.subTest(token=token):
                self.assertNotIn(token, APP_JS)
        self.assertIn('function clearChildren(', APP_JS)
        self.assertIn('appendChild(', APP_JS)

    def test_unsupported_css_features_are_not_required(self):
        self.assertNotRegex(STYLE_CSS, r'\bclamp\s*\(')
        self.assertNotRegex(STYLE_CSS, r'(?<![-\w])(?:min|max)\s*\(')
        self.assertNotRegex(STYLE_CSS, r'(?<![-\w])inset\s*:')

    def test_flex_layouts_have_no_gap_dependency(self):
        rules = re.findall(r'([^{}]+)\{([^{}]*)\}', STYLE_CSS)
        for selector, declarations in rules:
            if 'display:flex' in declarations:
                with self.subTest(selector=selector.strip()):
                    self.assertNotRegex(declarations, r'\bgap\s*:')
        self.assertIn('.task-row>*+*{margin-left:12px}', STYLE_CSS)
        self.assertIn('.topbar-right>*+*{margin-left:23px}', STYLE_CSS)

    def test_safari_12_is_documented_as_the_minimum(self):
        self.assertIn('minimum supported browser is Safari 12', README)

    def test_theme_textures_are_in_the_static_asset_allowlist(self):
        for asset in ('bottomland-camo.svg', 'nordic-stone.svg'):
            with self.subTest(asset=asset):
                self.assertIn("'/static/" + asset + "'", SERVER)
                self.assertIn("url('/static/" + asset + "')", STYLE_CSS)

    def test_ios_home_screen_metadata_is_present(self):
        self.assertIn('name="apple-mobile-web-app-capable" content="yes"', INDEX_HTML)
        self.assertIn('name="apple-mobile-web-app-status-bar-style" content="black"', INDEX_HTML)
        self.assertIn('name="apple-mobile-web-app-title" content="Hearth"', INDEX_HTML)


if __name__ == '__main__':
    unittest.main()
