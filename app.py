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


def create_app():
    app = Flask(__name__, instance_relative_config=True)

    secret_key = os.getenv("SECRET_KEY")
    if not secret_key:
        raise RuntimeError("Set SECRET_KEY in your environment or .env file.")

    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        SECRET_KEY=secret_key,
        DATABASE=os.path.join(app.instance_path, "library.db"),
        SESSION_TYPE="filesystem",
        SESSION_FILE_DIR=os.path.join(app.instance_path, "flask_session"),
        SESSION_PERMANENT=False,
    )

    Session(app)
    app.teardown_appcontext(close_db)

    @app.route("/")
    def index():
        return render_template("index.html")

    return app


app = create_app()

