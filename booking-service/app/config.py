from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    booking_db_host: str
    booking_db_port: int
    booking_db_name: str
    booking_db_user: str
    booking_db_password: str

    flight_grpc_host: str
    flight_grpc_port: int

    service_api_key: str

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.booking_db_user}:{self.booking_db_password}"
            f"@{self.booking_db_host}:{self.booking_db_port}/{self.booking_db_name}"
        )

    @property
    def grpc_target(self) -> str:
        return f"{self.flight_grpc_host}:{self.flight_grpc_port}"


settings = Settings()