import os
import sqlite3

from dotenv import load_dotenv
from flask import Flask, current_app, g,  redirect, render_template, session, request, flash
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


app = Flask(__name__, instance_relative_config=True)
app.config["DATABASE"] = os.path.join(app.instance_path, "library.db")
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
app.teardown_appcontext(close_db)


@app.route("/")
def index():
    if session.get("user_id") is None:
        return redirect("/register")
    return render_template("index.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    """Log user in"""
    session.clear()

    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        if not username:
            flash("Must provide username.", "error")
            return render_template("login.html"), 403

        if not password:
            flash("Must provide password.", "error")
            return render_template("login.html"), 403

        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()

        if user is None or not check_password_hash(user["hash"], password):
            flash("Invalid username and/or password.", "error")
            return render_template("login.html"), 403

        session["user_id"] = user["id"]
        return redirect("/")

    return render_template("login.html")

@app.route("/logout")
def logout():
    """Log user out"""
    session.clear()
    return redirect("/login")


@app.route("/register", methods=["GET", "POST"])
def register():
    """Register user"""
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        confirmation = request.form.get("confirmation")

        # 1. Check if anything is blank
        if not username:
            flash("Must provide username.", "error")
            return render_template("register.html"), 400
        elif not password:
            flash("Must provide password.", "error")
            return render_template("register.html"), 400
        elif not confirmation:
            flash("Must confirm password.", "error")
            return render_template("register.html"), 400

        # 2. Check if the two passwords match
        elif password != confirmation:
            flash("Passwords do not match.", "error")
            return render_template("register.html"), 400

        # 3. Hash password and insert into database
        hashed_password = generate_password_hash(password)
        db = get_db()

        try:
            cursor = db.execute(
                "INSERT INTO users (username, hash) VALUES (?, ?)",
                (username, hashed_password),
            )
            db.commit()
            new_id = cursor.lastrowid
        except sqlite3.IntegrityError:
            flash("Username already exists.", "error")
            return render_template("register.html"), 400

        # 4. Log them in and send them home
        session["user_id"] = new_id
        return redirect("/")

    return render_template("register.html")


@app.route("/change_pass", methods=["GET", "POST"])
def change_pass():
    """Change user's password"""
    if session.get("user_id") is None:
        return redirect("/login")

    if request.method == "POST":
        current = request.form.get("current_password")
        new = request.form.get("new_password")
        confirm = request.form.get("confirmation")

        # 1. Make sure all fields are filled
        if not current or not new or not confirm:
            flash("Must fill out all fields.", "error")
            return render_template("change_password.html"), 400

        # 2. Verify current password against the stored hash
        user_id = session["user_id"]
        db = get_db()
        user = db.execute(
            "SELECT hash FROM users WHERE id = ?", (user_id,)
        ).fetchone()

        if user is None or not check_password_hash(user["hash"], current):
            flash("Current password is incorrect.", "error")
            return render_template("change_password.html"), 403

        # 3. Make sure new password and confirmation match
        if new != confirm:
            flash("New passwords do not match.", "error")
            return render_template("change_password.html"), 400

        # 4. Hash the new password and update the database
        new_hash = generate_password_hash(new)
        db.execute(
            "UPDATE users SET hash = ? WHERE id = ?",
            (new_hash, user_id),
        )
        db.commit()

        flash("Password changed!", "success")
        return redirect("/")

    return render_template("change_password.html")


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    user_id = session["user_id"]

    if request.method == "POST":
        action = request.form.get("action")

        # 1. Update username
        if action == "update_profile":
            new_username = request.form.get("username", "").strip()
            if not new_username:
                flash("Username cannot be empty.", "error")
                return redirect("/settings")

            try:
                db.execute(
                    "UPDATE users SET username = ? WHERE id = ?",
                    (new_username, user_id),
                )
                db.commit()
                flash("Profile updated!", "success")
            except sqlite3.IntegrityError:
                flash("That username is already taken.", "error")

        # 2. Save preferences (stored in session for now)
        elif action == "update_preferences":
            session["theme"] = request.form.get("theme", "light")
            session["default_media"] = request.form.get("default_media", "all")
            flash("Preferences saved!", "success")

        # 3. Delete account
        elif action == "delete_account":
            db.execute("DELETE FROM users WHERE id = ?", (user_id,))
            db.commit()
            session.clear()
            flash("Your account has been deleted.", "success")
            return redirect("/register")

        return redirect("/settings")

    user = db.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
    return render_template("settings.html", user=user)