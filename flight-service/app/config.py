from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    flight_db_host: str
    flight_db_port: int
    flight_db_name: str
    flight_db_user: str
    flight_db_password: str

    redis_host: str
    redis_port: int

    flight_grpc_port: int
    service_api_key: str

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.flight_db_user}:{self.flight_db_password}"
            f"@{self.flight_db_host}:{self.flight_db_port}/{self.flight_db_name}"
        )


settings = Settings()