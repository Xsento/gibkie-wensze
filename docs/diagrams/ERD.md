```mermaid
erDiagram
    USERS ||--o{ TRIP_MEMBERS : "uczestniczy (1:N)"
    TRIPS ||--o{ TRIP_MEMBERS : "posiada (1:N)"
    TRIP_MEMBERS ||--o{ AVAILABILITIES : "określa (1:N)"
    TRIPS ||--o{ EVENTS : "ma propozycje (1:N)"
    TRIP_MEMBERS ||--o{ EVENT_VOTES : "głosuje (1:N)"
    EVENTS ||--o{ EVENT_VOTES : "otrzymuje (1:N)"
    TRIPS ||--o{ EVENT_CATEGORIES : "definiuje kategorie (1:N)"

    USERS {
        int id PK
        string email "unique"
        string password_hash
        string name
    }

    TRIPS {
        int id PK
        string title
        date start_date
        date end_date
        date approved_start "nullable"
        date approved_end "nullable"
    }

    TRIP_MEMBERS {
        int id PK
        int trip_id FK "unique (trip_id, user_id)"
        int user_id FK
        string name
        boolean is_organizer
    }

    AVAILABILITIES {
        int id PK
        int trip_member_id FK "unique (trip_member_id, day)"
        date day
        boolean state
    }

    EVENTS {
        int id PK
        int trip_id FK "unique (trip_id, name)"
        string name
        string description "nullable"
        string location "nullable"
        string category "nocleg | atrakcja | nazwa z EVENT_CATEGORIES"
        datetime date "nullable"
        datetime voteDeadline "nullable, po terminie głosowanie zamknięte"
    }

    EVENT_VOTES {
        int id PK
        int trip_member_id FK "unique (trip_member_id, event_id)"
        int event_id FK
        boolean vote
    }

    EVENT_CATEGORIES {
        int id PK
        int trip_id FK "unique (trip_id, name)"
        string name
    }
```