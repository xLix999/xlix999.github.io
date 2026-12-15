#!/usr/bin/env python3
"""xLixDex – holt wöchentlich den TCGplayer-Katalog (über tcgcsv.com) und erzeugt:
   sealed-katalog.json   alle versiegelten Produkte (Name, Set, US-Marktpreis)
   tcgplayer-preise.json US-Marktpreise aller Karten, zugeordnet zu den Karten-IDs der Kartendatenbank (TCGdex)
Läuft als GitHub-Automatik (.github/workflows/daten-aktualisieren.yml). Nur Standardbibliothek."""
import json, re, sys, time, urllib.request, concurrent.futures as cf
from datetime import date

UA = {'User-Agent': 'xLixDex-Datenupdate (github.com/xLix999/xlix999.github.io)'}

def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except Exception as e:
            if i == tries - 1: raise
            time.sleep(2 + 3 * i)

def norm(s):
    s = s.lower().replace('&', ' and ').replace('é', 'e')
    s = re.sub(r"^(swsh|sv|sm|me|xy|bw)\d*[a-z]?\s*[:\-]\s*", '', s)
    s = re.sub(r'[^a-z0-9 ]+', ' ', s)
    s = re.sub(r'\b(base set|pokemon)\b', ' ', s)
    s = re.sub(r'^ex ', '', s.strip())
    return re.sub(r'\s+', ' ', s).strip()

OVERRIDE = {
    'SM Base Set': 'sm1', 'XY Base Set': 'xy1', 'Base Set': 'base1', 'Base Set 2': 'base4', 'Expedition': 'ecard1',
    'XY Promos': 'xyp', 'SWSH: Sword & Shield Promo Cards': 'swshp', 'SV: Scarlet & Violet Promo Cards': 'svp', 'SM Promos': 'smp',
    'Black and White Promos': 'bwp', 'HGSS Promos': 'hgssp', 'Diamond and Pearl Promos': 'dpp', 'Nintendo Promos': 'np', 'WoTC Promo': 'basep',
    'ME: Mega Evolution Promo': 'mep', 'Generations: Radiant Collection': 'g1', 'Legendary Treasures: Radiant Collection': 'rc',
    'SV: Scarlet & Violet 151': 'sv03.5', 'SVE: Scarlet & Violet Energies': 'sve', 'MEE: Mega Evolution Energies': 'mee',
    'ME: Ascended Heroes': 'me02.5', 'SV: Black Bolt': 'sv10.5b', 'SV: White Flare': 'sv10.5w', 'ME: 30th Celebration': '30th',
    'ME: 30th Celebration Classic Collection': '30th-c', 'Pokemon GO': 'swsh10.5', 'Rumble': 'ru1', 'Kalos Starter Set': 'xy0',
    'Dragon Vault': 'dv1', 'Detective Pikachu': 'det1', 'Hidden Fates: Shiny Vault': 'sma', 'Shining Fates: Shiny Vault': 'swsh4.5sv',
    'Celebrations: Classic Collection': 'cel25cc', 'SWSH: Crown Zenith': 'swsh12.5', 'SWSH: Crown Zenith: Galarian Gallery': 'swsh12.5gg',
}

def map_groups(groups, sets):
    """TCGplayer-Gruppen → TCGdex-Set-IDs"""
    by_norm = {}
    for sid, name in sets:
        by_norm.setdefault(norm(name), sid)
    out, miss = {}, []
    for gid, gname in groups:
        sid = OVERRIDE.get(gname) or by_norm.get(norm(gname))
        m = re.match(r"McDonald's (?:Promos (\d{4})|25th Anniversary Promos)$", gname)
        if not sid and m:
            sid = by_norm.get(norm("McDonald's Collection " + (m.group(1) or '2021')))
        if not sid:
            n = norm(gname)
            # „SWSH12: Silver Tempest Trainer Gallery“ → „silver tempest trainer gallery“ usw. – sonst Präfix-Vergleich
            cands = [s for k, s in by_norm.items() if k and (k == n or (len(k) > 5 and (n.startswith(k + ' ') or k.startswith(n + ' '))))]
            sid = cands[0] if len(cands) == 1 else None
        if sid: out[gid] = sid
        else: miss.append(gname)
    return out, miss

def num_key(number):
    """'006/165' → '6', 'SV049/SV094' → 'SV49', 'TG05/TG30' → 'TG5'"""
    n = str(number or '').split('/')[0].strip().upper()
    m = re.match(r'^([A-Z]*)0*(\d+)([A-Z]?)$', n)
    return (m.group(1) + m.group(2) + m.group(3)) if m else n

