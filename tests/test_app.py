"""Automatische Tests für xLixDex (laufen bei jeder Änderung auf GitHub).

Die App wird in einem echten Browser (Chromium) geöffnet. Alle Internet-Abfragen werden
durch Testdaten ersetzt – die Tests brauchen keine Schlüssel und kein Konto.
Lokal starten:  pip install pytest playwright && playwright install chromium && pytest tests
"""
import json, re, threading, functools, http.server, socketserver, os
import pytest
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8765
VERSION = re.search(r'Version (\d+\.\d+)', open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()).group(1)

# ---------- Testdaten ----------
SETS = {"xy1": ("XY", [("1", "Venusaur EX"), ("1a", "Venusaur EX"), ("2", "M Venusaur EX"), ("3", "Pikachu"), ("4", "Blastoise EX")]),
        "xy2": ("Flashfire", [("12", "Charizard EX"), ("13", "M Charizard EX"), ("14", "Zoroark BREAK"), ("15", "Fennekin"), ("100", "Charizard EX")])}
PRICE = {"xy1-1": 3.2, "xy1-1a": 34.0, "xy1-2": 12.5, "xy1-4": 4.0, "xy2-12": 9.9, "xy2-14": 1.1, "xy2-100": 9.9}
CMF = {"v": "test", "en": {"xy2": {"14": 1.05, "15": 0.1, "100": 50}}}
TCP = {"v": "test", "src": "test",
       "ja": {"SV2a|6": [1.5, None, 777001], "SV2a|201": [300, None, 777201], "SV2a|9": [10, None, 777009]},
       "en": {"xy1|1": [4, None, 501], "xy1|2": [14, None, 502], "xy1|4": [5, None, 504], "xy2|12": [30, None, 512],
              "xy2|13": [70, None, 513], "xy2|14": [1.2, None, 514, "H"], "xy2|15": [0.2, None, 515, "R"], "xy2|100": [330, None, 600]}}


def card(sid, lid, name):
    cid = f"{sid}-{lid}"
    pricing = {"cardmarket": {"trend": PRICE[cid], "idProduct": (281494 if lid in ("12", "100") else int(re.sub(r'\D', '', lid)) + (5000 if lid.endswith('a') else 1000))}} if cid in PRICE else {"cardmarket": None}
    return {"id": cid, "localId": lid, "name": name, "image": "", "set": {"id": sid, "name": SETS[sid][0], "cardCount": {"official": 106, "total": 109}}, "pricing": pricing,
            "dexId": [9] if "Blastoise" in name else [1],
            "attacks": [{"name": "Tackle"}, {"name": "Big Hit"}] if "EX" in name else [], "abilities": [{"name": "Shield"}] if name.startswith("M ") else []}


