import grpc

import flight_pb2
import flight_pb2_grpc

from app.config import settings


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
        "departure_time": flight.departure_time.ToDatetime().isoformat() if flight.HasField("departure_time") else None,
        "arrival_time": flight.arrival_time.ToDatetime().isoformat() if flight.HasField("arrival_time") else None,
        "total_seats": flight.total_seats,
        "available_seats": flight.available_seats,
        "price": flight.price,
        "status": flight.status,
    }