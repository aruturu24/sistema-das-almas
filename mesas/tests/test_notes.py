from mesas.app.notes import render_notes


def test_render_notes_keeps_markdown_and_line_breaks():
    html = str(render_notes("**Forte**\nsegunda linha\n\n- um\n- dois"))
    assert "<strong>Forte</strong>" in html
    assert "<br" in html
    assert "<li>um</li>" in html
    assert "<li>dois</li>" in html


def test_render_notes_strips_script_and_bad_links():
    html = str(
        render_notes(
            '<script>alert(1)</script>\n\n[ok](https://example.com) [ruim](javascript:alert(1))\n\n<img src=x onerror=alert(1)>'
        )
    )
    assert "<script>" not in html
    assert "onerror" not in html
    assert "<img" not in html
    assert 'href="https://example.com"' in html
    assert "javascript:" not in html
    assert "ruim" in html


def test_render_notes_demotes_headings():
    html = str(render_notes("# Capítulo\n\n## Seção"))
    assert "<h1>" not in html
    assert "<h2>" not in html
    assert html.count("<h3>") == 2