def fake_api(route):
    u = route.request.url
    h = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}
    body = None
    if 'tcgplayer-preise.json' in u: body = TCP
    elif 'cardmarket-preise.json' in u: body = CMF
    elif u.endswith('/en/series'): body = [{"id": "xy", "name": "XY"}]
    elif u.endswith('/en/series/xy'): body = {"sets": [{"id": "xy1", "name": "XY"}, {"id": "xy2", "name": "Flashfire"}]}
    elif re.search(r'/ja/sets/SV2a$', u): body = {"id": "SV2a", "name": "ポケモンカード151", "cardCount": {"official": 165, "total": 210}, "cards": [{"id": "SV2a-006", "localId": "006", "name": "リザードン"}, {"id": "SV2a-201", "localId": "201", "name": "リザードンex", "image": "https://assets.tcgdex.net/ja/SV/SV2a/201"}]}
    elif u.endswith('/ja/sets'): body = [{"id": "SV2a", "name": "ポケモンカード151", "cardCount": {"official": 165, "total": 210}}, {"id": "S12a", "name": "VSTARユニバース", "cardCount": {"official": 172, "total": 262}}]
    elif u.endswith('/ja/series'): body = [{"id": "SV", "name": "スカーレット&バイオレット"}, {"id": "S", "name": "ソード&シールド"}]
    elif u.endswith('/ja/series/SV'): body = {"sets": [{"id": "SV2a"}]}
    elif u.endswith('/ja/series/S'): body = {"sets": [{"id": "S12a"}]}
    elif '/en/rarities/' in u:
        body = {"name": "x", "cards": [{"id": "xy2-13"}, {"id": "xy1-1a"}]} if 'Ultra%20Rare' in u else {"name": "x", "cards": [{"id": "xy2-100"}]} if 'Secret%20Rare' in u else {"name": "x", "cards": []}
    elif u.endswith('/en/sets'): body = [{"id": "xy1", "name": "XY", "cardCount": {"official": 146, "total": 146}}, {"id": "xy2", "name": "Flashfire", "cardCount": {"official": 106, "total": 109}}]
    elif re.search(r'/(en|de)/sets/(xy1|xy2)$', u):
        sid = u.rsplit('/', 1)[1]
        body = {"id": sid, "name": SETS[sid][0], "cardCount": {"official": 106, "total": 109},
                "cards": [{"id": f"{sid}-{l}", "localId": l, "name": n, "image": f"https://assets.tcgdex.net/en/xy/{sid}/{l}"} for l, n in SETS[sid][1]]}
    elif re.search(r'/(en|de)/sets/(xy1|xy2)/\w+$', u):
        sid, raw = u.rsplit('/', 2)[1], u.rsplit('/', 1)[1]
        lid = str(int(re.sub(r'\D', '', raw) or 0)) + (raw[-1] if raw[-1].isalpha() else '')
        n = dict(SETS[sid][1]).get(lid)
        if n: body = card(sid, lid, n)
    elif 'cards?name=' in u and '/en/' in u: body = [{"id": "xy1-4", "localId": "4", "name": "Blastoise EX"}]
    elif 'cards?dexId=eq:9' in u and '/ja/' in u: body = [{"id": "SV2a-009", "localId": "009", "name": "カメックスex"}, {"id": "S12a-030", "localId": "030", "name": "カメックス"}]
    elif 'zh-tw/cards?name=' in u: body = [{"id": "SV2a-009", "localId": "009", "name": "水箭龜ex"}]
    elif u.endswith('/zh-tw/sets'): body = [{"id": "SV2a", "name": "寶可夢卡牌151", "cardCount": {"official": 165, "total": 210}}]
    elif u.endswith('/zh-tw/series'): body = [{"id": "SV", "name": "朱&紫"}]
    elif u.endswith('/zh-tw/series/SV'): body = {"sets": [{"id": "SV2a"}]}
    elif 'cards?dexId=eq:9' in u: body = []
    elif '/ja/cards/SV2a-009' in u: body = {"id": "SV2a-009", "localId": "009", "name": "カメックスex", "image": "", "set": {"id": "SV2a", "name": "ポケモンカード151", "cardCount": {"official": 165, "total": 210}}}
    elif '/cards/' in u:
        cid = u.rsplit('/', 1)[1]
        if '-' in cid:
            sid, lid = cid.rsplit('-', 1)
            n = dict(SETS.get(sid, ("", []))[1]).get(lid)
            if n: body = card(sid, lid, n)
    elif 'workers.dev' in u:
        if u.endswith('/status'): body = {"ok": True, "ppt": True, "pw": False}
        elif '/ppt' in u: body = {"data": {"priceHistory": {"conditions": {"Near Mint": {"latestPrice": 100}, "Lightly Played": {"latestPrice": 70}, "Moderately Played": {"latestPrice": 40}}}}}
    if body is None:
        return route.fulfill(status=404, body='{}', headers=h)
    route.fulfill(status=200, body=json.dumps(body), headers=h)


def item(uid, cid, num, price, **extra):
    sid = cid.rsplit('-', 1)[0]
    d = {"uid": uid, "id": cid, "lang": "de", "name": cid, "en": cid, "set": SETS[sid][0], "setId": sid, "num": num, "total": "",
         "img": "", "variant": "normal", "qty": 1, "prices": {"trend": price}, "added": 1, "updated": 1}
    d.update(extra)
    return d


# ---------- Aufbau ----------
@pytest.fixture(scope="session")
def server():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    handler = functools.partial(Quiet, directory=ROOT)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://localhost:{PORT}/index.html"
    httpd.shutdown()


