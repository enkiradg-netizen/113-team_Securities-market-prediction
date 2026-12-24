from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[\w.-]+$"),
    ]
    password: SecretStr = Field(
        min_length=8,
        max_length=128,
        description="От 8 до 128 символов, хотя бы один непробельный символ.",
    )

    @field_validator("password")
    @classmethod
    def reject_blank_password(cls, password: SecretStr) -> SecretStr:
        if password.get_secret_value().isspace():
            raise ValueError("Пароль не может состоять только из пробельных символов")
        return password


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
