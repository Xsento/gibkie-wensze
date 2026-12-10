-- US-2: kategorie głosowania dodawane przez uczestników wyjazdu.
-- Kategorie 'nocleg' i 'atrakcja' są wbudowane i nie wymagają wpisów w tej tabeli.
-- Istniejąca baza PostgreSQL (bez kasowania danych): uruchom ten skrypt jeden raz.

CREATE TABLE IF NOT EXISTS event_categories (
    id SERIAL PRIMARY KEY,
    trip_id INTEGER NOT NULL REFERENCES trips (id) ON DELETE CASCADE,
    name VARCHAR(32) NOT NULL,
    CONSTRAINT uq_trip_category_name UNIQUE (trip_id, name)
);
