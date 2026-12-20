"""Structured rejection of physically impossible or unsupported state transitions."""


class PhysicalStateRejected(ValueError):
    """A requested interval cannot be committed; carries machine-readable details.

    Raised by pure sub-models and converted by the coupled coordinator into an
    UNAVAILABLE result with ``rejection_details``; no partial state is committed.
    """

    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code = code
        self.details = dict(details)

    def as_dict(self) -> dict:
        return {"code": self.code, "reason": str(self), **self.details}
