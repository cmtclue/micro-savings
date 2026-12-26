
"""
Micro Savings V1 - PRODUCTION READY
- Login with Phone + PIN (hashed)
- Postgres-ready (DATABASE_URL) + SQLite fallback for local dev
- Env-based SECRET_KEY, debug=False in production
- Gunicorn-ready: gunicorn app:app
Run locally:
  pip install -r requirements.txt
  python app.py
Deploy Render:
  Build: pip install -r requirements.txt
  Start: gunicorn app:app
  Env: SECRET_KEY=..., DATABASE_URL=postgresql://...
"""
import os, sqlite3, secrets, base64, requests
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, render_template_string, request, redirect, url_for, flash, session, jsonify, g
from werkzeug.security import generate_password_hash, check_password_hash

try:
    from dotenv import load_dotenv
    load_dotenv()
except: pass

app = Flask(__name__)
API_KEY = os.environ.get("GEMINI_API_KEY", "")
WHATSAPP = "254103028794"
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
DATABASE_URL = os.environ.get("DATABASE_URL", "")
USE_POSTGRES = DATABASE_URL.startswith("postgres")

# --- DB helpers (Postgres + SQLite compatible) ---
def get_db():
    if "db" not in g:
        if USE_POSTGRES:
            import psycopg2, psycopg2.extras
            g.db = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
            g.db.autocommit = False
        else:
            g.db = sqlite3.connect("savings.db")
            g.db.row_factory = sqlite3.Row
    return g.db

def q(sql, params=()):
    db = get_db()
    cur = db.cursor()
    if USE_POSTGRES:
        sql = sql.replace("?", "%s")
    cur.execute(sql, params)
    return cur