@pytest.fixture()
def page(server):
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={'width': 390, 'height': 844})
        pg.errors = []
        pg.on('pageerror', lambda e: pg.errors.append(str(e)))
        pg.route('**/*', lambda r: r.continue_() if r.request.url.startswith(f'http://localhost:{PORT}') and 'tcgplayer-preise' not in r.request.url and 'cardmarket-preise' not in r.request.url
                 else (fake_api(r) if any(k in r.request.url for k in ('api.tcgdex', 'tcgplayer-preise', 'cardmarket-preise', 'workers.dev')) else r.abort()))
        pg.url0 = server
        yield pg
        b.close()


def open_app(pg, col=None, extra=None):
    pg.goto(pg.url0)
    pg.evaluate("([c, e]) => { localStorage.clear(); if (c) localStorage.setItem('pkm-collection-v1', JSON.stringify(c)); for (const [k, v] of Object.entries(e || {})) localStorage.setItem(k, JSON.stringify(v)); }", [col, extra])
    pg.reload()
    pg.wait_for_timeout(500)


# ---------- Tests ----------
def test_startet_ohne_fehler(page):
    open_app(page)
    assert f'v{VERSION}' in page.inner_text('h1')
    tabs = page.inner_text('.tabs')
    for t in ('Scan', 'Sammlung', 'Sets', 'Checkliste', 'Portfolio'):
        assert t in tabs
    assert page.errors == []


def test_gesamtwert_mit_zustand_und_eigenem_wert(page):
    col = [item("a", "xy2-13", "13", 100.0, cond="EX"), item("b", "xy1-1", "1", 10.0, own=25.0), item("c", "xy1-4", "4", 4.0, qty=2)]
    open_app(page, col)
    page.click('#tabCol')
    page.wait_for_timeout(300)
    # EX ohne Weiterleitung = fester Abschlag 85 % → 85 + 25 + 8 = 118
    assert '118,00' in page.inner_text('#hdrVal')
    assert 'EX (85 %)' in page.inner_text('#list')
    assert page.errors == []


def test_umschalter_karten_sealed(page):
    open_app(page)
    page.click('#tabCol')
    page.click('#viewCol .colsw [data-cs="sealed"]')
    assert page.is_visible('#viewSealed') and not page.is_visible('#viewCol')
    page.click('#tabScan')
    page.click('#tabCol')
    assert page.is_visible('#viewSealed')
    assert page.errors == []


def test_set_ansicht_preise_und_summe(page):
    open_app(page, [item("a", "xy2-13", "13", 41.5)])
    page.click('#tabSets')
    page.wait_for_timeout(1500)
    page.uncheck('#sMine')
    page.click('.srow[data-s="xy2"]')
    page.wait_for_timeout(1500)
    assert 'Fehlen' in page.inner_text('#svSum')
    page.check('#svMissing')
    page.select_option('#svSort', 'dear')
    page.wait_for_timeout(300)
    first = page.locator('#svGrid .cand').first.inner_text()
    assert '#100' in first   # teuerste fehlende Karte zuerst
    k14 = page.locator('#svGrid .cand', has_text='#14').first.inner_text()
    assert '1,10' in k14 and 'US' not in k14   # Cardmarket-Preis wie in der Sammlung, nicht der US-Preis
    assert 'US' in first   # #100 teilt sich die Produkt-ID mit #12 → Cardmarket nicht eindeutig, US-Schätzung bleibt
    assert page.errors == []


def test_set_liste_bis_komplett_mit_cardmarket(page):
    open_app(page, [item("a", "xy2-13", "13", 41.5)])
    page.click('#tabSets')
    page.wait_for_timeout(1500)
    row = page.locator('.srow[data-s="xy2"]').inner_text()
    # fehlen 12 (nur US 30 $), 14 (1,05 €), 15 (0,10 €), 100 (Cardmarket 50 € statt US 330 $) → ≈ 78,75 €
    assert '78,75' in row and 'bis komplett' in row, row
    assert page.errors == []


