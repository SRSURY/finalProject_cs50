-- Add the library app's database tables here. Initialize the database later
-- with Flask's CLI or a small setup script that executes this schema.
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    email TEXT UNIQUE,
    hash TEXT NOT NULL,
    display_name TEXT,
    bio TEXT,
    avatar_url TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE media (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT NOT NULL,         -- The ID from the API (e.g., '27205' from TMDB)
    source TEXT NOT NULL,              -- 'imdb', 'googlebooks', 'spotify', etc.
    title TEXT NOT NULL,
    type TEXT NOT NULL CHECK(type IN ('movie', 'series', 'book', 'music')),
    creator TEXT,                      -- Director, Author, or Artist
    release_year INTEGER,
    genre TEXT,
    description TEXT,
    cover_url TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source, external_id)        -- Prevents duplicate copies of the same item
);

CREATE TABLE favorites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    
);