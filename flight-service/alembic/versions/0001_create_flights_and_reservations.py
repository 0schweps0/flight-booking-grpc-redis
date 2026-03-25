"""create flights and seat reservations

Revision ID: 0001_create_flights_and_reservations
Revises: None
Create Date: 2026-03-25 18:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_flights"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    flight_status = sa.Enum(
        "SCHEDULED",
        "DEPARTED",
        "CANCELLED",
        "COMPLETED",
        name="flight_status",
    )

    reservation_status = sa.Enum(
        "ACTIVE",
        "RELEASED",
        "EXPIRED",
        name="reservation_status",
    )

    op.create_table(
        "flights",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("flight_number", sa.String(), nullable=False),
        sa.Column("airline", sa.String(), nullable=False),
        sa.Column("origin", sa.String(length=3), nullable=False),
        sa.Column("destination", sa.String(length=3), nullable=False),
        sa.Column("departure_time", sa.DateTime(), nullable=False),
        sa.Column("arrival_time", sa.DateTime(), nullable=False),
        sa.Column("total_seats", sa.Integer(), nullable=False),
        sa.Column("available_seats", sa.Integer(), nullable=False),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("status", flight_status, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("flight_number", "departure_time", name="uq_flight_number_departure_time"),
        sa.CheckConstraint("total_seats > 0", name="chk_total_seats_positive"),
        sa.CheckConstraint("available_seats >= 0", name="chk_available_seats_nonnegative"),
        sa.CheckConstraint("price > 0", name="chk_price_positive"),
    )

    op.create_index("ix_flights_origin", "flights", ["origin"], unique=False)
    op.create_index("ix_flights_destination", "flights", ["destination"], unique=False)
    op.create_index("ix_flights_departure_time", "flights", ["departure_time"], unique=False)

    op.create_table(
        "seat_reservations",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("booking_id", sa.String(), nullable=False),
        sa.Column("flight_id", sa.String(), nullable=False),
        sa.Column("seat_count", sa.Integer(), nullable=False),
        sa.Column("status", reservation_status, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["flight_id"], ["flights.id"]),
        sa.UniqueConstraint("booking_id", name="uq_reservation_booking_id"),
        sa.CheckConstraint("seat_count > 0", name="chk_seat_count_positive"),
    )

    op.create_index("ix_seat_reservations_booking_id", "seat_reservations", ["booking_id"], unique=False)
    op.create_index("ix_seat_reservations_flight_id", "seat_reservations", ["flight_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_seat_reservations_flight_id", table_name="seat_reservations")
    op.drop_index("ix_seat_reservations_booking_id", table_name="seat_reservations")
    op.drop_table("seat_reservations")

    op.drop_index("ix_flights_departure_time", table_name="flights")
    op.drop_index("ix_flights_destination", table_name="flights")
    op.drop_index("ix_flights_origin", table_name="flights")
    op.drop_table("flights")

    sa.Enum(name="reservation_status").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="flight_status").drop(op.get_bind(), checkfirst=True)