def test_android_installieren(page):
    page.add_init_script("Object.defineProperty(navigator, 'userAgent', {get: () => 'Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/131 Mobile'})")
    open_app(page)
    page.wait_for_timeout(3400)
    assert page.is_visible('#iosHint') and 'Browser-Menü' in page.inner_text('#instTxt')
    # Chrome meldet, dass die App installierbar ist → eigener Knopf
    page.evaluate("() => { window.__p = 0; const e = new Event('beforeinstallprompt'); e.prompt = () => { window.__p++; }; e.userChoice = Promise.resolve({outcome: 'accepted'}); window.dispatchEvent(e); }")
    page.wait_for_timeout(200)
    assert page.is_visible('#instBtn')
    page.click('#instBtn')
    page.wait_for_timeout(300)
    assert page.evaluate('window.__p') == 1 and not page.is_visible('#iosHint')
    assert page.errors == []


def test_design_umschalten(page):
    open_app(page)
    assert page.evaluate("document.documentElement.dataset.look") == 'classic'   # Standard beim ersten Öffnen
    assert page.evaluate("getComputedStyle(document.querySelector('.tabs')).position") != 'fixed'
    page.click('#menuBtn')
    page.click('#thLook [data-l="apple"]')
    assert page.evaluate("document.documentElement.dataset.look") == 'apple'
    assert page.evaluate("getComputedStyle(document.querySelector('.tabs')).position") == 'fixed'   # Tab-Leiste unten
    page.reload(); page.wait_for_timeout(400)
    assert page.evaluate("document.documentElement.dataset.look") == 'apple'   # bleibt gespeichert
    assert page.errors == []


def test_checkliste_seltenheit(page):
    open_app(page, None, {"pkm-goal": {"series": ["xy"], "types": ["ALL"], "off": [], "name": "", "rar": ["UR"]}})
    page.click('#tabGoal')
    page.wait_for_timeout(800)
    assert page.locator('#gRar [data-r="UR"][aria-pressed="true"]').count() == 1
    assert 'Ultra Rare' in page.inner_text('#gSum')
    page.click('#gLoad')
    page.wait_for_timeout(3000)
    names = page.locator('#gGrid .cand b').all_inner_texts()
    assert len(names) == 2 and any('M Charizard EX' in n for n in names), names   # nur die beiden Ultra Rares aus xy1/xy2
    assert page.errors == []


def test_checkliste_fullart_zwilling_ausserhalb_der_liste(page):
    # Liste nur „Secret Rare“: xy2-100 teilt sich die Cardmarket-Produkt-ID mit der normalen xy2-12 (nicht in der Liste) → Cardmarket-Preis unsicher
    open_app(page, None, {"pkm-goal": {"series": ["xy"], "types": ["ALL"], "off": [], "name": "", "rar": ["SR"]}})
    page.click('#tabGoal'); page.wait_for_timeout(800)
    page.click('#gLoad'); page.wait_for_timeout(3000)
    txt = page.inner_text('#gGrid')
    assert 'Charizard EX' in txt and '9,90' not in txt, txt   # nicht der Preis der normalen Karte
    assert page.errors == []


def test_kamera_aus(page):
    # Kamera simulieren (Leinwand-Stream statt echter Kamera)
    page.add_init_script("""navigator.mediaDevices.getUserMedia = async () => { const c = document.createElement('canvas'); c.width = 640; c.height = 480;
      const g = c.getContext('2d'); setInterval(() => { g.fillStyle = '#'+Math.floor(Math.random()*16777215).toString(16).padStart(6,'0'); g.fillRect(0,0,640,480); }, 100);
      const st = c.captureStream(10); window.__track = st.getVideoTracks()[0]; return st; };""")
    open_app(page)
    page.click('#btnCam'); page.wait_for_timeout(800)
    assert page.is_visible('#btnCamOff') and not page.is_visible('#camOff')
    page.click('#btnCamOff'); page.wait_for_timeout(200)
    assert page.evaluate("window.__track.readyState") == 'ended'   # Kamera wirklich aus
    assert page.is_visible('#btnCam') and not page.is_visible('#btnCamOff') and page.is_disabled('#btnScan')
    page.click('#btnCam'); page.wait_for_timeout(800)   # lässt sich wieder einschalten
    assert page.is_visible('#btnCamOff')
    assert page.errors == []


