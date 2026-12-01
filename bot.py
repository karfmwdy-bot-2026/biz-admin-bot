import os, json, time, ast, operator, sqlite3, threading, datetime, requests

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ADMIN_ID = int(os.environ.get("ADMIN_ID", "8455955053"))
CTX = threading.local()
BOT_USERNAME = ""
API = f"https://api.telegram.org/bot{TOKEN}/"
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "biz2.db")
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Africa/Cairo")
except Exception:
    TZ = datetime.timezone(datetime.timedelta(hours=2))
ICON = " 📢"


def db():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def init():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS owners(id INTEGER PRIMARY KEY, name TEXT, joined INTEGER);
    CREATE TABLE IF NOT EXISTS users(owner INTEGER, id INTEGER, name TEXT, username TEXT, joined INTEGER, blocked INTEGER DEFAULT 0, PRIMARY KEY(owner,id));
    CREATE TABLE IF NOT EXISTS settings(owner INTEGER, k TEXT, v TEXT, PRIMARY KEY(owner,k));
    CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, kind TEXT, k TEXT, v TEXT, UNIQUE(owner,kind,k));
    CREATE TABLE IF NOT EXISTS state(uid INTEGER PRIMARY KEY, st TEXT);
    CREATE TABLE IF NOT EXISTS ctx(uid INTEGER PRIMARY KEY, owner INTEGER);
    CREATE TABLE IF NOT EXISTS conns(bc TEXT PRIMARY KEY, owner INTEGER, enabled INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS groups(chat INTEGER PRIMARY KEY, owner INTEGER);
    CREATE TABLE IF NOT EXISTS bmsgs(bc TEXT, chat INTEGER, mid INTEGER, uid INTEGER, text TEXT, ts INTEGER, PRIMARY KEY(bc,chat,mid));
    CREATE TABLE IF NOT EXISTS subs(uid INTEGER PRIMARY KEY, name TEXT, username TEXT, first INTEGER, sub_end INTEGER DEFAULT 0, cancelled INTEGER DEFAULT 0, act_ts INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS sched(id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, at INTEGER, text TEXT, done INTEGER DEFAULT 0);
    """)
    try:
        c.execute("ALTER TABLE subs ADD COLUMN act_ts INTEGER DEFAULT 0")
    except Exception:
        pass
    c.commit(); c.close()


def OWN():
    return CTX.owner


def get(k, d=""):
    c = db(); r = c.execute("SELECT v FROM settings WHERE owner=? AND k=?", (OWN(), k)).fetchone(); c.close()
    return r["v"] if r else d


def put(k, v):
    c = db(); c.execute("REPLACE INTO settings VALUES(?,?,?)", (OWN(), k, str(v))); c.commit(); c.close()


def flag(k, d="0"):
    return get(k, d) == "1"


def items(kind):
    c = db(); r = c.execute("SELECT id,k,v FROM items WHERE owner=? AND kind=? ORDER BY id", (OWN(), kind)).fetchall(); c.close()
    return r


def api(method, **p):
    try:
        return requests.post(API + method, json=p, timeout=60).json()
    except Exception as e:
        print("api error", method, e)
        return {}


def send(chat, text, kb=None, bc=None):
    p = {"chat_id": chat, "text": text}
    if kb:
        p["reply_markup"] = {"inline_keyboard": kb}
    if bc:
        p["business_connection_id"] = bc
    return api("sendMessage", **p)


def edit(chat, mid, text, kb=None):
    p = {"chat_id": chat, "message_id": mid, "text": text}
    if kb:
        p["reply_markup"] = {"inline_keyboard": kb}
    return api("editMessageText", **p)


def set_state(uid, st):
    c = db()
    if st:
        c.execute("REPLACE INTO state VALUES(?,?)", (uid, st))
    else:
        c.execute("DELETE FROM state WHERE uid=?", (uid,))
    c.commit(); c.close()


def get_state(uid):
    c = db(); r = c.execute("SELECT st FROM state WHERE uid=?", (uid,)).fetchone(); c.close()
    return r["st"] if r else None


# ---------------- menu ----------------
# (key, label, default style). Rows are listed right button first (RTL).
MENU = [
    [("toggle", "التفعيل والتعطيل", "danger"), ("forced", "الإشتراك الإجباري", "primary")],
    [("banned", "الكلمات الممنوعة", "primary"), ("replies", "إدارة الردود", "primary")],
    [("calc", "الآلة الحاسبة", "primary"), ("cmds", "تخصيص الأوامر", "primary")],
    [("media", "إدارة الميديا", "primary"), ("welcome", "رسالة الترحيب", "primary")],
    [("codes", "أكواد التحويل", "primary"), ("watch", "رصد الحذف والتعديل", "danger")],
    [("methods", "طرق التحويل", "primary"), ("rates", "أسعار العملات", "primary")],
    [("bc", "الإذاعة للعملاء", "primary"), ("muted", "إدارة المكتومين", "primary")],
    [("backup", "النسخ الاحتياطي", "primary"), ("sched", "الرسائل المجدولة", "primary")],
    [("acct", "إعدادات الحساب", "primary"), ("sub", "الاشتراك", "primary")],
    [("games", "الألعاب", "primary"), ("bio", "اختيار النبذة", "primary")],
    [("wipe", "مسح رسائل العملاء", "danger"), ("auto", "النشر التلقائي", "primary")],
    [("colors", "تلوين الأزرار", "primary")],
    [("admin", "لوحة الأدمن", "primary")],
]
STYLES = ["primary", "success", "danger", ""]
STYLE_NAME = {"primary": "🔵 أزرق", "success": "🟢 أخضر", "danger": "🔴 أحمر", "": "⚪ عادي"}


def style_of(key, default):
    try:
        return json.loads(get("styles", "{}")).get(key, default)
    except Exception:
        return default


def btn(text, data, style=None):
    b = {"text": text, "callback_data": data}
    if style:
        b["style"] = style
    return b


def main_kb():
    kb = []
    for row in MENU:
        r = []
        if row[0][0] == "admin" and OWN() != ADMIN_ID:
            continue
        for key, label, st in row:
            t = label + ICON
            if key == "forced":
                t = label + (" ✅" if gget("forced_ch") else " ❌")
            if key == "toggle":
                t = label + (" 🟢" if flag("enabled", "1") else " ⛔")
            if key == "watch":
                t = label + (" ✅" if flag("watch") else " ❌")
            r.append(btn(t, "m:" + key, style_of(key, st)))
        kb.append(r)
    return kb


def header():
    bc = owner_bc()
    link = "🔔 متصل" if bc else "🔕 غير متصل (اربط البوت من إعدادات تيليجرام بزنس)"
    return f"حالة الربط: {link}\n{sub_line(OWN())}\n\n💬 اختر من القائمة"


def home(chat, mid=None):
    if mid:
        edit(chat, mid, header(), main_kb())
    else:
        send(chat, header(), main_kb())


BACK = [[btn("⬅️ رجوع", "home", "primary")]]

def get_ctx(uid):
    c = db(); r = c.execute("SELECT owner FROM ctx WHERE uid=?", (uid,)).fetchone(); c.close()
    return r["owner"] if r else None


def set_ctx(uid, owner):
    c = db()
    if owner is None:
        c.execute("DELETE FROM ctx WHERE uid=?", (uid,))
    else:
        c.execute("REPLACE INTO ctx VALUES(?,?)", (uid, owner))
    c.commit(); c.close()


def owner_bc():
    c = db(); r = c.execute("SELECT bc FROM conns WHERE owner=? AND enabled=1", (OWN(),)).fetchone(); c.close()
    return r["bc"] if r else None


def gget(k, d=""):
    c = db(); r = c.execute("SELECT v FROM settings WHERE owner=0 AND k=?", (k,)).fetchone(); c.close()
    return r["v"] if r else d


def gput(k, v):
    c = db(); c.execute("REPLACE INTO settings VALUES(0,?,?)", (k, str(v))); c.commit(); c.close()


def g_has(kind, uid):
    c = db(); r = c.execute("SELECT 1 FROM items WHERE owner=0 AND kind=? AND k=?", (kind, str(uid))).fetchone(); c.close()
    return r is not None


def g_banned(uid):
    return uid != ADMIN_ID and g_has("gban", uid)


def g_muted(uid):
    return uid != ADMIN_ID and g_has("gmute", uid)


SUB_MODE_KEY = "sub_mode"


def sub_mode_on():
    """Global admin switch: True = subscription mode, False = free for everyone."""
    return gget(SUB_MODE_KEY, "0") == "1"


def sub_mode_ts():
    try:
        return int(gget("sub_mode_ts", "0") or 0)
    except Exception:
        return 0


FD_NAMES = {5: "السبت", 6: "الأحد", 0: "الاثنين", 1: "الثلاثاء", 2: "الأربعاء", 3: "الخميس", 4: "الجمعة"}


def fd_enabled():
    return gget("fd_on", "1") == "1"


def _fd_json(k):
    try:
        v = json.loads(gget(k, "[]") or "[]")
        return v if isinstance(v, list) else []
    except Exception:
        return []


def fd_days_list():
    out = []
    for x in _fd_json("fd_days"):
        try:
            out.append(int(x))
        except Exception:
            continue
    return out


def fd_ranges_list():
    out = []
    for it in _fd_json("fd_ranges"):
        try:
            a = str(it[0]); b = str(it[1]) if len(it) > 1 else a
            out.append([a, b])
        except Exception:
            continue
    return out


def _fd_free_date(d):
    if not fd_enabled():
        return False
    if d.weekday() in fd_days_list():
        return True
    iso = d.isoformat()
    for a, b in fd_ranges_list():
        if a <= iso <= b:
            return True
    return False


def is_free_day(ts=None):
    return _fd_free_date(datetime.datetime.fromtimestamp(ts or time.time(), TZ).date())


def fd_settle():
    """For every free day that has fully passed, push each trial and subscription forward one day, so countdowns pause on free days."""
    try:
        today = datetime.datetime.now(TZ).date()
        yday = today - datetime.timedelta(days=1)
        cur = yday
        last = gget("fd_last", "")
        if last:
            try:
                cur = datetime.date.fromisoformat(last) + datetime.timedelta(days=1)
            except Exception:
                cur = yday
        if cur > yday:
            return 0
        shift = 0
        while cur <= yday:
            if _fd_free_date(cur):
                shift += 1
            cur += datetime.timedelta(days=1)
        gput("fd_last", yday.isoformat())
        if shift:
            c = db()
            c.execute("UPDATE subs SET first=first+?", (shift * 86400,))
            c.execute("UPDATE subs SET sub_end=sub_end+? WHERE sub_end>0", (shift * 86400,))
            c.commit(); c.close()
        return shift
    except Exception as e:
        print("fd_settle error", repr(e), flush=True)
        return 0


def freedays_view():
    on = fd_enabled(); days = fd_days_list(); rngs = fd_ranges_list()
    t = "🎁 الأيام المجانية (لكل المستخدمين)\nالحالة: " + ("مفعّلة ✅" if on else "متوقفة ❌")
    t += "\nأيام الأسبوع: " + ("، ".join(FD_NAMES[d] for d in sorted(days)) if days else "مفيش")
    t += "\nتواريخ محددة: " + ("، ".join(a if a == b else a + " → " + b for a, b in rngs) if rngs else "مفيش")
    t += "\nالنهاردة: " + ("يوم مجاني 🎉" if is_free_day() else "يوم عادي")
    t += "\n\nفي اليوم المجاني الكل بيدخل عادي والصلاحية بتظهر \"يوم مجاني\"، والعدّاد بيقف: الأيام المجانية مش بتتحسب من التجربة ولا من الاشتراك."
    kb = []
    order = [5, 6, 0, 1, 2, 3, 4]
    for i in range(0, len(order), 2):
        row = []
        for d in order[i:i + 2]:
            row.append(btn(("✅ " if d in days else "▫️ ") + FD_NAMES[d], "fd:t:%d" % d, "success" if d in days else "primary"))
        kb.append(row)
    kb.append([btn("➕ إضافة تاريخ أو مدى", "fd:add", "primary")])
    for i, (a, b) in enumerate(rngs[:8]):
        kb.append([btn("❌ حذف " + (a if a == b else a + " → " + b), "fd:del:%d" % i, "danger")])
    kb.append([btn("⏸ إيقاف الأيام المجانية" if on else "▶️ تشغيل الأيام المجانية", "fd:on", "danger" if on else "success")])
    if days or rngs:
        kb.append([btn("🗑 مسح كل الأيام", "fd:clear", "danger")])
    kb.append([btn("↩️ لوحة الأدمن", "m:admin", "primary")])
    return t, kb


TRIAL_SEC = 24 * 3600
EXPIRED_MSG = "⛔ انتهت فترة اشتراكك. تواصل مع صاحب البوت لتجديد الاشتراك."


def ensure_sub(uid, name="", username=""):
    c = db()
    c.execute("INSERT OR IGNORE INTO subs(uid,name,username,first) VALUES(?,?,?,?)", (uid, name or "", (username or "").lower(), int(time.time())))
    if name or username:
        c.execute("UPDATE subs SET name=?, username=? WHERE uid=?", (name or "", (username or "").lower(), uid))
    c.commit(); c.close()


def sub_raw(uid):
    """The user's own subscription state, ignoring the free-mode switch and free days."""
    if uid == ADMIN_ID:
        return "admin", 0
    c = db(); r = c.execute("SELECT * FROM subs WHERE uid=?", (uid,)).fetchone(); c.close()
    if not r:
        return "none", 0
    now = time.time()
    if r["sub_end"] > now:
        return "sub", r["sub_end"]
    base = max(r["first"], sub_mode_ts())
    if not r["cancelled"] and r["sub_end"] == 0 and base + TRIAL_SEC > now:
        return "trial", base + TRIAL_SEC
    end = r["sub_end"] or (base + TRIAL_SEC)
    return "expired", end


def sub_info(uid):
    """(status, end_ts). status: admin, free, freeday, none, sub, trial, expired."""
    if uid == ADMIN_ID:
        return "admin", 0
    if not sub_mode_on():
        return "free", 0
    if is_free_day():
        return "freeday", 0
    return sub_raw(uid)


def fmt_day(ts):
    try:
        return datetime.datetime.fromtimestamp(int(ts), TZ).strftime("%Y-%m-%d")
    except Exception:
        return "-"


def sub_act_ts(r):
    try:
        return int(r["act_ts"] or 0)
    except Exception:
        return 0


def sub_left_text(end):
    left = int(end - time.time())
    if left <= 0:
        return "انتهى"
    if left >= 86400:
        return "%d يوم" % max(1, -(-left // 86400))
    return "%d ساعة" % max(1, -(-left // 3600))


def sub_line(uid):
    st, end = sub_info(uid)
    left = end - time.time()
    if st == "admin":
        return "💎 الصلاحية: أدمن (بدون انتهاء)"
    if st == "free":
        return "💎 الصلاحية: مجاني"
    if st == "freeday":
        return "💎 الصلاحية: يوم مجاني"
    if st == "sub":
        return "💎 الصلاحية: مشترك - باقي %d يوم" % max(1, -(-int(left) // 86400))
    if st == "trial":
        return "💎 الصلاحية: تجربة مجانية - باقي %d ساعة" % max(1, -(-int(left) // 3600))
    return "💎 الصلاحية: منتهية"


def fmt_ts(ts):
    return datetime.datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d %H:%M")


def find_sub_user(q):
    q = q.strip()
    c = db()
    if q.lstrip("-").isdigit():
        r = c.execute("SELECT * FROM subs WHERE uid=?", (int(q),)).fetchone()
    else:
        r = c.execute("SELECT * FROM subs WHERE username=?", (q.lstrip("@").lower(),)).fetchone()
    c.close()
    return r


def sub_user_label(r):
    n = r["name"] or "-"
    return f"{n}" + (f" @{r['username']}" if r["username"] else "") + f" ({r['uid']})"


def sub_card(uid):
    c = db(); r = c.execute("SELECT * FROM subs WHERE uid=?", (uid,)).fetchone(); c.close()
    st, end = sub_info(uid)
    name = {"sub": "مشترك", "trial": "تجربة مجانية", "expired": "منتهي", "none": "-", "admin": "أدمن", "free": "مجاني", "freeday": "يوم مجاني"}[st]
    raw_st, raw_end = sub_raw(uid)
    lines = ["👤 " + sub_user_label(r), "الحالة: " + name]
    act = sub_act_ts(r)
    trial_start = max(int(r["first"] or 0), sub_mode_ts())
    if raw_st == "sub":
        lines.append("تاريخ التفعيل: " + fmt_ts(act or trial_start))
        lines.append("تاريخ الانتهاء: " + fmt_ts(raw_end))
        lines.append("باقي: " + sub_left_text(raw_end))
    elif raw_st == "trial":
        lines.append("بداية التجربة: " + fmt_ts(trial_start))
        lines.append("تاريخ الانتهاء: " + fmt_ts(raw_end))
        lines.append("باقي: " + sub_left_text(raw_end))
    elif raw_st == "expired":
        lines.append(("تاريخ التفعيل: " + fmt_ts(act)) if act else ("بداية التجربة: " + fmt_ts(trial_start)))
        lines.append("تاريخ الانتهاء: " + fmt_ts(raw_end))
        lines.append("باقي: انتهى")
    elif raw_st == "none":
        lines.append("لسه مفيش اشتراك ولا تجربة محفوظة.")
    if st == "freeday":
        lines.append("النهاردة يوم مجاني 🎁 (العدّاد واقف)")
    if st == "free":
        lines.append("نظام الاشتراك متوقف — مفيش اشتراك مطلوب.")
    t = "\n".join(lines)
    kb = [[btn("تفعيل %s" % lbl, "gs:a:%d:a:%d" % (uid, d), "success") for lbl, d in (("يوم", 1), ("7 أيام", 7), ("30 يوم", 30))],
          [btn("تفعيل مدة مخصصة", "gs:c:%d:a" % uid, "success")],
          [btn("تمديد %s" % lbl, "gs:a:%d:e:%d" % (uid, d), "primary") for lbl, d in (("يوم", 1), ("7 أيام", 7), ("30 يوم", 30))],
          [btn("تمديد مدة مخصصة", "gs:c:%d:e" % uid, "primary")],
          [btn("🛑 إلغاء الاشتراك", "gs:x:%d" % uid, "danger")],
          [btn("↩️ إدارة الاشتراكات", "gs:menu", "primary")]]
    return t, kb


def apply_sub(uid, mode, days):
    now = int(time.time())
    c = db(); r = c.execute("SELECT sub_end, act_ts FROM subs WHERE uid=?", (uid,)).fetchone()
    base = max(r["sub_end"], now) if (mode == "e" and r) else now
    act = int(r["act_ts"] or 0) if r else 0
    if mode != "e" or not act:
        act = now
    c.execute("UPDATE subs SET sub_end=?, cancelled=0, act_ts=? WHERE uid=?", (base + days * 86400, act, uid)); c.commit(); c.close()


def subs_menu_text():
    c = db(); rows = c.execute("SELECT * FROM subs ORDER BY first DESC").fetchall(); c.close()
    lines = []; cnt = {"sub": 0, "trial": 0, "expired": 0, "free": 0, "freeday": 0}
    for r in rows:
        st, end = sub_info(r["uid"])
        if st in cnt:
            cnt[st] += 1
        raw_st, raw_end = sub_raw(r["uid"])
        act = sub_act_ts(r)
        start = act or max(int(r["first"] or 0), sub_mode_ts())
        if raw_st == "sub":
            body = "✅ مشترك · تفعيل %s · ينتهي %s · باقي %s" % (fmt_day(start), fmt_day(raw_end), sub_left_text(raw_end))
        elif raw_st == "trial":
            body = "🕐 تجربة · بداية %s · تنتهي %s · باقي %s" % (fmt_day(start), fmt_day(raw_end), sub_left_text(raw_end))
        elif raw_st == "expired":
            body = "⛔ منتهي · %s %s · انتهى %s" % ("تفعيل" if act else "بداية", fmt_day(start), fmt_day(raw_end))
        else:
            body = "—"
        if st == "freeday":
            body += " · 🎁 يوم مجاني"
        if st == "free":
            body = "🆓 مجاني — مفيش اشتراك مطلوب"
        lines.append(sub_user_label(r) + "\n   " + body)
    if sub_mode_on():
        head = f"مشتركين: {cnt['sub']} | تجربة: {cnt['trial']} | منتهي: {cnt['expired']}"
        if cnt["freeday"]:
            head += f" | يوم مجاني: {cnt['freeday']}"
    else:
        head = f"🆓 نظام الاشتراك متوقف — البوت مجاني للكل ({cnt['free']} مستخدم)"
    t = ("👥 إدارة الاشتراكات\n" + head + "\n\n"
         + ("\n".join(lines[:30]) if lines else "مفيش مستخدمين لسه."))
    if len(lines) > 30:
        t += f"\n... و{len(lines) - 30} كمان"
    return t


def closed_msg(uid):
    """Text shown to a non-admin panel user when the bot is closed or in maintenance, else None."""
    if uid == ADMIN_ID:
        return None
    if gget("maint") == "1":
        return gget("maint_msg") or "🛠 البوت في صيانة دلوقتي، ارجع بعد شوية."
    if gget("open", "1") != "1":
        return "🔒 البوت مقفول حالياً."
    if sub_info(uid)[0] == "expired":
        return EXPIRED_MSG
    return None


def g_blocked(uid):
    return uid != ADMIN_ID and (g_banned(uid) or g_muted(uid) or closed_msg(uid) is not None)


DEFAULT_WELCOME = "أهلاً بيك {name} 👋\nاكتب سؤالك أو اختار من القايمة."

KINDS = {
    "replies": ("reply", "💬 إدارة الردود", "ابعت الكلمة اللي لما العميل يكتبها البوت يرد", True),
    "cmds": ("cmd", "⌨️ تخصيص الأوامر", "ابعت اسم الأمر (بدون /)", True),
    "codes": ("code", "🔢 أكواد التحويل", "ابعت اسم الكود (مثال: فودافون كاش)", True),
    "methods": ("method", "🏦 طرق التحويل", "ابعت اسم الطريقة (مثال: انستا باي)", True),
    "banned": ("banned", "🚫 الكلمات الممنوعة", "ابعت الكلمة الممنوعة (أو أكتر، كل واحدة في سطر)", False),
    "muted": ("muted", "🔇 المكتومين", "ابعت رقم ID العميل اللي عاوز تكتمه", False),
    "gbans": ("gban", "⛔ المحظورين من البوت كله", "ابعت رقم ID الشخص اللي عاوز تحظره من البوت", False),
    "gmutes": ("gmute", "🔇 المكتومين من البوت كله", "ابعت رقم ID الشخص اللي عاوز تكتمه", False),
    "bans": ("userban", "⛔ المحظورين", "ابعت رقم ID العميل اللي عاوز تحظره", False),
}


def show_list(chat, mid, key):
    kind, title, _, has_v = KINDS[key]
    rows = items(kind)
    t = title + "\n\n"
    if kind == "banned":
        t += "بتتحذف الرسالة وبيتحذر العضو (في الجروبات اللي البوت أدمن فيها وفي شات البزنس).\n\n"
    if kind == "muted":
        t += "رسائل المكتومين بتتجاهل وتتحذف في شات البزنس.\n\n"
    if kind == "gban":
        t += "المحظور مبيقدرش يستخدم البوت خالص وبيتطرد من الجروبات المربوطة.\n\n"
    if kind == "gmute":
        t += "المكتوم البوت بيتجاهله ومبيرد عليه.\n\n"
    if kind == "userban":
        t += "المحظور البوت مبيرد عليه خالص، وبيتطرد من الجروبات اللي البوت أدمن فيها.\n\n"
    if kind == "cmd":
        pass
    t += "\n".join(("• " + r["k"] + ((" ← " + r["v"][:40]) if has_v else "")) for r in rows) or "لا يوجد بعد."
    kb = [[btn("➕ إضافة", "add:" + key, "success")]]
    if key == "muted":
        kb.append([btn("⛔ المحظورين", "m:bans", "danger")])
    if key == "bans":
        kb.append([btn("🔇 المكتومين", "m:muted", "primary")])
    for r in rows:
        kb.append([btn("🗑 " + r["k"][:30], f"del:{key}:{r['id']}", "danger")])
    edit(chat, mid, t, kb + BACK)


# ---------------- helpers ----------------
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos,
       ast.FloorDiv: operator.floordiv}


def _ev(n):
    if isinstance(n, ast.Expression):
        return _ev(n.body)
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
        return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in OPS:
        a, b = _ev(n.left), _ev(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 100:
            raise ValueError
        return OPS[type(n.op)](a, b)
    if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
        return OPS[type(n.op)](_ev(n.operand))
    raise ValueError


def calc(expr):
    expr = expr.replace("×", "*").replace("÷", "/").replace("^", "**").replace("،", "").replace(",", "")
    tr = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
    try:
        r = _ev(ast.parse(expr.translate(tr).strip(), mode="eval"))
        return str(round(r, 8)) if isinstance(r, float) else str(r)
    except Exception:
        return None


def rates_text():
    try:
        d = requests.get("https://open.er-api.com/v6/latest/USD", timeout=20).json()["rates"]
        names = [("EGP", "جنيه مصري"), ("SAR", "ريال سعودي"), ("AED", "درهم إماراتي"), ("EUR", "يورو"),
                 ("GBP", "جنيه إسترليني"), ("KWD", "دينار كويتي")]
        out = ["💱 أسعار العملات مقابل الدولار (1 USD):"]
        for c, n in names:
            if c in d:
                out.append(f"• {n}: {d[c]:.2f}")
        if "EGP" in d:
            out.append("\nمقابل الجنيه المصري:")
            for c, n in names[1:5]:
                if c in d:
                    out.append(f"• 1 {n} = {d['EGP'] / d[c]:.2f} جنيه")
        return "\n".join(out)
    except Exception:
        return "تعذر جلب الأسعار دلوقتي، جرب بعد شوية."


def customers():
    c = db(); r = [x["id"] for x in c.execute("SELECT id FROM users WHERE owner=? AND blocked=0", (OWN(),))]; c.close()
    return r


def do_broadcast(owner, text):
    CTX.owner = owner
    ok = fail = 0
    for uid in customers():
        r = api("sendMessage", chat_id=uid, text=text)
        if r.get("ok"):
            ok += 1
        else:
            fail += 1
            if r.get("error_code") in (403, 400):
                c = db(); c.execute("UPDATE users SET blocked=1 WHERE owner=? AND id=?", (owner, uid)); c.commit(); c.close()
        time.sleep(0.05)
    send(owner, f"✅ الإذاعة خلصت\nوصلت: {ok}\nفشلت: {fail}")


def customer_cmds(uid, text, bc=None, chat=None):
    """Commands/keywords available to customers. Returns True if handled."""
    to = chat or uid
    low = text.lower().strip()
    if low.startswith("/"):
        name = low[1:].split()[0].split("@")[0]
        if name in ("codes", "كود", "الاكواد"):
            rows = items("code")
            send(to, "🔢 أكواد التحويل:\n" + ("\n".join(f"• {r['k']}: {r['v']}" for r in rows) or "لا يوجد."), bc=bc); return True
        if name in ("methods", "طرق"):
            rows = items("method")
            send(to, "🏦 طرق التحويل:\n" + ("\n".join(f"• {r['k']}: {r['v']}" for r in rows) or "لا يوجد."), bc=bc); return True
        if name in ("rates", "اسعار"):
            send(to, rates_text(), bc=bc); return True
        if name == "calc":
            r = calc(text.split(None, 1)[1]) if len(text.split(None, 1)) > 1 else None
            send(to, ("🧮 " + r) if r else "اكتب العملية بعد الأمر، مثال: /calc 5*12", bc=bc); return True
        for r in items("cmd"):
            if r["k"].lower() == name:
                send(to, r["v"], bc=bc); return True
        return False
    for r in items("reply"):
        if r["k"].lower() in low:
            send(to, r["v"], bc=bc); return True
    return False


def violates(m, text):
    low = (text or "").lower()
    for r in items("banned"):
        if r["k"].lower() in low:
            return True
    if flag("blk_link") and ("http://" in low or "https://" in low or "t.me/" in low or "@" in low):
        return True
    for key, fld in (("blk_photo", "photo"), ("blk_video", "video"), ("blk_voice", "voice"),
                     ("blk_doc", "document"), ("blk_sticker", "sticker")):
        if flag(key) and fld in m:
            return True
    return False


_FCACHE = {}


def is_forced_ok(uid):
    ch = gget("forced_ch")
    if not ch or uid == ADMIN_ID:
        return True
    k = (ch, uid)
    if _FCACHE.get(k, 0) > time.time():
        return True
    r = api("getChatMember", chat_id=ch, user_id=uid)
    ok = bool(r.get("ok") and r["result"]["status"] in ("member", "administrator", "creator", "restricted"))
    if ok:
        _FCACHE[k] = time.time() + 120
    return ok


def forced_prompt(uid):
    """If the user must join the channel first, send the prompt and return True."""
    if is_forced_ok(uid):
        return False
    ch = gget("forced_ch")
    link = "https://t.me/" + ch.lstrip("@") if ch.startswith("@") else None
    kb = [[{"text": "📢 اشترك في القناة", "url": link}]] if link else None
    send(uid, "لازم تشترك في القناة الأول عشان تكمل، وبعدين ابعت /start تاني.", kb)
    return True


# ---------------- admin panel ----------------
def media_kb():
    names = [("blk_photo", "الصور"), ("blk_video", "الفيديو"), ("blk_voice", "الصوتيات"),
             ("blk_doc", "الملفات"), ("blk_sticker", "الملصقات"), ("blk_link", "الروابط واليوزرات")]
    kb = []
    for i in range(0, len(names), 2):
        kb.append([btn(("🚫 " if flag(k) else "✅ ") + n, "mt:" + k, "danger" if flag(k) else "success") for k, n in names[i:i + 2]])
    return kb + BACK


def show(chat, mid, key):
    if key in KINDS:
        return show_list(chat, mid, key)
    if key == "toggle":
        on = flag("enabled", "1")
        put("enabled", "0" if on else "1")
        t = "⛔ تم تعطيل البوت. العملاء مش هيتردلهم." if on else "🟢 تم تفعيل البوت."
        return edit(chat, mid, t, BACK)
    if key == "welcome":
        t = "رسالة الترحيب الحالية:\n\n" + get("welcome", DEFAULT_WELCOME) + "\n\n(استخدم {name} لاسم العميل)"
        return edit(chat, mid, t, [[btn("✏️ تعديل", "set:welcome", "primary")]] + BACK)
    if key == "calc":
        set_state(OWN(), "calc")
        return edit(chat, mid, "🧮 ابعت العملية الحسابية (مثال: 25*4+10). العملاء يقدروا يستخدموا /calc كمان.", BACK)
    if key == "media":
        return edit(chat, mid, "🎞 إدارة الميديا\nاضغط لمنع/السماح (بيتحذف من العملاء في شات البزنس والجروبات):", media_kb())
    if key == "watch":
        on = flag("watch"); put("watch", "0" if on else "1")
        t = ("🔴 تم إيقاف رصد الحذف والتعديل." if on else
             "✅ تم تشغيل رصد الحذف والتعديل. لما عميل يحذف أو يعدل رسالة في شات البزنس هتوصلك نسخة الرسالة الأصلية.")
        return edit(chat, mid, t, BACK)
    if key == "rates":
        return edit(chat, mid, rates_text(), BACK)
    if key == "bc":
        t = f"📢 الإذاعة هتوصل لـ {len(customers())} عميل."
        return edit(chat, mid, t, [[btn("✍️ اكتب رسالة الإذاعة", "set:bc", "primary")]] + BACK)
    if key == "backup":
        edit(chat, mid, "⏳ جاري تجهيز النسخة...", BACK)
        try:
            c = db(); o = OWN()
            data = {
                "settings": {r["k"]: r["v"] for r in c.execute("SELECT k,v FROM settings WHERE owner=?", (o,))},
                "items": [dict(r) for r in c.execute("SELECT kind,k,v FROM items WHERE owner=?", (o,))],
                "customers": [dict(r) for r in c.execute("SELECT id,name,username,joined,blocked FROM users WHERE owner=?", (o,))],
            }
            c.close()
            requests.post(API + "sendDocument", data={"chat_id": chat, "caption": "💾 نسخة احتياطية " + datetime.datetime.now(TZ).strftime("%Y-%m-%d %H:%M")},
                          files={"document": ("backup.json", json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))}, timeout=120)
        except Exception as e:
            send(chat, "فشل النسخ: " + str(e))
        return
    if key == "sched":
        c = db(); rows = c.execute("SELECT id,at,text FROM sched WHERE owner=? AND done=0 ORDER BY at", (OWN(),)).fetchall(); c.close()
        t = "⏰ الرسائل المجدولة (بتوقيت القاهرة)\n\n" + "\n".join(
            f"• {datetime.datetime.fromtimestamp(r['at'], TZ).strftime('%Y-%m-%d %H:%M')}: {r['text'][:30]}" for r in rows) if rows else "⏰ الرسائل المجدولة\n\nلا يوجد."
        kb = [[btn("➕ جدولة رسالة", "set:sched", "success")]]
        for r in rows:
            kb.append([btn(f"🗑 #{r['id']}", f"delsch:{r['id']}", "danger")])
        return edit(chat, mid, t, kb + BACK)
    if key == "acct":
        me = api("getMe").get("result", {})
        c = db(); n = c.execute("SELECT COUNT(*) n FROM users WHERE owner=?", (OWN(),)).fetchone()["n"]; b = c.execute("SELECT COUNT(*) n FROM users WHERE owner=? AND blocked=1", (OWN(),)).fetchone()["n"]
        d = c.execute("SELECT COUNT(*) n FROM users WHERE owner=? AND joined>?", (OWN(), int(time.time()) - 86400)).fetchone()["n"]; c.close()
        t = (f"⚙️ إعدادات الحساب\nالبوت: @{me.get('username','')}\nالـ ID بتاعك: {OWN()}\n"
             f"ربط البزنس: {'متصل' if owner_bc() else 'غير متصل'}\n"
             f"العملاء: {n}\nجدد آخر 24 ساعة: {d}\nحاجبين البوت: {b}\nالبوت: {'مفعّل' if flag('enabled','1') else 'معطّل'}")
        return edit(chat, mid, t, BACK)
    if key == "admin":
        if OWN() != ADMIN_ID:
            return edit(chat, mid, "⛔ مش مسموحلك.", BACK)
        c = db()
        no = c.execute("SELECT COUNT(*) n FROM owners").fetchone()["n"]
        nc = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        nb = c.execute("SELECT COUNT(*) n FROM conns WHERE enabled=1").fetchone()["n"]
        ng = c.execute("SELECT COUNT(*) n FROM items WHERE owner=0 AND kind='gban'").fetchone()["n"]
        nm = c.execute("SELECT COUNT(*) n FROM items WHERE owner=0 AND kind='gmute'").fetchone()["n"]
        c.close()
        op = gget("open", "1") == "1"; mt = gget("maint") == "1"
        t = (f"👑 لوحة الأدمن (ليك إنت بس)\nالبوت: {'مفتوح 🟢' if op else 'مقفول 🔒'}\nالصيانة: {'شغالة 🛠' if mt else 'مقفولة'}\n"
             f"مستخدمين البوت: {no}\nإجمالي العملاء: {nc}\nحسابات بزنس متصلة: {nb}\n"
             f"محظورين: {ng} | مكتومين: {nm}")
        fch = gget("forced_ch")
        t += "\nالاشتراك الإجباري: " + (fch if fch else "مقفول")
        sm = sub_mode_on()
        t += "\nنظام الاشتراك: " + ("مفعّل 💳 (تجربة 24 ساعة وبعدها اشتراك)" if sm else "متوقف 🆓 (البوت مجاني للكل)")
        t += "\nالأيام المجانية: " + ("مفعّلة 🎁" if fd_enabled() else "متوقفة") + (" — النهاردة يوم مجاني 🎉" if is_free_day() else "")
        kb = [[btn("💳 نظام الاشتراك: مفعّل" if sm else "🆓 نظام الاشتراك: متوقف", "g:submode", "success" if sm else "danger")],
              [btn("🔒 قفل البوت" if op else "🟢 فتح البوت", "g:open", "danger" if op else "success")],
              [btn("📌 الاشتراك الإجباري", "g:forced", "primary"), btn("👥 إدارة الاشتراكات", "gs:menu", "primary")],
              [btn("🎁 الأيام المجانية", "g:freedays", "primary")],
              [btn("🛠 إيقاف الصيانة" if mt else "🛠 تشغيل الصيانة", "g:maint", "danger" if not mt else "success"),
               btn("✏️ رسالة الصيانة", "set:maint", "primary")],
              [btn("⛔ حظر / فك حظر", "m:gbans", "danger"), btn("🔇 كتم / فك كتم", "m:gmutes", "primary")],
              [btn("🔄 تحديث", "m:admin", "success")]]
        return edit(chat, mid, t, kb + BACK)
    if key == "freedays":
        if OWN() != ADMIN_ID:
            return edit(chat, mid, "⛔ مش مسموحلك.", BACK)
        t, kb = freedays_view()
        return edit(chat, mid, t, kb)
    if key in ("gforced", "forced"):
        ch = gget("forced_ch")
        if OWN() != ADMIN_ID:
            return edit(chat, mid, "📌 الاشتراك الإجباري\n" + (("مفعّل على القناة: " + ch) if ch else "مش مفعّل دلوقتي.") + "\n(الإعداد ده للأدمن بس)", BACK)
        t = "📌 الاشتراك الإجباري (لكل مستخدمي البوت)\nالقناة الحالية: " + (ch or "غير محددة") + "\nالبوت لازم يكون أدمن في القناة."
        kb = [[btn("✏️ تحديد القناة", "set:gforced", "primary")]]
        if ch:
            kb.append([btn("❌ إلغاء الاشتراك الإجباري", "g:fclr", "danger")])
        return edit(chat, mid, t, kb + [[btn("↩️ لوحة الأدمن", "m:admin", "primary")]])
    if key == "sub":
        if not sub_mode_on():
            return edit(chat, mid, "💎 الاشتراك\nالبوت مجاني دلوقتي: مفيش تجربة ولا صلاحية بتنتهي، استخدمه براحتك.", BACK)
        st, end = sub_info(OWN())
        if st == "freeday":
            return edit(chat, mid, "💎 الاشتراك\nالنهاردة يوم مجاني 🎁 — استخدم البوت عادي، ومفيش خصم من التجربة ولا من الاشتراك.", BACK)
        if st == "admin":
            body = "إنت الأدمن، مفيش اشتراك عليك."
        elif st == "sub":
            body = "اشتراكك شغال - باقي %d يوم (ينتهي %s)." % (max(1, -(-int(end - time.time()) // 86400)), fmt_ts(end))
        elif st == "trial":
            body = "تجربة مجانية - باقي %d ساعة (تنتهي %s)." % (max(1, -(-int(end - time.time()) // 3600)), fmt_ts(end))
        elif st == "expired":
            body = "اشتراكك انتهى. تواصل مع صاحب البوت لتجديده."
        else:
            body = "مفيش اشتراك مسجل عليك."
        return edit(chat, mid, "💎 الاشتراك\n" + body + "\n\nللتجديد تواصل مع صاحب البوت.", BACK)
    if key == "games":
        kb = [[btn(e, "dice:" + e) for e in ("🎲", "🎯", "🏀")], [btn(e, "dice:" + e) for e in ("⚽", "🎳", "🎰")]]
        return edit(chat, mid, "🎮 الألعاب\nاختار لعبة وهتتبعتلك هنا. العملاء يقدروا يكتبوا /game:", kb + BACK)
    if key == "bio":
        return edit(chat, mid, "📝 النبذة الحالية: " + (get("bio") or "غير محددة") + "\nاضغط لتغييرها (حتى 300 حرف):",
                    [[btn("✏️ تغيير النبذة", "set:bio", "primary")]] + BACK)
    if key == "wipe":
        kb = [[btn("⚠️ أيوه امسح", "wipe_go", "danger"), btn("إلغاء", "home", "primary")]]
        return edit(chat, mid, "🗑 مسح رسائل العملاء\nهيتمسح كل رسائل العملاء اللي البوت سجلها في شات البزنس (آخر 48 ساعة تقريباً بحسب حدود تيليجرام). متأكد؟", kb)
    if key == "auto":
        on = flag("auto_on")
        t = (f"🔁 النشر التلقائي\nالحالة: {'شغال' if on else 'واقف'}\nالوجهة: {get('auto_chat') or 'غير محددة'}\n"
             f"كل: {get('auto_min') or '-'} دقيقة\nالنص: {get('auto_text')[:80] or '-'}\n\n"
             "للجروب/القناة اللي إنت أدمن فيها بس، والبوت لازم يكون أدمن. أقل فاصل 60 دقيقة.")
        kb = [[btn("⚙️ ضبط الوجهة والنص والفاصل", "set:auto", "primary")],
              [btn("⏸ إيقاف" if on else "▶️ تشغيل", "autotoggle", "danger" if on else "success")]]
        return edit(chat, mid, t, kb + BACK)
    if key == "colors":
        try:
            sty = json.loads(get("styles", "{}"))
        except Exception:
            sty = {}
        kb = []
        for row in MENU:
            for k, label, st in row:
                if k == "colors":
                    continue
                cur = sty.get(k, st)
                kb.append([btn(f"{label}: {STYLE_NAME[cur]}", "col:" + k, cur or None)])
        kb.append([btn("↩️ رجوع للألوان الافتراضية", "colreset", "danger")])
        return edit(chat, mid, "🎨 تلوين الأزرار\nاضغط على زر عشان تغير لونه (أزرق، أخضر، أحمر، عادي):", kb + BACK)


PROMPTS = {
    "welcome": "ابعت رسالة الترحيب الجديدة (تقدر تكتب {name} لاسم العميل):",
    "bc": "ابعت نص الإذاعة دلوقتي:",
    "bio": "ابعت النبذة الجديدة (حتى 300 حرف):",
    "sched": "ابعت السطر الأول بالتاريخ والوقت بتوقيت القاهرة بالشكل ده: 2026-12-01 18:30\nوتحته في سطر جديد نص الرسالة:",
    "auto": "ابعت 3 سطور:\n1) يوزر/ID الجروب أو القناة بتاعتك\n2) الفاصل بالدقايق (60 أو أكتر)\n3) نص الإعلان (ممكن يكمل على أكتر من سطر)",
}


def handle_callback(cb):
    uid = cb["from"]["id"]
    chat = cb["message"]["chat"]["id"]
    mid = cb["message"]["message_id"]
    api("answerCallbackQuery", callback_query_id=cb["id"])
    if chat != uid:
        return
    if g_blocked(uid):
        cm = closed_msg(uid)
        if cm and not (g_banned(uid) or g_muted(uid)):
            send(uid, cm)
        return
    if forced_prompt(uid):
        return
    CTX.owner = uid
    c = db(); c.execute("INSERT OR IGNORE INTO owners VALUES(?,?,?)", (uid, cb["from"].get("first_name", ""), int(time.time()))); c.commit(); c.close()
    d = cb["data"]
    if d.startswith("gs:"):
        if uid != ADMIN_ID:
            return
        p = d.split(":")
        back = [[btn("↩️ لوحة الأدمن", "m:admin", "primary")]]
        if p[1] == "menu":
            set_state(uid, None)
            return edit(chat, mid, subs_menu_text(), [[btn("🔎 بحث بالـ ID أو اليوزر", "gs:find", "primary")]] + back)
        if p[1] == "find":
            set_state(uid, "gs:find"); return edit(chat, mid, "ابعت الـ ID أو اليوزر (مثال @name) بتاع المستخدم:", [[btn("↩️ إدارة الاشتراكات", "gs:menu", "primary")]])
        if p[1] in ("a", "c", "x"):
            tu = int(p[2])
            if not find_sub_user(str(tu)):
                return edit(chat, mid, "المستخدم مش موجود.", back)
            if p[1] == "a":
                apply_sub(tu, p[3], int(p[4]))
            elif p[1] == "x":
                c = db(); c.execute("UPDATE subs SET sub_end=?, cancelled=1 WHERE uid=?", (int(time.time()), tu)); c.commit(); c.close()
            else:
                set_state(uid, "gs:days:%d:%s" % (tu, p[3]))
                return edit(chat, mid, "ابعت عدد الأيام (رقم من 1 لـ 3650):", [[btn("↩️ إدارة الاشتراكات", "gs:menu", "primary")]])
            t, kb = sub_card(tu)
            return edit(chat, mid, "✅ تم.\n\n" + t, kb)
        return
    if d.startswith("fd:"):
        if uid != ADMIN_ID:
            return
        p = d.split(":")
        if p[1] == "t":
            wd = int(p[2]); days = fd_days_list()
            days = [x for x in days if x != wd] if wd in days else sorted(set(days + [wd]))
            gput("fd_days", json.dumps(sorted(set(days))))
            return show(chat, mid, "freedays")
        if p[1] == "on":
            gput("fd_on", "0" if fd_enabled() else "1"); return show(chat, mid, "freedays")
        if p[1] == "clear":
            gput("fd_days", "[]"); gput("fd_ranges", "[]"); return show(chat, mid, "freedays")
        if p[1] == "add":
            set_state(uid, "fd:add")
            return edit(chat, mid, "ابعت التاريخ بالشكل:\n2026-12-05\nأو مدى بالشكل:\n2026-12-05 2026-12-08", [[btn("↩️ الأيام المجانية", "m:freedays", "primary")]])
        if p[1] == "del":
            i = int(p[2]); rngs = fd_ranges_list()
            if 0 <= i < len(rngs):
                rngs.pop(i); gput("fd_ranges", json.dumps(rngs))
            return show(chat, mid, "freedays")
        return
    if "forced" in d and d not in ("g:forced", "set:gforced", "m:forced"):
        return
    if d == "g:fclr":
        if uid == ADMIN_ID:
            gput("forced_ch", ""); _FCACHE.clear(); return show(chat, mid, "gforced")
        return
    if any(x in d for x in ("gbans", "gmutes", "g:open", "g:maint", "set:maint", "m:admin", "g:forced", "set:gforced", "g:submode", "g:freedays")):
        if uid != ADMIN_ID:
            return
        if "gbans" in d or "gmutes" in d:
            CTX.owner = 0
        if d == "g:open":
            gput("open", "0" if gget("open", "1") == "1" else "1"); return show(chat, mid, "admin")
        if d == "g:maint":
            gput("maint", "0" if gget("maint", "1") == "1" else "1"); return show(chat, mid, "admin")
        if d == "g:freedays":
            return show(chat, mid, "freedays")
        if d == "g:submode":
            if sub_mode_on():
                gput("sub_mode", "0")
            else:
                gput("sub_mode", "1"); gput("sub_mode_ts", int(time.time()))
            return show(chat, mid, "admin")
        if d == "g:forced":
            return show(chat, mid, "gforced")
        if d == "set:gforced":
            set_state(uid, "set:gforced"); return edit(chat, mid, "ابعت يوزر القناة (مثال @mychannel) أو رقمها:", BACK)
        if d == "set:maint":
            set_state(uid, "set:maint"); return edit(chat, mid, "ابعت رسالة الصيانة اللي هتظهر للمستخدمين:", BACK)
    if d == "home":
        set_state(uid, None); return home(chat, mid)
    if d.startswith("m:"):
        set_state(uid, None); return show(chat, mid, d[2:])
    if d.startswith("add:"):
        key = d[4:]; set_state(uid, "add:" + key)
        return edit(chat, mid, KINDS[key][2] + ":", BACK)
    if d.startswith("del:"):
        _, key, i = d.split(":")
        c = db(); c.execute("DELETE FROM items WHERE id=? AND owner=?", (int(i), OWN())); c.commit(); c.close()
        return show_list(chat, mid, key)
    if d.startswith("set:"):
        k = d[4:]; set_state(uid, "set:" + k); return edit(chat, mid, PROMPTS[k], BACK)
    if d.startswith("mt:"):
        k = d[3:]; put(k, "0" if flag(k) else "1"); return edit(chat, mid, "🎞 إدارة الميديا", media_kb())
    if d.startswith("delsch:"):
        c = db(); c.execute("DELETE FROM sched WHERE id=? AND owner=?", (int(d[7:]), OWN())); c.commit(); c.close()
        return show(chat, mid, "sched")
    if d.startswith("dice:"):
        return api("sendDice", chat_id=chat, emoji=d[5:])
    if d == "autotoggle":
        put("auto_on", "0" if flag("auto_on") else "1")
        if flag("auto_on"):
            put("auto_last", int(time.time()))
        return show(chat, mid, "auto")
    if d.startswith("col:"):
        k = d[4:]
        try:
            sty = json.loads(get("styles", "{}"))
        except Exception:
            sty = {}
        default = next(s for row in MENU for kk, _, s in row if kk == k)
        cur = sty.get(k, default)
        sty[k] = STYLES[(STYLES.index(cur) + 1) % len(STYLES)]
        put("styles", json.dumps(sty)); return show(chat, mid, "colors")
    if d == "colreset":
        put("styles", "{}"); return show(chat, mid, "colors")
    if d == "wipe_go":
        n = wipe_customers()
        return edit(chat, mid, f"🗑 تم مسح {n} رسالة.", BACK)
    if d == "adm_toggle":
        put("enabled", "0" if flag("enabled", "1") else "1"); return show(chat, mid, "admin")
    if d == "bc_go":
        st = get_state(uid) or ""
        if st.startswith("bcgo:"):
            set_state(uid, None)
            edit(chat, mid, "⏳ جاري الإرسال...")
            threading.Thread(target=do_broadcast, args=(uid, st[5:]), daemon=True).start()


def wipe_customers():
    c = db()
    o = OWN()
    rows = c.execute("SELECT b.bc,b.chat,b.mid FROM bmsgs b JOIN conns k ON k.bc=b.bc WHERE k.owner=? AND b.uid<>0 AND b.uid<>?", (o, o)).fetchall()
    n = 0
    groups = {}
    for r in rows:
        groups.setdefault(r["bc"], []).append(r["mid"])
    for bc, ids in groups.items():
        for i in range(0, len(ids), 100):
            r = api("deleteBusinessMessages", business_connection_id=bc, message_ids=ids[i:i + 100])
            if r.get("ok"):
                n += len(ids[i:i + 100])
    for bc in groups:
        c.execute("DELETE FROM bmsgs WHERE bc=? AND uid<>0 AND uid<>?", (bc, o))
    c.commit(); c.close()
    return n


def owner_admin_of(ch, owner):
    """True if `owner` is creator/admin of chat `ch` and the bot is admin there too."""
    r = api("getChatMember", chat_id=ch, user_id=owner)
    if not (r.get("ok") and r["result"]["status"] in ("creator", "administrator")):
        return False
    me = api("getMe").get("result", {})
    b = api("getChatMember", chat_id=ch, user_id=me.get("id", 0))
    return bool(b.get("ok") and b["result"]["status"] in ("administrator", "creator"))


def handle_admin_text(m):
    uid = m["from"]["id"]
    text = m.get("text", "")
    st = get_state(uid)
    if not st:
        return False
    if st == "set:gforced":
        if uid != ADMIN_ID:
            set_state(uid, None); return True
        ch = text.strip()
        if owner_admin_of(ch, uid):
            gput("forced_ch", ch); _FCACHE.clear(); set_state(uid, None)
            send(uid, "✅ اتفعل الاشتراك الإجباري على " + ch); home(uid)
        else:
            send(uid, "لازم تكون أدمن في القناة والبوت كمان أدمن فيها، واليوزر صح.")
        return True
    if st.startswith("gs:"):
        if uid != ADMIN_ID:
            set_state(uid, None); return True
        p = st.split(":")
        if p[1] == "find":
            r = find_sub_user(text)
            if not r:
                send(uid, "مش لاقي المستخدم ده. لازم يكون فتح البوت وبعت /start الأول. جرب ID أو يوزر تاني:"); return True
            set_state(uid, None); t, kb = sub_card(r["uid"]); send(uid, t, kb); return True
        if p[1] == "days":
            tx = text.strip()
            if not (tx.isdigit() and 1 <= int(tx) <= 3650):
                send(uid, "ابعت رقم صحيح من 1 لـ 3650:"); return True
            tu = int(p[2]); apply_sub(tu, p[3], int(tx)); set_state(uid, None)
            t, kb = sub_card(tu); send(uid, "✅ تم.\n\n" + t, kb); return True
        set_state(uid, None); return True
    if st == "fd:add":
        if uid != ADMIN_ID:
            set_state(uid, None); return True
        parts = text.split()
        try:
            a = datetime.date.fromisoformat(parts[0])
            b = datetime.date.fromisoformat(parts[1]) if len(parts) > 1 else a
            if b < a:
                a, b = b, a
            rngs = fd_ranges_list()
            item = [a.isoformat(), b.isoformat()]
            if item not in rngs:
                rngs.append(item); gput("fd_ranges", json.dumps(rngs))
            set_state(uid, None)
            send(uid, "✅ اتضاف: " + (a.isoformat() if a == b else a.isoformat() + " → " + b.isoformat()))
            t, kb = freedays_view(); send(uid, t, kb); return True
        except Exception:
            send(uid, "الشكل غلط. مثال:\n2026-12-05\nأو\n2026-12-05 2026-12-08"); return True
    if st in ("add:gbans", "add:gmutes", "set:maint"):
        if uid != ADMIN_ID:
            set_state(uid, None); return True
        CTX.owner = 0
        if st == "set:maint":
            gput("maint_msg", text[:300]); set_state(uid, None); CTX.owner = uid
            send(uid, "✅ اتحفظت رسالة الصيانة."); home(uid); return True
    if st == "calc":
        r = calc(text); send(uid, ("🧮 " + r) if r else "عملية غير صحيحة، جرب تاني."); return True
    if st.startswith("add:"):
        key = st[4:]; kind, _, _, has_v = KINDS[key]
        if has_v:
            set_state(uid, f"addv:{key}:{text.strip()}"); send(uid, "تمام، ابعت النص/الرد:"); return True
        c = db()
        for w in text.splitlines():
            w = w.strip()
            if w:
                c.execute("INSERT OR IGNORE INTO items(owner,kind,k,v) VALUES(?,?,?,?)", (OWN(), kind, w.lower() if kind == "banned" else w, ""))
        c.commit(); c.close(); set_state(uid, None); send(uid, "✅ اتضافت."); home(uid); return True
    if st.startswith("addv:"):
        _, key, k = st.split(":", 2)
        kind = KINDS[key][0]
        if kind == "cmd":
            k = k.lstrip("/").lower()
        c = db(); c.execute("REPLACE INTO items(owner,kind,k,v) VALUES(?,?,?,?)", (OWN(), kind, k, text)); c.commit(); c.close()
        set_state(uid, None); send(uid, "✅ اتحفظ."); home(uid); return True
    if st.startswith("set:"):
        k = st[4:]
        if k == "welcome":
            put("welcome", text); send(uid, "✅ اتحفظت رسالة الترحيب.")
        elif k == "bio":
            put("bio", text[:300])
            send(uid, "✅ اتغيرت النبذة. بتظهر للعملاء تحت رسالة الترحيب.")
        elif k == "bc":
            set_state(uid, "bcgo:" + text)
            send(uid, "دي معاينة الإذاعة:\n\n" + text, [[btn("✅ ابعت للكل", "bc_go", "success")], [btn("❌ إلغاء", "home", "danger")]])
            return True
        elif k == "sched":
            try:
                first, body = text.split("\n", 1)
                dt = datetime.datetime.strptime(first.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
                c = db(); c.execute("INSERT INTO sched(owner,at,text) VALUES(?,?,?)", (OWN(), int(dt.timestamp()), body.strip())); c.commit(); c.close()
                send(uid, "✅ اتجدولت.")
            except Exception:
                send(uid, "الشكل غلط. مثال:\n2026-12-01 18:30\nنص الرسالة"); return True
        elif k == "auto":
            try:
                a = text.split("\n", 2)
                mins = max(60, int(a[1].strip()))
                if not owner_admin_of(a[0].strip(), uid):
                    send(uid, "لازم تكون أدمن في الجروب/القناة والبوت كمان أدمن فيها."); return True
                put("auto_chat", a[0].strip()); put("auto_min", mins); put("auto_text", a[2]); put("auto_last", int(time.time()))
                send(uid, f"✅ اتضبط. كل {mins} دقيقة. فعّله من الزر.")
            except Exception:
                send(uid, "الشكل غلط، ابعت 3 سطور زي ما اتطلب."); return True
        set_state(uid, None); home(uid); return True
    return False


# ---------------- customer side ----------------
def register(owner, u):
    c = db()
    new = c.execute("SELECT 1 FROM users WHERE owner=? AND id=?", (owner, u["id"])).fetchone() is None
    if new:
        c.execute("INSERT INTO users VALUES(?,?,?,?,?,0)", (owner, u["id"], u.get("first_name", ""), u.get("username", ""), int(time.time())))
    else:
        c.execute("UPDATE users SET blocked=0 WHERE owner=? AND id=?", (owner, u["id"]))
    c.commit(); c.close()
    return new


def is_muted(uid):
    return any(r["k"] == str(uid) for r in items("muted"))


def is_banned(uid):
    return any(r["k"] == str(uid) for r in items("userban"))


def welcome_text(u):
    t = get("welcome", DEFAULT_WELCOME).replace("{name}", u.get("first_name", ""))
    bio = get("bio")
    return t + ("\n\n" + bio if bio else "")


def owner_exists(o):
    c = db(); r = c.execute("SELECT 1 FROM owners WHERE id=?", (o,)).fetchone(); c.close()
    return r is not None


def customer_flow(owner, m, start=False):
    CTX.owner = owner
    u = m["from"]; uid = u["id"]
    if g_banned(uid) or g_muted(uid) or g_blocked(owner):
        return
    text = m.get("text") or m.get("caption") or ""
    register(owner, u)
    if not flag("enabled", "1"):
        return
    if is_muted(uid) or is_banned(uid):
        return
    if forced_prompt(uid):
        return
    if start:
        return send(uid, welcome_text(u))
    if text.startswith("/game"):
        return api("sendDice", chat_id=uid, emoji="🎲")
    customer_cmds(uid, text)


def handle_message(m):
    chat = m["chat"]
    u = m.get("from", {})
    uid = u.get("id", 0)
    text = m.get("text") or m.get("caption") or ""
    if chat["type"] in ("group", "supergroup"):
        if text.startswith("/link"):
            if owner_admin_of(chat["id"], uid) and owner_exists(uid):
                c = db(); c.execute("REPLACE INTO groups VALUES(?,?)", (chat["id"], uid)); c.commit(); c.close()
                send(chat["id"], "✅ تم ربط الجروب بحسابك. الكلمات الممنوعة وإدارة الميديا والحظر والكتم هتشتغل هنا.")
            else:
                send(chat["id"], "لازم تكون أدمن في الجروب والبوت أدمن فيه، وتكون فتحت البوت وبعتله /start في الخاص.")
            return
        c = db(); g = c.execute("SELECT owner FROM groups WHERE chat=?", (chat["id"],)).fetchone(); c.close()
        if not g:
            return
        owner = g["owner"]; CTX.owner = owner
        if uid == owner:
            return
        if g_banned(uid):
            api("deleteMessage", chat_id=chat["id"], message_id=m["message_id"])
            api("banChatMember", chat_id=chat["id"], user_id=uid)
            return
        if g_muted(uid):
            return
        if is_banned(uid):
            api("deleteMessage", chat_id=chat["id"], message_id=m["message_id"])
            api("banChatMember", chat_id=chat["id"], user_id=uid)
            return
        if flag("enabled", "1") and (is_muted(uid) or violates(m, text)):
            api("deleteMessage", chat_id=chat["id"], message_id=m["message_id"])
            if not is_muted(uid):
                send(chat["id"], f"⚠️ {u.get('first_name','')} الرسالة اتحذفت لأنها مخالفة.")
        return
    if chat["type"] != "private" or not uid:
        return
    print("[msg] private from", uid, flush=True)
    if g_banned(uid) or g_muted(uid):
        return
    if text.startswith("/id"):
        return send(uid, f"رقم الـ ID بتاعك: {uid}")
    parts = text.split()
    cmd = parts[0].split("@")[0] if parts else ""
    if cmd == "/start" and len(parts) > 1 and parts[1].isdigit() and int(parts[1]) != uid and owner_exists(int(parts[1])):
        set_ctx(uid, int(parts[1]))
        return customer_flow(int(parts[1]), m, start=True)
    if cmd in ("/start", "/admin", "/panel"):
        ensure_sub(uid, u.get("first_name", ""), u.get("username", ""))
        cm = closed_msg(uid)
        if cm:
            return send(uid, cm)
        if forced_prompt(uid):
            return
        CTX.owner = uid
        c = db(); c.execute("INSERT OR IGNORE INTO owners VALUES(?,?,?)", (uid, u.get("first_name", ""), int(time.time()))); c.commit(); c.close()
        set_ctx(uid, None); set_state(uid, None)
        return home(uid)
    if get_state(uid) and not closed_msg(uid):
        CTX.owner = uid
        if handle_admin_text(m):
            return
    o = get_ctx(uid)
    if o:
        return customer_flow(o, m)
    send(uid, closed_msg(uid) or "اضغط /start عشان تفتح لوحة التحكم.")


def handle_business_connection(bcn):
    owner = bcn["user"]["id"]
    CTX.owner = owner
    en = 1 if bcn.get("is_enabled", True) else 0
    c = db()
    c.execute("INSERT OR IGNORE INTO owners VALUES(?,?,?)", (owner, bcn["user"].get("first_name", ""), int(time.time())))
    c.execute("REPLACE INTO conns VALUES(?,?,?)", (bcn["id"], owner, en))
    c.commit(); c.close()
    ensure_sub(owner, bcn["user"].get("first_name", ""), bcn["user"].get("username", ""))
    send(owner, "🔔 تم ربط البوت بحساب البزنس." if en else "🔕 تم فصل البوت من حساب البزنس.")


def conn_owner(bc):
    c = db(); r = c.execute("SELECT owner,enabled FROM conns WHERE bc=?", (bc,)).fetchone(); c.close()
    return (r["owner"], r["enabled"]) if r else (None, 0)


def handle_business_message(m, edited=False):
    bc = m["business_connection_id"]
    owner, en = conn_owner(bc)
    if not owner or not en or g_blocked(owner):
        return
    CTX.owner = owner
    chat = m["chat"]["id"]
    u = m.get("from", {})
    uid = u.get("id", 0)
    text = m.get("text") or m.get("caption") or ""
    c = db()
    if uid == owner:
        c.execute("REPLACE INTO bmsgs VALUES(?,?,?,?,?,?)", (bc, chat, m["message_id"], 0, text, int(time.time())))
        c.commit(); c.close(); return
    if edited:
        old = c.execute("SELECT text FROM bmsgs WHERE bc=? AND chat=? AND mid=?", (bc, chat, m["message_id"])).fetchone()
        c.execute("REPLACE INTO bmsgs VALUES(?,?,?,?,?,?)", (bc, chat, m["message_id"], uid, text, int(time.time())))
        c.commit(); c.close()
        if flag("watch"):
            send(owner, f"✏️ {u.get('first_name','')} ({uid}) عدّل رسالة\nقبل: {old['text'] if old else '(غير مسجلة)'}\nبعد: {text}")
        return
    c.execute("REPLACE INTO bmsgs VALUES(?,?,?,?,?,?)", (bc, chat, m["message_id"], uid, text, int(time.time())))
    c.commit(); c.close()
    if not flag("enabled", "1") or g_muted(uid):
        return
    if g_banned(uid):
        api("deleteBusinessMessages", business_connection_id=bc, message_ids=[m["message_id"]])
        return
    new = register(owner, u)
    if is_muted(uid) or is_banned(uid) or violates(m, text):
        api("deleteBusinessMessages", business_connection_id=bc, message_ids=[m["message_id"]])
        return
    if new:
        send(chat, welcome_text(u), bc=bc)
        return
    customer_cmds(uid, text, bc=bc, chat=chat)


def handle_deleted_business(d):
    bc = d["business_connection_id"]; chat = d["chat"]["id"]
    owner, en = conn_owner(bc)
    if not owner or not en:
        return
    CTX.owner = owner
    if not flag("watch"):
        return
    c = db()
    for mid in d.get("message_ids", []):
        r = c.execute("SELECT uid,text FROM bmsgs WHERE bc=? AND chat=? AND mid=?", (bc, chat, mid)).fetchone()
        if r and r["uid"]:
            send(owner, f"🗑 عميل ({r['uid']}) حذف رسالة:\n{r['text'] or '(ميديا بدون نص)'}")
    c.close()


# ---------------- background jobs ----------------
def jobs():
    while True:
        try:
            now = int(time.time())
            fd_settle()
            c = db()
            for r in c.execute("SELECT id,owner,text FROM sched WHERE done=0 AND at<=?", (now,)).fetchall():
                c.execute("UPDATE sched SET done=1 WHERE id=?", (r["id"],))
                c.commit()
                threading.Thread(target=do_broadcast, args=(r["owner"], r["text"]), daemon=True).start()
            c.execute("DELETE FROM bmsgs WHERE ts<?", (now - 3 * 86400,)); c.commit()
            owners = [x["owner"] for x in c.execute("SELECT owner FROM settings WHERE k='auto_on' AND v='1'").fetchall()]
            c.close()
            for o in owners:
                CTX.owner = o
                if get("auto_chat") and get("auto_text"):
                    last = int(get("auto_last", "0") or 0)
                    if now - last >= max(60, int(get("auto_min", "60"))) * 60:
                        put("auto_last", now)
                        api("sendMessage", chat_id=get("auto_chat"), text=get("auto_text"))
        except Exception as e:
            print("jobs error", e, flush=True)
        time.sleep(30)


def main():
    global BOT_USERNAME
    init()
    fd_settle()
    api("deleteWebhook")
    BOT_USERNAME = api("getMe").get("result", {}).get("username", "")
    api("setMyCommands", commands=[{"command": "start", "description": "ابدأ"}, {"command": "id", "description": "رقم الـ ID"}])
    threading.Thread(target=jobs, daemon=True).start()
    offset = 0
    allowed = ["message", "callback_query", "business_connection", "business_message",
               "edited_business_message", "deleted_business_messages"]
    while True:
        r = api("getUpdates", offset=offset, timeout=50, allowed_updates=allowed)
        for up in r.get("result", []):
            offset = up["update_id"] + 1
            try:
                if "callback_query" in up:
                    handle_callback(up["callback_query"])
                elif "message" in up:
                    handle_message(up["message"])
                elif "business_connection" in up:
                    handle_business_connection(up["business_connection"])
                elif "business_message" in up:
                    handle_business_message(up["business_message"])
                elif "edited_business_message" in up:
                    handle_business_message(up["edited_business_message"], True)
                elif "deleted_business_messages" in up:
                    handle_deleted_business(up["deleted_business_messages"])
            except Exception as e:
                print("handler error", repr(e), flush=True)
        if not r.get("ok"):
            time.sleep(3)


if __name__ == "__main__":
    main()
