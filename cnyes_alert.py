import os, json, time, base64, webbrowser, threading, re, subprocess
try:
    import winsound
except ImportError:
    winsound = None
try:
    from plyer import notification
except ImportError:
    notification = None
from urllib.parse import urlparse, parse_qs
from http.server import HTTPServer, BaseHTTPRequestHandler
from datetime import datetime, timedelta, timezone
import requests

TW_TZ = timezone(timedelta(hours=8))
def now_tw():
    return datetime.now(TW_TZ)

WATCHLIST = {
    '3008': {'name': '大立光',   'target': 4210.0, 'type': 'below', 'cat': '📷 光學鏡頭'},
    '3406': {'name': '玉晶光',   'target': 750.0,  'type': 'below', 'cat': '📷 光學鏡頭'},
    '2330': {'name': '台積電',   'target': 2200.0, 'type': 'below', 'cat': '🔬 半導體 / IC'},
    '2454': {'name': '聯發科',   'target': 3900.0, 'type': 'below', 'cat': '🔬 半導體 / IC'},
    '3661': {'name': '世芯-KY',  'target': 4000.0, 'type': 'below', 'cat': '🔬 半導體 / IC'},
    '5274': {'name': '信驊',     'target': 4500.0, 'type': 'below', 'cat': '🔬 半導體 / IC'},
    '2344': {'name': '華邦電',   'target': 112.0,  'type': 'below', 'cat': '🔬 半導體 / IC'},
    '3017': {'name': '奇鋐',     'target': 2700.0, 'type': 'below', 'cat': '🖥️ AI 散熱 / PCB'},
    '3653': {'name': '健策',     'target': 4600.0, 'type': 'below', 'cat': '🖥️ AI 散熱 / PCB'},
    '3324': {'name': '雙鴻',     'target': 880.0,  'type': 'below', 'cat': '🖥️ AI 散熱 / PCB'},
    '2383': {'name': '台光電',   'target': 4300.0, 'type': 'below', 'cat': '🖥️ AI 散熱 / PCB'},
    '2368': {'name': '金像電',   'target': 800.0,  'type': 'below', 'cat': '🖥️ AI 散熱 / PCB'},
    '3037': {'name': '欣興',     'target': 770.0,  'type': 'below', 'cat': '🖥️ AI 散熱 / PCB'},
    '2312': {'name': '金寶',     'target': 27.0,   'type': 'below', 'cat': '🏭 電子代工 / AI 伺服器'},
    '2483': {'name': '百容',     'target': 25.5,   'type': 'below', 'cat': '💡 光電 / 零組件'},
    '2491': {'name': '吉祥全',   'target': 27.0,   'type': 'below', 'cat': '💡 光電 / 零組件'},
    '6226': {'name': '光鼎',     'target': 24.0,   'type': 'below', 'cat': '💡 光電 / 零組件'},
    '7765': {'name': '中華資安', 'target': 380.0,  'type': 'below', 'cat': '🛡️ 資安 / 資訊服務'},
    '6811': {'name': '宏碁資訊', 'target': 265.0,  'type': 'below', 'cat': '🛡️ 資安 / 資訊服務'},
    '7767': {'name': '仁大資訊', 'target': 70.0,   'type': 'below', 'cat': '🛡️ 資安 / 資訊服務'},
    '2603': {'name': '長榮',     'target': 260.0,  'type': 'below', 'cat': '🚢 航運'},
    '2890': {'name': '永豐金',   'target': 38.0,   'type': 'below', 'cat': '🏦 銀行'},
    '5876': {'name': '上海商銀', 'target': 49.0,   'type': 'below', 'cat': '🏦 銀行'},
}
WL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "watchlist.json")
def load_wl():
    if os.path.exists(WL_FILE):
        try:
            with open(WL_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if isinstance(d, dict) and d:
                    WATCHLIST.clear(); WATCHLIST.update(d)
        except Exception: pass

def save_wl():
    try:
        with open(WL_FILE, "w", encoding="utf-8") as f:
            json.dump(WATCHLIST, f, ensure_ascii=False, indent=2)
    except Exception: pass

load_wl()
OTC_LIST = {'3324', '5274', '6811', '7767'} | {k for k, v in WATCHLIST.items() if v.get('otc')}
START_TS = time.time()
PORT = int(os.environ.get("PORT", 8885))
latest_status, last_update_str, last_notified = {}, "讀取中...", {}
idx_str, idx_col = "讀取中...", "#f1f5f9"
mkt_mood = ""
muted_stocks, stats_map, ready_state, price_history = set(), {}, {}, {}


def play_alert(name, sid, cond_txt, t, p):
    if winsound:
        try:
            for _ in range(2):
                winsound.Beep(1047, 130); winsound.Beep(1319, 130); winsound.Beep(1568, 320); time.sleep(0.15)
        except Exception: pass
    if notification:
        try:
            notification.notify(title=f"台股到價提醒：{name}", message=f"{name}({sid}) 已{cond_txt} {t}！最新價：{p}", app_name="台股監控", timeout=10)
        except Exception: pass

def calc_est_vol(v):
    now = now_tw()
    if now.weekday() >= 5: return v
    m = (now.hour * 60 + now.minute) - 540
    return v if (m <= 0 or m >= 270) else int(v / max(m / 270.0, 0.04))

def calc_stats():
    twse_u = base64.b64decode("aHR0cHM6Ly93d3cudHdzZS5jb20udHcvZXhjaGFuZ2VSZXBvcnQvU1RPQ0tfREFZ").decode()
    now = now_tw()
    ym_list = [now.strftime("%Y%m01"), (now.replace(day=1) - timedelta(days=1)).strftime("%Y%m01")]
    for sid in list(WATCHLIST.keys()):
        try:
            pts = []
            for ym in reversed(ym_list):
                r = requests.get(f"{twse_u}?response=json&date={ym}&stockNo={sid}", headers={"User-Agent": "Mozilla/5.0"}, timeout=10).json()
                for row in r.get("data", []):
                    try: pts.append((float(row[6].replace(",", "")), float(row[4].replace(",", "")), float(row[5].replace(",", ""))))
                    except Exception: pass
                time.sleep(0.4)
            pts = pts[-11:]; n = len(pts)
            if n >= 2:
                mv = [abs(pts[i][0] - pts[i-1][0]) / pts[i-1][0] * 100 for i in range(1, n)]
                rg = [(pts[i][1] - pts[i][2]) / pts[i-1][0] * 100 for i in range(1, n)]
                avg_m, avg_r = sum(mv) / len(mv), sum(rg) / len(rg)
                ret10 = (pts[-1][0] - pts[0][0]) / pts[0][0] * 100
                tip = "⚡ 高波動 (設 4%~6%)" if avg_m >= 3.0 else ("🔥 中波動 (設 2.5%~4%)" if avg_m >= 1.8 else "🐢 穩健型 (設 1%~2%)")
                stats_map[sid] = (f"{avg_m:.2f}%", f"{avg_r:.2f}%", f"{ret10:+.2f}%", tip, avg_m >= 4.0)
            else: stats_map[sid] = ("--", "--", "--", "無資料", False)
        except Exception: stats_map[sid] = ("--", "--", "--", "讀取逾時", False)
def save_watchlist_to_file(sid, new_val=None, new_type=None):
    try:
        with open(__file__, "r", encoding="utf-8") as f: txt = f.read()
        if new_val is not None:
            txt = re.sub(rf"('{sid}':\s*\{{'name':\s*'[^']+',\s*'target':\s*)[\d.]+(,)", rf"\g<1>{new_val}\g<2>", txt)
        if new_type is not None:
            txt = re.sub(rf"('{sid}':\s*\{{[^}}]*'type':\s*)'(?:above|below)'", rf"\g<1>'{new_type}'", txt)
        with open(__file__, "w", encoding="utf-8") as f: f.write(txt)
    except Exception: pass

def fetch_loop():
    global latest_status, last_update_str, idx_str, idx_col, mkt_mood
    base_url = base64.b64decode("aHR0cHM6Ly93cy5hcGkuY255ZXMuY29tL3dzL2FwaS92MS9xdW90ZS9xdW90ZXMv").decode()
    while True:
        try:
            symbols = ",".join([f"{'OTC' if s in OTC_LIST else 'TWS'}:{s}:STOCK" for s in WATCHLIST] + ['TWS:TSE01:INDEX'])
            resp = requests.get(base_url + symbols, headers={"User-Agent": "Mozilla/5.0"}, timeout=10).json()
            if resp.get("statusCode") == 200:
                pmap = {}
                for i in resp.get("data", []):
                    cp = i.get("0", "").split(":")
                    if len(cp) >= 2 and i.get("6") is not None:
                        code = cp[1]; pv = float(i["6"]); prev = float(i.get("21") or pv)
                        hi = float(i.get("12") or pv); lo = float(i.get("13") or pv)
                        vol = int(float(i.get("800001") or i.get("17") or 0))
                        if code == "TSE01":
                            df = pv - prev; pct = (df / prev * 100) if prev else 0
                            idx_str = f"{pv:,.2f} ({df:+.2f} / {pct:+.2f}%)"
                            idx_col = "#ff6b6b" if df > 0 else ("#34d399" if df < 0 else "#f1f5f9")
                        else: pmap[code] = (pv, prev, hi, lo, vol)
                now_ts = time.time(); new_st = {}
                for sid, info in WATCHLIST.items():
                    p, prev, hi_p, lo_p, vol_lots = pmap.get(sid, (None, None, None, None, 0))
                    s_badge = ""
                    if p is not None:
                        h = price_history.setdefault(sid, []); h.append((now_ts, p))
                        h[:] = [(ts, pr) for ts, pr in h if now_ts - ts <= 120]
                        if len(h) >= 2 and h[0][1]:
                            sc = (p - h[0][1]) / h[0][1] * 100
                            if sc >= 1.2: s_badge = f"<span class='pulse-badge' style='background:#991b1b;color:#fecaca;border:1px solid #f87171;'>⚡急拉 {sc:+.1f}%</span>"
                            elif sc <= -1.2: s_badge = f"<span class='pulse-badge' style='background:#065f46;color:#a7f3d0;border:1px solid #34d399;'>📉急殺 {sc:+.1f}%</span>"
                    if hi_p is not None and lo_p is not None and p is not None:
                        avg_p = (hi_p + lo_p + p) / 3
                        st_tag = "<span style='color:#ff6b6b;font-weight:bold;'>站上▲</span>" if p >= avg_p else "<span style='color:#34d399;font-weight:bold;'>跌破▼</span>"
                        v_txt = f" ｜ 量 {vol_lots:,} (估 {calc_est_vol(vol_lots):,})" if vol_lots > 0 else ""
                        hl_str = f"高 {hi_p:.1f} / 低 {lo_p:.1f} ｜ 均 {avg_p:.1f} ({st_tag}){v_txt}"
                    else: hl_str = ""
                    t, name, c, cat = info['target'], info['name'], info['type'], info.get('cat', '其他')
                    if p is not None and prev:
                        df = p - prev; cpct = df / prev * 100; arw = "▲" if df > 0 else ("▼" if df < 0 else ""); p_txt = f"{p:.2f}" if p < 100 else f"{p:.1f}"; df_txt = f"{abs(df):.2f}" if p < 100 else f"{abs(df):.1f}"
                        p_str = f"{p_txt} {arw}{df_txt} ({cpct:+.2f}%) {s_badge}"
                        pcol = '#ff6b6b' if p > prev else ('#34d399' if p < prev else '#f1f5f9')
                    else: p_str = f"{p:.1f}" if p is not None else "讀取中"; pcol = '#f1f5f9'
                    is_muted = sid in muted_stocks; dist_str = "--"; is_near = False
                    if p is not None and t:
                        dp = (t - p) / p * 100; dist_str = f"{dp:+.2f}%"; is_near = abs(dp) <= 2.0
                        if sid not in ready_state: ready_state[sid] = (p < t) if c == 'above' else (p > t)
                        crossed = ready_state[sid] and ((c == 'above' and p >= t) or (c == 'below' and p <= t))
                        if (c == 'above' and p < t) or (c == 'below' and p > t): ready_state[sid] = True
                    else: crossed = False
                    trig = crossed and (not is_muted)
                    if trig and (time.time() - START_TS > 15) and (time.time() - last_notified.get(sid, 0) > 300):
                        last_notified[sid] = time.time()
                        threading.Thread(target=play_alert, args=(name, sid, "突破" if c == 'above' else "跌破", t, p), daemon=True).start()
                    new_st[sid] = {'name': name, 'price': p_str, 'pcol': pcol, 'target': f"{t:.1f}", 'cond': '突破 >=' if c == 'above' else '跌破 <=', 'trig': trig, 'muted': is_muted, 'cat': cat, 'dist': dist_str, 'near': is_near, 'hl': hl_str}
                up_c = sum(1 for k, v in pmap.items() if k in WATCHLIST and v[0] > v[1])
                dn_c = sum(1 for k, v in pmap.items() if k in WATCHLIST and v[0] < v[1])
                fl_c = sum(1 for k, v in pmap.items() if k in WATCHLIST and v[0] == v[1])
                mkt_mood = f" ｜ <span style='color:#ff6b6b;font-weight:bold;'>🔴紅 {up_c}</span> / <span style='color:#34d399;font-weight:bold;'>🟢綠 {dn_c}</span> / ⚪平 {fl_c}"
                latest_status = new_st; last_update_str = now_tw().strftime('%H:%M:%S')
        except Exception as e: last_update_str = f"連線重試 ({e})"
        time.sleep(5)
class WebHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args): pass
    def redir(self, u="/"):
        self.send_response(302); self.send_header("Location", u); self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path); qs = parse_qs(parsed.query)
        if "muteall" in qs:
            if len(muted_stocks) == len(WATCHLIST): muted_stocks.clear()
            else: muted_stocks.update(WATCHLIST.keys())
            for k in latest_status: latest_status[k]["muted"] = (k in muted_stocks); latest_status[k]["trig"] = False
            return self.redir()
        if "beep" in qs:
            if winsound: threading.Thread(target=lambda: [winsound.Beep(1047, 130), winsound.Beep(1319, 130), winsound.Beep(1568, 320)], daemon=True).start()
            return self.redir()
        if "dir" in qs:
            sid = qs.get("dir", [""])[0]
            if sid in WATCHLIST:
                nt = 'below' if WATCHLIST[sid]['type'] == 'above' else 'above'
                WATCHLIST[sid]['type'] = nt; ready_state.pop(sid, None); last_notified.pop(sid, None)
                save_wl(); save_watchlist_to_file(sid, new_type=nt)
                if sid in latest_status: latest_status[sid]['cond'] = "突破 >=" if nt == 'above' else "跌破 <="; latest_status[sid]['trig'] = False
            return self.redir()
        if parsed.path == "/toggle" or "toggle" in qs:
            sid = qs.get("sid", qs.get("toggle", [""]))[0]
            if sid in muted_stocks: muted_stocks.remove(sid)
            elif sid in WATCHLIST: muted_stocks.add(sid)
            if sid in latest_status:
                latest_status[sid]['muted'] = (sid in muted_stocks)
                if sid in muted_stocks: latest_status[sid]['trig'] = False
            return self.redir()
        if parsed.path == "/update" or "price" in qs:
            sid = qs.get("sid", [""])[0]
            try:
                val = float(qs.get("price", [""])[0])
                if sid in WATCHLIST:
                    WATCHLIST[sid]['target'] = val; ready_state.pop(sid, None); last_notified.pop(sid, None)
                    save_wl(); save_watchlist_to_file(sid, new_val=val)
                    if sid in latest_status: latest_status[sid]['target'] = f"{val:.1f}"; latest_status[sid]['trig'] = False
            except ValueError: pass
            return self.redir()
        if parsed.path == '/preview':
            sid = qs.get('sid', [''])[0].strip().upper()
            info_html = f"<div style='color:#f87171;margin:16px 0;'>⚠️ 奇摩股市查無代號 <b>{sid}</b>，請返回確認。</div>"
            form_part = ""
            if sid:
                p = prev = hi = lo = None; vol = '--'; nm = ''; cat_auto = '自選股'; is_otc = False
                for sfx in (".TW", ".TWO"):
                    try:
                        y_api = base64.b64decode("aHR0cHM6Ly9xdWVyeTEuZmluYW5jZS55YWhvby5jb20vdjgvZmluYW5jZS9jaGFydC8=").decode() + f"{sid}{sfx}?interval=1d&range=1d"
                        ym = requests.get(y_api, headers={'User-Agent': 'Mozilla/5.0'}, timeout=4).json()["chart"]["result"][0]["meta"]
                        if ym.get("regularMarketPrice") is not None:
                            p = float(ym["regularMarketPrice"]); prev = float(ym.get("chartPreviousClose") or p)
                            hi = float(ym.get("regularMarketDayHigh") or p); lo = float(ym.get("regularMarketDayLow") or p)
                            vol = int(ym.get("regularMarketVolume") or 0) // 1000; is_otc = (sfx == ".TWO"); break
                    except Exception: pass
                try:
                    yl = base64.b64decode("aHR0cHM6Ly90dy5zdG9jay55YWhvby5jb20vcXVvdGUv").decode() + sid
                    yr = requests.get(yl, headers={'User-Agent': 'Mozilla/5.0'}, timeout=4).text
                    m1 = re.search(r"<title>([^(（<]+)", yr); m2 = re.search(r'"sectorName"\s*:\s*"([^"]+)"', yr)
                    if m1 and m1.group(1).strip(): nm = m1.group(1).strip()
                    if m2 and m2.group(1).strip(): cat_auto = m2.group(1).strip()
                except Exception: pass
                if p is not None:
                    nm = nm or sid; df = p - prev; pct = (df / prev * 100) if prev else 0
                    col = '#ff6b6b' if df > 0 else ('#34d399' if df < 0 else '#f1f5f9'); arw = '▲ ' if df > 0 else ('▼ ' if df < 0 else '')
                    yl = base64.b64decode("aHR0cHM6Ly90dy5zdG9jay55YWhvby5jb20vcXVvdGUv").decode() + sid
                    info_html = f"<div style='background:#0f172a;padding:8px 12px;border-radius:6px;margin:8px 0;border-left:3px solid #a855f7;font-size:12px;'><div style='font-size:14px;font-weight:bold;margin-bottom:3px;'>{nm} ({sid}) <span style='font-size:11px;background:#1e293b;color:#38bdf8;padding:1px 6px;border-radius:8px;'>{'上櫃' if is_otc else '上市'}｜{cat_auto}</span> <a href='{yl}' target='_blank' style='font-size:11px;color:#c084fc;margin-left:6px;text-decoration:none;'>[奇摩 ↗]</a></div><div>最新價：<strong style='color:{col};font-size:15px;'>{p:g}</strong> <span style='color:{col};'>({arw}{df:+.2f} / {pct:+.2f}%)</span> ｜ 高 <b>{hi:g}</b> / 低 <b>{lo:g}</b> ｜ 量 <b>{vol}</b> 張</div></div>"
                    form_part = f"<form action='/add' method='get' style='display:flex;flex-direction:column;gap:6px;font-size:12px;'><input type='hidden' name='sid' value='{sid}'><input type='hidden' name='otc' value='{'1' if is_otc else '0'}'><div style='display:flex;gap:8px;'><div style='flex:1;'><label style='color:#94a3b8;'>名稱：</label><input name='name' value='{nm}' required style='width:100%;box-sizing:border-box;background:#0f172a;color:#f1f5f9;border:1px solid #475569;padding:4px 6px;border-radius:4px;'></div><div style='flex:1;'><label style='color:#94a3b8;'>分類：</label><input name='cat' value='{cat_auto}' style='width:100%;box-sizing:border-box;background:#0f172a;color:#f1f5f9;border:1px solid #475569;padding:4px 6px;border-radius:4px;'></div></div><div style='display:flex;gap:8px;'><div style='flex:1;'><label style='color:#94a3b8;'>條件：</label><select name='type' style='width:100%;background:#0f172a;color:#f1f5f9;border:1px solid #475569;padding:4px 6px;border-radius:4px;'><option value='above'>突破 &gt;=</option><option value='below' selected>跌破 &lt;=</option></select></div><div style='flex:1;'><label style='color:#94a3b8;'>目標價：</label><input name='target' type='number' step='0.01' placeholder='輸入目標價' required autofocus style='width:100%;box-sizing:border-box;background:#0f172a;color:#f1f5f9;border:1px solid #a855f7;padding:4px 6px;border-radius:4px;'></div></div><div style='display:flex;gap:8px;margin-top:4px;'><button type='submit' style='flex:2;background:#7e22ce;color:#fff;border:none;padding:6px;border-radius:5px;font-weight:bold;cursor:pointer;'>✅ 確認儲存</button><a href='/' style='flex:1;text-align:center;background:#334155;color:#cbd5e1;text-decoration:none;padding:6px;border-radius:5px;font-weight:bold;'>❌ 取消</a></div></form>"
            if not form_part: form_part = "<a href='/' style='display:inline-block;background:#334155;color:#fff;text-decoration:none;padding:5px 12px;border-radius:5px;font-size:12px;'>← 返回首頁</a>"
            p_html = f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>查詢 - {sid}</title></head><body style='background:#0f172a;color:#f1f5f9;font-family:sans-serif;display:flex;justify-content:center;align-items:center;min-height:100vh;margin:0;'><div style='background:#1e293b;padding:12px 16px;border-radius:8px;border:1px solid #334155;width:90%;max-width:340px;'><div style='font-size:14px;font-weight:bold;color:#c084fc;'>🟣 奇摩股市即時查詢確認</div>{info_html}{form_part}</div></body></html>"
            self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.end_headers(); self.wfile.write(p_html.encode('utf-8')); return
        if parsed.path == '/add':
            sid = qs.get('sid', [''])[0].strip(); name = qs.get('name', [''])[0].strip(); t_s = qs.get('target', [''])[0].strip()
            tp = qs.get('type', ['above'])[0].strip(); cat = qs.get('cat', ['自選股'])[0].strip() or '自選股'
            is_otc = qs.get('otc', ['0'])[0] == '1'
            if sid and name and t_s:
                try:
                    WATCHLIST[sid] = {'name': name, 'target': float(t_s), 'type': tp if tp in ('above', 'below') else 'above', 'cat': cat, 'otc': is_otc}
                    if is_otc: OTC_LIST.add(sid)
                    save_wl()
                except Exception: pass
            return self.redir()
        if parsed.path == '/reorder':
            sid = qs.get('sid', [''])[0].strip()
            target_sid = qs.get('to', [''])[0].strip()
            pos = qs.get('pos', ['before'])[0].strip()
            keys = list(WATCHLIST.keys())
            if sid in keys and target_sid in keys and sid != target_sid:
                WATCHLIST[sid]['cat'] = WATCHLIST[target_sid].get('cat', '自選股')
                keys.remove(sid)
                t_idx = keys.index(target_sid)
                if pos == 'after':
                    keys.insert(t_idx + 1, sid)
                else:
                    keys.insert(t_idx, sid)
                reordered = {k: WATCHLIST[k] for k in keys}
                WATCHLIST.clear(); WATCHLIST.update(reordered); save_wl()
            self.send_response(200); self.end_headers(); return
        if parsed.path == '/move':
            sid = qs.get('sid', [''])[0].strip(); act = qs.get('act', [''])[0].strip(); keys = list(WATCHLIST.keys())
            if sid in keys:
                idx = keys.index(sid)
                if act == 'up' and idx > 0:
                    keys[idx], keys[idx - 1] = keys[idx - 1], keys[idx]; WATCHLIST[sid]['cat'] = WATCHLIST[keys[idx]]['cat']
                elif act == 'down' and idx < len(keys) - 1:
                    keys[idx], keys[idx + 1] = keys[idx + 1], keys[idx]; WATCHLIST[sid]['cat'] = WATCHLIST[keys[idx]]['cat']
                elif act == 'top':
                    if WATCHLIST[sid].get('cat') != '📌 置頂重點觀察':
                        WATCHLIST[sid]['orig_cat'] = WATCHLIST[sid].get('cat', '自選股')
                    WATCHLIST[sid]['cat'] = '📌 置頂重點觀察'
                    keys.insert(0, keys.pop(idx))
                elif act == 'untop':
                    orig = WATCHLIST[sid].pop('orig_cat', '自選股')
                    WATCHLIST[sid]['cat'] = orig
                    keys.pop(idx)
                    last_i = max([i for i, k in enumerate(keys) if WATCHLIST[k].get('cat') == orig], default=-1)
                    if last_i != -1: keys.insert(last_i + 1, sid)
                    else: keys.append(sid)
                reordered = {k: WATCHLIST[k] for k in keys}; WATCHLIST.clear(); WATCHLIST.update(reordered); save_wl()
            return self.redir()
        if parsed.path == '/del':
            sid = qs.get('sid', [''])[0].strip()
            if sid in WATCHLIST: del WATCHLIST[sid]; latest_status.pop(sid, None); save_wl()
            return self.redir()

        tab = qs.get("tab", ["live"])[0]; only_near = qs.get("near", ["0"])[0] == "1"
        trig_cnt = sum(1 for v in latest_status.values() if v.get("trig"))
        self.send_response(200); self.send_header("Content-type", "text/html; charset=utf-8"); self.end_headers()
        rows, last_cat = [], None
        yh_base = base64.b64decode("aHR0cHM6Ly90dy5zdG9jay55YWhvby5jb20vcXVvdGUv").decode()
        L = chr(60)
        if tab == "live":
            for sid, info in WATCHLIST.items():
                st = latest_status.get(sid, {'name': info['name'], 'price': '讀取中', 'pcol': '#f1f5f9', 'target': f"{info['target']:.1f}", 'cond': '突破 >=' if info['type'] == 'above' else '跌破 <=', 'trig': False, 'muted': sid in muted_stocks, 'cat': info['cat'], 'dist': '--', 'near': False, 'hl': ''})
                if only_near and (not st.get('near')) and (not st.get('trig')): continue
                if st['cat'] != last_cat: rows.append(f'{L}tr class="cat-row">{L}td colspan="7">{st["cat"]}{L}/td>{L}/tr>'); last_cat = st['cat']
                bg = "background:#451a1a;" if st['trig'] else ""
                badge = f'{L}span style="background:#ef444433;color:#fca5a5;border:1px solid #ef444488;padding:3px 9px;border-radius:99px;font-size:12px;font-weight:bold;">🔔 已觸發！{L}/span>' if st['trig'] else ("🔕 已靜音" if st['muted'] else "✅ 監控中")
                btxt = "開啟通知" if st['muted'] else "關閉通知"
                yh_url = f"{yh_base}{sid}{'.TWO' if sid in OTC_LIST else '.TW'}"
                dir_col = "#38bdf8" if "突破" in st["cond"] else "#f472b6"; dist_col = '#fbbf24' if st.get('near') else '#94a3b8'
                rows.append(f'{L}tr draggable="true" data-sid="{sid}" style="{bg}cursor:grab;">{L}td style="color:#f59e0b;font-weight:bold;" title="按住左鍵可上下拖曳移動">{L}span style="color:#64748b;margin-right:5px;font-size:13px;">⋮⋮{L}/span>{sid}{L}/td>{L}td>{L}a href="{yh_url}" target="_blank" class="stk-link">{st["name"]}{L}/a>{L}/td>{L}td style="color:{st["pcol"]};font-weight:bold;">{st["price"]}{L}div style="font-size:11px;color:#94a3b8;font-weight:normal;margin-top:2px;">{st.get("hl","")}{L}/div>{L}/td>{L}td style="color:{dist_col};font-weight:bold;">{st.get("dist","--")}{L}/td>{L}td>{L}form action="/update" method="get" class="cond-form">{L}a href="/?dir={sid}" class="dir-btn" style="color:{dir_col};">{st["cond"]}{L}/a>{L}input type="hidden" name="sid" value="{sid}">{L}input type="number" step="0.1" name="price" value="{st["target"]}">{L}button type="submit">改{L}/button>{L}/form>{L}/td>{L}td>{badge}{L}/td>{L}td>{L}a href="/move?sid={sid}&act={"untop" if st["cat"]=="📌 置頂重點觀察" else "top"}" style="background:{"#92400e" if st["cat"]=="📌 置頂重點觀察" else "#1e3a8a"};color:{"#fef3c7" if st["cat"]=="📌 置頂重點觀察" else "#93c5fd"};text-decoration:none;padding:5px 7px;border-radius:5px;font-size:12px;font-weight:bold;margin-right:3px;">{"取消置頂" if st["cat"]=="📌 置頂重點觀察" else "置頂"}{L}/a>{L}a href="/?toggle={sid}" class="ctrl-btn">{btxt}{L}/a> {L}a href="/del?sid={sid}" onclick="return confirm(\'確定要刪除 {sid} 嗎？\')" style="background:#701a75;color:#f5d0fe;text-decoration:none;margin-left:8px;font-size:12px;font-weight:bold;border:1px solid #86198f;padding:6px 12px;border-radius:6px;">🗑️ 刪除{L}/a>{L}/td>{L}/tr>')
            thead = f"{L}th>代號{L}/th>{L}th>名稱{L}/th>{L}th>最新價 (漲跌幅){L}/th>{L}th>距目標價{L}/th>{L}th>提醒條件 (點條件可切換){L}/th>{L}th>狀態{L}/th>{L}th>單獨控制{L}/th>"
        else:
            for sid, info in WATCHLIST.items():
                if info['cat'] != last_cat: rows.append(f'{L}tr class="cat-row">{L}td colspan="7">{info["cat"]}{L}/td>{L}/tr>'); last_cat = info['cat']
                am, ar, r10, tip, hi = stats_map.get(sid, ("計算中...", "--", "--", "請稍候", False))
                yh_url = f"{yh_base}{sid}{'.TWO' if sid in OTC_LIST else '.TW'}"
                am_col = "#f59e0b" if hi else "#e2e8f0"; r10_col = "#ff6b6b" if r10.startswith("+") else ("#34d399" if r10.startswith("-") else "#e2e8f0")
                rows.append(f'{L}tr>{L}td style="color:#f59e0b;font-weight:bold;">{sid}{L}/td>{L}td>{L}a href="{yh_url}" target="_blank" class="stk-link">{info["name"]}{L}/a>{L}/td>{L}td style="color:{am_col};font-weight:bold;">{am}{L}/td>{L}td>{ar}{L}/td>{L}td style="color:{r10_col};font-weight:bold;">{r10}{L}/td>{L}td style="color:{am_col};">{tip}{L}/td>{L}/tr>')
            thead = f"{L}th>代號{L}/th>{L}th>名稱{L}/th>{L}th>平均日波動%{L}/th>{L}th>近10日日均振幅%{L}/th>{L}th>近10日累計%{L}/th>{L}th>建議抓價空間{L}/th>"
        ref = f'{L}script>window.lockRef=false;document.addEventListener("focusin",function(e){{if(e.target.tagName==="INPUT")window.lockRef=true;}});setInterval(function(){{if(!window.lockRef)if(!window.isDragging)location.reload();}},3000);{L}/script>' if tab == "live" else ""
        c1, c2 = ("active" if tab == "live" else ""), ("active" if tab == "stats" else "")
        n_st = "background:#b45309 !important;color:#fef3c7 !important;border-color:#f59e0b !important;" if only_near else ""
        css = '*{box-sizing:border-box;}.drag-over-top td{border-top:2px solid #38bdf8 !important;}.drag-over-bot td{border-bottom:2px solid #38bdf8 !important;}tbody tr[draggable="true"]:active{cursor:grabbing;opacity:0.65;}body{font-family:"Microsoft JhengHei",sans-serif;background:#181a1f;color:#f8fafc;margin:0;padding:18px;zoom:0.54;}.box{max-width:1120px;margin:0 auto;}.top{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:14px;background:#22252c;padding:12px 18px;border-radius:10px;border:1px solid #363b47;}.title-area h2{margin:0 0 4px 0;font-size:18px;color:#fff;display:flex;align-items:center;gap:8px;}.sub{color:#cbd5e1;font-size:12px;}.tabs{display:flex;gap:8px;align-items:center;flex-wrap:wrap;}.tabs a{padding:7px 13px;border-radius:6px;text-decoration:none;color:#cbd5e1;background:#1e293b;border:1px solid #334155;font-size:13px;font-weight:bold;}.tabs a.active{background:linear-gradient(135deg,#0284c7,#2563eb);color:#fff;border-color:#38bdf8;}.beep-btn{background:#1e293b !important;color:#fbbf24 !important;border-color:#f59e0b66 !important;}table{width:100%;border-collapse:separate;border-spacing:0;background:#22252c;border-radius:10px;overflow:hidden;border:1px solid #363b47;}th{background:#2c303a;color:#cbd5e1;font-size:13px;font-weight:bold;padding:11px 12px;text-align:center;border-bottom:1px solid #323744;white-space:nowrap;}td{padding:8px 12px;text-align:center;border-bottom:1px solid #323744;font-size:14px;white-space:nowrap;font-variant-numeric:tabular-nums;}tbody tr:not(.cat-row):hover{background:#2a2e38;}.cat-row td{background:#2c303a;text-align:left;color:#38bdf8;font-weight:bold;padding:7px 14px;font-size:13px;border-left:4px solid #0284c7;}.stk-link{color:#fff;text-decoration:none;font-weight:bold;font-size:15px;}.stk-link:hover{color:#38bdf8;text-decoration:underline;}.cond-form{display:inline-flex;align-items:center;gap:6px;margin:0;}.dir-btn{text-decoration:none;font-weight:bold;padding:4px 9px;background:#181a1f;border:1px solid #334155;border-radius:5px;font-size:13px;}.cond-form input{width:76px;padding:4px 6px;background:#0f172a;color:#fff;border:1px solid #475569;border-radius:5px;text-align:center;font-weight:bold;font-size:14px;}.cond-form button{background:#0284c7;color:#fff;border:none;padding:5px 10px;border-radius:5px;font-weight:bold;cursor:pointer;font-size:13px;}.ctrl-btn{background:#334155;color:#e2e8f0;text-decoration:none;padding:5px 10px;border-radius:5px;font-size:12px;font-weight:bold;}.add-form{display:inline-flex;align-items:center;gap:6px;margin:0;}.add-form input{width:95px;padding:6px 9px;background:#0f172a;color:#fff;border:1px solid #a855f7;border-radius:6px;font-size:13px;font-weight:bold;}.add-form button{background:#7e22ce;color:#fff;border:none;padding:6px 12px;border-radius:6px;font-weight:bold;cursor:pointer;font-size:13px;}@keyframes pulse{0%,100%{opacity:1;}50%{opacity:0.45;}}.pulse-badge{animation:pulse 1.1s infinite;font-size:11px;padding:2px 6px;border-radius:5px;margin-left:5px;font-weight:bold;vertical-align:middle;}'
        body_html = f'{L}!DOCTYPE html>{L}html lang="zh-TW">{L}head>{L}meta charset="utf-8">{ref}{L}title>{f"🔔({trig_cnt}) " if trig_cnt>0 else ""}台股即時監控 ({len(WATCHLIST)}檔){L}/title>{L}style>{css}{L}/style>{L}/head>{L}body>{L}div class="box">{L}div class="top">{L}div class="title-area">{L}h2>📈 台股即時監控面板 {L}span style="font-size:14px;background:#0f172a;padding:3px 10px;border-radius:6px;border:1px solid #334155;color:{idx_col};">加權：{idx_str}{L}/span>{L}/h2>{L}div class="sub">最後更新：{last_update_str}{mkt_mood} ｜ 監控共 {len(WATCHLIST)} 檔（黃色「距目標價」代表相差 2% 內即將到價）{L}/div>{L}/div>{L}div class="tabs">{L}form action="/preview" method="get" class="add-form">{L}input name="sid" placeholder="輸入代號" required>{L}button type="submit">➕ 查詢新增{L}/button>{L}/form>{L}a href="/?tab=live" class="{c1}">⚡ 即時報價{L}/a>{L}a href="/?tab=stats" class="{c2}">📊 近10日波動{L}/a>{L}a href="/?near={"0" if only_near else "1"}" style="{n_st}">🎯 只看接近 (2%內){L}/a>{L}a href="/?muteall=1">{"🔊 全部開啟" if len(muted_stocks)==len(WATCHLIST) else "🔕 全部靜音"}{L}/a>{L}a href="/?beep=1" class="beep-btn">🔔 測試音效{L}/a>{L}/div>{L}/div>{L}table>{L}thead>{L}tr>{thead}{L}/tr>{L}/thead>{L}tbody>{"".join(rows) if rows else f"{L}tr>{L}td colspan='7' style='padding:24px;color:#94a3b8;'>目前沒有符合篩選條件的股票{L}/td>{L}/tr>"}{L}/tbody>{L}/table>{L}/div>{L}script>let dragSid=null,dragPos="before";window.isDragging=false;document.addEventListener("dragstart",e=>{{const tr=e.target.closest("tr[data-sid]");if(!tr)return;dragSid=tr.dataset.sid;window.isDragging=true;e.dataTransfer.effectAllowed="move";}});document.addEventListener("dragover",e=>{{const tr=e.target.closest("tr[data-sid]");document.querySelectorAll(".drag-over-top,.drag-over-bot").forEach(el=>el.classList.remove("drag-over-top","drag-over-bot"));if(!tr||tr.dataset.sid===dragSid)return;e.preventDefault();const rect=tr.getBoundingClientRect();dragPos=(e.clientY-rect.top)<(rect.height/2)?"before":"after";tr.classList.add(dragPos==="before"?"drag-over-top":"drag-over-bot");}});document.addEventListener("drop",e=>{{const tr=e.target.closest("tr[data-sid]");document.querySelectorAll(".drag-over-top,.drag-over-bot").forEach(el=>el.classList.remove("drag-over-top","drag-over-bot"));if(!tr||!dragSid||tr.dataset.sid===dragSid)return;e.preventDefault();fetch("/reorder?sid="+encodeURIComponent(dragSid)+"&to="+encodeURIComponent(tr.dataset.sid)+"&pos="+dragPos).then(()=>location.reload());}});document.addEventListener("dragend",()=>{{window.isDragging=false;document.querySelectorAll(".drag-over-top,.drag-over-bot").forEach(el=>el.classList.remove("drag-over-top","drag-over-bot"));}});{L}/script>{L}/body>{L}/html>'
        self.wfile.write(body_html.encode("utf-8"))

def group_wl():
    cats = list(dict.fromkeys(v.get('cat', '其他').strip() for v in WATCHLIST.values()))
    grouped = {}
    for c in cats:
        for k, v in WATCHLIST.items():
            if v.get('cat', '其他').strip() == c:
                v['cat'] = c
                grouped[k] = v
    WATCHLIST.clear()
    WATCHLIST.update(grouped)

group_wl()
_orig_save_wl = save_wl
def save_wl():
    group_wl()
    _orig_save_wl()

if __name__ == "__main__":
    threading.Thread(target=fetch_loop, daemon=True).start()
    threading.Thread(target=calc_stats, daemon=True).start()
    print(f'Server running on port {PORT}...')
    if not os.environ.get('RENDER'): threading.Timer(1.0, lambda: webbrowser.open(f'http://127.0.0.1:{PORT}')).start()
    HTTPServer(("0.0.0.0", PORT), WebHandler).serve_forever()