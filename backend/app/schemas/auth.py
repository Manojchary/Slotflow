from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, SecretStr
from pydantic_core import PydanticCustomError

from app.domain.users import Role

MIN_PASSWORD_LENGTH = 12
# An upper limit stops huge inputs from tying up the password hasher.
MAX_PASSWORD_LENGTH = 128


def _check_new_password(password: SecretStr) -> SecretStr:
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise PydanticCustomError(
            "password_length",
            "Use between {minimum} and {maximum} characters.",
            {"minimum": MIN_PASSWORD_LENGTH, "maximum": MAX_PASSWORD_LENGTH},
        )
    return password


NewPassword = Annotated[
    SecretStr,
    AfterValidator(_check_new_password),
    Field(json_schema_extra={"minLength": MIN_PASSWORD_LENGTH, "maxLength": MAX_PASSWORD_LENGTH}),
]
# Login ignores the minimum, so the rules for new passwords can change later.
ExistingPassword = Annotated[SecretStr, Field(max_length=MAX_PASSWORD_LENGTH)]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: NewPassword


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: ExistingPassword


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    role: Role
