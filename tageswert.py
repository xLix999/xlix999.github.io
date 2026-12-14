"""xLixDex – nächtlicher Tageswert

Läuft jeden Abend als GitHub-Automatik (siehe .github/workflows/tageswert.yml).
Für jedes Konto in Firebase:
  1. Karten und Sealed-Produkte lesen
  2. Cardmarket-Preise der Karten frisch von TCGdex holen (TCGplayer-Preise aus tcgplayer-preise.json)
  3. Gesamtwert so rechnen wie die App (eigener Wert > Trendpreis × Zustandsfaktor, plus Sealed)
  4. Wert für heute in settings/history eintragen – nur wenn die App für heute noch keinen gespeichert hat

Braucht das GitHub-Secret FIREBASE_SA (Inhalt der Dienstkonto-JSON-Datei aus Firebase).
Das Protokoll ist öffentlich sichtbar – deshalb werden nur Anzahlen ausgegeben, keine Werte oder Konten.
"""
import json, os, re, sys, time
import concurrent.futures as cf
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

ASIA = {'ja', 'ko', 'zh-tw', 'zh-cn', 'th', 'id'}


def fs_val(v):
    """Firestore-REST-Wert → Python"""
    if 'nullValue' in v: return None
    if 'booleanValue' in v: return v['booleanValue']
    if 'integerValue' in v: return int(v['integerValue'])
    if 'doubleValue' in v: return float(v['doubleValue'])
    if 'stringValue' in v: return v['stringValue']
    if 'timestampValue' in v: return v['timestampValue']
    if 'mapValue' in v: return {k: fs_val(x) for k, x in v['mapValue'].get('fields', {}).items()}
    if 'arrayValue' in v: return [fs_val(x) for x in v['arrayValue'].get('values', [])]
    return None


def num_key(n):
    n = str(n or '').split('/')[0].strip().upper()
    m = re.match(r'^([A-Z]*)0*(\d+)([A-Z]?)$', n)
    return (m.group(1) + m.group(2) + m.group(3)) if m else n


def pos(v):
    return v if isinstance(v, (int, float)) and v > 0 else None


def cm_trend(card, variant):
    """wie cmPrices() in der App: Trendpreis, bei Ausreißern der Durchschnitt"""
    cm = ((card or {}).get('pricing') or {}).get('cardmarket') or {}
    s = '-holo' if variant == 'holo' else ''
    g = lambda k: pos(cm.get(k + s))
    trend, ref = g('trend'), g('avg30') or g('avg') or g('avg7')
    if trend and ref and (trend < ref / 4 or trend > ref * 4): trend = ref
    return trend or g('avg30') or g('avg') or g('low')


