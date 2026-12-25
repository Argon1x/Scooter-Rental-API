from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class WriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UserCreateRequest(WriteRequest):
    name: str = Field(..., min_length=1)
    login: str = Field(..., min_length=3, max_length=32)
    password: SecretStr = Field(..., min_length=8, max_length=128)
    user_type: str = Field(default="regular")


class UserUpdateRequest(WriteRequest):
    name: Optional[str] = Field(default=None, min_length=1)
    user_type: Optional[str] = Field(default=None)

    @field_validator("user_type")
    @classmethod
    def validate_type(cls, value):
        if value is None:
            raise ValueError("Поле 'user_type' не может быть null.")
        return value


class UserResponse(BaseModel):
    id: int
    name: str
    login: Optional[str] = None
    role: str
    user_type: str
    max_rentals: int
    rented_scooter_ids: List[int]
    rented_scooters: Optional[List[Dict[str, Any]]] = None


class ScooterCreateRequest(WriteRequest):
    model: str = Field(..., min_length=1)
    charge_level: int = Field(default=100, ge=0, le=100, strict=True)


class ScooterUpdateRequest(WriteRequest):
    model: Optional[str] = Field(default=None, min_length=1)
    charge_level: Optional[int] = Field(default=None, ge=0, le=100, strict=True)


class ScooterResponse(BaseModel):
    id: int
    model: str
    charge_level: int
    status: str
    current_user_id: Optional[int] = None
    current_user: Optional[Dict[str, Any]] = None


class RentalResponse(BaseModel):
    id: int
    user_id: Optional[int] = None
    scooter_id: Optional[int] = None
    status: str
    battery_used: Optional[int] = 0
    user_name: Optional[str] = None
    scooter_model: Optional[str] = None


class RentRequest(WriteRequest):
    user_id: Optional[int] = Field(default=None, gt=0, strict=True)


class ReturnRequest(WriteRequest):
    battery_used: int = Field(default=10, ge=0, le=100, strict=True)


class ChargeRequest(WriteRequest):
    amount: int = Field(default=50, gt=0, strict=True)


class OperationResponse(BaseModel):
    message: str
    scooter: ScooterResponse


class MessageResponse(BaseModel):
    message: str


class ErrorResponse(BaseModel):
    error: str
    status: int
