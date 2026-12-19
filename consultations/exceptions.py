from rest_framework.exceptions import APIException


class InvalidAction(APIException):
    """Raised for wrong state transitions and business-rule failures. DRF turns it into HTTP 400."""

    status_code = 400
    default_detail = "This action is not allowed."
    default_code = "invalid_action"
