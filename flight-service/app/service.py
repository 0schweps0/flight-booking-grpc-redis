from concurrent import futures
from datetime import datetime, timezone
import json

import grpc
import redis
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy import func
from sqlalchemy.orm import Session

import flight_pb2
import flight_pb2_grpc

from app.config import settings
from app.db import SessionLocal
from app.models import Flight, FlightStatus, ReservationStatus, SeatReservation


redis_client = redis.Redis(
    host=settings.redis_host,
    port=settings.redis_port,
    decode_responses=True,
)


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


def flight_to_cache_dict(flight: Flight):
    return {
        "id": flight.id,
        "flight_number": flight.flight_number,
        "airline": flight.airline,
        "origin": flight.origin,
        "destination": flight.destination,
        "departure_time": flight.departure_time.isoformat(),
        "arrival_time": flight.arrival_time.isoformat(),
        "total_seats": flight.total_seats,
        "available_seats": flight.available_seats,
        "price": float(flight.price),
        "status": map_flight_status(flight.status),
    }


def cache_dict_to_proto(data: dict):
    departure_dt = datetime.fromisoformat(data["departure_time"])
    arrival_dt = datetime.fromisoformat(data["arrival_time"])

    return flight_pb2.FlightMessage(
        id=data["id"],
        flight_number=data["flight_number"],
        airline=data["airline"],
        origin=data["origin"],
        destination=data["destination"],
        departure_time=to_timestamp(departure_dt),
        arrival_time=to_timestamp(arrival_dt),
        total_seats=data["total_seats"],
        available_seats=data["available_seats"],
        price=data["price"],
        status=data["status"],
    )


def flight_cache_key(flight_id: str) -> str:
    return f"flight:{flight_id}"


def search_cache_key(origin: str, destination: str, date_value: str | None) -> str:
    safe_date = date_value or "all"
    return f"search:{origin}:{destination}:{safe_date}"


def invalidate_flight_cache(flight_id: str) -> None:
    redis_client.delete(flight_cache_key(flight_id))


def invalidate_search_cache() -> None:
    keys = redis_client.keys("search:*")
    if keys:
        redis_client.delete(*keys)


class FlightService(flight_pb2_grpc.FlightServiceServicer):
    def SearchFlights(self, request, context):
        check_auth(context)

        date_value = None
        if request.HasField("date"):
            date_value = request.date.ToDatetime().date().isoformat()

        cache_key = search_cache_key(request.origin, request.destination, date_value)
        cached = redis_client.get(cache_key)

        if cached:
            print(f"[CACHE HIT] {cache_key}", flush=True)
            data = json.loads(cached)
            return flight_pb2.SearchFlightsResponse(
                flights=[cache_dict_to_proto(item) for item in data]
            )

        print(f"[CACHE MISS] {cache_key}", flush=True)

        db: Session = SessionLocal()
        try:
            query = db.query(Flight).filter(
                Flight.origin == request.origin,
                Flight.destination == request.destination,
                Flight.status == FlightStatus.SCHEDULED,
            )

            if request.HasField("date"):
                requested_date = request.date.ToDatetime().date()
                query = query.filter(func.date(Flight.departure_time) == requested_date)

            flights = query.all()
            proto_flights = [flight_to_proto(f) for f in flights]

            redis_client.set(
                cache_key,
                json.dumps([flight_to_cache_dict(f) for f in flights]),
                ex=300,
            )

            return flight_pb2.SearchFlightsResponse(flights=proto_flights)
        finally:
            db.close()

    def GetFlight(self, request, context):
        check_auth(context)

        cache_key = flight_cache_key(request.flight_id)
        cached = redis_client.get(cache_key)

        if cached:
            print(f"[CACHE HIT] {cache_key}", flush=True)
            data = json.loads(cached)
            return cache_dict_to_proto(data)

        print(f"[CACHE MISS] {cache_key}", flush=True)

        db: Session = SessionLocal()
        try:
            flight = db.get(Flight, request.flight_id)
            if not flight:
                context.abort(grpc.StatusCode.NOT_FOUND, "Flight not found")

            proto_flight = flight_to_proto(flight)

            redis_client.set(
                cache_key,
                json.dumps(flight_to_cache_dict(flight)),
                ex=300,
            )

            return proto_flight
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

            invalidate_flight_cache(request.flight_id)
            invalidate_search_cache()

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

            invalidate_flight_cache(flight.id)
            invalidate_search_cache()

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