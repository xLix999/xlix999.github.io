#!/usr/bin/env python3
"""xLixDex – holt wöchentlich die Cardmarket-Preise (Trend, über TCGdex) aller Karten der westlichen Sets
   und schreibt sie nach cardmarket-preise.json: {"v": Datum, "en": {"setId": {"nummer": preis_eur}}}.
   Die App rechnet damit in der Set-Liste „bis komplett“ – so wie in der Sammlung mit Cardmarket statt US-Preisen.
   Karten, die sich in einem Set die Cardmarket-Produkt-ID teilen (z. B. normale Karte + Full Art), fehlen absichtlich:
   dort ist der Cardmarket-Preis nicht eindeutig, die App nimmt dann den US-Preis als Schätzung.
   Nur Standardbibliothek. Läuft in .github/workflows/daten-aktualisieren.yml nach daten_aktualisieren.py."""
import json, re, sys, time, urllib.request, urllib.parse, concurrent.futures as cf
from datetime import date

UA = {'User-Agent': 'xLixDex-Datenupdate (github.com/xLix999/xlix999.github.io)'}
API = 'https://api.tcgdex.net/v2/en/'


def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if i == tries - 1: return None
        except Exception:
            if i == tries - 1: return None
        time.sleep(2 + 3 * i)


def num_key(number):
    """wie numKey in der App: '006' → '6', 'TG05' → 'TG5', '65a' → '65A'"""
    n = str(number or '').split('/')[0].strip().upper()
    m = re.match(r'^([A-Z]*)0*(\d+)([A-Z]?)$', n)
    return (m.group(1) + m.group(2) + m.group(3)) if m else n


def price(cm):
    """wie priceOfCard/cmPrices in der App: normal, sonst Holo; Trend, Ausreißer → Durchschnitt"""
    if not cm: return None
    for s in ('', '-holo'):
        g = lambda k: cm.get(k + s) if isinstance(cm.get(k + s), (int, float)) and cm.get(k + s) > 0 else None
        trend, avg30, avg, avg7, low = g('trend'), g('avg30'), g('avg'), g('avg7'), g('low')
        if not (trend or avg30 or avg or low): continue
        ref = avg30 or avg or avg7
        if trend and ref and (trend < ref / 4 or trend > ref * 4): trend = ref
        return trend or avg30 or avg or low
    return None


def main():
    tcp = json.load(open('tcgplayer-preise.json', encoding='utf-8'))
    sets = sorted({k.split('|')[0] for k in tcp.get('en', {})})
    print(f'{len(sets)} Sets')
    cards = []
    with cf.ThreadPoolExecutor(8) as ex:
        for sid, d in zip(sets, ex.map(lambda s: get(API + 'sets/' + urllib.parse.quote(s)), sets)):
            for c in (d or {}).get('cards') or []:
                if c.get('id'): cards.append((sid, c['id'], c.get('localId')))
    print(f'{len(cards)} Karten')
    t0, res = time.time(), {}
    with cf.ThreadPoolExecutor(12) as ex:
        futs = {ex.submit(get, API + 'cards/' + urllib.parse.quote(cid)): (sid, cid, lid) for sid, cid, lid in cards}
        for i, f in enumerate(cf.as_completed(futs)):
            sid, cid, lid = futs[f]
            d = f.result()
            cm = d and (d.get('pricing') or {}).get('cardmarket')
            p = price(cm)
            if p is not None:
                res.setdefault(sid, []).append((num_key(lid), round(p, 2), cm.get('idProduct')))
            if i and i % 2000 == 0: print(f'{i} Karten in {int(time.time() - t0)} s')
    out, n, amb = {}, 0, 0
    for sid, lst in res.items():
        cnt = {}
        for _, _, pid in lst:
            if pid: cnt[pid] = cnt.get(pid, 0) + 1
        m = {}
        for k, p, pid in lst:
            if pid and cnt[pid] > 1: amb += 1; continue
            m[k] = p; n += 1
        if m: out[sid] = dict(sorted(m.items(), key=lambda kv: (re.sub(r'\d', '', kv[0]), int(re.sub(r'\D', '', kv[0]) or 0), kv[0])))
    if n < 5000:
        sys.exit(f'Nur {n} Preise gefunden – Datei wird nicht überschrieben')
    json.dump({'v': date.today().isoformat(), 'src': 'Cardmarket-Trend über TCGdex', 'en': out},
              open('cardmarket-preise.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'{n} Preise in {len(out)} Sets, {amb} nicht eindeutig, {int(time.time() - t0)} s')


if __name__ == '__main__':
    main()
