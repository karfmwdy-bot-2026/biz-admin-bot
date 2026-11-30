import os, json, time, ast, operator, sqlite3, threading, datetime, requests

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ADMIN_ID = int(os.environ.get("ADMIN_ID", "8455955053"))
API = f"https://api.telegram.org/bot{TOKEN}/"
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "biz.db")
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
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, username TEXT, joined INTEGER, blocked INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, k TEXT, v TEXT, UNIQUE(kind,k));
    CREATE TABLE IF NOT EXISTS state(uid INTEGER PRIMARY KEY, st TEXT);
    CREATE TABLE IF NOT EXISTS bmsgs(bc TEXT, chat INTEGER, mid INTEGER, uid INTEGER, text TEXT, ts INTEGER, PRIMARY KEY(bc,chat,mid));
    CREATE TABLE IF NOT EXISTS sched(id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, text TEXT, done INTEGER DEFAULT 0);
    """)
    c.commit(); c.close()


def get(k, d=""):
    c = db(); r = c.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone(); c.close()
    return r["v"] if r else d


def put(k, v):
    c = db(); c.execute("REPLACE INTO settings VALUES(?,?)", (k, str(v))); c.commit(); c.close()


def flag(k, d="0"):
    return get(k, d) == "1"


def items(kind):
    c = db(); r = c.execute("SELECT id,k,v FROM items WHERE kind=? ORDER BY id", (kind,)).fetchall(); c.close()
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
        for key, label, st in row:
            t = label + ICON
            if key == "forced":
                t = label + (" ✅" if get("forced_ch") else " ❌")
            if key == "toggle":
                t = label + (" 🟢" if flag("enabled", "1") else " ⛔")
            if key == "watch":
                t = label + (" ✅" if flag("watch") else " ❌")
            r.append(btn(t, "m:" + key, style_of(key, st)))
        kb.append(r)
    return kb


def header():
    bc = get("bc_id")
    link = "🔔 متصل" if bc and flag("bc_on", "1") else "🔕 غير متصل (اربط البوت من إعدادات تيليجرام بزنس)"
    return f"حالة الربط: {link}\n💎 الصلاحية: نسخة خاصة بدون اشتراك\n\n💬 اختر من القائمة"


def home(chat, mid=None):
    if mid:
        edit(chat, mid, header(), main_kb())
    else:
        send(chat, header(), main_kb())


BACK = [[btn("⬅️ رجوع", "home", "primary")]]

DEFAULT_WELCOME = "أهلاً بيك {name} 👋\nاكتب سؤالك أو اختار من القايمة."

KINDS = {
    "replies": ("reply", "💬 إدارة الردود", "ابعت الكلمة اللي لما العميل يكتبها البوت يرد", True),
    "cmds": ("cmd", "⌨️ تخصيص الأوامر", "ابعت اسم الأمر (بدون /)", True),
    "codes": ("code", "🔢 أكواد التحويل", "ابعت اسم الكود (مثال: فودافون كاش)", True),
    "methods": ("method", "🏦 طرق التحويل", "ابعت اسم الطريقة (مثال: انستا باي)", True),
    "banned": ("banned", "🚫 الكلمات الممنوعة", "ابعت الكلمة الممنوعة (أو أكتر، كل واحدة في سطر)", False),
    "muted": ("muted", "🔇 المكتومين", "ابعت رقم ID العميل اللي عاوز تكتمه", False),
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
    if kind == "userban":
        t += "المحظور البوت مبيرد عليه خالص، وبيتطرد من الجروبات اللي البوت أدمن فيها.\n\n"
    if kind == "cmd":
        pass
    t += "\n".join(("• " + r["k"] + ((" ← " + r["v"][:40]) if has_v else "")) for r in rows) or "لا يوجد بعد."
    kb = [[btn("➕ إضافة", "add:" + key, "success")]]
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
    c = db(); r = [x["id"] for x in c.execute("SELECT id FROM users WHERE blocked=0")]; c.close()
    return r


def do_broadcast(text):
    ok = fail = 0
    for uid in customers():
        r = api("sendMessage", chat_id=uid, text=text)
        if r.get("ok"):
            ok += 1
        else:
            fail += 1
            if r.get("error_code") in (403, 400):
                c = db(); c.execute("UPDATE users SET blocked=1 WHERE id=?", (uid,)); c.commit(); c.close()
        time.sleep(0.05)
    send(ADMIN_ID, f"✅ الإذاعة خلصت\nوصلت: {ok}\nفشلت: {fail}")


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


def is_forced_ok(uid):
    ch = get("forced_ch")
    if not ch or uid == ADMIN_ID:
        return True
    r = api("getChatMember", chat_id=ch, user_id=uid)
    return r.get("ok") and r["result"]["status"] in ("member", "administrator", "creator", "restricted")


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
    if key == "forced":
        ch = get("forced_ch")
        t = "📌 الاشتراك الإجباري\nالقناة الحالية: " + (ch or "غير محددة") + "\nالبوت لازم يكون أدمن في القناة."
        kb = [[btn("✏️ تحديد القناة", "set:forced", "primary")]]
        if ch:
            kb.append([btn("❌ إلغاء الاشتراك الإجباري", "clr:forced", "danger")])
        return edit(chat, mid, t, kb + BACK)
    if key == "welcome":
        t = "رسالة الترحيب الحالية:\n\n" + get("welcome", DEFAULT_WELCOME) + "\n\n(استخدم {name} لاسم العميل)"
        return edit(chat, mid, t, [[btn("✏️ تعديل", "set:welcome", "primary")]] + BACK)
    if key == "calc":
        set_state(ADMIN_ID, "calc")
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
            with open(DB, "rb") as f:
                requests.post(API + "sendDocument", data={"chat_id": chat, "caption": "💾 نسخة احتياطية " + datetime.datetime.now(TZ).strftime("%Y-%m-%d %H:%M")},
                              files={"document": ("biz-backup.db", f)}, timeout=120)
        except Exception as e:
            send(chat, "فشل النسخ: " + str(e))
        return
    if key == "sched":
        c = db(); rows = c.execute("SELECT id,at,text FROM sched WHERE done=0 ORDER BY at").fetchall(); c.close()
        t = "⏰ الرسائل المجدولة (بتوقيت القاهرة)\n\n" + "\n".join(
            f"• {datetime.datetime.fromtimestamp(r['at'], TZ).strftime('%Y-%m-%d %H:%M')}: {r['text'][:30]}" for r in rows) if rows else "⏰ الرسائل المجدولة\n\nلا يوجد."
        kb = [[btn("➕ جدولة رسالة", "set:sched", "success")]]
        for r in rows:
            kb.append([btn(f"🗑 #{r['id']}", f"delsch:{r['id']}", "danger")])
        return edit(chat, mid, t, kb + BACK)
    if key == "acct":
        me = api("getMe").get("result", {})
        c = db(); n = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]; b = c.execute("SELECT COUNT(*) n FROM users WHERE blocked=1").fetchone()["n"]
        d = c.execute("SELECT COUNT(*) n FROM users WHERE joined>?", (int(time.time()) - 86400,)).fetchone()["n"]; c.close()
        t = (f"⚙️ إعدادات الحساب\nالبوت: @{me.get('username','')}\nالأدمن: {ADMIN_ID}\n"
             f"ربط البزنس: {'متصل' if get('bc_id') and flag('bc_on','1') else 'غير متصل'}\n"
             f"العملاء: {n}\nجدد آخر 24 ساعة: {d}\nحاجبين البوت: {b}\nالبوت: {'مفعّل' if flag('enabled','1') else 'معطّل'}")
        return edit(chat, mid, t, BACK)
    if key == "admin":
        on = flag("enabled", "1")
        t = (f"👑 لوحة الأدمن\nالأدمن: {ADMIN_ID}\nالبوت: {'مفعّل' if on else 'معطّل'}\n"
             f"رصد الحذف والتعديل: {'شغال' if flag('watch') else 'واقف'}\n"
             f"الاشتراك الإجباري: {get('forced_ch') or 'غير مفعّل'}\n"
             f"النشر التلقائي: {'شغال' if flag('auto_on') else 'واقف'}\n"
             f"العملاء: {len(customers())} | محظورين: {len(items('userban'))} | مكتومين: {len(items('muted'))}")
        kb = [[btn("⛔ حظر / فك حظر", "m:bans", "danger"), btn("🔇 كتم / فك كتم", "m:muted", "primary")],
              [btn("🟢 تشغيل البوت" if not on else "⛔ إيقاف البوت", "adm_toggle", "success" if not on else "danger")],
              [btn("📊 الإحصائيات", "m:acct", "primary"), btn("🔄 تحديث", "m:admin", "success")]]
        return edit(chat, mid, t, kb + BACK)
    if key == "sub":
        return edit(chat, mid, "💎 الاشتراك\nدي نسخة خاصة بيك، مفيش اشتراك ولا مدة تجربة.", BACK)
    if key == "games":
        kb = [[btn(e, "dice:" + e) for e in ("🎲", "🎯", "🏀")], [btn(e, "dice:" + e) for e in ("⚽", "🎳", "🎰")]]
        return edit(chat, mid, "🎮 الألعاب\nاختار لعبة وهتتبعتلك هنا. العملاء يقدروا يكتبوا /game:", kb + BACK)
    if key == "bio":
        return edit(chat, mid, "📝 النبذة الحالية للبوت: " + (get("bio") or "غير محددة") + "\nاضغط لتغييرها (حتى 120 حرف):",
                    [[btn("✏️ تغيير النبذة", "set:bio", "primary")]] + BACK)
    if key == "wipe":
        kb = [[btn("⚠️ أيوه امسح", "wipe_go", "danger"), btn("إلغاء", "home", "primary")]]
        return edit(chat, mid, "🗑 مسح رسائل العملاء\nهيتمسح كل رسائل العملاء اللي البوت سجلها في شات البزنس (آخر 48 ساعة تقريباً بحسب حدود تيليجرام). متأكد؟", kb)
    if key == "auto":
        on = flag("auto_on")
        t = (f"🔁 النشر التلقائي\nالحالة: {'شغال' if on else 'واقف'}\nالوجهة: {get('auto_chat') or 'غير محددة'}\n"
             f"كل: {get('auto_min') or '-'} دقيقة\nالنص: {get('auto_text')[:80] or '-'}\n\n"
             "للجروب/القناة بتاعتك بس، والبوت لازم يكون أدمن. أقل فاصل 30 دقيقة.")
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
    "forced": "ابعت يوزر القناة (مثال @mychannel) أو رقمها:",
    "welcome": "ابعت رسالة الترحيب الجديدة (تقدر تكتب {name} لاسم العميل):",
    "bc": "ابعت نص الإذاعة دلوقتي:",
    "bio": "ابعت النبذة الجديدة (حتى 120 حرف):",
    "sched": "ابعت السطر الأول بالتاريخ والوقت بتوقيت القاهرة بالشكل ده: 2026-12-01 18:30\nوتحته في سطر جديد نص الرسالة:",
    "auto": "ابعت 3 سطور:\n1) يوزر/ID الجروب أو القناة بتاعتك\n2) الفاصل بالدقايق (30 أو أكتر)\n3) نص الإعلان (ممكن يكمل على أكتر من سطر)",
}


def handle_callback(cb):
    uid = cb["from"]["id"]
    chat = cb["message"]["chat"]["id"]
    mid = cb["message"]["message_id"]
    api("answerCallbackQuery", callback_query_id=cb["id"])
    if uid != ADMIN_ID:
        return
    d = cb["data"]
    if d == "home":
        set_state(uid, None); return home(chat, mid)
    if d.startswith("m:"):
        set_state(uid, None); return show(chat, mid, d[2:])
    if d.startswith("add:"):
        key = d[4:]; set_state(uid, "add:" + key)
        return edit(chat, mid, KINDS[key][2] + ":", BACK)
    if d.startswith("del:"):
        _, key, i = d.split(":")
        c = db(); c.execute("DELETE FROM items WHERE id=?", (int(i),)); c.commit(); c.close()
        return show_list(chat, mid, key)
    if d.startswith("set:"):
        k = d[4:]; set_state(uid, "set:" + k); return edit(chat, mid, PROMPTS[k], BACK)
    if d == "clr:forced":
        put("forced_ch", ""); return show(chat, mid, "forced")
    if d.startswith("mt:"):
        k = d[3:]; put(k, "0" if flag(k) else "1"); return edit(chat, mid, "🎞 إدارة الميديا", media_kb())
    if d.startswith("delsch:"):
        c = db(); c.execute("DELETE FROM sched WHERE id=?", (int(d[7:]),)); c.commit(); c.close()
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
            threading.Thread(target=do_broadcast, args=(st[5:],), daemon=True).start()


def wipe_customers():
    c = db()
    rows = c.execute("SELECT bc,chat,mid FROM bmsgs WHERE uid<>? ORDER BY bc,chat", (0,)).fetchall()
    conn = get("bc_user")
    n = 0
    groups = {}
    for r in rows:
        groups.setdefault(r["bc"], []).append(r["mid"])
    for bc, ids in groups.items():
        for i in range(0, len(ids), 100):
            r = api("deleteBusinessMessages", business_connection_id=bc, message_ids=ids[i:i + 100])
            if r.get("ok"):
                n += len(ids[i:i + 100])
    c.execute("DELETE FROM bmsgs WHERE uid<>?", (0,)); c.commit(); c.close()
    return n


def handle_admin_text(m):
    uid = m["from"]["id"]
    text = m.get("text", "")
    st = get_state(uid)
    if not st:
        return False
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
                c.execute("INSERT OR IGNORE INTO items(kind,k,v) VALUES(?,?,?)", (kind, w.lower() if kind == "banned" else w, ""))
        c.commit(); c.close(); set_state(uid, None); send(uid, "✅ اتضافت."); home(uid); return True
    if st.startswith("addv:"):
        _, key, k = st.split(":", 2)
        kind = KINDS[key][0]
        if kind == "cmd":
            k = k.lstrip("/").lower()
        c = db(); c.execute("REPLACE INTO items(kind,k,v) VALUES(?,?,?)", (kind, k, text)); c.commit(); c.close()
        set_state(uid, None); send(uid, "✅ اتحفظ."); home(uid); return True
    if st.startswith("set:"):
        k = st[4:]
        if k == "welcome":
            put("welcome", text); send(uid, "✅ اتحفظت رسالة الترحيب.")
        elif k == "forced":
            ch = text.strip()
            r = api("getChat", chat_id=ch)
            if r.get("ok"):
                put("forced_ch", ch); send(uid, "✅ اتفعل الاشتراك الإجباري على " + ch)
            else:
                send(uid, "مقدرتش أوصل للقناة دي. تأكد إن البوت أدمن فيها واليوزر صح."); return True
        elif k == "bio":
            put("bio", text[:120]); api("setMyShortDescription", short_description=text[:120]); api("setMyDescription", description=text[:512])
            send(uid, "✅ اتغيرت النبذة.")
        elif k == "bc":
            set_state(uid, "bcgo:" + text)
            send(uid, "دي معاينة الإذاعة:\n\n" + text, [[btn("✅ ابعت للكل", "bc_go", "success")], [btn("❌ إلغاء", "home", "danger")]])
            return True
        elif k == "sched":
            try:
                first, body = text.split("\n", 1)
                dt = datetime.datetime.strptime(first.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
                c = db(); c.execute("INSERT INTO sched(at,text) VALUES(?,?)", (int(dt.timestamp()), body.strip())); c.commit(); c.close()
                send(uid, "✅ اتجدولت.")
            except Exception:
                send(uid, "الشكل غلط. مثال:\n2026-12-01 18:30\nنص الرسالة"); return True
        elif k == "auto":
            try:
                a = text.split("\n", 2)
                mins = max(30, int(a[1].strip()))
                if not api("getChat", chat_id=a[0].strip()).get("ok"):
                    send(uid, "مقدرتش أوصل للجروب/القناة. اتأكد إن البوت أدمن فيها."); return True
                put("auto_chat", a[0].strip()); put("auto_min", mins); put("auto_text", a[2]); put("auto_last", int(time.time()))
                send(uid, f"✅ اتضبط. كل {mins} دقيقة. فعّله من الزر.")
            except Exception:
                send(uid, "الشكل غلط، ابعت 3 سطور زي ما اتطلب."); return True
        set_state(uid, None); home(uid); return True
    return False


# ---------------- customer side ----------------
def register(u):
    c = db()
    new = c.execute("SELECT 1 FROM users WHERE id=?", (u["id"],)).fetchone() is None
    if new:
        c.execute("INSERT INTO users VALUES(?,?,?,?,0)", (u["id"], u.get("first_name", ""), u.get("username", ""), int(time.time())))
    else:
        c.execute("UPDATE users SET blocked=0 WHERE id=?", (u["id"],))
    c.commit(); c.close()
    return new


def is_muted(uid):
    return any(r["k"] == str(uid) for r in items("muted"))


def is_banned(uid):
    return any(r["k"] == str(uid) for r in items("userban"))


def handle_message(m):
    chat = m["chat"]
    u = m.get("from", {})
    uid = u.get("id", 0)
    text = m.get("text") or m.get("caption") or ""
    if chat["type"] in ("group", "supergroup"):
        if uid != ADMIN_ID and is_banned(uid):
            api("deleteMessage", chat_id=chat["id"], message_id=m["message_id"])
            api("banChatMember", chat_id=chat["id"], user_id=uid)
            return
        if uid != ADMIN_ID and flag("enabled", "1") and (is_muted(uid) or violates(m, text)):
            api("deleteMessage", chat_id=chat["id"], message_id=m["message_id"])
            if not is_muted(uid):
                send(chat["id"], f"⚠️ {u.get('first_name','')} الرسالة اتحذفت لأنها مخالفة.")
        return
    if chat["type"] != "private":
        return
    print("[msg] private from", uid, u.get("username", ""), "admin" if uid == ADMIN_ID else "customer", flush=True)
    if text.startswith("/id"):
        send(uid, f"رقم الـ ID بتاعك: {uid}")
        return
    if uid == ADMIN_ID:
        if text.startswith("/start") or text.startswith("/admin"):
            set_state(uid, None); return home(uid)
        if handle_admin_text(m):
            return
    new = register(u)
    if not flag("enabled", "1") and uid != ADMIN_ID:
        return
    if is_muted(uid) or is_banned(uid):
        return
    if not is_forced_ok(uid):
        ch = get("forced_ch")
        link = "https://t.me/" + ch.lstrip("@") if ch.startswith("@") else None
        kb = [[{"text": "📢 اشترك في القناة", "url": link}]] if link else None
        send(uid, "لازم تشترك في القناة الأول عشان تكمل، وبعدين ابعت /start.", kb)
        return
    if text.startswith("/start"):
        return send(uid, get("welcome", DEFAULT_WELCOME).replace("{name}", u.get("first_name", "")))
    if text.startswith("/game"):
        return api("sendDice", chat_id=uid, emoji="🎲")
    customer_cmds(uid, text)


def handle_business_connection(bcn):
    put("bc_id", bcn["id"]); put("bc_user", bcn["user"]["id"]); put("bc_on", "1" if bcn.get("is_enabled", True) else "0")
    send(ADMIN_ID, "🔔 تم ربط البوت بحساب البزنس." if bcn.get("is_enabled", True) else "🔕 تم فصل البوت من حساب البزنس.")


def handle_business_message(m, edited=False):
    bc = m["business_connection_id"]
    chat = m["chat"]["id"]
    u = m.get("from", {})
    uid = u.get("id", 0)
    text = m.get("text") or m.get("caption") or ""
    owner = int(get("bc_user", "0") or 0)
    c = db()
    if uid == owner:
        c.execute("REPLACE INTO bmsgs VALUES(?,?,?,?,?,?)", (bc, chat, m["message_id"], 0, text, int(time.time())))
        c.commit(); c.close(); return
    if edited:
        old = c.execute("SELECT text FROM bmsgs WHERE bc=? AND chat=? AND mid=?", (bc, chat, m["message_id"])).fetchone()
        c.execute("REPLACE INTO bmsgs VALUES(?,?,?,?,?,?)", (bc, chat, m["message_id"], uid, text, int(time.time())))
        c.commit(); c.close()
        if flag("watch"):
            send(ADMIN_ID, f"✏️ {u.get('first_name','')} ({uid}) عدّل رسالة\nقبل: {old['text'] if old else '(غير مسجلة)'}\nبعد: {text}")
        return
    c.execute("REPLACE INTO bmsgs VALUES(?,?,?,?,?,?)", (bc, chat, m["message_id"], uid, text, int(time.time())))
    c.commit(); c.close()
    if not flag("enabled", "1"):
        return
    new = register(u)
    if is_muted(uid) or is_banned(uid) or violates(m, text):
        api("deleteBusinessMessages", business_connection_id=bc, message_ids=[m["message_id"]])
        return
    if new and get("welcome", DEFAULT_WELCOME):
        send(chat, get("welcome", DEFAULT_WELCOME).replace("{name}", u.get("first_name", "")), bc=bc)
        return
    customer_cmds(uid, text, bc=bc, chat=chat)


def handle_deleted_business(d):
    if not flag("watch"):
        return
    bc = d["business_connection_id"]; chat = d["chat"]["id"]
    c = db()
    for mid in d.get("message_ids", []):
        r = c.execute("SELECT uid,text FROM bmsgs WHERE bc=? AND chat=? AND mid=?", (bc, chat, mid)).fetchone()
        if r and r["uid"]:
            send(ADMIN_ID, f"🗑 عميل ({r['uid']}) حذف رسالة:\n{r['text'] or '(ميديا بدون نص)'}")
    c.close()


# ---------------- background jobs ----------------
def jobs():
    while True:
        try:
            now = int(time.time())
            c = db()
            for r in c.execute("SELECT id,text FROM sched WHERE done=0 AND at<=?", (now,)).fetchall():
                c.execute("UPDATE sched SET done=1 WHERE id=?", (r["id"],))
                c.commit()
                threading.Thread(target=do_broadcast, args=(r["text"],), daemon=True).start()
            c.execute("DELETE FROM bmsgs WHERE ts<?", (now - 3 * 86400,)); c.commit(); c.close()
            if flag("auto_on") and get("auto_chat") and get("auto_text"):
                last = int(get("auto_last", "0") or 0)
                if now - last >= int(get("auto_min", "60")) * 60:
                    put("auto_last", now)
                    api("sendMessage", chat_id=get("auto_chat"), text=get("auto_text"))
        except Exception as e:
            print("jobs error", e)
        time.sleep(30)


def main():
    init()
    api("deleteWebhook")
    api("setMyCommands", commands=[{"command": "start", "description": "ابدأ"}])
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
                print("handler error", repr(e))
        if not r.get("ok"):
            time.sleep(3)


if __name__ == "__main__":
    main()
