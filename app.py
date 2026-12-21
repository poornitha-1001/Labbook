import os, sqlite3, secrets
from datetime import date
from functools import wraps
from flask import Flask, g, render_template, request, redirect, session, flash, abort, url_for
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["DB"] = os.environ.get("DB_PATH", "lab.db")
SLOTS = ["09:00-10:00", "10:00-11:00", "11:15-12:15", "14:00-15:00", "15:00-16:00"]

def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DB"])
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(_):
    if "db" in g: g.pop("db").close()

def init_db():
    with app.app_context():
        d = db()
        d.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, usn TEXT UNIQUE, password TEXT, role TEXT DEFAULT 'student');
        CREATE TABLE IF NOT EXISTS equipment(id INTEGER PRIMARY KEY, name TEXT UNIQUE, lab TEXT, quantity INTEGER);
        CREATE TABLE IF NOT EXISTS bookings(id INTEGER PRIMARY KEY, user_id INTEGER, equipment_id INTEGER, day TEXT, slot TEXT, purpose TEXT, status TEXT DEFAULT 'Pending');
        """)
        if not d.execute("SELECT 1 FROM equipment").fetchone():
            d.executemany("INSERT INTO equipment(name,lab,quantity) VALUES(?,?,?)", [
                ("Digital Oscilloscope", "Electronics Lab", 2), ("Arduino Uno Kit", "IoT Lab", 5),
                ("Raspberry Pi 4", "IoT Lab", 3), ("Network Switch Kit", "Networks Lab", 1)])
        pw = os.environ.get("ADMIN_PASSWORD")
        if pw and not d.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            d.execute("INSERT INTO users(name,usn,password,role) VALUES('Lab Admin','ADMIN',?,'admin')", (generate_password_hash(pw),))
        d.commit()

@app.before_request
def csrf():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and not app.testing and request.form.get("csrf") != session["csrf"]:
        abort(400)

def login_required(role=None):
    def deco(f):
        @wraps(f)
        def inner(*a, **k):
            if "uid" not in session: return redirect(url_for("login"))
            if role and session["role"] != role: abort(403)
            return f(*a, **k)
        return inner
    return deco

@app.route("/")
def home():
    q = request.args.get("q", "")
    items = db().execute("SELECT * FROM equipment WHERE name LIKE ? OR lab LIKE ?", (f"%{q}%", f"%{q}%")).fetchall()
    return render_template("home.html", items=items, q=q)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name, usn, pw = (request.form.get(k, "").strip() for k in ("name", "usn", "password"))
        usn = usn.upper()
        if not name or not usn or len(pw) < 6 or usn == "ADMIN":
            flash("Enter name, USN and a password of at least 6 characters.")
        else:
            try:
                db().execute("INSERT INTO users(name,usn,password) VALUES(?,?,?)", (name, usn, generate_password_hash(pw)))
                db().commit(); flash("Registered. Please log in.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That USN is already registered.")
    return render_template("auth.html", mode="Register")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = db().execute("SELECT * FROM users WHERE usn=?", (request.form.get("usn", "").strip().upper(),)).fetchone()
        if u and check_password_hash(u["password"], request.form.get("password", "")):
            session.clear(); session.update(uid=u["id"], name=u["name"], role=u["role"])
            return redirect(url_for("admin" if u["role"] == "admin" else "home"))
        flash("Wrong USN or password.")
    return render_template("auth.html", mode="Login")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/book/<int:eid>", methods=["GET", "POST"])
@login_required("student")
def book(eid):
    item = db().execute("SELECT * FROM equipment WHERE id=?", (eid,)).fetchone() or abort(404)
    if request.method == "POST":
        day, slot, purpose = (request.form.get(k, "").strip() for k in ("day", "slot", "purpose"))
        try: valid = date.fromisoformat(day) >= date.today()
        except ValueError: valid = False
        taken = db().execute("SELECT COUNT(*) FROM bookings WHERE equipment_id=? AND day=? AND slot=? AND status IN ('Pending','Approved')", (eid, day, slot)).fetchone()[0]
        mine = db().execute("SELECT 1 FROM bookings WHERE user_id=? AND equipment_id=? AND day=? AND slot=? AND status IN ('Pending','Approved')", (session["uid"], eid, day, slot)).fetchone()
        if not valid or slot not in SLOTS or not purpose: flash("Choose today or a later date, a slot and a purpose.")
        elif mine: flash("You already booked this slot.")
        elif taken >= item["quantity"]: flash("No units left for that slot.")
        else:
            db().execute("INSERT INTO bookings(user_id,equipment_id,day,slot,purpose) VALUES(?,?,?,?,?)", (session["uid"], eid, day, slot, purpose))
            db().commit(); flash("Booking request sent.")
            return redirect(url_for("mine"))
    return render_template("book.html", item=item, slots=SLOTS, today=date.today().isoformat())

QUERY = "SELECT b.*, e.name equipment, u.name student, u.usn FROM bookings b JOIN equipment e ON e.id=b.equipment_id JOIN users u ON u.id=b.user_id "

@app.route("/mine")
@login_required("student")
def mine():
    rows = db().execute(QUERY + "WHERE b.user_id=? ORDER BY b.id DESC", (session["uid"],)).fetchall()
    return render_template("list.html", rows=rows, admin=False)

@app.post("/cancel/<int:bid>")
@login_required("student")
def cancel(bid):
    db().execute("UPDATE bookings SET status='Cancelled' WHERE id=? AND user_id=? AND status IN ('Pending','Approved')", (bid, session["uid"]))
    db().commit(); return redirect(url_for("mine"))

@app.route("/admin")
@login_required("admin")
def admin():
    rows = db().execute(QUERY + "ORDER BY b.status='Pending' DESC, b.day").fetchall()
    return render_template("list.html", rows=rows, admin=True)

@app.post("/admin/<int:bid>/<status>")
@login_required("admin")
def decide(bid, status):
    if status not in ("Approved", "Rejected"): abort(404)
    db().execute("UPDATE bookings SET status=? WHERE id=? AND status='Pending'", (status, bid))
    db().commit(); return redirect(url_for("admin"))

@app.post("/admin/equipment")
@login_required("admin")
def add_equipment():
    name, lab = request.form.get("name", "").strip(), request.form.get("lab", "").strip()
    qty = request.form.get("quantity", type=int)
    if name and lab and qty and qty > 0:
        try:
            db().execute("INSERT INTO equipment(name,lab,quantity) VALUES(?,?,?)", (name, lab, qty)); db().commit(); flash("Equipment added.")
        except sqlite3.IntegrityError: flash("That equipment already exists.")
    else: flash("Fill in all equipment fields.")
    return redirect(url_for("admin"))

init_db()
if __name__ == "__main__": app.run()