def test_checkliste_holo_rare_laut_tcgplayer(page):
    # Kartendatenbank kennt bei XY kein „Holo Rare“ (Mock: leer) – TCGplayer schon: xy2-14 ist Holo Rare, xy2-15 nur Rare
    open_app(page, None, {"pkm-goal": {"series": ["xy"], "types": ["ALL"], "off": [], "name": "", "rar": ["H"]}})
    page.click('#tabGoal'); page.wait_for_timeout(800)
    page.click('#gLoad'); page.wait_for_timeout(3000)
    ids = page.locator('#gGrid .cand').evaluate_all("els => els.map(e => e.innerText)")
    assert len(ids) == 1 and '14' in ids[0], ids
    assert page.errors == []


def test_checkliste_mindestqualitaet(page):
    col = [item("a", "xy2-13", "13", 41.5, cond="LP"), item("b", "xy1-1", "1", 3.0)]
    open_app(page, col)
    page.click('#tabGoal')
    page.wait_for_timeout(600)
    page.click('#gLoad')
    page.wait_for_timeout(3000)
    have_alle = page.inner_text('#gHave')
    page.select_option('#gCond', 'NM')
    page.wait_for_timeout(300)
    assert page.inner_text('#gHave') != have_alle          # LP-Karte zählt bei „ab NM“ nicht mehr
    assert 'hast du nur in LP' in page.inner_text('#gGrid')
    page.select_option('#gCond', 'LP')
    page.wait_for_timeout(300)
    assert ' LP' in page.inner_text('#gGrid')               # Preise zeigen den Zustand an
    assert page.errors == []


def test_portfolio_chart_tageszacken(page):
    days = {f"2026-12-{d:02d}": 1000 + (d * 37 % 11) * 25 for d in range(1, 12)}
    open_app(page, [item("a", "xy1-1", "1", 1300.0)], {"pkm-history": days})
    page.click('#tabPf')
    page.wait_for_timeout(600)
    svg = page.inner_html('#pfChart')
    assert ' L' in svg and ' C' not in svg                 # gerade Linien statt Kurve
    assert svg.count('r="2.5"') >= 10                       # ein Punkt pro Tag
    assert page.errors == []


def test_cardmarket_knopf_oeffnet_genau_diese_karte(page):
    pw = {"results": [
        {"card_info": {"name": "Venusaur EX", "set_name": "XY - XY", "card_number": "1/146"}, "cardmarket": {"product_url": "https://www.cardmarket.com/en/Pokemon/Products/Singles/XY/Venusaur-EX-V2-XY1", "prices": [{"variant_type": "normal", "trend": 33.0}]}},
        {"card_info": {"name": "Venusaur EX", "set_name": "XY - XY", "card_number": "1/146"}, "cardmarket": {"product_url": "https://www.cardmarket.com/en/Pokemon/Products/Singles/XY/Venusaur-EX-V1-XY1", "prices": [{"variant_type": "normal", "trend": 3.1}]}},
        {"card_info": {"name": "Venusaur EX", "set_name": "XY - Flashfire", "card_number": "1/106"}, "cardmarket": {"product_url": "https://www.cardmarket.com/en/Pokemon/Products/Singles/Flashfire/Venusaur-EX-FLF1", "prices": [{"variant_type": "normal", "trend": 9.0}]}}]}
    h = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}
    page.route('https://x.t.workers.dev/**', lambda r: r.fulfill(status=200, headers=h, body=json.dumps(
        {"ok": True, "ppt": True, "pw": True} if r.request.url.endswith('/status') else pw if '/pw/search' in r.request.url else {})))
    page.context.route('https://www.cardmarket.com/**', lambda r: r.fulfill(status=200, body='<html>Cardmarket</html>', headers={"Content-Type": "text/html"}))
    open_app(page, [item("b", "xy1-4", "4", 3.0)], {"pkm-cfw": {"url": "https://x.t.workers.dev"}})
    page.click('#tabGoal')
    page.wait_for_timeout(600)
    page.click('#gLoad')
    page.wait_for_timeout(3000)
    btn = page.locator('#gGrid .cand[data-id="xy1-1"] [data-cm]')
    with page.context.expect_page() as neu:
        btn.click()
    p2 = neu.value
    p2.wait_for_url(re.compile('cardmarket'), timeout=8000)
    assert p2.url == 'https://www.cardmarket.com/de/Pokemon/Products/Singles/XY/Venusaur-EX-V1-XY1'   # genau die Karte, passende Version
    p2.close()
    assert page.inner_text('#gHave').startswith('1 von')       # Klick fügt keine Karte hinzu
    assert page.errors == []


