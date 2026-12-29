import os
import sqlite3
import requests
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


@app.route("/wishlist")
def wishlist():
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    items = db.execute(
        """
        SELECT m.id, m.title, m.type, m.release_year, m.cover_url
        FROM wishlists w
        JOIN media m ON w.media_id = m.id
        WHERE w.user_id = ?
        ORDER BY w.added_at DESC
        """,
        (session["user_id"],),
    ).fetchall()

    return render_template("wishlists.html", items=items)


@app.route("/wishlist/remove/<int:media_id>", methods=["POST"])
def remove_from_wishlist(media_id):
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    db.execute(
        "DELETE FROM wishlists WHERE user_id = ? AND media_id = ?",
        (session["user_id"], media_id),
    )
    db.commit()
    flash("Removed from wishlist.", "success")
    return redirect("/wishlist")



@app.route("/search")
def search():
    if session.get("user_id") is None:
        return redirect("/login")

    query = request.args.get("q", "").strip()
    if not query:
        return redirect("/")

    results = []

    # 1. Movies & Series (TMDB)
    tmdb_key = os.getenv("TMDB_API_KEY")
    if tmdb_key:
        try:
            tmdb_res = requests.get(
                "https://api.themoviedb.org/3/search/multi",
                params={"api_key": tmdb_key, "query": query, "page": 1},
                timeout=5,
            )
            if tmdb_res.ok:
                for item in tmdb_res.json().get("results", []):
                    media_type = item.get("media_type")
                    if media_type not in ("movie", "tv"):
                        continue

                    poster = item.get("poster_path")
                    date_str = item.get("release_date") or item.get("first_air_date") or ""

                    results.append({
                        "external_id": f"tmdb_{media_type}_{item.get('id')}",
                        "title": item.get("title") or item.get("name") or "Untitled",
                        "type": "movie" if media_type == "movie" else "series",
                        "year": date_str[:4] if date_str else None,
                        "cover_url": f"https://image.tmdb.org/t/p/w500{poster}" if poster else None,
                    })
        except requests.RequestException:
            pass

    # 2. Books (Open Library)
    try:
        book_res = requests.get(
            "https://openlibrary.org/search.json",
            params={"q": query, "limit": 6},
            timeout=5,
        )
        if book_res.ok:
            for doc in book_res.json().get("docs", []):
                cover_id = doc.get("cover_i")
                results.append({
                    "external_id": f"ol_{doc.get('key', '').replace('/works/', '')}",
                    "title": doc.get("title", "Untitled"),
                    "type": "book",
                    "year": doc.get("first_publish_year"),
                    "cover_url": f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg" if cover_id else None,
                })
    except requests.RequestException:
        pass

    # 3. Music (iTunes Search API)
    try:
        music_res = requests.get(
            "https://itunes.apple.com/search",
            params={"term": query, "entity": "album", "limit": 6},
            timeout=5,
        )
        if music_res.ok:
            for album in music_res.json().get("results", []):
                artwork = album.get("artworkUrl100")
                # Upgrade iTunes artwork from 100x100 to 600x600 for crisp posters
                cover_url = artwork.replace("100x100bb", "600x600bb") if artwork else None
                date_str = album.get("releaseDate", "")

                results.append({
                    "external_id": f"itunes_{album.get('collectionId')}",
                    "title": album.get("collectionName", "Untitled"),
                    "type": "music",
                    "year": date_str[:4] if date_str else None,
                    "cover_url": cover_url,
                })
    except requests.RequestException:
        pass

    return render_template("search.html", query=query, results=results)


@app.route("/wishlist/add", methods=["POST"])
def add_to_wishlist():
    if session.get("user_id") is None:
        return redirect("/login")

    external_id = (request.form.get("external_id") or "").strip()
    title = request.form.get("title")
    media_type = request.form.get("type")
    year = request.form.get("year") or None
    cover_url = request.form.get("cover_url") or None

    if not external_id:
        flash("Missing item ID. Please refresh your search results and try again.", "error")
        return redirect("/")

    # Derive the API source from the external_id prefix
    if external_id.startswith("tmdb_"):
        source = "tmdb"
    elif external_id.startswith("ol_"):
        source = "openlibrary"
    elif external_id.startswith("itunes_"):
        source = "itunes"
    else:
        source = "unknown"

    db = get_db()

    existing = db.execute(
        "SELECT id FROM media WHERE external_id = ?",
        (external_id,),
    ).fetchone()

    if existing:
        media_id = existing["id"]
    else:
        cursor = db.execute(
            "INSERT INTO media (external_id, source, title, type, release_year, cover_url) VALUES (?, ?, ?, ?, ?, ?)",
            (external_id, source, title, media_type, year, cover_url),
        )
        media_id = cursor.lastrowid

    db.execute(
        "INSERT OR IGNORE INTO wishlists (user_id, media_id) VALUES (?, ?)",
        (session["user_id"], media_id),
    )
    db.commit()

    flash(f'Added "{title}" to your wishlist!', "success")
    return redirect("/wishlist")