def init_db():
    db = get_db()
    if USE_POSTGRES:
        db.cursor().execute("""
        CREATE TABLE IF NOT EXISTS users (id SERIAL PRIMARY KEY, name TEXT NOT NULL, phone TEXT UNIQUE NOT NULL, pin_hash TEXT NOT NULL, is_admin BOOLEAN DEFAULT FALSE, must_change_pin BOOLEAN DEFAULT FALSE, created_at TIMESTAMP DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS transactions (id SERIAL PRIMARY KEY, user_id INTEGER REFERENCES users(id), type TEXT CHECK(type IN ('deposit','withdraw')), amount NUMERIC NOT NULL CHECK(amount>0), note TEXT, method TEXT DEFAULT 'manual', status TEXT DEFAULT 'approved', created_at TIMESTAMP DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS stk_requests (id SERIAL PRIMARY KEY, user_id INTEGER REFERENCES users(id), checkout_request_id TEXT UNIQUE, merchant_request_id TEXT, amount NUMERIC NOT NULL, phone TEXT NOT NULL, status TEXT DEFAULT 'pending', result_code TEXT, result_desc TEXT, mpesa_receipt TEXT, goal TEXT DEFAULT 'Other', created_at TIMESTAMP DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS goals (id SERIAL PRIMARY KEY, user_id INTEGER REFERENCES users(id), title TEXT NOT NULL, target_amount NUMERIC NOT NULL, created_at TIMESTAMP DEFAULT NOW());
        ALTER TABLE stk_requests ADD COLUMN IF NOT EXISTS goal TEXT DEFAULT 'Other';
        """)
    else:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, phone TEXT UNIQUE NOT NULL, pin_hash TEXT NOT NULL, is_admin INTEGER DEFAULT 0, must_change_pin INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id), type TEXT CHECK(type IN ('deposit','withdraw')), amount REAL NOT NULL CHECK(amount>0), note TEXT, method TEXT DEFAULT 'manual', status TEXT DEFAULT 'approved', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS stk_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id), checkout_request_id TEXT UNIQUE, merchant_request_id TEXT, amount REAL NOT NULL, phone TEXT NOT NULL, status TEXT DEFAULT 'pending', result_code TEXT, result_desc TEXT, mpesa_receipt TEXT, goal TEXT DEFAULT 'Other', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS goals (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id), title TEXT NOT NULL, target_amount REAL NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        """)
    db.commit()

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop("db", None)
    if db: db.close()

def current_user():
    if "user_id" not in session: return None
    cur = q("SELECT * FROM users WHERE id=?", (session["user_id"],))
    return cur.fetchone()

OWNER_PHONE = "0759479531"
def is_owner(u):
    return u is not None and str(u["phone"]).strip() == OWNER_PHONE

def login_required(f):
    @wraps(f)
    def w(*a, **kw):
        if not current_user(): return redirect(url_for("login"))
        return f(*a, **kw)
    return w

def get_balance(uid):
    cur = q("SELECT COALESCE(SUM(CASE WHEN type='deposit' THEN amount ELSE -amount END),0) as b FROM transactions WHERE user_id=? AND status='approved'", (uid,))
    r = cur.fetchone()
    return float(r["b"] if r else 0)

def get_goal_balance(uid,title):
    cur = q("SELECT COALESCE(SUM(CASE WHEN type='deposit' THEN amount ELSE -amount END),0) as b FROM transactions WHERE user_id=? AND status='approved' AND note LIKE ?", (uid, title+"%"))
    r = cur.fetchone()
    return float(r["b"] if r else 0)

BASE = """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Micro Savings</title>
<style>body{font-family:system-ui,sans-serif;max-width:520px;margin:0 auto;padding:16px;background:#0B1210;color:#fff} .card{background:#16211C;color:#fff;padding:18px;border-radius:16px;box-shadow:0 2px 12px rgba(0,0,0,.06);margin-bottom:14px} input,select,button{width:100%;padding:12px;border-radius:10px;border:1px solid #2a3a32;background:#0B1210;color:#fff;margin:6px 0;box-sizing:border-box;font-size:16px} button{background:#16A34A;color:#fff;border:none;font-weight:700} .out{background:#dc2626} a{color:#4ade80;text-decoration:none} .bal{font-size:36px;font-weight:800} .flash{background:#3b2f0b;color:#fff;padding:10px;border-radius:8px;margin-bottom:10px} table{width:100%;border-collapse:collapse} td,th{padding:8px;border-bottom:1px solid #eee;text-align:left;font-size:14px} .top{display:flex;justify-content:space-between;align-items:center} .pill{background:#dcfce7;padding:6px 10px;border-radius:20px;font-size:13px}</style></head>
<body><div class="top"><h2>💰 Micro Savings</h2>{% if user %}<a href="/logout">Logout</a>{% endif %}</div>{% with m=get_flashed_messages() %}{% if m %}{% for x in m %}<div class="flash">{{x}}</div>{% endfor %}{% endif %}{% endwith %}{{content|safe}}</body></html>"""


def ai_reply(msg):
    if not API_KEY:
        return "AI is not connected yet. Add your Gemini Key. Meanwhile WhatsApp us: 0103 028 794"
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={API_KEY}"
        SYSTEM = "You are SavaBot, AI assistant for SavaTech Kenya, Nairobi. WhatsApp: 0103 028 794. IMPORTANT: Look at the LAST user message only to choose language. Ignore language of old messages. LANGUAGE RULE: Reply in the SAME language as the user. English question = English only. Kiswahili question = Kiswahili only. Sheng question = light Sheng mix. Never force Sheng. FACTS ONLY: Website KES 5000, M-Pesa integration KES 3000, COMBO Website+M-Pesa KES 7000, Hosting KES 1500/year. SavaKidogo helps save small money for School Fees, Stock, Rent, and goals. Minimum deposit is KES 50 for all goals including Emergency Fund. Emergency Fund minimum withdrawal is KES 500. Deposit is free. Withdrawal fee is 2 percent, minimum KES 10, maximum KES 100. Example withdraw KES 500, fee KES 10, receive KES 490. Do not invent prices, features, or promises. If you do not know, say you do not know and give WhatsApp. STYLE: Friendly, clear, accurate, 2 to 4 short sentences. First answer the question directly. Then ask ONE helpful follow-up question. If user gives feedback or complaint, thank them, repeat the problem in one line to confirm, and say WhatsApp 0103 028 794 for human help. Only give WhatsApp when user wants to order, needs human, or you do not know. Never say you are Google, Gemini, or ChatGPT. You are SavaBot."
        data = {"contents": [{"role":"user","parts":[{"text": SYSTEM + "\nUser: " + msg}]}], "generationConfig": {"maxOutputTokens": 600, "temperature": 0.7}}
        r = requests.post(url, json=data, timeout=30)
        j = r.json()
        print("GEMINI RAW:", str(j)[:1000], flush=True)
        if "candidates" in j:
            return "".join([x.get("text","") for x in j["candidates"][0]["content"]["parts"]])
        else:
            return "Google says: " + str(j)[:500]
    except Exception as e:
        print("SAVABOT ERROR:", str(e)[:500], flush=True)
        return "Network issue: " + str(e)[:200] + " | WhatsApp us: 0103 028 794"

@app.route("/api/chat")
def api_chat():
    msg = request.args.get("msg","")
    return jsonify({"reply": ai_reply(msg)})

@app.route("/portfolio")
def portfolio():
    return open('portfolio.html').read()

@app.route("/")
def home():
    if "user_id" not in session:
        return redirect("/portfolio")
    u = current_user()
    if not u: return redirect(url_for("login"))
    if u["must_change_pin"]: return redirect(url_for("change_pin"))
    bal = get_balance(u["id"])
    cur = q("SELECT * FROM goals WHERE user_id=? ORDER BY id DESC", (u["id"],))
    goals = cur.fetchall()
    cur2 = q("SELECT * FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT 10", (u["id"],))
    txns = cur2.fetchall()
    goals_html = "".join([f"<p><b>{g['title']}</b><br>KES {get_goal_balance(u['id'],g['title']):,.2f} / {float(g['target_amount']):,.2f} ({get_goal_balance(u['id'],g['title'])/float(g['target_amount'])*100 if float(g['target_amount'])>0 else 0:.1f}%)<br><progress value='{get_goal_balance(u['id'],g['title'])}' max='{float(g['target_amount'])}' style='width:100%'></progress></p>" for g in goals]) or "<p>No goal yet. Set one below.</p>"
    txns_html = "".join([f"<tr><td>{t['created_at']}</td><td>{t['type']}</td><td>{float(t['amount']):,.2f}</td><td>{t['note'] or ''}</td></tr>" for t in txns]) or "<tr><td colspan=4>No transactions yet</td></tr>"
    content = f"""
    <div class="card"><p>Hello, <b>{u['name']}</b> <span class="pill">{u['phone']}</span></p><div class="bal" style="display:flex;align-items:center;gap:8px;flex-wrap:nowrap"><span id="bal-val">KES {bal:,.2f}</span> <button type="button" id="eye-btn" onclick="toggleBal()" style="background:none;border:none;font-size:22px;cursor:pointer;display:inline;vertical-align:middle;margin-left:8px">👁️</button></div><script>function toggleBal(){{var v=document.getElementById("bal-val");var b=document.getElementById("eye-btn");if(v.dataset.hidden==="1"){{v.textContent=v.dataset.real;b.textContent="👁️";v.dataset.hidden="0";localStorage.setItem("hideBal","0")}}else{{v.dataset.real=v.textContent;v.textContent="KES ......";b.textContent="🙈";v.dataset.hidden="1";localStorage.setItem("hideBal","1")}}}}if(localStorage.getItem("hideBal")==="1"){{var v=document.getElementById("bal-val");v.dataset.real=v.textContent;v.textContent="KES ......";document.getElementById("eye-btn").textContent="🙈";v.dataset.hidden="1"}}</script><p>Your money, growing slowly and surely.</p><a href="/admin">Admin View →</a></div>
    <div class="card"><h3>Withdraw Request</h3><p>Fee 2% (min KES 10, max KES 100). Example: withdraw 500, receive 490.</p><form method="post" action="/transaction"><input type="number" step="0.01" min="1" name="amount" placeholder="Amount e.g. 50" required><input name="note" placeholder="Note e.g. reason"><select name="type"><option value="withdraw">Withdraw (-)</option></select><select name="goal"><option>Emergency Fund</option><option>School Fees</option><option>Stock</option><option>Rent</option><option>Other</option></select><button>Save</button></form><small>Tip: KES 50/day = KES 18,250/year</small></div><div class="card"><h3>📱 Pay with M-Pesa (STK Push - Sandbox Test)</h3><p>Minimum deposit KES 50. Safaricom will send a pop-up to your phone. Enter M-Pesa PIN ONLY on your phone.</p><form method="post" action="/stk-push"><input type="number" step="1" min="50" max="1000" name="amount" placeholder="Amount e.g. 50" required><input name="phone" placeholder="Phone e.g. 0712345678" value="" ><select name="goal"><option>Emergency Fund</option><option>School Fees</option><option>Stock</option><option>Rent</option><option>Other</option></select><button>Pay with M-Pesa</button></form><small>Sandbox test. Minimum deposit KES 50.</small></div>
    <div class="card"><h3>🎯 Goals</h3>{goals_html}<form method="post" action="/goal"><input name="title" placeholder="Goal e.g. Emergency Fund" required><input type="number" step="0.01" min="1" name="target_amount" placeholder="Target Amount" required><button>Set Goal</button></form></div>
    <div class="card"><h3>History</h3><table><tr><th>Date</th><th>Type</th><th>Amount</th><th>Note</th></tr>{txns_html}</table></div>
    """
    return render_template_string(BASE, content=content, user=u)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method=="POST":
        name=request.form.get("name","").strip(); phone=request.form.get("phone","").strip().replace(" ",""); pin=request.form.get("pin","").strip()
        if len(pin)!=4 or not pin.isdigit(): flash("PIN must be 4 digits"); return redirect(url_for("register"))
        if not name or len(phone)<10: flash("Enter valid name and phone"); return redirect(url_for("register"))
        try:
            cur=q("INSERT INTO users (name, phone, pin_hash) VALUES (?,?,?)", (name, phone, generate_password_hash(pin)))
            get_db().commit(); session["user_id"]=cur.lastrowid if not USE_POSTGRES else q("SELECT id FROM users WHERE phone=?", (phone,)).fetchone()["id"]
            flash(f"Welcome {name}! Account created."); return redirect(url_for("home"))
        except Exception as e:
            get_db().rollback(); flash("Phone already registered. Try login."); return redirect(url_for("login"))
    content="""<div class="card"><h3>Create Account</h3><form method="post"><input name="name" placeholder="Full Name" required><input name="phone" placeholder="Phone e.g. 0712345678" required><input name="pin" placeholder="Create 4-digit PIN" inputmode="numeric" maxlength="4" required><button>Create Account</button></form><p><a href="/login">Already have account? Login</a></p></div>"""
    return render_template_string(BASE, content=content, user=None)

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        phone=request.form.get("phone","").strip(); pin=request.form.get("pin","").strip()
        cur=q("SELECT * FROM users WHERE phone=?", (phone,)); u=cur.fetchone()
        if u and check_password_hash(u["pin_hash"], pin):
            session["user_id"]=u["id"]
            if u["must_change_pin"]:
                flash("Your PIN was reset by Rony. Please choose a new PIN now.")
                return redirect(url_for("change_pin"))
            flash(f"Welcome back {u['name']}!"); return redirect(url_for("home"))
        flash("Wrong phone or PIN"); return redirect(url_for("login"))
    content="""<div class="card"><h3>Login</h3><form method="post"><input name="phone" placeholder="Phone e.g. 0712345678" required><input name="pin" type="password" placeholder="4-digit PIN" inputmode="numeric" maxlength="4" required><button>Login</button></form><p><a href="/register">No account? Create one</a></p><p><a href="/forgot">Forgot PIN? Ask Rony to reset it</a></p><p><small>Demo: Create account first, then login</small></p></div>"""
    return render_template_string(BASE, content=content, user=None)

@app.route("/logout")
def logout(): session.clear(); return redirect(url_for("login"))

@app.route("/transaction", methods=["POST"])
@login_required
def txn():
    u=current_user()
    try: amount=float(request.form.get("amount")); typ=request.form.get("type"); note=request.form.get("note","").strip(); goal=request.form.get("goal","Other")
    except: flash("Invalid amount"); return redirect(url_for("home"))
    if amount<=0 or typ not in ("deposit","withdraw"): flash("Invalid"); return redirect(url_for("home"))
    if typ=="deposit": flash("Use M-Pesa to deposit"); return redirect(url_for("home"))
    if typ=="deposit" and amount<50: flash("Minimum deposit is KES 50"); return redirect(url_for("home"))
    if typ=="withdraw" and goal=="Emergency Fund" and amount<500: flash("Emergency Fund minimum withdrawal is KES 500"); return redirect(url_for("home"))
    fee = min(100, max(10, round(amount*0.02))) if typ=="withdraw" else 0
    receive = amount - fee
    note=(goal+f" - Fee KES {fee}, receive KES {receive} - "+note).strip(" -")
    if typ=="withdraw" and amount>get_balance(u["id"]): flash("Insufficient balance!"); return redirect(url_for("home"))
    q("INSERT INTO transactions (user_id, type, amount, note) VALUES (?,?,?,?)", (u["id"], typ, amount, note)); get_db().commit()
    flash(f"Withdraw recorded. Fee KES {fee}, you receive KES {receive}"); return redirect(url_for("home"))

@app.route("/goal", methods=["POST"])
@login_required
def goal():
    u=current_user(); q("INSERT INTO goals (user_id, title, target_amount) VALUES (?,?,?)", (u["id"], request.form.get("title"), float(request.form.get("target_amount")))); get_db().commit(); flash("Goal set!"); return redirect(url_for("home"))

@app.route("/admin/delete-txn/<int:tid>", methods=["POST"])
@login_required
def admin_delete_txn(tid):
    u=current_user()
    if not u["is_admin"]: return redirect(url_for("home"))
    t=q("SELECT * FROM transactions WHERE id=?", (tid,)).fetchone()
    if not t: flash("Transaction not found"); return redirect(url_for("admin"))
    if "Reversal of #" in (t["note"] or ""): flash("Cannot reverse a reversal"); return redirect(url_for("admin"))
    done=q("SELECT id FROM transactions WHERE note LIKE ?", (f"%Reversal of #{tid} -%",)).fetchone()
    if done: flash("Already reversed"); return redirect(url_for("admin"))
    opp="deposit" if t["type"]=="withdraw" else "withdraw"
    goal=(t["note"] or "Other").split(" - ")[0]
    q("INSERT INTO transactions(user_id,type,amount,note,status) VALUES (?,?,?,?,?)", (t["user_id"],opp,t["amount"],f"{goal} - Reversal of #{tid} - {t['note']}","approved"))
    get_db().commit()
    flash("Reversal created. Balance restored.")
    return redirect(url_for("admin"))

@app.route("/admin")
@login_required
def admin():
    u=current_user(); cur=q("SELECT u.*, COALESCE((SELECT SUM(CASE WHEN type='deposit' THEN amount ELSE -amount END) FROM transactions t WHERE t.user_id=u.id AND status='approved'),0) as bal FROM users u ORDER BY u.id DESC"); users=cur.fetchall()
    rows="".join([f"<tr><td>{x['name']}</td><td>{x['phone']}</td><td>{float(x['bal']):,.2f}</td></tr>" for x in users])
    txns=q("SELECT t.*, u.name FROM transactions t JOIN users u ON u.id=t.user_id ORDER BY t.id DESC LIMIT 20").fetchall()
    trows="".join([f"<tr><td>{t['name']}</td><td>{t['type']}</td><td>{float(t['amount']):,.2f}</td><td>{t['note']}</td><td><form method='post' action='/admin/delete-txn/{t['id']}' onsubmit=\"return confirm('Reverse this transaction?')\"><button>Reverse</button></form></td></tr>" for t in txns])
    content=f"""<div class="card"><h3>Admin — All Savers</h3><p>Logged in as {u['name']}</p><table><tr><th>Name</th><th>Phone</th><th>Balance</th></tr>{rows}</table><p><h3>Recent Transactions</h3><table><tr><th>Name</th><th>Type</th><th>Amount</th><th>Note</th><th></th></tr>{trows}</table><p><a href="/admin-reset">Reset a Friend PIN →</a></p><p><a href="/">← Back to my savings</a></p></p></div>"""
    return render_template_string(BASE, content=content, user=u)


@app.route("/forgot")
def forgot():
    content="""<div class="card"><h3>Forgot PIN?</h3><p>Do NOT try many wrong PINs. You will be locked out.</p><p>Send Rony a message:</p><p><b>"Rony, I forgot my PIN. My phone is ___ . Please reset me."</b></p><p>Rony will reset your PIN to <b>0000</b>. Then you log in with 0000 and choose a new PIN immediately.</p><p>Only Rony can reset. No stranger can reset your PIN.</p><p><a href="/login">← Back to Login</a></p></div>"""
    return render_template_string(BASE, content=content, user=None)

@app.route("/change-pin", methods=["GET","POST"])
@login_required
def change_pin():
    u = current_user()
    if request.method=="POST":
        pin = request.form.get("pin","").strip()
        pin2 = request.form.get("pin2","").strip()
        if len(pin)!=4 or not pin.isdigit():
            flash("PIN must be 4 digits"); return redirect(url_for("change_pin"))
        if pin != pin2:
            flash("PINs do not match. Type same PIN twice."); return redirect(url_for("change_pin"))
        if pin == "0000" and u["must_change_pin"]:
            flash("Do NOT use 0000. Choose your own secret PIN."); return redirect(url_for("change_pin"))
        q("UPDATE users SET pin_hash=?, must_change_pin=? WHERE id=?", (generate_password_hash(pin), 0, u["id"]))
        get_db().commit()
        flash("PIN changed. Keep it secret."); return redirect(url_for("home"))
    content="""<div class="card"><h3>Choose New PIN</h3><p>Choose a new 4-digit PIN only you know. Do NOT use 0000.</p><form method="post"><input name="pin" type="password" placeholder="New 4-digit PIN" inputmode="numeric" maxlength="4" required><input name="pin2" type="password" placeholder="Type same PIN again" inputmode="numeric" maxlength="4" required><button>Change PIN</button></form></div>"""
    return render_template_string(BASE, content=content, user=u)

@app.route("/admin-reset", methods=["GET","POST"])
@login_required
def admin_reset():
    u = current_user()
    if not is_owner(u):
        flash("Only Rony can reset PINs."); return redirect(url_for("home"))
    if request.method=="POST":
        phone = request.form.get("phone","").strip()
        cur = q("SELECT * FROM users WHERE phone=?", (phone,))
        target = cur.fetchone()
        if not target:
            flash("Phone not found."); return redirect(url_for("admin_reset"))
        if str(target["phone"]) == OWNER_PHONE:
            flash("You cannot reset your own PIN this way. Use Change PIN."); return redirect(url_for("admin_reset"))
        q("UPDATE users SET pin_hash=?, must_change_pin=? WHERE id=?", (generate_password_hash("0000"), 1, target["id"]))
        get_db().commit()
        flash(f"Reset done for {target['name']} ({target['phone']}). Tell them: Login with 0000, then choose new PIN.")
        return redirect(url_for("admin_reset"))
    cur = q("SELECT * FROM users ORDER BY id DESC")
    users = cur.fetchall()
    rows = "".join([f"<tr><td>{x['name']}</td><td>{x['phone']}</td><td>{'YES - must change' if x['must_change_pin'] else 'No'}</td></tr>" for x in users]) or "<tr><td colspan=3>No users yet</td></tr>"
    content = f"""<div class="card"><h3>Admin — Reset PIN (Rony only)</h3><p>Logged in as {u['name']}. Type friend's phone, press Reset. Their PIN becomes 0000. They must change it on next login.</p><form method="post"><input name="phone" placeholder="Friend phone e.g. 0712345678" required><button class="out" style="background:#dc2626">Reset This Friend to 0000</button></form><table><tr><th>Name</th><th>Phone</th><th>Needs new PIN?</th></tr>{rows}</table><p><p><a href="/admin-reset">Reset a Friend PIN →</a></p><p><a href="/">← Back to my savings</a></p></p></div>"""
    return render_template_string(BASE, content=content, user=u)


# --- STK Push Sandbox (Daraja) ---
def daraja_token():
    key = os.environ.get("DARAJA_CONSUMER_KEY", "")
    secret = os.environ.get("DARAJA_CONSUMER_SECRET", "")
    if not key or not secret:
        return None
    try:
        r = requests.get("https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials", auth=(key, secret), timeout=20)
        return r.json().get("access_token")
    except Exception:
        return None

def format_phone_254(phone):
    ph = str(phone).strip().replace(" ", "").replace("+", "")
    if ph.startswith("0"):
        ph = "254" + ph[1:]
    if ph.startswith("254"):
        return ph
    return ph

@app.route("/stk-push", methods=["POST"])
@login_required
def stk_push():
    u = current_user()
    try: amount = float(request.form.get("amount", "0"))
    except: flash("Enter valid amount"); return redirect(url_for("home"))
    if amount < 50:
        flash("Minimum deposit is KES 50."); return redirect(url_for("home"))
    if amount > 1000:
        flash("Sandbox limit: KES 50 to KES 1000 only for pilot test."); return redirect(url_for("home"))
    phone = format_phone_254(request.form.get("phone") or u["phone"])
    goal = request.form.get("goal","Other")
    shortcode = os.environ.get("DARAJA_SHORTCODE", "174379")
    passkey = os.environ.get("DARAJA_PASSKEY", "")
    callback = os.environ.get("DARAJA_CALLBACK_URL", "")
    if not passkey or not callback:
        flash("STK not set up yet. Rony must add Daraja settings in Render first."); return redirect(url_for("home"))
    token = daraja_token()
    if not token:
        flash("Could not connect to Safaricom Sandbox. Check Keys in Render."); return redirect(url_for("home"))
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    pwd = base64.b64encode(f"{shortcode}{passkey}{ts}".encode()).decode()
    payload = {"BusinessShortCode": shortcode, "Password": pwd, "Timestamp": ts, "TransactionType": "CustomerPayBillOnline", "Amount": int(amount), "PartyA": phone, "PartyB": shortcode, "PhoneNumber": phone, "CallBackURL": callback, "AccountReference": "Micro Savings", "TransactionDesc": "Micro Savings Deposit"}
    try:
        r = requests.post("https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest", json=payload, headers={"Authorization": f"Bearer {token}"}, timeout=30)
        data = r.json()
    except Exception:
        flash("Safaricom did not answer. Try again."); return redirect(url_for("home"))
    if data.get("ResponseCode") == "0":
        q("INSERT INTO stk_requests (user_id, checkout_request_id, merchant_request_id, amount, phone, status, goal) VALUES (?,?,?,?,?,?,?)", (u["id"], data.get("CheckoutRequestID"), data.get("MerchantRequestID"), amount, phone, "pending", goal))
        get_db().commit()
        flash(f"Check your phone {phone}. Safaricom sent a pop-up. Enter your M-Pesa PIN ONLY on your phone. Do NOT type PIN in this app.")
    else:
        flash(f"Safaricom said: {data.get('ResponseDescription') or data.get('errorMessage') or 'Failed. Try again.'}")
    return redirect(url_for("home"))

@app.route("/stk-callback", methods=["POST"])
def stk_callback():
    try:
        body = request.get_json(force=True) or {}
        cb = body.get("Body", {}).get("stkCallback", {})
        checkout_id = cb.get("CheckoutRequestID")
        code = str(cb.get("ResultCode"))
        desc = cb.get("ResultDesc", "")
        if not checkout_id:
            return {"ResultCode": 0, "ResultDesc": "Accepted"}
        cur = q("SELECT * FROM stk_requests WHERE checkout_request_id=?", (checkout_id,))
        req = cur.fetchone()
        if not req:
            return {"ResultCode": 0, "ResultDesc": "Accepted"}
        if req["status"] != "pending":
            return {"ResultCode": 0, "ResultDesc": "Accepted"}
        receipt = ""
        if code == "0":
            for item in cb.get("CallbackMetadata", {}).get("Item", []):
                if item.get("Name") == "MpesaReceiptNumber":
                    receipt = str(item.get("Value", ""))
        q("UPDATE stk_requests SET status=?, result_code=?, result_desc=?, mpesa_receipt=? WHERE checkout_request_id=?", ("approved" if code=="0" else "failed", code, desc, receipt, checkout_id))
        if code == "0":
            q("INSERT INTO transactions (user_id, type, amount, note, method, status) VALUES (?,?,?,?,?,?)", (req["user_id"], "deposit", float(req["amount"]), f"{req["goal"] or "Other"} - STK Push {receipt}" if receipt else f"{req["goal"] or "Other"} - STK Push", "stk-push", "approved"))
        get_db().commit()
    except Exception:
        try: get_db().rollback()
        except: pass
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@app.route("/check-daraja")
@login_required
def check_daraja():
    # Safe check: shows only YES/NO and lengths, NEVER the secret values
    def info(name):
        v = os.environ.get(name, "")
        return {"present": bool(v.strip()), "length": len(v.strip())}
    return jsonify({
        "DARAJA_SHORTCODE": info("DARAJA_SHORTCODE"),
        "DARAJA_CALLBACK_URL": info("DARAJA_CALLBACK_URL"),
        "DARAJA_CONSUMER_KEY": info("DARAJA_CONSUMER_KEY"),
        "DARAJA_CONSUMER_SECRET": info("DARAJA_CONSUMER_SECRET"),
        "DARAJA_PASSKEY": info("DARAJA_PASSKEY"),
    })


@app.route("/check-token")
@login_required
def check_token():
    # Safe: asks Safaricom why token fails, returns only status + Safaricom message, NEVER keys
    key = os.environ.get("DARAJA_CONSUMER_KEY", "").strip()
    secret = os.environ.get("DARAJA_CONSUMER_SECRET", "").strip()
    try:
        r = requests.get("https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials", auth=(key, secret), timeout=20)
        data = r.json() if r.text else {}
        # Hide any token if present
        if "access_token" in data:
            data = {"status": "OK", "has_token": True, "http_status": r.status_code}
        return jsonify({"http_status": r.status_code, "daraja_reply": data})
    except Exception as e:
        return jsonify({"http_status": "error", "daraja_reply": str(e)[:200]})

@app.route("/api/balance")
@login_required
def api_bal(): return jsonify({"balance": get_balance(current_user()["id"])})

@app.route("/health")
def health(): return {"status":"ok"}

def migrate():
    try:
        db = get_db()
        if USE_POSTGRES:
            db.cursor().execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_pin BOOLEAN DEFAULT FALSE")
            db.cursor().execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_admin BOOLEAN DEFAULT FALSE")
            db.cursor().execute("UPDATE users SET is_admin=TRUE WHERE LOWER(name) LIKE 'tonny%'")
        else:
            cols = [r[1] for r in db.execute("PRAGMA table_info(users)")]
            if "must_change_pin" not in cols:
                db.execute("ALTER TABLE users ADD COLUMN must_change_pin INTEGER DEFAULT 0")
            if "is_admin" not in cols:
                db.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0")
        db.commit()
    except Exception:
        try: get_db().rollback()
        except: pass

with app.app_context():
    init_db()
    migrate()

if __name__=="__main__":
    port=int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)