def test_binder_seite_mehrere_karten(page, tmp_path):
    from PIL import Image
    img = tmp_path / 'binder.jpg'
    Image.new('RGB', (1200, 1600), (200, 200, 200)).save(img)
    antwort = {"cards": [
        {"name": "Glurak-EX", "name_en": "Charizard EX", "language": "de", "number": "12", "total": "106", "set_code": "", "hp": "180", "illustrator": "", "variant": "normal", "box": [0.02, 0.02, 0.32, 0.32]},
        {"name": "Zoroark-TURBO", "name_en": "Zoroark BREAK", "language": "de", "number": "14", "total": "106", "set_code": "", "hp": "", "illustrator": "", "variant": "normal", "box": [0.35, 0.02, 0.65, 0.32]}]}
    calls = []
    def claude(route):
        calls.append(1)
        route.fulfill(status=200, headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"},
                      body=json.dumps({"content": [{"type": "text", "text": json.dumps(antwort)}], "usage": {"input_tokens": 1500, "output_tokens": 300}}))
    page.route('https://api.anthropic.com/**', claude)
    open_app(page, None, {"pkm-ai": {"key": "sk-ant-test", "model": "auto"}})
    page.check('#autoAdd')
    page.set_input_files('#multiPhoto', str(img))
    page.wait_for_timeout(8000)
    q = page.inner_text('#queueBox')
    assert len(calls) == 1, q                                   # ein einziger KI-Aufruf für die ganze Seite
    col = page.evaluate("JSON.parse(localStorage.getItem('pkm-collection-v1') || '[]').map(x => x.id)")
    assert 'xy2-12' in col and 'xy2-14' in col, q
    assert page.errors == []


def test_zweitdruck_gleiche_nummer_wird_angeboten(page, tmp_path):
    from PIL import Image
    img = tmp_path / 'karte.jpg'
    Image.new('RGB', (630, 880), (180, 180, 180)).save(img)
    antwort = {"is_card": True, "name": "Venusaur-EX", "name_en": "Venusaur EX", "language": "en", "number": "1", "total": "146", "set_code": "", "hp": "", "illustrator": "", "variant": "normal"}
    page.route('https://api.anthropic.com/**', lambda r: r.fulfill(status=200, headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"},
               body=json.dumps({"content": [{"type": "text", "text": json.dumps(antwort)}], "usage": {"input_tokens": 1, "output_tokens": 1}})))
    open_app(page, None, {"pkm-ai": {"key": "sk-ant-test", "model": "haiku"}})
    page.set_input_files('#photo', str(img))
    page.wait_for_timeout(6000)
    q = page.inner_text('#queueBox')
    assert 'mögliche Karten' in q, q        # normale Karte UND Zweitdruck (1a) stehen zur Auswahl
    assert page.errors == []


def test_zweitdruck_bekommt_eigenes_bild(page):
    open_app(page, [item("a", "xy2-13", "13", 41.5)])
    page.click('#tabSets')
    page.wait_for_timeout(1500)
    page.uncheck('#sMine')
    page.click('.srow[data-s="xy1"]')
    page.wait_for_timeout(2000)
    html = page.inner_html('#svGrid')
    assert 'tcgplayer-cdn.tcgplayer.com/product/501_in_200x200.jpg' in html   # normale Karte 1: Bild von TCGplayer
    assert page.errors == []


def test_fehlliste_fuer_cardmarket(page):
    open_app(page, [item("b", "xy1-1", "1", 3.0)])
    page.click('#tabGoal')
    page.wait_for_timeout(600)
    page.click('#gLoad')
    page.wait_for_timeout(3000)
    page.click('#gCmList')
    page.wait_for_selector('#cmTxt', timeout=8000)
    txt = page.input_value('#cmTxt')
    assert '1 M Venusaur EX Shield Tackle Big Hit (XY)' in txt
    assert '1 Zoroark BREAK (Flashfire)' in txt
    assert '2 Charizard EX Tackle Big Hit (Flashfire)' in txt   # 12 und 100 (gleicher Text) in einer Zeile
    assert page.errors == []


