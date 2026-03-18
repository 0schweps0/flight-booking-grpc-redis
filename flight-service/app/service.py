from concurrent import futures
from datetime import datetime, timezone

import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy import select
from sqlalchemy.orm import Session

import flight_pb2
import flight_pb2_grpc

from app.config import settings
from app.db import Base, SessionLocal, engine
from app.models import Flight, FlightStatus, ReservationStatus, SeatReservation


def check_auth(context: grpc.ServicerContext):
    metadata = dict(context.invocation_metadata())
    api_key = metadata.get("x-api-key")
    if api_key != settings.service_api_key:
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "Invalid service credentials")


def to_timestamp(dt: datetime) -> Timestamp:
    ts = Timestamp()
    ts.FromDatetime(dt.replace(tzinfo=timezone.utc))
    return ts


def map_flight_status(status: FlightStatus):
    return {
        FlightStatus.SCHEDULED: flight_pb2.SCHEDULED,
        FlightStatus.DEPARTED: flight_pb2.DEPARTED,
        FlightStatus.CANCELLED: flight_pb2.CANCELLED,
        FlightStatus.COMPLETED: flight_pb2.COMPLETED,
    }[status]


def map_reservation_status(status: ReservationStatus):
    return {
        ReservationStatus.ACTIVE: flight_pb2.ACTIVE,
        ReservationStatus.RELEASED: flight_pb2.RELEASED,
        ReservationStatus.EXPIRED: flight_pb2.EXPIRED,
    }[status]


def flight_to_proto(flight: Flight):
    return flight_pb2.FlightMessage(
        id=flight.id,
        flight_number=flight.flight_number,
        airline=flight.airline,
        origin=flight.origin,
        destination=flight.destination,
        departure_time=to_timestamp(flight.departure_time),
        arrival_time=to_timestamp(flight.arrival_time),
        total_seats=flight.total_seats,
        available_seats=flight.available_seats,
        price=float(flight.price),
        status=map_flight_status(flight.status),
    )


class FlightService(flight_pb2_grpc.FlightServiceServicer):
    def SearchFlights(self, request, context):
        check_auth(context)

        db: Session = SessionLocal()
        try:
            query = db.query(Flight).filter(
                Flight.origin == request.origin,
                Flight.destination == request.destination,
                Flight.status == FlightStatus.SCHEDULED,
            )

            flights = query.all()
            return flight_pb2.SearchFlightsResponse(
                flights=[flight_to_proto(f) for f in flights]
            )
        finally:
            db.close()

    def GetFlight(self, request, context):
        check_auth(context)

        db: Session = SessionLocal()
        try:
            flight = db.get(Flight, request.flight_id)
            if not flight:
                context.abort(grpc.StatusCode.NOT_FOUND, "Flight not found")
            return flight_to_proto(flight)
        finally:
            db.close()

    def ReserveSeats(self, request, context):
        check_auth(context)

        if request.seat_count <= 0:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "seat_count must be positive")

        db: Session = SessionLocal()
        try:
            existing = db.query(SeatReservation).filter(
                SeatReservation.booking_id == request.booking_id
            ).first()

            if existing and existing.status == ReservationStatus.ACTIVE:
                return flight_pb2.ReserveSeatsResponse(
                    reservation_id=existing.id,
                    status=map_reservation_status(existing.status),
                )

            flight = (
                db.query(Flight)
                .filter(Flight.id == request.flight_id)
                .with_for_update()
                .first()
            )

            if not flight:
                context.abort(grpc.StatusCode.NOT_FOUND, "Flight not found")

            if flight.status != FlightStatus.SCHEDULED:
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, "Flight is not schedulable")

            if flight.available_seats < request.seat_count:
                context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, "Not enough seats")

            flight.available_seats -= request.seat_count

            reservation = SeatReservation(
                booking_id=request.booking_id,
                flight_id=request.flight_id,
                seat_count=request.seat_count,
                status=ReservationStatus.ACTIVE,
            )
            db.add(reservation)
            db.commit()
            db.refresh(reservation)

            return flight_pb2.ReserveSeatsResponse(
                reservation_id=reservation.id,
                status=map_reservation_status(reservation.status),
            )
        finally:
            db.close()

    def ReleaseReservation(self, request, context):
        check_auth(context)

        db: Session = SessionLocal()
        try:
            reservation = (
                db.query(SeatReservation)
                .filter(SeatReservation.booking_id == request.booking_id)
                .with_for_update()
                .first()
            )

            if not reservation:
                context.abort(grpc.StatusCode.NOT_FOUND, "Reservation not found")

            if reservation.status != ReservationStatus.ACTIVE:
                return flight_pb2.ReleaseReservationResponse(
                    released=False,
                    status=map_reservation_status(reservation.status),
                )

            flight = (
                db.query(Flight)
                .filter(Flight.id == reservation.flight_id)
                .with_for_update()
                .first()
            )

            if not flight:
                context.abort(grpc.StatusCode.NOT_FOUND, "Flight not found")

            flight.available_seats += reservation.seat_count
            reservation.status = ReservationStatus.RELEASED
            db.commit()

            return flight_pb2.ReleaseReservationResponse(
                released=True,
                status=map_reservation_status(reservation.status),
            )
        finally:
            db.close()


def make_server():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    flight_pb2_grpc.add_FlightServiceServicer_to_server(FlightService(), server)
    server.add_insecure_port(f"[::]:{settings.flight_grpc_port}")
    return server