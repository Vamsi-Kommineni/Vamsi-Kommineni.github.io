"""Build the site into a temporary directory and check the output.

Run with `python -m pytest` (or `make test`). The build itself is the fixture:
if a template or a YAML file is broken, every test here fails together.
"""
import html as htmlmod
import json
import hashlib
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

import pytest
from markupsafe import escape
from pypdf import PdfReader

import build

PAGES = ["index.html", "research/index.html", "projects/index.html",
         "publications/index.html", "cv/index.html", "talks/index.html",
         "contact/index.html", "404.html"]

# Text style rules (see README): no en or em dashes, American spelling. Only
# words that never occur in publication or talk titles are listed, because
# titles are kept exactly as published. Lower-case terms match case-insensitively.
STYLE_VIOLATIONS = ["–", "—", "organised", "organisation", "analysed", "defence",
                    "colour", "optimised"]

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}


# --------------------------------------------------------------------------- #
# fixtures / helpers
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="session")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("dist")
    build.build(out)
    return out


def text_files(site):
    return [p for p in site.rglob("*")
            if p.suffix in (".html", ".xml", ".txt", ".webmanifest")]


def html_files(site):
    return sorted(site.rglob("*.html"))


def read(site, rel):
    return (site / rel).read_text(encoding="utf-8")


class TagBalance(HTMLParser):
    """Track open/close tags; a mismatch usually means a broken template."""

    def __init__(self):
        super().__init__()
        self.stack, self.problems = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append((tag, self.getpos()[0]))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack or self.stack[-1][0] != tag:
            self.problems.append(f"line {self.getpos()[0]}: </{tag}> does not match "
                                 f"{'<' + self.stack[-1][0] + '>' if self.stack else 'nothing'}")
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()


# --------------------------------------------------------------------------- #
# whole-site checks
# --------------------------------------------------------------------------- #
def test_expected_files_exist(site):
    expected = PAGES + ["sitemap.xml", "robots.txt", "site.webmanifest", ".nojekyll",
                        "favicon.ico", "Vamsi-Kommineni-CV.pdf", "assets/css/styles.css",
                        "assets/js/main.js", "assets/img/og.png", "assets/img/me.jpg"]
    missing = [f for f in expected if not (site / f).is_file()]
    assert not missing, missing


def test_text_style_rules(site):
    hits = []
    for f in text_files(site):
        text = f.read_text(encoding="utf-8")
        low = text.lower()
        for term in STYLE_VIOLATIONS:
            if (term in low) if term.islower() else (term in text):
                hits.append(f"{f.relative_to(site)}: {term!r}")
    assert not hits, "\n".join(hits)


def test_no_unrendered_template_syntax(site):
    for f in html_files(site):
        text = f.read_text(encoding="utf-8")
        assert "{{" not in text and "{%" not in text, f.relative_to(site)


def test_html_tags_balanced(site):
    for f in html_files(site):
        p = TagBalance()
        p.feed(f.read_text(encoding="utf-8"))
        assert not p.problems and not p.stack, f"{f.relative_to(site)}: {p.problems or p.stack}"


def test_one_h1_and_a_title_per_page(site):
    for rel in PAGES:
        text = read(site, rel)
        assert text.count("<h1") == 1, rel
        m = re.search(r"<title>(.*?)</title>", text, re.S)
        assert m and m.group(1).strip(), rel


def test_internal_links_and_anchors_resolve(site):
    missing = []
    for f in html_files(site):
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r'(?:href|src)="([^"]+)"', text):
            u = htmlmod.unescape(m.group(1))
            if u.startswith(("http://", "https://", "mailto:", "data:")):
                continue
            path, _, frag = u.partition("#")
            target = f if not path else site / path.lstrip("/")
            if target.is_dir():
                target = target / "index.html"
            if not target.exists():
                missing.append(f"{f.relative_to(site)}: {u}")
            elif frag and target.suffix == ".html" and f'id="{frag}"' not in target.read_text(encoding="utf-8"):
                missing.append(f"{f.relative_to(site)}: {u} (no element with id={frag!r})")
    assert not missing, "\n".join(missing)