def test_fehlliste_nur_ausgewaehlte_karten(page):
    open_app(page, [item("b", "xy1-1", "1", 3.0)])
    page.click('#tabGoal')
    page.wait_for_timeout(600)
    page.click('#gLoad')
    page.wait_for_timeout(3000)
    page.click('#gSelBtn')
    page.click('#gGrid .cand[data-id="xy2-14"]')
    page.click('#gGrid .cand[data-id="xy1-4"]')
    assert 'Auswahl für Cardmarket (2)' in page.inner_text('#gCmList')
    assert page.evaluate("JSON.parse(localStorage.getItem('pkm-collection-v1')).length") == 1   # Antippen fügt im Auswahl-Modus nichts hinzu
    page.click('#gSelBtn')
    page.click('#gCmList')
    page.wait_for_selector('#cmTxt', timeout=8000)
    txt = page.input_value('#cmTxt')
    assert txt.splitlines() == ['1 Blastoise EX Tackle Big Hit (XY)', '1 Zoroark BREAK (Flashfire)'] or sorted(txt.splitlines()) == sorted(['1 Blastoise EX Tackle Big Hit (XY)', '1 Zoroark BREAK (Flashfire)'])
    assert page.errors == []


def test_sets_in_asiatischen_sprachen(page):
    ja = item("j", "xy1-1", "1", 2.0); ja.update({"id": "SV2a-006", "lang": "ja", "setId": "SV2a", "set": "ポケモンカード151", "num": "006"})
    open_app(page, [item("a", "xy2-13", "13", 41.5), ja])
    page.click('#tabSets')
    page.wait_for_timeout(1200)
    assert 'SV2a' not in page.inner_html('#sList')            # westliche Ansicht zeigt keine japanischen Sets
    page.select_option('#sLang', 'ja')
    page.wait_for_timeout(1500)
    html = page.inner_text('#sList')
    assert 'ポケモンカード151' in html and '1/165' in html       # japanisches Set mit meiner Karte
    page.uncheck('#sMine')
    page.wait_for_timeout(300)
    assert 'VSTARユニバース' in page.inner_text('#sList')
    assert page.errors == []


def test_asiatische_fotos_und_cardmarket_link(page):
    pw = {"results": [{"card_info": {"name": "Charizard - 006/165", "set_name": "SV2a: Pokemon Card 151", "card_number": "006/165"},
                       "cardmarket": {"product_url": "https://www.cardmarket.com/en/Pokemon/Products/Singles/Pokemon-Card-151/Charizard-V1-sv2a006", "prices": []}}]}
    h = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}
    page.route('https://x.t.workers.dev/**', lambda r: r.fulfill(status=200, headers=h, body=json.dumps(
        {"ok": True, "ppt": True, "pw": True} if r.request.url.endswith('/status') else pw if '/pw/search' in r.request.url else {})))
    page.context.route('https://www.cardmarket.com/**', lambda r: r.fulfill(status=200, body='<html>CM</html>', headers={"Content-Type": "text/html"}))
    open_app(page, None, {"pkm-cfw": {"url": "https://x.t.workers.dev"}, "pkm-slang": "ja"})
    page.click('#tabSets')
    page.wait_for_timeout(1200)
    page.uncheck('#sMine')
    page.click('.srow[data-s="SV2a"]')
    page.wait_for_timeout(2000)
    html = page.inner_html('#svGrid')
    assert 'tcgplayer-cdn.tcgplayer.com/product/777001_in_200x200.jpg' in html   # Karte ohne Foto: TCGplayer-Foto
    assert 'assets.tcgdex.net/ja/SV/SV2a/201/low.webp' in html                   # vorhandenes Foto bleibt
    with page.context.expect_page() as neu:
        page.locator('#svGrid .cand[data-id="SV2a-006"] [data-cm]').click()
    p2 = neu.value
    p2.wait_for_url(re.compile('cardmarket'), timeout=8000)
    assert p2.url == 'https://www.cardmarket.com/de/Pokemon/Products/Singles/Pokemon-Card-151/Charizard-V1-sv2a006'
    assert page.errors == []


