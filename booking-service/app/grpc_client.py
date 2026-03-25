import time

import grpc

import flight_pb2
import flight_pb2_grpc

from app.config import settings


RETRYABLE_CODES = {
    grpc.StatusCode.UNAVAILABLE,
    grpc.StatusCode.DEADLINE_EXCEEDED,
}

MAX_RETRIES = 3
BASE_DELAY_SECONDS = 0.1
GRPC_TIMEOUT_SECONDS = 2.0


def get_stub():
    channel = grpc.insecure_channel(settings.grpc_target)
    stub = flight_pb2_grpc.FlightServiceStub(channel)
    metadata = [("x-api-key", settings.service_api_key)]
    return stub, metadata


def grpc_to_dict_flight(flight):
    return {
        "id": flight.id,
        "flight_number": flight.flight_number,
        "airline": flight.airline,
        "origin": flight.origin,
        "destination": flight.destination,
        "departure_time": flight.departure_time.ToDatetime().isoformat()
        if flight.HasField("departure_time")
        else None,
        "arrival_time": flight.arrival_time.ToDatetime().isoformat()
        if flight.HasField("arrival_time")
        else None,
        "total_seats": flight.total_seats,
        "available_seats": flight.available_seats,
        "price": flight.price,
        "status": flight.status,
    }


def _call_with_retry(method, request, metadata):
    last_error = None

    for attempt in range(MAX_RETRIES):
        try:
            return method(
                request,
                metadata=metadata,
                timeout=GRPC_TIMEOUT_SECONDS,
            )
        except grpc.RpcError as e:
            last_error = e

            if e.code() not in RETRYABLE_CODES:
                raise

            if attempt == MAX_RETRIES - 1:
                raise

            delay = BASE_DELAY_SECONDS * (2 ** attempt)
            print(
                f"[GRPC RETRY] method={method._method.decode()} "
                f"attempt={attempt + 1} code={e.code().name} "
                f"sleep={delay}s",
                flush=True,
            )
            time.sleep(delay)

    raise last_error


def search_flights(origin: str, destination: str, date=None):
    stub, metadata = get_stub()
    request = flight_pb2.SearchFlightsRequest(
        origin=origin,
        destination=destination,
    )
    if date is not None:
        request.date.CopyFrom(date)

    return _call_with_retry(stub.SearchFlights, request, metadata)


def get_flight_by_id(flight_id: str):
    stub, metadata = get_stub()
    request = flight_pb2.GetFlightRequest(flight_id=flight_id)
    return _call_with_retry(stub.GetFlight, request, metadata)


def reserve_seats(booking_id: str, flight_id: str, seat_count: int):
    stub, metadata = get_stub()
    request = flight_pb2.ReserveSeatsRequest(
        booking_id=booking_id,
        flight_id=flight_id,
        seat_count=seat_count,
    )
    return _call_with_retry(stub.ReserveSeats, request, metadata)


def release_reservation(booking_id: str):
    stub, metadata = get_stub()
    request = flight_pb2.ReleaseReservationRequest(booking_id=booking_id)
    return _call_with_retry(stub.ReleaseReservation, request, metadata)