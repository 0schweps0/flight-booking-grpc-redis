from datetime import datetime
from pydantic import BaseModel, EmailStr


class CreateBookingRequest(BaseModel):
    user_id: str
    flight_id: str
    passenger_name: str
    passenger_email: EmailStr
    seat_count: int


class BookingResponse(BaseModel):
    id: str
    user_id: str
    flight_id: str
    passenger_name: str
    passenger_email: str
    seat_count: int
    total_price: float
    status: str
    created_at: datetime

    class Config:
        from_attributes = True