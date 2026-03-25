```mermaid
erDiagram
    FLIGHTS {
        string id PK
        string flight_number
        string airline
        string origin
        string destination
        datetime departure_time
        datetime arrival_time
        int total_seats
        int available_seats
        numeric price
        string status
    }

    SEAT_RESERVATIONS {
        string id PK
        string booking_id UK
        string flight_id FK
        int seat_count
        string status
        datetime created_at
    }

    BOOKINGS {
        string id PK
        string user_id
        string flight_id
        string passenger_name
        string passenger_email
        int seat_count
        numeric total_price
        string status
        datetime created_at
    }

    FLIGHTS ||--o{ SEAT_RESERVATIONS : has