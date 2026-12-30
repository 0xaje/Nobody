"""Why a job stops. No message here may hold a customer's value or a credential."""


class Refused(Exception):
    """Something was found, broken or not supported: the copy is not released."""


class Inconclusive(Exception):
    """Something required could not be checked: the copy is not released."""
