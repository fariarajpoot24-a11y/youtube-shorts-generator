"""
services/errors.py
One exception type used by the whole pipeline. 'code' is a short machine-readable
string, 'message' is shown to the user, 'hint' tells them how to fix it.
"""


class PipelineError(Exception):
    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint

    def to_dict(self):
        return {"code": self.code, "message": self.message, "hint": self.hint}
