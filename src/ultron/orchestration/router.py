"""The engine table from the specification, as one small pure function that is tested in every combination."""

from dataclasses import dataclass
from enum import StrEnum

from ultron.core.types import Mode, Privacy


class Route(StrEnum):
    LOCAL = "local"
    CLOUD = "cloud"
    ASK_CLOUD = "ask_cloud"  # show exactly what would be sent, and wait for a yes
    NONE = "none"  # nothing suitable is ready
    REFUSE = "refuse"


@dataclass(frozen=True)
class Decision:
    route: Route
    reason: str
    offer_cloud: bool = False  # the interface may offer "ask the cloud instead", which still needs consent


def decide(mode: Mode, privacy: Privacy, *, allow_personal: bool, cloud_ready: bool, local_ready: bool) -> Decision:
    if privacy is Privacy.SECRET:
        return Decision(Route.REFUSE, "Secrets are never given to any AI.")
    if mode is Mode.LOCAL:
        return Decision(Route.LOCAL, "Local AI mode is on.") if local_ready else Decision(Route.NONE, "No local model is ready.")
    free_to_send = privacy is Privacy.GENERAL or (privacy is Privacy.PERSONAL and allow_personal)
    if mode is Mode.CLOUD:
        if not cloud_ready:
            return Decision(Route.NONE, "The cloud provider is not set up.")
        if free_to_send:
            return Decision(Route.CLOUD, "Cloud AI mode is on.")
        return Decision(Route.ASK_CLOUD, "This contains private content.")
    if free_to_send and cloud_ready:
        return Decision(Route.CLOUD, "Nothing private is included.")
    if local_ready:
        return Decision(
            Route.LOCAL,
            "Private content stays on this PC." if not free_to_send else "The cloud is not ready.",
            offer_cloud=cloud_ready and not free_to_send,
        )
    if cloud_ready:
        return Decision(Route.ASK_CLOUD, "This contains private content and no local model is ready.")
    return Decision(Route.NONE, "Neither a local model nor a cloud provider is ready.")