def test_jsonld_blocks_are_valid_json(site):
    n = 0
    for f in html_files(site):
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>',
                                f.read_text(encoding="utf-8"), re.S):
            data = json.loads(block)
            assert data.get("@context") == "https://schema.org", f.relative_to(site)
            n += 1
    assert n >= len(PAGES)  # at least the Person block on every page


def test_person_block_names_no_current_employer(site):
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>',
                        read(site, "index.html"), re.S)
    person = next(d for d in map(json.loads, blocks) if d.get("@type") == "Person")
    assert "worksFor" not in person
    assert person["affiliation"]["name"] == build.site["affiliation"]


def test_webmanifest_is_valid_json(site):
    data = json.loads(read(site, "site.webmanifest"))
    assert data["name"] == build.site["name"]
    assert all((site / i["src"].lstrip("/")).is_file() for i in data["icons"])


def test_sitemap_lists_every_page_and_robots_points_to_it(site):
    root = ET.fromstring(read(site, "sitemap.xml"))
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = {e.text for e in root.findall("s:url/s:loc", ns)}
    assert locs == {build.abs_url(p["url"]) for p in build.PAGES}
    assert "404" not in " ".join(locs)
    # a date that changes on every build tells crawlers nothing
    assert root.find("s:url/s:lastmod", ns) is None
    assert "Sitemap: " + build.abs_url("/sitemap.xml") in read(site, "robots.txt")


def test_404_is_noindex_and_other_pages_are_indexable(site):
    assert 'content="noindex, follow"' in read(site, "404.html")
    for rel in PAGES:
        if rel != "404.html":
            assert 'content="index, follow' in read(site, rel), rel
            assert '<link rel="canonical"' in read(site, rel), rel


# --------------------------------------------------------------------------- #
# each page renders what its data file says
# --------------------------------------------------------------------------- #
def test_about_page(site):
    text = read(site, "index.html")
    assert str(escape(build.about["heading"])) + "</h1>" in text
    assert text.count('class="work-head"') == len(build.about["work"])
    assert text.index(build.about["work_heading"]) < text.index("Timeline")
    assert len(re.findall(r'<li><span class="when', text)) == len(build.news)
    assert str(escape(build.site["location"])) in text


def test_projects_page(site):
    text = read(site, "projects/index.html")
    positions = [text.index(f'id="{p["id"]}"') for p in build.projects["items"]]
    assert positions == sorted(positions)  # rendered in data order
    for p in build.projects["items"]:
        for link in p.get("links", []):
            assert str(escape(link["label"])) in text, link
        if p.get("diagram"):
            assert 'class="diagram"' in text


def test_publications_page(site):
    text = read(site, "publications/index.html")
    for it in build.pubs["items"]:
        assert str(escape(it["title"])) in text, it["id"]
    for y in build.years:
        assert f'<option value="{y}">' in text
    # newest first inside every group
    for group in re.findall(r'<section class="pubgroup-wrap".*?</section>', text, re.S):
        years = [int(y) for y in re.findall(r'data-year="(\d+)"', group)]
        assert years == sorted(years, reverse=True), years


def test_cv_page(site):
    text = read(site, "cv/index.html")
    for anchor in ("experience", "projects", "education", "skills"):
        assert f'id="{anchor}"' in text
    assert text.index('id="projects"') < text.index('id="education"')
    for e in build.experience:
        assert str(escape(e["when"])) in text, e["role"]
    for ed in build.education:
        assert str(escape(ed["degree"])) in text
    for s in build.skills:
        assert str(escape(s["group"])) + ":" in text
    assert text.count('class="cvproj"') == 1 and len(build.cv["projects"]) >= 1


def test_contact_and_talks_pages(site):
    contact = read(site, "contact/index.html")
    assert str(escape(build.contact["sub"].strip())) in " ".join(contact.split())
    if build.contact.get("permit"):
        assert str(escape(build.contact["permit"])) in contact
    talks = read(site, "talks/index.html")
    for o in build.talks["organized"]:
        assert str(escape(o["tag"])) in talks
    for s in build.talks["supervision"]:
        assert str(escape(s["title"])) in talks


# --------------------------------------------------------------------------- #
# unit tests for build.py helpers
# --------------------------------------------------------------------------- #
# Personal data that must not come back: a phone number anywhere, or the name
# of a supervised student. The CV PDF is exported by hand from a document that
# may still hold the phone number, so it is checked too.
PHONE = re.compile(r"\+\d{2}[\d ()/-]{8,}\d")


