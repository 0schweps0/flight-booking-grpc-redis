import uuid
from typing import Optional

import grpc
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy.orm import Session

import flight_pb2

from app.db import Base, engine, get_db
from app.grpc_client import get_stub, grpc_to_dict_flight
from app.models import Booking, BookingStatus
from app.schemas import BookingResponse, CreateBookingRequest

app = FastAPI(title="Booking Service")

# Временный стартовый вариант.
# Позже заменим на Alembic migrations.
Base.metadata.create_all(bind=engine)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/flights")
def search_flights(
    origin: str = Query(...),
    destination: str = Query(...),
    date: Optional[str] = Query(None),
):
    stub, metadata = get_stub()
    req = flight_pb2.SearchFlightsRequest(
        origin=origin,
        destination=destination,
    )
    try:
        response = stub.SearchFlights(req, metadata=metadata)
        return [grpc_to_dict_flight(f) for f in response.flights]
    except grpc.RpcError as e:
        raise HTTPException(status_code=502, detail=e.details())


@app.get("/flights/{flight_id}")
def get_flight(flight_id: str):
    stub, metadata = get_stub()
    try:
        flight = stub.GetFlight(
            flight_pb2.GetFlightRequest(flight_id=flight_id),
            metadata=metadata,
        )
        return grpc_to_dict_flight(flight)
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="Flight not found")
        raise HTTPException(status_code=502, detail=e.details())


@app.post("/bookings", response_model=BookingResponse)
def create_booking(payload: CreateBookingRequest, db: Session = Depends(get_db)):
    if payload.seat_count <= 0:
        raise HTTPException(status_code=400, detail="seat_count must be positive")

    booking_id = str(uuid.uuid4())
    stub, metadata = get_stub()

    try:
        flight = stub.GetFlight(
            flight_pb2.GetFlightRequest(flight_id=payload.flight_id),
            metadata=metadata,
        )
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="Flight not found")
        raise HTTPException(status_code=502, detail=e.details())

    try:
        stub.ReserveSeats(
            flight_pb2.ReserveSeatsRequest(
                booking_id=booking_id,
                flight_id=payload.flight_id,
                seat_count=payload.seat_count,
            ),
            metadata=metadata,
        )
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.RESOURCE_EXHAUSTED:
            raise HTTPException(status_code=409, detail="Not enough seats")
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

    stub, metadata = get_stub()
    try:
        stub.ReleaseReservation(
            flight_pb2.ReleaseReservationRequest(booking_id=booking_id),
            metadata=metadata,
        )
    except grpc.RpcError as e:
        raise HTTPException(status_code=502, detail=e.details())

    booking.status = BookingStatus.CANCELLED
    db.commit()
    db.refresh(booking)
    return booking