class BusinessError(Exception):
    """Error de regla de negocio: se devuelve al cliente como HTTP 422 con mensaje legible."""

    def __init__(self, message: str, code: str = "business_error", status: int = 422):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


class NotFound(BusinessError):
    def __init__(self, what: str):
        super().__init__(f"{what} no encontrado(a)", "not_found", 404)


class Forbidden(BusinessError):
    def __init__(self, message: str = "No tiene permiso para esta operación"):
        super().__init__(message, "forbidden", 403)
