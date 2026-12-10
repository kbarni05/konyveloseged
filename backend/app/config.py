from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./konyveloseged.db"
    app_secret_key: str = "dev-secret-key-change-me-in-production-32chars"
    encryption_key: str = ""

    admin_email: str = "admin@konyveloseged.hu"
    admin_password: str = "admin1234"
    admin_name: str = "Főkönyvelő"

    upload_dir: str = "./uploads"
    rlb_nas_dir: str = "/mnt/rlb"

    nav_software_id: str = "HU1234567890123456"
    nav_software_name: str = "KonyveloSeged"
    nav_software_version: str = "1.0"
    nav_software_dev_name: str = "KonyveloSeged Fejleszto"
    nav_software_dev_contact: str = "info@konyveloseged.hu"
    nav_software_dev_country: str = "HU"
    nav_software_dev_tax_number: str = "12345678"


settings = Settings()