def test_checkliste_mit_asiatischen_karten(page):
    page.route('https://api.anthropic.com/**', lambda r: r.fulfill(status=200, headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"},
               body=json.dumps({"content": [{"type": "text", "text": '{"zh-tw":"水箭龜","zh-cn":"水箭龟","th":"คาเม็กซ์"}'}], "usage": {"input_tokens": 1, "output_tokens": 1}})))
    open_app(page, [item("b", "xy1-1", "1", 3.0)], {"pkm-ai": {"key": "sk-ant-test", "model": "haiku"}, "pkm-goal": {"series": ["xy", "sv"], "types": ["EX", "ex"], "off": [], "name": "Blastoise"}})
    page.click('#tabGoal')
    page.wait_for_timeout(600)
    assert page.is_checked('#gAsia')
    page.click('#gLoad')
    page.wait_for_timeout(4000)
    grid = page.inner_text('#gGrid')
    assert 'Blastoise EX' in grid
    assert 'カメックスex' in grid and 'JP' in grid          # japanische ex-Karte (SV-Ära) mit Sprach-Kennzeichen
    assert '水箭龜ex' in grid                                   # chinesische Karte über den übersetzten Namen
    assert 'カメックス\n' not in grid                        # normale Karte ohne ex fällt raus
    page.click('#gGrid .cand[data-id="SV2a-009"]')
    page.wait_for_timeout(1500)
    col = page.evaluate("JSON.parse(localStorage.getItem('pkm-collection-v1')).map(x => x.id + ':' + x.lang)")
    assert 'SV2a-009:ja' in col                                # als japanische Karte hinzugefügt
    assert page.errors == []


@pytest.mark.parametrize("alt_ai", [None, {"key": "sk-ant-test", "model": "auto"}])
def test_scan_mit_gemini_kostenlos(page, tmp_path, alt_ai):
    from PIL import Image
    img = tmp_path / 'karte.jpg'
    Image.new('RGB', (630, 880), (180, 180, 180)).save(img)
    antwort = {"is_card": True, "name": "Zoroark-TURBO", "name_en": "Zoroark BREAK", "language": "de", "number": "14", "total": "106", "set_code": "", "hp": "", "illustrator": "", "variant": "normal"}
    h = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}
    calls = {"gemini": 0, "claude": 0}
    def worker(r):
        u = r.request.url
        if u.endswith('/status'): return r.fulfill(status=200, headers=h, body=json.dumps({"ok": True, "ppt": True, "pw": False, "gemini": True}))
        if '/gemini' in u:
            calls["gemini"] += 1
            assert 'model=gemini-3.5-flash-lite' in u  # zuerst das schnelle Modell
            body = json.loads(r.request.post_data)
            assert body["contents"][0]["parts"][0]["inline_data"]["mime_type"] == "image/jpeg"
            return r.fulfill(status=200, headers=h, body=json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(antwort)}]}}]}))
        r.fulfill(status=404, headers=h, body='{}')
    def claude(r):
        calls["claude"] += 1
        r.fulfill(status=500, headers=h, body='{}')
    page.route('https://x.t.workers.dev/**', worker)
    page.route('https://api.anthropic.com/**', claude)
    ls = {"pkm-cfw": {"url": "https://x.t.workers.dev"}}
    if alt_ai: ls["pkm-ai"] = alt_ai  # alter Standard „auto“ mit Claude-Schlüssel → trotzdem erst Gemini
    open_app(page, None, ls)
    page.wait_for_timeout(1500)
    assert 'Gemini' in page.inner_text('#modeLine')
    page.check('#autoAdd')
    page.set_input_files('#photo', str(img))
    page.wait_for_timeout(5000)
    col = page.evaluate("JSON.parse(localStorage.getItem('pkm-collection-v1') || '[]').map(x => x.id)")
    assert 'xy2-14' in col, page.inner_text('#queueBox')
    assert calls == {"gemini": 1, "claude": 0}
    assert page.errors == []