def main():
    sa = os.environ.get('FIREBASE_SA', '').strip()
    if not sa:
        print('Secret FIREBASE_SA fehlt – nichts zu tun.'); return
    info = json.loads(sa)
    project = info['project_id']
    creds = service_account.Credentials.from_service_account_info(info, scopes=['https://www.googleapis.com/auth/cloud-platform', 'https://www.googleapis.com/auth/datastore'])
    fs = AuthorizedSession(creds)
    base = f'https://firestore.googleapis.com/v1/projects/{project}/databases/(default)/documents'

    # alle Karten aller Konten (Collection-Group-Abfrage über users/*/cards)
    r = fs.post(base + ':runQuery', json={'structuredQuery': {'from': [{'collectionId': 'cards', 'allDescendants': True}]}}, timeout=120)
    if not r.ok:
        try: err = r.json()
        except Exception: err = r.text[:300]
        msg = err[0].get('error', err) if isinstance(err, list) and err else err.get('error', err) if isinstance(err, dict) else err
        sys.exit(f'Firestore-Abfrage abgelehnt (HTTP {r.status_code}): {json.dumps(msg, ensure_ascii=False)[:600]}')
    users = {}
    for row in r.json():
        d = row.get('document')
        if not d: continue
        parts = d['name'].split('/documents/')[1].split('/')
        if len(parts) != 4 or parts[0] != 'users': continue
        users.setdefault(parts[1], []).append({k: fs_val(v) for k, v in d.get('fields', {}).items()})
    print(f'{len(users)} Konten, {sum(len(v) for v in users.values())} Karten')

    # TCGplayer-Wochendatei (für Karten mit US-Preis) und Wechselkurs
    try: tcp = json.load(open('tcgplayer-preise.json', encoding='utf-8'))
    except Exception: tcp = {'en': {}, 'ja': {}}
    try: fx = requests.get('https://api.frankfurter.dev/v1/latest?base=USD&symbols=EUR', timeout=20).json()['rates']['EUR']
    except Exception: fx = 0.92

    # frische Cardmarket-Preise von TCGdex (eine Abfrage pro verschiedener Karte)
    need = set()
    for items in users.values():
        for x in items:
            p = x.get('prices') or {}
            if x.get('own') is None and not p.get('src') and not p.get('usd') and x.get('id'):
                lang = x.get('lang') or 'de'
                need.add(((lang if lang in ASIA else 'en'), x['id']))
    sess = requests.Session()
    def get_card(key):
        lang, cid = key
        for l in ([lang, 'en'] if lang != 'en' else ['en']):
            try:
                rr = sess.get(f'https://api.tcgdex.net/v2/{l}/cards/{cid}', timeout=30)
                if rr.ok: return key, rr.json()
            except Exception: pass
        return key, None
    cards = {}
    with cf.ThreadPoolExecutor(8) as ex:
        for key, c in ex.map(get_card, sorted(need)): cards[key] = c
    fresh_ok = sum(1 for c in cards.values() if c)
    print(f'{fresh_ok}/{len(need)} Karten mit frischem Preis von TCGdex')

    today = datetime.now(ZoneInfo('Europe/Berlin')).date().isoformat()
    written = skipped = 0
    for uid, items in users.items():
        hist_url = f'{base}/users/{uid}/settings/history'
        h = fs.get(hist_url, timeout=30)
        days = (fs_val({'mapValue': {'fields': h.json().get('fields', {})}}) or {}).get('days') or {} if h.ok else {}
        if days.get(today) is not None:
            skipped += 1; continue   # die App hat heute schon einen Wert gespeichert
        total = 0.0
        for x in items:
            qty = x.get('qty') or 1
            if x.get('own') is not None:
                total += float(x['own']) * qty; continue
            p = x.get('prices') or {}
            price = None
            lang = x.get('lang') or 'de'
            if not p.get('src') and not p.get('usd'):
                price = cm_trend(cards.get(((lang if lang in ASIA else 'en'), x.get('id'))), x.get('variant'))
            elif p.get('usd') or str(p.get('src') or '').startswith('TCGplayer'):
                t = tcp.get('ja' if lang in ASIA else 'en', {}).get(f"{x.get('setId')}|{num_key(x.get('num'))}")
                if t and (t[0] or t[1]): price = round((t[1] if x.get('variant') == 'holo' and t[1] else (t[0] or t[1])) * fx, 2)
            if price is None:
                price = pos(p.get('trend')) or pos(p.get('avg30')) or pos(p.get('avg')) or pos(p.get('low')) or 0
            total += price * (x.get('cf') or 1) * qty
        s = fs.get(f'{base}/users/{uid}/settings/sealed', timeout=30)
        if s.ok:
            for y in (fs_val({'mapValue': {'fields': s.json().get('fields', {})}}) or {}).get('items') or []:
                total += (y.get('price') or 0) * (y.get('qty') or 1)
        body = {'fields': {'days': {'mapValue': {'fields': {today: {'doubleValue': round(total, 2)}}}}}}
        w = fs.patch(hist_url, params={'updateMask.fieldPaths': f'days.`{today}`'}, json=body, timeout=30)
        if w.ok: written += 1
        else: print('Schreiben fehlgeschlagen, HTTP', w.status_code, file=sys.stderr)
    print(f'Tageswert {today}: {written} eingetragen, {skipped} hatten schon einen Wert aus der App')


if __name__ == '__main__':
    main()
