import grpc

from app.circuit_breaker import CircuitBreaker
from app.grpc_client import (
    get_flight_by_id,
    release_reservation,
    reserve_seats,
    search_flights,
)


breaker = CircuitBreaker(failure_threshold=5, recovery_timeout=15)

RETRYABLE_CODES = {
    grpc.StatusCode.UNAVAILABLE,
    grpc.StatusCode.DEADLINE_EXCEEDED,
}


def guarded_search_flights(origin: str, destination: str, date=None):
    breaker.before_request()
    try:
        result = search_flights(origin=origin, destination=destination, date=date)
        breaker.record_success()
        return result
    except grpc.RpcError as e:
        if e.code() in RETRYABLE_CODES:
            breaker.record_failure()
        else:
            breaker.record_success()
        raise


def guarded_get_flight_by_id(flight_id: str):
    breaker.before_request()
    try:
        result = get_flight_by_id(flight_id)
        breaker.record_success()
        return result
    except grpc.RpcError as e:
        if e.code() in RETRYABLE_CODES:
            breaker.record_failure()
        else:
            breaker.record_success()
        raise


def guarded_reserve_seats(booking_id: str, flight_id: str, seat_count: int):
    breaker.before_request()
    try:
        result = reserve_seats(
            booking_id=booking_id,
            flight_id=flight_id,
            seat_count=seat_count,
        )
        breaker.record_success()
        return result
    except grpc.RpcError as e:
        if e.code() in RETRYABLE_CODES:
            breaker.record_failure()
        else:
            breaker.record_success()
        raise


def guarded_release_reservation(booking_id: str):
    breaker.before_request()
    try:
        result = release_reservation(booking_id)
        breaker.record_success()
        return result
    except grpc.RpcError as e:
        if e.code() in RETRYABLE_CODES:
            breaker.record_failure()
        else:
            breaker.record_success()
        raise