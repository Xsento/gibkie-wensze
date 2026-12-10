-- US-2: głosowanie na propozycje noclegów i atrakcji
-- Nowa baza: wystarczy `flask --app run init-db` (tworzy tabele z modeli).
-- Istniejąca baza PostgreSQL (bez kasowania danych): uruchom ten skrypt jeden raz.

-- Propozycje to wydarzenia wyjazdu; rodzaj rozróżnia kolumna category ('nocleg' / 'atrakcja').
CREATE TABLE IF NOT EXISTS events (
    id SERIAL PRIMARY KEY,
    trip_id INTEGER NOT NULL REFERENCES trips (id) ON DELETE CASCADE,
    name VARCHAR(80) NOT NULL,
    description VARCHAR(500),
    location VARCHAR(80),
    category VARCHAR(32) NOT NULL,
    date TIMESTAMP WITHOUT TIME ZONE,
    "voteDeadline" TIMESTAMP WITHOUT TIME ZONE,
    CONSTRAINT uq_trip_event_name UNIQUE (trip_id, name)
);

-- Jeden uczestnik może zagłosować na daną propozycję tylko raz.
CREATE TABLE IF NOT EXISTS event_votes (
    id SERIAL PRIMARY KEY,
    trip_member_id INTEGER NOT NULL REFERENCES trip_members (id) ON DELETE CASCADE,
    event_id INTEGER NOT NULL REFERENCES events (id) ON DELETE CASCADE,
    vote BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_member_event UNIQUE (trip_member_id, event_id)
);