def test_no_phone_number_in_data_or_pages(site):
    for path in sorted(build.DATA.glob("*.yaml")):
        assert not PHONE.search(path.read_text(encoding="utf-8")), path.name
    for page in PAGES:
        assert not PHONE.search(read(site, page)), page


def test_no_phone_number_in_the_cv_pdf():
    text = "\n".join(p.extract_text() or "" for p in PdfReader(build.ROOT / "CV_Kommineni.pdf").pages)
    assert not PHONE.search(text)


def test_supervised_students_are_not_named():
    for item in build.talks.get("supervision", []):
        assert "student" not in item, item.get("title")


def test_live_data_passes_validation():
    assert build.validate_data(build.SECTIONS, build.pubs, build.projects) == []


def test_validate_data_flags_the_yaml_colon_trap():
    broken = {"about": {"bio": [{"I build systems": "with LLMs"}]}}
    errs = build.validate_data(broken, build.pubs, build.projects)
    assert len(errs) == 1 and "mapping key" in errs[0]


def test_validate_data_flags_bad_publications():
    pubs = {"types": [{"key": "journal"}],
            "items": [{"id": "a", "type": "blog", "title": "t", "year": 2020, "venue": "v", "authors": "x"},
                      {"id": "a", "type": "journal", "title": "", "year": 2021, "venue": "v", "authors": "x"}]}
    errs = build.validate_data({}, pubs, build.projects)
    assert any("unknown type" in e for e in errs)
    assert any("duplicate id" in e for e in errs)
    assert any("missing required key 'title'" in e for e in errs)


def test_validate_data_flags_bad_project_ids():
    base = {"name": "n", "role": "r", "description": "d", "repo": "https://x"}
    projects = {"items": [dict(base, id="Bad Id"), dict(base, id="ok"), dict(base, id="ok")]}
    errs = build.validate_data({}, build.pubs, projects)
    assert any("needs an `id`" in e for e in errs)
    assert any("duplicate id 'ok'" in e for e in errs)


def test_mdinline_unwraps_single_paragraph_only():
    assert str(build.mdinline("**a** b")) == "<strong>a</strong> b"
    assert str(build.mdinline("a\n\nb")) == "<p>a</p>\n<p>b</p>"


def test_highlight_me_escapes_html_and_wraps_name():
    out = str(build.highlight_me("<b>X</b>, V. K. Kommineni", "V. K. Kommineni"))
    assert "&lt;b&gt;" in out and '<span class="me">V. K. Kommineni</span>' in out


def test_linklabel():
    assert build.linklabel("https://x/y.PDF") == "PDF"
    assert build.linklabel("https://doi.org/10.1/x") == "DOI"
    assert build.linklabel("https://arxiv.org/abs/1") == "arXiv"
    assert build.linklabel("https://example.org") == "Link"


def test_url_helpers():
    assert build.url("https://x") == "https://x"
    assert build.url("/cv/") == build.BASEURL + "/cv/"
    assert build.abs_url("/cv/") == build.site["url"].rstrip("/") + build.BASEURL + "/cv/"


def test_build_refuses_to_delete_the_project():
    with pytest.raises(SystemExit):
        build.build(build.ROOT)
    with pytest.raises(SystemExit):
        build.build(build.ROOT.parent)


def test_gen_assets_reports_missing_fonts(tmp_path):
    import gen_assets
    assert gen_assets.missing_fonts(tmp_path) == list(gen_assets.REQUIRED_FONTS)
    for name in gen_assets.REQUIRED_FONTS:
        (tmp_path / name).write_bytes(b"")
    assert gen_assets.missing_fonts(tmp_path) == []


def test_gen_assets_stops_without_fonts_and_leaves_images_alone():
    import gen_assets
    if not gen_assets.missing_fonts():
        pytest.skip("fonts are installed; running the script would redraw the images")

    def digests():
        return {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                for f in sorted(gen_assets.OUT.iterdir()) if f.is_file()}

    before = digests()
    run = subprocess.run([sys.executable, str(build.ROOT / "gen_assets.py")],
                         capture_output=True, text=True)
    assert run.returncode != 0
    assert "missing font file" in run.stderr
    assert digests() == before
