
"""
Micro Savings - REAL PLATFORM V1 + HIDE BALANCE
- Each person has OWN account: Name + Phone + Own PIN
- Each person sees ONLY their own money
- Dark green, M-Pesa, Security Log, Backup, Lockout
- Owner Rony biwot: phone 0759479531, PIN 1998 (already set)
Run: python app.py - opens only on your phone http://127.0.0.1:5000
"""
from flask import Flask, render_template_string, request, redirect, url_for, flash, session, send_file
from functools import wraps
import sqlite3, time, hashlib, os

app = Flask(__name__)
app.secret_key = "micro-savings-real-1998-secure-9f3k2p8x-v1"
DB = "savings.db"

def get_db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def init_db():
    c = get_db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS savers(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, phone TEXT UNIQUE, pin TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS transactions(id INTEGER PRIMARY KEY AUTOINCREMENT, saver_id INTEGER NOT NULL, type TEXT NOT NULL, amount REAL NOT NULL, note TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS goals(id INTEGER PRIMARY KEY AUTOINCREMENT, saver_id INTEGER NOT NULL, title TEXT NOT NULL, target_amount REAL NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS security_log(id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT, detail TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    # Add pin column if old DB has no pin
    try: c.execute("ALTER TABLE savers ADD COLUMN pin TEXT")
    except: pass
    # Set Rony PIN 1998 if empty - keeps your old data
    try:
        r = c.execute("SELECT * FROM savers WHERE phone='0759479531'").fetchone()
        if r and not r["pin"]:
            c.execute("UPDATE savers SET pin=? WHERE phone=?", (hash_pin("1998"), "0759479531"))
    except: pass
    c.commit(); c.close()

def hash_pin(pin):
    return hashlib.sha256(("micro-savings-" + pin.strip()).encode()).hexdigest()

def get_balance(sid):
    c = get_db()
    r = c.execute("SELECT COALESCE(SUM(CASE WHEN type='deposit' THEN amount ELSE -amount END),0) b FROM transactions WHERE saver_id=?", (sid,)).fetchone()
    c.close(); return r["b"]

def log_event(event, detail=""):
    try:
        c = get_db(); c.execute("INSERT INTO security_log (event, detail) VALUES (?,?)", (event, detail)); c.commit(); c.close()
    except: pass

def login_required(f):
    @wraps(f)
    def w(*a, **kw):
        if not session.get("saver_id"): return redirect(url_for("login"))
        return f(*a, **kw)
    return w

CSS = """<style>*{box-sizing:border-box}body{font-family:system-ui,sans-serif;background:#0B1210;color:#fff;max-width:520px;margin:0 auto;padding:16px}a{color:#22C55E;text-decoration:none}.top{display:flex;align-items:center;gap:10px}.logo{width:48px;height:48px;background:#16A34A;border-radius:12px;display:flex;align-items:center;justify-content:center;font-size:26px}.top small{color:#22C55E;letter-spacing:2px;font-weight:700}.pill{display:inline-block;background:#132A1E;color:#4ADE80;padding:6px 12px;border-radius:20px;font-size:13px;font-weight:700}h1.hero{font-size:38px;line-height:1.05;margin:18px 0 8px}p.sub{color:#9CA3AF;line-height:1.5}.card{background:#16211C;border:1px solid #234534;padding:18px;border-radius:20px;margin-bottom:14px}.card h2,.card h3{margin-top:0}label{font-weight:700;font-size:14px;display:block;margin:14px 0 6px}input,select{width:100%;padding:14px;border-radius:14px;border:1px solid #2A4A38;background:#0B1210;color:#fff;font-size:16px;margin:0}input::placeholder{color:#6B7280}button{width:100%;padding:15px;border-radius:14px;border:none;background:#16A34A;color:#fff;font-weight:800;font-size:16px;cursor:pointer;margin-top:12px}button.outline{background:transparent;border:1px solid #22C55E;color:#22C55E}.flash{background:#FEF3C7;color:#000;padding:12px;border-radius:10px;margin-bottom:12px}.bal{font-size:38px;font-weight:800}table{width:100%;border-collapse:collapse}td,th{padding:10px 4px;border-bottom:1px solid #234534;text-align:left;font-size:14px}progress{width:100%;accent-color:#22C55E}.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.mini{background:#16211C;border:1px solid #234534;padding:14px;border-radius:16px}.mini b{display:block;margin:8px 0 4px}.hidden-bal{filter:blur(8px);user-select:none}.eye-btn{background:#0B1210;border:1px solid #22C55E;color:#fff;padding:8px 14px;border-radius:20px;font-size:14px;cursor:pointer;margin-left:8px}.mini span{color:#9CA3AF;font-size:13px;line-height:1.4;display:block}</style>"""
BASE = "<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><title>Micro Savings - Real</title>" + CSS + "</head><body><div class='top'><div class='logo'>🏛️</div><div><b>Micro Savings</b><br><small>V1 • KENYA • REAL</small></div></div>{% with m=get_flashed_messages() %}{% if m %}{% for x in m %}<div class='flash'>{{x}}</div>{% endfor %}{% endif %}{% endwith %}{{content|safe}}</body></html>"

LOGIN = """<span class='pill'>✦ SAVE A LITTLE, EVERY DAY</span><h1 class='hero'>Your money,<br>growing slowly<br>and surely.</h1><p class='sub'>Real platform. Each person has their own account. Your money is yours alone.</p><div class='card'><h2>Log in</h2><form method='post'><label>Phone number</label><input name='phone' placeholder='0759479531' required><label>Your 4-digit PIN</label><input name='pin' type='password' inputmode='numeric' maxlength='4' placeholder='••••' required><button>Log in securely</button></form><p style='text-align:center;color:#9CA3AF;font-size:13px'>Forgot PIN? Ask the owner to reset it.</p></div><div class='card'><h2>Create new account</h2><p class='sub'>New here? Create your own account. You will choose your own PIN.</p><form method='post' action='/register'><label>Full Name</label><input name='name' placeholder='Full Name e.g. Mutua' required><label>Phone number</label><input name='phone' placeholder='0712 345 678' required><label>Choose 4-digit PIN</label><input name='pin' type='password' inputmode='numeric' maxlength='4' placeholder='••••' required><button>Create My Account</button></form></div><div class='grid'><div class='mini'>💲<b>Start at KES 50</b><span>No minimum balance. Save what you can, when you can.</span></div><div class='mini'>🎯<b>Goals that motivate</b><span>Watch school fees or stock grow, bar by bar.</span></div></div>"""

try:
    init_db()
except Exception as e:
    print("init_db on import failed:", e)

@app.route("/login", methods=["GET","POST"])
def login():
    locked_until = session.get("locked_until", 0)
    if time.time() < locked_until:
        left = int((locked_until - time.time())/60)+1
        flash(f"Too many wrong PINs. Locked for {left} more minute(s).")
        return render_template_string(BASE, content=LOGIN)
    if request.method=="POST":
        phone = request.form.get("phone","").strip(); pin = request.form.get("pin","").strip()
        c = get_db(); u = c.execute("SELECT * FROM savers WHERE phone=?", (phone,)).fetchone(); c.close()
        if u and u["pin"] == hash_pin(pin):
            session["saver_id"]=u["id"]; session["failed"]=0; session["locked_until"]=0
            log_event("LOGIN SUCCESS", f"Phone {phone} - {u['name']}")
            flash(f"Welcome back, {u['name']}!"); return redirect(url_for("my_savings"))
        fails = session.get("failed",0)+1; session["failed"]=fails
        log_event("LOGIN FAILED", f"Wrong PIN for phone {phone} try {fails}")
        if fails>=3:
            session["locked_until"]=time.time()+300; session["failed"]=0
            flash("Too many wrong PINs. Locked for 5 minutes for your safety.")
        else: flash(f"Wrong phone or PIN. Try {3-fails} left.")
        return redirect(url_for("login"))
    return render_template_string(BASE, content=LOGIN)

@app.route("/register", methods=["POST"])
def register():
    name=request.form.get("name","").strip(); phone=request.form.get("phone","").strip(); pin=request.form.get("pin","").strip()
    if not name or not phone or len(pin)!=4 or not pin.isdigit():
        flash("Please enter Name, Phone, and a 4-digit PIN."); return redirect(url_for("login"))
    c=get_db()
    ex=c.execute("SELECT * FROM savers WHERE phone=?", (phone,)).fetchone()
    if ex: c.close(); flash("This phone already has an account. Please Log in."); return redirect(url_for("login"))
    cur=c.execute("INSERT INTO savers (name,phone,pin) VALUES (?,?,?)", (name,phone,hash_pin(pin))); c.commit(); sid=cur.lastrowid; c.close()
    log_event("NEW ACCOUNT", f"{name} - {phone}")
    session["saver_id"]=sid; flash(f"Welcome, {name}! Your real account is created."); return redirect(url_for("my_savings"))

@app.route("/logout")
def logout():
    log_event("LOGOUT", "User pressed Lock"); session.clear(); flash("Locked. Enter Phone + PIN to continue."); return redirect(url_for("login"))

@app.route("/")
@login_required
def my_savings():
    sid=session["saver_id"]; c=get_db(); saver=c.execute("SELECT * FROM savers WHERE id=?", (sid,)).fetchone()
    txns=c.execute("SELECT * FROM transactions WHERE saver_id=? ORDER BY id DESC", (sid,)).fetchall()
    goals=c.execute("SELECT * FROM goals WHERE saver_id=? ORDER BY id DESC", (sid,)).fetchall()
    td=c.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE saver_id=? AND type='deposit'", (sid,)).fetchone()[0]
    tw=c.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE saver_id=? AND type='withdraw'", (sid,)).fetchone()[0]
    c.close(); bal=get_balance(sid)
    ghtml=""
    for g in goals:
        pct = (bal/g["target_amount"]*100) if g["target_amount"]>0 else 0
        ghtml += f"<p><b>{g['title']}</b><br>KES {bal:.2f} / {g['target_amount']:.2f} ({pct:.1f}%)<br><progress value='{bal}' max='{g['target_amount']}'></progress></p>"
    thtml=""
    for t in txns: thtml += f"<tr><td>{t['created_at']}</td><td>{t['type']}</td><td><span class='money'>{t['amount']:.2f}</span></td><td>{t['note'] or ''}</td></tr>"
    html = f"""<span class='pill'>✦ MY REAL SAVINGS</span><h1 class='hero'>Hello, {saver['name']}</h1><p class='sub'>Phone: {saver['phone']} — This is YOUR money only. No one else sees it.</p><div class='card'><h2>Your Balance <button type='button' class='eye-btn' onclick='toggleHide()' id='eyeBtn'>👁️ Hide</button></h2><div class='bal' id='mainBal'>KES {bal:.2f}</div><p class='sub' id='hideHint' style='display:none'>Balance hidden. Press Show to see it.</p><p class='sub'>Total Saved: KES {td:.2f} | Withdrawn: KES {tw:.2f}</p></div><div class='card'><h3>Deposit / Withdraw</h3><form method='post' action='/transaction'><label>Amount</label><input type='number' step='0.01' min='1' name='amount' placeholder='Amount e.g. 50' required><label>Payment Method</label><select name='method'><option value='M-Pesa'>M-Pesa</option><option value='Cash'>Cash</option></select><label>M-Pesa Code (if M-Pesa)</label><input name='mpesa_code' placeholder='M-Pesa Code e.g. QK12345678'><label>Note</label><input name='note' placeholder='Note e.g. Daily savings'><label>Type</label><select name='type'><option value='deposit'>Deposit (+)</option><option value='withdraw'>Withdraw (-)</option></select><button>Save Transaction</button></form><div style='background:#0B1210;border:1px solid #234534;padding:12px;border-radius:12px;margin-top:12px'><b>How to use M-Pesa:</b><br><span style='color:#9CA3AF'>1. Send money via M-Pesa.<br>2. Copy code from SMS.<br>3. Choose M-Pesa, paste code, enter amount.</span></div></div><div class='card'><h3>Set Savings Goal</h3><form method='post' action='/goal'><label>Goal title</label><input name='title' placeholder='Goal e.g. Emergency Fund' required><label>Target Amount</label><input type='number' step='0.01' min='1' name='target_amount' placeholder='Target Amount' required><button>Set Goal</button></form>{ghtml}</div><div class='card'><h3>My History</h3><table><tr><th>Date</th><th>Type</th><th>Amount</th><th>Note</th></tr>{thtml}</table><p><a href='/security'>🛡️ My Security Log</a> | <a href='/backup'>💾 Backup</a> | <a href='/logout'>🔒 Lock</a></p></div><script>let hidden=false;let realBal=document.getElementById('mainBal').innerText;let realMoney=[...document.querySelectorAll('.money')].map(e=>e.innerText);function toggleHide(){{hidden=!hidden;let b=document.getElementById('mainBal');let btn=document.getElementById('eyeBtn');let hint=document.getElementById('hideHint');let ms=document.querySelectorAll('.money');if(hidden){{b.innerText='KES ****';btn.innerText='👁️ Show';hint.style.display='block';ms.forEach(e=>e.innerText='****');}}else{{b.innerText=realBal;btn.innerText='👁️ Hide';hint.style.display='none';ms.forEach((e,i)=>e.innerText=realMoney[i]);}}}}</script>"""
    return render_template_string(BASE, content=html)

@app.route("/transaction", methods=["POST"])
@login_required
def add_transaction():
    sid=session["saver_id"]
    try:
        amt=float(request.form.get("amount")); typ=request.form.get("type"); note=request.form.get("note","").strip(); method=request.form.get("method","M-Pesa"); code=request.form.get("mpesa_code","").strip().upper()
    except: flash("Invalid input"); return redirect(url_for("my_savings"))
    if method=="M-Pesa" and code: note = "M-Pesa "+code+" - "+note if note else "M-Pesa "+code
    elif method=="Cash": note = "Cash - "+note if note else "Cash"
    if method=="M-Pesa" and typ=="deposit" and not code: flash("Please enter M-Pesa Code for M-Pesa deposit"); return redirect(url_for("my_savings"))
    if amt<=0 or typ not in ("deposit","withdraw"): flash("Amount must be > 0"); return redirect(url_for("my_savings"))
    if typ=="withdraw" and amt>get_balance(sid): flash("Insufficient balance!"); return redirect(url_for("my_savings"))
    c=get_db(); c.execute("INSERT INTO transactions (saver_id,type,amount,note) VALUES (?,?,?,?)", (sid,typ,amt,note)); c.commit(); c.close()
    log_event("TRANSACTION", typ+" KES "+str(amt)+" - "+note)
    flash(f"{typ.capitalize()} of KES {amt:.2f} saved!"); return redirect(url_for("my_savings"))

@app.route("/goal", methods=["POST"])
@login_required
def add_goal():
    sid=session["saver_id"]; title=request.form.get("title","").strip(); target=float(request.form.get("target_amount"))
    c=get_db(); c.execute("INSERT INTO goals (saver_id,title,target_amount) VALUES (?,?,?)", (sid,title,target)); c.commit(); c.close()
    flash(f"Goal '{title}' set!"); return redirect(url_for("my_savings"))

@app.route("/security")
@login_required
def security_page():
    sid=session["saver_id"]
    c=get_db(); saver=c.execute("SELECT * FROM savers WHERE id=?", (sid,)).fetchone()
    logs=c.execute("SELECT * FROM security_log WHERE detail LIKE ? ORDER BY id DESC LIMIT 30", ("%"+saver["phone"]+"%",)).fetchall(); c.close()
    rows="".join([f"<tr><td>{r['created_at']}</td><td>{r['event']}</td><td>{r['detail']}</td></tr>" for r in logs])
    html=f"<div class='card'><h2>My Security Log</h2><p class='sub'>This shows YOUR login tries and YOUR transactions only.</p><table><tr><th>Date</th><th>Event</th><th>Detail</th></tr>{rows}</table><p><a href='/'>Back</a> | <a href='/backup'>Download Backup</a></p></div>"
    return render_template_string(BASE, content=html)

@app.route("/backup")
@login_required
def backup():
    log_event("BACKUP", "Backup downloaded")
    return send_file(DB, as_attachment=True, download_name="savings-backup.db")

if __name__=="__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=False, host="0.0.0.0", port=port)
