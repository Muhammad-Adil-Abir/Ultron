"""Errors that carry a message fit to show to the user."""


class UltronError(Exception):
    """Base error. `user_message` is shown on screen and always addresses the user as Sir."""

    default = "Something went wrong, Sir. The details are in the log."

    def __init__(self, user_message: str | None = None, *, detail: str = "") -> None:
        self.user_message = user_message or self.default
        self.detail = detail
        super().__init__(detail or self.user_message)


class PathError(UltronError):
    default = "I cannot use my own folder, Sir. Please check that the drive is connected and writable."


class ConfigError(UltronError):
    default = "My settings file could not be saved, Sir. Please check the free space on the drive."


class AlreadyRunning(UltronError):
    default = "I am already running, Sir. Please use the window that is open."


class DatabaseError(UltronError):
    default = "My database could not be opened, Sir. Nothing has been changed."


class VaultError(UltronError):
    default = "The vault could not be opened, Sir."


class WrongPassword(VaultError):
    default = "That password did not open the vault, Sir."


class VaultLocked(VaultError):
    default = "The vault is locked, Sir. Please unlock it first."


class EngineError(UltronError):
    default = "The AI engine stopped answering, Sir."


class EngineUnavailable(EngineError):
    default = "No AI engine is ready, Sir. Please add a local model or a cloud key in Settings."


class Cancelled(UltronError):
    default = "Stopped, Sir."


class CloudError(EngineError):
    default = "The cloud provider did not answer, Sir."

    def __init__(self, user_message: str | None = None, *, detail: str = "", kind: str = "error") -> None:
        super().__init__(user_message, detail=detail)
        self.kind = kind


class CostCapReached(CloudError):
    default = "This would go over your monthly cloud limit, Sir, so I have not sent it."


class ConsentDeclined(UltronError):
    default = "Understood, Sir. Nothing was sent."


class SecretBlocked(UltronError):
    default = (
        "That message looks like it contains a password or key, Sir, so I have not given it to any AI. "
        "Please remove it and send the message again."
    )


class DocumentError(UltronError):
    default = "I could not read that document safely, Sir."


class VoiceUnavailable(UltronError):
    default = "Voice is not available right now, Sir."


class VisionUnavailable(UltronError):
    default = "I cannot look at images right now, Sir."


class ActionRefused(UltronError):
    default = "I am not able to do that, Sir."


class BackupError(UltronError):
    default = "The backup could not be completed, Sir. Your data has not been changed."