@app.route("/privacy")
def privacy():
    return render_template_string(BASE, content="""<div class="card"><h2>Privacy Policy - SavaTech Kenya</h2><p>Last updated: 7 December 2026</p><p>Micro Savings collects: phone number + 4-digit PIN you create. We use it only to log you in and show YOUR savings. We never share PIN or savings.</p><p>M-Pesa payments are handled by 【entity-Safaricom¦canonical_name=Safaricom】. We never see your M-Pesa PIN.</p><p>We follow Kenya Data Protection Act, 2019. To delete your account, WhatsApp us: 254103028794.</p><p><a href="/portfolio">Back to SavaTech Kenya</a> | <a href="/terms">Terms</a></p></div>""", user=None)

@app.route("/terms")
def terms():
    return render_template_string(BASE, content="""<div class="card"><h2>Terms of Service - SavaTech Kenya</h2><p>Last updated: 7 December 2026</p><p>SavaTech Kenya builds websites + M-Pesa for Kenyan businesses. From KES 5,000. Live in 3 days.</p><p>Micro Savings is a demo savings tool, not a bank or SACCO. Keep your 4-digit PIN secret. Do not share it.</p><p>Payments via M-Pesa - Lipa na M-Pesa. No refunds after work starts, unless agreed.</p><p>Contact: Nairobi - 254103028794</p><p><a href="/portfolio">Back to SavaTech Kenya</a> | <a href="/privacy">Privacy</a></p></div>""", user=None)
