import os
import sqlite3
import requests
from datetime import datetime, timezone
from werkzeug.utils import secure_filename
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

def get_spotify_token():
    client_id = os.getenv("SPOTIFY_CLIENT_ID")
    client_secret = os.getenv("SPOTIFY_CLIENT_SECRET")
    if not client_id or not client_secret:
        return None

    try:
        res = requests.post(
            "https://accounts.spotify.com/api/token",
            data={"grant_type": "client_credentials"},
            auth=(client_id, client_secret),
            timeout=5,
        )
        if res.ok:
            return res.json().get("access_token")
    except requests.RequestException:
        pass
    return None

app = Flask(__name__, instance_relative_config=True)
app.config["DATABASE"] = os.path.join(app.instance_path, "library.db")
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads", "avatars")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def format_member_since(created_at_str):
    if not created_at_str:
        return "just joined"
    try:
        created = datetime.strptime(created_at_str[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        days = (now - created).days

        if days < 1:
            return "today"
        elif days < 30:
            return f"{days} day{'s' if days != 1 else ''}"
        elif days < 365:
            months = days // 30
            return f"{months} month{'s' if months != 1 else ''}"
        else:
            years = days // 365
            return f"{years} year{'s' if years != 1 else ''}"
    except ValueError:
        return "a while"
    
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
                "INSERT INTO users (username, hash, created_at) VALUES (?, ?, CURRENT_TIMESTAMP)",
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

        # 1. Update profile (username, email, bio, avatar)
        if action == "update_profile":
            new_username = request.form.get("username", "").strip()
            new_email = request.form.get("email", "").strip() or None
            new_bio = request.form.get("bio", "").strip() or None

            if not new_username:
                flash("Username cannot be empty.", "error")
                return redirect("/settings")

            # Handle optional avatar upload
            avatar_file = request.files.get("avatar")
            new_avatar_url = None
            if avatar_file and avatar_file.filename:
                if allowed_file(avatar_file.filename):
                    ext = avatar_file.filename.rsplit(".", 1)[1].lower()
                    filename = secure_filename(f"user_{user_id}.{ext}")
                    avatar_file.save(os.path.join(UPLOAD_FOLDER, filename))
                    new_avatar_url = f"/static/uploads/avatars/{filename}"
                else:
                    flash("Invalid image format. Use PNG, JPG, GIF, or WebP.", "error")
                    return redirect("/settings")

            try:
                if new_avatar_url:
                    db.execute(
                        "UPDATE users SET username = ?, email = ?, bio = ?, avatar_url = ? WHERE id = ?",
                        (new_username, new_email, new_bio, new_avatar_url, user_id),
                    )
                else:
                    db.execute(
                        "UPDATE users SET username = ?, email = ?, bio = ? WHERE id = ?",
                        (new_username, new_email, new_bio, user_id),
                    )
                db.commit()
                flash("Profile updated!", "success")
            except sqlite3.IntegrityError:
                flash("That username is already taken.", "error")

        # 2. Save preferences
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

    user = db.execute(
        "SELECT id, username, email, bio, avatar_url, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()

    member_for = format_member_since(user["created_at"])
    return render_template("settings.html", user=user, member_for=member_for)

@app.route("/search")
def search():
    if session.get("user_id") is None:
        return redirect("/login")

    query = request.args.get("q", "").strip()
    media_filter = request.args.get("type", "all")   # all, movie, series, book, music
    sort_by = request.args.get("sort", "relevance")  # relevance, title_asc, title_desc, year_desc, year_asc

    if not query:
        return redirect("/")

    results = []

    # 1. Movies & Series (TMDB)
    if media_filter in("all", "movie", "series"):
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

        # OMDb (Movies & Series)
            omdb_key = os.getenv("OMDB_API_KEY")
            if omdb_key:
                try:
                    omdb_res = requests.get(
                        "https://www.omdbapi.com/",
                        params={"apikey": omdb_key, "s": query},
                        timeout=5,
                    )
                    if omdb_res.ok and omdb_res.json().get("Response") == "True":
                        for item in omdb_res.json().get("Search", [])[:6]:
                            item_type = item.get("Type")
                            if item_type not in ("movie", "series"):
                                continue
        
                            poster = item.get("Poster")
                            results.append({
                                "external_id": f"omdb_{item.get('imdbID')}",
                                "title": item.get("Title", "Untitled"),
                                "type": item_type,
                                "year": item.get("Year", "")[:4] or None,
                                "cover_url": poster if poster and poster != "N/A" else None,
                            })
                except requests.RequestException:
                    pass
        pass

    # 2. Books (Google Books)
    if media_filter in ("all", "book"):
        google_key = os.getenv("GOOGLE_BOOKS_API_KEY")
        if google_key:
            try:
                gb_res = requests.get(
                    "https://www.googleapis.com/books/v1/volumes",
                    params={"q": query, "maxResults": 6, "key": google_key},
                    timeout=5,
                )
                if gb_res.ok:
                    for item in gb_res.json().get("items", []):
                        info = item.get("volumeInfo", {})
                        image_links = info.get("imageLinks", {})
                        date_str = info.get("publishedDate", "")

                        results.append({
                            "external_id": f"gbooks_{item.get('id')}",
                            "title": info.get("title", "Untitled"),
                            "type": "book",
                            "year": date_str[:4] if date_str else None,
                            "cover_url": image_links.get("thumbnail"),
                        })
            except requests.RequestException:
                pass
            # 3. Books (Open Library)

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
        pass

    if media_filter in ("all", "music"):

        # 4. Music (Spotify)
        sp_token = get_spotify_token()
        if sp_token:
            try:
                sp_res = requests.get(
                    "https://api.spotify.com/v1/search",
                    headers={"Authorization": f"Bearer {sp_token}"},
                    params={"q": query, "type": "album", "limit": 6},
                    timeout=5,
                )
                if sp_res.ok:
                    for album in sp_res.json().get("albums", {}).get("items", []):
                        images = album.get("images", [])
                        cover_url = images[0]["url"] if images else None
                        date_str = album.get("release_date", "")

                        results.append({
                            "external_id": f"spotify_{album.get('id')}",
                            "title": album.get("name", "Untitled"),
                            "type": "music",
                            "year": date_str[:4] if date_str else None,
                            "cover_url": cover_url,
                        })
            except requests.RequestException:
                pass

        
        # 5. Music (iTunes)
        try:
            music_res = requests.get(
                "https://itunes.apple.com/search",
                params={"term": query, "entity": "album", "limit": 6},
                timeout=5,
            )
            if music_res.ok:
                for album in music_res.json().get("results", []):
                    artwork = album.get("artworkUrl100")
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

        pass

    if media_filter != "all":
        results = [item for item in results if item["type"] == media_filter]

    # Sort results
    def get_year(item):
        try:
            return int(item["year"])
        except (TypeError, ValueError):
            return 0

    if sort_by == "title_asc":
        results.sort(key=lambda x: (x["title"] or "").lower())
    elif sort_by == "title_desc":
        results.sort(key=lambda x: (x["title"] or "").lower(), reverse=True)
    elif sort_by == "year_desc":
        results.sort(key=get_year, reverse=True)
    elif sort_by == "year_asc":
        # Push items with no year to the bottom
        results.sort(key=lambda x: get_year(x) if get_year(x) > 0 else 9999)

    db = get_db()
    user_wishlists = db.execute(
        "SELECT id, name FROM wishlists WHERE user_id = ? ORDER BY name ASC",
        (session["user_id"],),
    ).fetchall()

    return render_template(
        "search.html",
        query=query,
        results=results,
        media_filter=media_filter,
        sort_by=sort_by,
        user_wishlists=user_wishlists,
    )

@app.route("/wishlist")
def wishlist():
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    wishlists = db.execute(
        """
        SELECT w.id, w.name, w.genre,
               COUNT(wi.media_id) AS item_count,
               (
                   SELECT m.cover_url
                   FROM wishlist_items wi2
                   JOIN media m ON wi2.media_id = m.id
                   WHERE wi2.wishlist_id = w.id AND m.cover_url IS NOT NULL
                   ORDER BY wi2.added_at DESC
                   LIMIT 1
               ) AS cover_url
        FROM wishlists w
        LEFT JOIN wishlist_items wi ON w.id = wi.wishlist_id
        WHERE w.user_id = ?
        GROUP BY w.id
        ORDER BY w.created_at DESC
        """,
        (session["user_id"],),
    ).fetchall()

    return render_template("wishlists.html", wishlists=wishlists)


@app.route("/wishlist/create", methods=["POST"])
def create_wishlist():
    if session.get("user_id") is None:
        return redirect("/login")

    name = (request.form.get("name") or "").strip()
    genre = (request.form.get("genre") or "").strip() or "General"

    if not name:
        flash("Wishlist name cannot be empty.", "error")
        return redirect("/wishlist")

    db = get_db()
    db.execute(
        "INSERT INTO wishlists (user_id, name, genre) VALUES (?, ?, ?)",
        (session["user_id"], name, genre),
    )
    db.commit()

    flash(f'Created wishlist "{name}"!', "success")
    return redirect("/wishlist")


@app.route("/wishlist/<int:wishlist_id>")
def view_wishlist(wishlist_id):
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    wl = db.execute(
        "SELECT * FROM wishlists WHERE id = ? AND user_id = ?",
        (wishlist_id, session["user_id"]),
    ).fetchone()

    if wl is None:
        flash("Wishlist not found.", "error")
        return redirect("/wishlist")

    items = db.execute(
        """
        SELECT m.id, m.title, m.type, m.release_year, m.cover_url
        FROM wishlist_items wi
        JOIN media m ON wi.media_id = m.id
        WHERE wi.wishlist_id = ?
        ORDER BY wi.added_at DESC
        """,
        (wishlist_id,),
    ).fetchall()

    return render_template("wishlist_detail.html", wishlist=wl, items=items)


@app.route("/wishlist/<int:wishlist_id>/remove/<int:media_id>", methods=["POST"])
def remove_from_wishlist(wishlist_id, media_id):
    if session.get("user_id") is None:
        return redirect("/login")
    db = get_db()
    # Verify the wishlist belongs to the logged-in user
    wl = db.execute(
        "SELECT id FROM wishlists WHERE id = ? AND user_id = ?",
        (wishlist_id, session["user_id"]),
    ).fetchone()

    if wl:
        db.execute(
            "DELETE FROM wishlist_items WHERE wishlist_id = ? AND media_id = ?",
            (wishlist_id, media_id),
        )
        db.commit()
        flash("Removed from wishlist.", "success")

    return redirect(f"/wishlist/{wishlist_id}")


@app.route("/wishlist/<int:wishlist_id>/delete", methods=["POST"])
def delete_wishlist(wishlist_id):
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    db.execute(
        "DELETE FROM wishlists WHERE id = ? AND user_id = ?",
        (wishlist_id, session["user_id"]),
    )
    db.commit()
    flash("Wishlist deleted.", "success")
    return redirect("/wishlist")

@app.route("/wishlist/add", methods=["POST"])
def add_to_wishlist():
    if session.get("user_id") is None:
        return redirect("/login")

    wishlist_id = request.form.get("wishlist_id")
    external_id = (request.form.get("external_id") or "").strip()
    title = request.form.get("title")
    media_type = request.form.get("type")
    year = request.form.get("year") or None
    cover_url = request.form.get("cover_url") or None

    if not wishlist_id or not external_id:
        flash("Please select a wishlist first.", "error")
        return redirect("/wishlist")

    if external_id.startswith("tmdb_"):
        source = "tmdb"
    elif external_id.startswith("omdb_"):
        source = "omdb"
    elif external_id.startswith("gbooks_"):
        source = "google_books"
    elif external_id.startswith("ol_"):
        source = "openlibrary"
    elif external_id.startswith("spotify_"):
        source = "spotify"
    elif external_id.startswith("itunes_"):
        source = "itunes"
    else:
        source = "unknown"

    db = get_db()

    # Verify the target wishlist belongs to the user
    wl = db.execute(
        "SELECT id FROM wishlists WHERE id = ? AND user_id = ?",
        (wishlist_id, session["user_id"]),
    ).fetchone()
    if wl is None:
        flash("Invalid wishlist.", "error")
        return redirect("/wishlist")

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
        "INSERT OR IGNORE INTO wishlist_items (wishlist_id, media_id) VALUES (?, ?)",
        (wishlist_id, media_id),
    )
    db.commit()

    flash(f'Added "{title}" to your wishlist!', "success")
    return redirect(f"/wishlist/{wishlist_id}")



@app.route("/my-lists/add", methods=["POST"])
def add_to_my_lists():
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    media_id = request.form.get("media_id")
    status = request.form.get("status", "completed")

    # If coming from Search, find or insert the media record first
    if not media_id:
        external_id = (request.form.get("external_id") or "").strip()
        title = request.form.get("title")
        media_type = request.form.get("type")
        year = request.form.get("year") or None
        cover_url = request.form.get("cover_url") or None

        if not external_id:
            flash("Missing item ID.", "error")
            return redirect("/")

        if external_id.startswith("tmdb_"):
            source = "tmdb"
        elif external_id.startswith("omdb_"):
            source = "omdb"
        elif external_id.startswith("gbooks_"):
            source = "google_books"
        elif external_id.startswith("ol_"):
            source = "openlibrary"
        elif external_id.startswith("spotify_"):
            source = "spotify"
        elif external_id.startswith("itunes_"):
            source = "itunes"
        else:
            source = "unknown"

        existing = db.execute(
            "SELECT id FROM media WHERE external_id = ?", (external_id,)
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
        """
        INSERT INTO user_library (user_id, media_id, status)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id, media_id) DO UPDATE SET status = excluded.status
        """,
        (session["user_id"], media_id, status),
    )
    from_wishlist_id = request.form.get("from_wishlist_id")
    if from_wishlist_id:
        wl = db.execute(
            "SELECT id FROM wishlists WHERE id = ? AND user_id = ?",
            (from_wishlist_id, session["user_id"]),
        ).fetchone()
        if wl:
            db.execute(
                "DELETE FROM wishlist_items WHERE wishlist_id = ? AND media_id = ?",
                (from_wishlist_id, media_id),
            )

    db.commit()

    if from_wishlist_id:
        flash("Moved from wishlist to My Lists!", "success")
    else:
        flash("Saved to My Lists!", "success")

    return redirect("/my-lists")


@app.route("/my-lists/favorite/<int:media_id>", methods=["POST"])
def toggle_favorite(media_id):
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    db.execute(
        """
        UPDATE user_library
        SET is_favorite = CASE WHEN is_favorite = 1 THEN 0 ELSE 1 END
        WHERE user_id = ? AND media_id = ?
        """,
        (session["user_id"], media_id),
    )
    db.commit()
    return redirect(request.referrer or "/my-lists")


@app.route("/my-lists/remove/<int:media_id>", methods=["POST"])
def remove_from_my_lists(media_id):
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    db.execute(
        "DELETE FROM user_library WHERE user_id = ? AND media_id = ?",
        (session["user_id"], media_id),
    )
    db.commit()
    flash("Removed from My Lists.", "success")
    return redirect("/my-lists")


MEDIA_FOLDERS = [
    {"type": "movie", "label": "Movies", "icon": "🎬"},
    {"type": "series", "label": "Series", "icon": "📺"},
    {"type": "book", "label": "Books", "icon": "📚"},
    {"type": "music", "label": "Music", "icon": "🎵"},
]


def get_library_folders(db, user_id, favorites_only=False):
    fav_clause = "AND ul.is_favorite = 1" if favorites_only else ""
    rows = db.execute(
        f"""
        SELECT m.type,
               COUNT(ul.media_id) AS item_count,
               (
                   SELECT m2.cover_url
                   FROM user_library ul2
                   JOIN media m2 ON ul2.media_id = m2.id
                   WHERE ul2.user_id = ?
                     AND m2.type = m.type
                     {"AND ul2.is_favorite = 1" if favorites_only else ""}
                     AND m2.cover_url IS NOT NULL
                   ORDER BY ul2.added_at DESC
                   LIMIT 1
               ) AS cover_url
        FROM user_library ul
        JOIN media m ON ul.media_id = m.id
        WHERE ul.user_id = ? {fav_clause}
        GROUP BY m.type
        """,
        (user_id, user_id),
    ).fetchall()

    stats = {row["type"]: row for row in rows}
    folders = []
    for f in MEDIA_FOLDERS:
        row = stats.get(f["type"])
        folders.append({
            "type": f["type"],
            "label": f["label"],
            "icon": f["icon"],
            "item_count": row["item_count"] if row else 0,
            "cover_url": row["cover_url"] if row else None,
        })
    return folders


@app.route("/my-lists")
def my_lists():
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    folders = get_library_folders(db, session["user_id"], favorites_only=False)
    return render_template("my_lists.html", folders=folders)


@app.route("/my-lists/<media_type>")
def my_lists_folder(media_type):
    if session.get("user_id") is None:
        return redirect("/login")

    folder = next((f for f in MEDIA_FOLDERS if f["type"] == media_type), None)
    if folder is None:
        return redirect("/my-lists")

    db = get_db()
    items = db.execute(
        """
        SELECT m.id, m.title, m.type, m.release_year, m.cover_url,
               ul.status, ul.is_favorite
        FROM user_library ul
        JOIN media m ON ul.media_id = m.id
        WHERE ul.user_id = ? AND m.type = ?
        ORDER BY ul.added_at DESC
        """,
        (session["user_id"], media_type),
    ).fetchall()

    return render_template(
        "library_folder.html",
        items=items,
        folder_label=folder["label"],
        back_url="/my-lists",
        back_label="My Lists",
        is_favorites_view=False,
    )


@app.route("/favorites")
def favorites():
    if session.get("user_id") is None:
        return redirect("/login")

    db = get_db()
    folders = get_library_folders(db, session["user_id"], favorites_only=True)
    return render_template("favorites.html", folders=folders)


@app.route("/favorites/<media_type>")
def favorites_folder(media_type):
    if session.get("user_id") is None:
        return redirect("/login")

    folder = next((f for f in MEDIA_FOLDERS if f["type"] == media_type), None)
    if folder is None:
        return redirect("/favorites")

    db = get_db()
    items = db.execute(
        """
        SELECT m.id, m.title, m.type, m.release_year, m.cover_url,
               ul.status, ul.is_favorite
        FROM user_library ul
        JOIN media m ON ul.media_id = m.id
        WHERE ul.user_id = ? AND ul.is_favorite = 1 AND m.type = ?
        ORDER BY ul.added_at DESC
        """,
        (session["user_id"], media_type),
    ).fetchall()

    return render_template(
        "library_folder.html",
        items=items,
        folder_label=f"★ Favorite {folder['label']}",
        back_url="/favorites",
        back_label="Favorites",
        is_favorites_view=True,
    )