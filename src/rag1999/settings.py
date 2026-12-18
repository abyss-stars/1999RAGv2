from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    postgres_password: SecretStr
    postgres_host: str = "db"
    postgres_db: str = "rag1999"
    postgres_user: str = "rag1999"
