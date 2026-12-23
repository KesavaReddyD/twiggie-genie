"""Typed domain error catalogue shared by REST and MCP adapters."""

from enum import StrEnum


class ErrorCode(StrEnum):
    UNAUTHORIZED = "UNAUTHORIZED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    EMAIL_TAKEN = "EMAIL_TAKEN"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNKNOWN_CITY = "UNKNOWN_CITY"
    EVAL_DISABLED = "EVAL_DISABLED"

    RESTAURANT_NOT_FOUND = "RESTAURANT_NOT_FOUND"
    DISH_NOT_FOUND = "DISH_NOT_FOUND"
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    CART_ITEM_NOT_FOUND = "CART_ITEM_NOT_FOUND"

    DIET_VIOLATION = "DIET_VIOLATION"
    ALLERGEN_VIOLATION = "ALLERGEN_VIOLATION"
    QUANTITY_INVALID = "QUANTITY_INVALID"

    RESTAURANT_CLOSED = "RESTAURANT_CLOSED"
    CART_RESTAURANT_CONFLICT = "CART_RESTAURANT_CONFLICT"
    CART_EMPTY = "CART_EMPTY"

    CONFIRMATION_INVALID = "CONFIRMATION_INVALID"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    CONFIRMATION_USED = "CONFIRMATION_USED"
    CART_CHANGED = "CART_CHANGED"

    HIGH_VALUE_CONFIRMATION_REQUIRED = "HIGH_VALUE_CONFIRMATION_REQUIRED"
    ORDER_NOT_CANCELLABLE = "ORDER_NOT_CANCELLABLE"


ERROR_HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.UNAUTHORIZED: 401,
    ErrorCode.INVALID_CREDENTIALS: 401,
    ErrorCode.EMAIL_TAKEN: 409,
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.UNKNOWN_CITY: 422,
    ErrorCode.EVAL_DISABLED: 403,
    ErrorCode.RESTAURANT_NOT_FOUND: 404,
    ErrorCode.DISH_NOT_FOUND: 404,
    ErrorCode.ORDER_NOT_FOUND: 404,
    ErrorCode.CART_ITEM_NOT_FOUND: 404,
    ErrorCode.DIET_VIOLATION: 422,
    ErrorCode.ALLERGEN_VIOLATION: 422,
    ErrorCode.QUANTITY_INVALID: 422,
    ErrorCode.RESTAURANT_CLOSED: 409,
    ErrorCode.CART_RESTAURANT_CONFLICT: 409,
    ErrorCode.CART_EMPTY: 409,
    ErrorCode.CONFIRMATION_INVALID: 409,
    ErrorCode.CONFIRMATION_EXPIRED: 409,
    ErrorCode.CONFIRMATION_USED: 409,
    ErrorCode.CART_CHANGED: 409,
    ErrorCode.HIGH_VALUE_CONFIRMATION_REQUIRED: 409,
    ErrorCode.ORDER_NOT_CANCELLABLE: 409,
}


class DomainError(Exception):
    """Structured error raised by domain services."""

    def __init__(
        self,
        code: ErrorCode | str,
        message: str,
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = ErrorCode(code) if isinstance(code, str) else code
        self.message = message
        self.http_status = (
            http_status if http_status is not None else ERROR_HTTP_STATUS.get(self.code, 400)
        )

    def to_dict(self) -> dict[str, dict[str, str]]:
        return {"error": {"code": self.code.value, "message": self.message}}
