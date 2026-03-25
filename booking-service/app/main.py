import uuid
from datetime import datetime, timezone
from typing import Optional

import grpc
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy.orm import Session

from app.db import get_db
from app.flight_gateway import (
    guarded_get_flight_by_id,
    guarded_release_reservation,
    guarded_reserve_seats,
    guarded_search_flights,
)
from app.grpc_client import grpc_to_dict_flight
from app.models import Booking, BookingStatus
from app.schemas import BookingResponse, CreateBookingRequest

app = FastAPI(title="Booking Service")


@app.middleware("http")
async def add_request_id_and_log(request: Request, call_next):
    import time

    request_id = str(uuid.uuid4())
    start_time = time.time()

    response = await call_next(request)

    duration_ms = int((time.time() - start_time) * 1000)
    response.headers["X-Request-Id"] = request_id

    print(
        {
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": duration_ms,
        },
        flush=True,
    )

    return response


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/flights")
def api_search_flights(
    origin: str = Query(...),
    destination: str = Query(...),
    date: Optional[str] = Query(None),
):
    date_ts = None
    if date:
        try:
            parsed_date = datetime.strptime(date, "%Y-%m-%d")
            date_ts = Timestamp()
            date_ts.FromDatetime(parsed_date.replace(tzinfo=timezone.utc))
        except ValueError:
            raise HTTPException(status_code=400, detail="date must be in YYYY-MM-DD format")

    try:
        response = guarded_search_flights(origin=origin, destination=destination, date=date_ts)
        return [grpc_to_dict_flight(f) for f in response.flights]
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            raise HTTPException(status_code=503, detail="Flight service unavailable")
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise HTTPException(status_code=504, detail="Flight service timeout")
        raise HTTPException(status_code=502, detail=e.details())


@app.get("/flights/{flight_id}")
def api_get_flight(flight_id: str):
    try:
        flight = guarded_get_flight_by_id(flight_id)
        return grpc_to_dict_flight(flight)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="Flight not found")
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            raise HTTPException(status_code=503, detail="Flight service unavailable")
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise HTTPException(status_code=504, detail="Flight service timeout")
        raise HTTPException(status_code=502, detail=e.details())


@app.post("/bookings", response_model=BookingResponse)
def create_booking(payload: CreateBookingRequest, db: Session = Depends(get_db)):
    if payload.seat_count <= 0:
        raise HTTPException(status_code=400, detail="seat_count must be positive")

    booking_id = str(uuid.uuid4())

    try:
        flight = guarded_get_flight_by_id(payload.flight_id)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="Flight not found")
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            raise HTTPException(status_code=503, detail="Flight service unavailable")
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise HTTPException(status_code=504, detail="Flight service timeout")
        raise HTTPException(status_code=502, detail=e.details())

    try:
        guarded_reserve_seats(
            booking_id=booking_id,
            flight_id=payload.flight_id,
            seat_count=payload.seat_count,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.RESOURCE_EXHAUSTED:
            raise HTTPException(status_code=409, detail="Not enough seats")
        if e.code() == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="Flight not found")
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            raise HTTPException(status_code=503, detail="Flight service unavailable")
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise HTTPException(status_code=504, detail="Flight service timeout")
        raise HTTPException(status_code=502, detail=e.details())

    booking = Booking(
        id=booking_id,
        user_id=payload.user_id,
        flight_id=payload.flight_id,
        passenger_name=payload.passenger_name,
        passenger_email=payload.passenger_email,
        seat_count=payload.seat_count,
        total_price=payload.seat_count * flight.price,
        status=BookingStatus.CONFIRMED,
    )

    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking


@app.get("/bookings/{booking_id}", response_model=BookingResponse)
def get_booking(booking_id: str, db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking


@app.get("/bookings", response_model=list[BookingResponse])
def list_bookings(user_id: str, db: Session = Depends(get_db)):
    return db.query(Booking).filter(Booking.user_id == user_id).all()


@app.post("/bookings/{booking_id}/cancel", response_model=BookingResponse)
def cancel_booking(booking_id: str, db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")

    if booking.status == BookingStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="Booking already cancelled")

    try:
        guarded_release_reservation(booking_id)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="Reservation not found")
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            raise HTTPException(status_code=503, detail="Flight service unavailable")
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise HTTPException(status_code=504, detail="Flight service timeout")
        raise HTTPException(status_code=502, detail=e.details())

    booking.status = BookingStatus.CANCELLED
    db.commit()
    db.refresh(booking)
    return booking