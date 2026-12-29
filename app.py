import os
import sqlite3

from dotenv import load_dotenv
from flask import Flask, current_app, g, render_template
from flask_session import Session
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

app = Flask(__name__, instance_relative_config=True)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")

@app.route("/")
def index():
    return render_template("index.html")



#@app.route("/login", methods=["GET", "POST"])
#def login():
    """Log user in"""

    session.clear()

    if request.method == "POST":
        if not request.form.get("username"):
            return apology("must provide username", 403)

        elif not request.form.get("password"):
            return apology("must provide password", 403)

        rows = db.execute(
            "SELECT * FROM users WHERE username = ?", request.form.get("username")
        )

        if len(rows) != 1 or not check_password_hash(
            rows[0]["hash"], request.form.get("password")
        ):
            return apology("invalid username and/or password", 403)

        session["user_id"] = rows[0]["id"]

        return redirect("/")

    else:
        return render_template("login.html")


#@app.route("/logout")
#def logout():
    """Log user out"""

    session.clear()

    return redirect("/")

#@app.route("/register", methods=["GET", "POST"])
#def register():
    """Register user"""

    if request.method == "POST":
        nickname = request.form.get("username")
        pin = request.form.get("password")
        pin_again = request.form.get("confirmation")

        # 1. Check if anything is blank
        if not nickname:
            return apology("must provide nickname")
        elif not pin:
            return apology("must provide pin")
        elif not pin_again:
            return apology("must confirm pin")

        # 2. Check if the two pins match
        elif pin != pin_again:
            return apology("pins do not match")

        # 3.
        hashed_pin = generate_password_hash(pin)

        try:
            new_id = db.execute(
                "INSERT INTO users (username, hash) VALUES(?, ?)",
                nickname,
                hashed_pin,
            )
        except ValueError:
            return apology("nickname already exists")

        # 3. Log them in and send them home
        session["user_id"] = new_id
        return redirect("/")

    else:
        return render_template("register.html")


#@app.route("/change_pass", methods=["GET", "POST"])
#@login_required
#def change_pass():
    """Change user's password"""
    if request.method == "POST":
        current = request.form.get("current_password")
        new = request.form.get("new_password")
        confirm = request.form.get("confirmation")

        # 1. Make sure all fields are filled
        if not current or not new or not confirm:
            return apology("must fill out all fields")

        # 2. Verify current password against the stored hash
        user_id = session["user_id"]
        rows = db.execute("SELECT hash FROM users WHERE id = ?", user_id)

        if not check_password_hash(rows[0]["hash"], current):
            return apology("current password is incorrect")

        # 3. Make sure new password and confirmation match
        if new != confirm:
            return apology("new passwords do not match")

        # 4. Hash the new password and update the database
        new_hash = generate_password_hash(new)
        db.execute(
            "UPDATE users SET hash = ? WHERE id = ?",
            new_hash,
            user_id,
        )

        flash("Password changed!")
        return redirect("/")

    else:
        return render_template("change_password.html")