# Seltenheit laut TCGplayer (wie bei Cardmarket: unterscheidet z. B. Holo Rare von Rare – TCGdex tut das bei älteren Sets nicht)
RAR = {'Common': 'C', 'Uncommon': 'U', 'Rare': 'R', 'Holo Rare': 'H', 'Ultra Rare': 'UR', 'Secret Rare': 'SR', 'Promo': 'P',
       'Double Rare': 'DR', 'Illustration Rare': 'IR', 'Special Illustration Rare': 'SIR', 'Hyper Rare': 'HR', 'ACE SPEC Rare': 'ACE',
       'Radiant Rare': 'RAD', 'Amazing Rare': 'AMZ', 'Shiny Holo Rare': 'SH', 'Shiny Rare': 'SH', 'Shiny Ultra Rare': 'SUR',
       'Classic Collection': 'CC', 'Mega Hyper Rare': 'MHR', 'Mega Attack Rare': 'MAR', 'Rare BREAK': 'BRK', 'Prism Rare': 'PRS', 'Rare Ace': 'RACE'}
def rar_code(r):
    r = (r or '').strip()
    return RAR.get(r, r) or None

def prices_of(pr):
    by = {}
    for q in pr:
        v = q.get('marketPrice') or q.get('midPrice')
        if v: by[q.get('subTypeName') or 'Normal'] = round(float(v), 2)
    n = next((by[k] for k in ('Normal', 'Holofoil', 'Unlimited Holofoil', 'Unlimited', '1st Edition Holofoil', '1st Edition') if k in by), None)
    r = by.get('Reverse Holofoil')
    return n, r

def fetch_cat(cat):
    groups = get(f'https://tcgcsv.com/tcgplayer/{cat}/groups')['results']
    def one(g):
        p = get(f"https://tcgcsv.com/tcgplayer/{cat}/{g['groupId']}/products")['results']
        pr = get(f"https://tcgcsv.com/tcgplayer/{cat}/{g['groupId']}/prices")['results']
        bp = {}
        for q in pr: bp.setdefault(q['productId'], []).append(q)
        return g, p, bp
    res = []
    with cf.ThreadPoolExecutor(6) as ex:
        for r in ex.map(one, groups): res.append(r)
    return res

def main():
    today = date.today().isoformat()
    en_sets = [(s['id'], s['name']) for s in get('https://api.tcgdex.net/v2/en/sets')]
    ja_ids = {s['id'].lower(): s['id'] for s in get('https://api.tcgdex.net/v2/ja/sets')}
    sealed_groups, sealed, cards_en, cards_ja = [], [], {}, {}
    for cat, lang in ((3, 'en'), (85, 'ja')):
        data = fetch_cat(cat)
        gmap, miss = (map_groups([(g['groupId'], g['name']) for g, _, _ in data], en_sets) if lang == 'en' else ({}, []))
        if miss: print(f'[{lang}] ohne Zuordnung ({len(miss)}):', ', '.join(miss[:80]), file=sys.stderr)
        for g, prods, bp in data:
            has_sealed = False
            if lang == 'ja':
                code = g['name'].split(':')[0].strip().lower()
                sid = ja_ids.get(code)
            else:
                sid = gmap.get(g['groupId'])
            for x in prods:
                ext = {e['name']: e['value'] for e in (x.get('extendedData') or [])}
                n, r = prices_of(bp.get(x['productId'], []))
                if 'Number' not in ext and 'Rarity' not in ext:
                    sealed.append([x['productId'], x['name'], g['groupId'], n]); has_sealed = True
                elif sid and ext.get('Number'):
                    k = sid + '|' + num_key(ext['Number'])
                    tgt = cards_en if lang == 'en' else cards_ja
                    # gleiche Nummer mehrfach (z. B. Varianten): den höheren Normalpreis behalten
                    if k not in tgt or (n or 0) > (tgt[k][0] or 0): tgt[k] = [n, r, x['productId'], rar_code(ext.get('Rarity'))]
            if has_sealed: sealed_groups.append([g['groupId'], g['name'], lang, (g.get('publishedOn') or '')[:10]])
    if len(sealed) < 1000 or len(cards_en) < 5000:
        sys.exit(f'Zu wenige Daten ({len(sealed)} Sealed, {len(cards_en)} Karten) – nichts geschrieben.')
    with open('sealed-katalog.json', 'w', encoding='utf-8') as f:
        json.dump({'v': today, 'src': 'tcgcsv.com (TCGplayer)', 'groups': sealed_groups, 'p': sealed}, f, ensure_ascii=False, separators=(',', ':'))
    with open('tcgplayer-preise.json', 'w', encoding='utf-8') as f:
        json.dump({'v': today, 'src': 'tcgcsv.com (TCGplayer, USD)', 'en': cards_en, 'ja': cards_ja}, f, ensure_ascii=False, separators=(',', ':'))
    print(f'OK: {len(sealed)} Sealed-Produkte, {len(cards_en)} Karten (en), {len(cards_ja)} Karten (ja)')

if __name__ == '__main__':
    main()
