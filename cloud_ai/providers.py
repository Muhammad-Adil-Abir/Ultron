"""Provider facts, checked against the providers' own pages on 27 December 2026.

Prices are US dollars per million tokens. Model lists change often, so Settings can read the live list.
"""

from dataclasses import dataclass, field

CHECKED = "2026-12-27"
UNKNOWN_PRICE = (10.0, 50.0)  # used for estimates when a model is not listed, so the cap errs on the safe side


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    host: str
    base_url: str
    style: str  # openai | anthropic
    chat_model: str
    vision_model: str = ""
    stt_model: str = ""
    tts_model: str = ""
    tts_style: str = "openai"  # openai | gemini
    tts_voice: str = ""
    tts_languages: tuple[str, ...] = ("en",)
    prices: dict[str, tuple[float, float]] = field(default_factory=dict)
    stt_per_hour: float = 0.0
    stt_minimum_seconds: float = 0.0
    tts_per_million_chars: float = 0.0
    free_plan: bool = False
    free_plan_trains: bool = False
    key_page: str = ""
    data_note: str = ""


PROVIDERS: dict[str, Provider] = {
    p.id: p
    for p in (
        Provider(
            id="groq",
            name="Groq",
            host="api.groq.com",
            base_url="https://api.groq.com/openai/v1",
            style="openai",
            chat_model="openai/gpt-oss-120b",
            vision_model="qwen/qwen3.8-27b",
            stt_model="whisper-large-v3-turbo",
            tts_model="canopylabs/orpheus-v1-english",
            tts_voice="troy",
            prices={"openai/gpt-oss-120b": (0.33, 0.71), "openai/gpt-oss-20b": (0.17, 0.36), "qwen/qwen3.8-27b": (0.80, 4.00)},
            stt_per_hour=0.04,
            stt_minimum_seconds=10,
            tts_per_million_chars=22.0,
            free_plan=True,
            key_page="https://console.groq.com/keys",
            data_note="Groq says requests are not kept by default. Error and abuse logs may be kept for up to 30 days. "
            "You can switch on zero data retention in Groq's Data Controls.",
        ),
        Provider(
            id="gemini",
            name="Google Gemini",
            host="generativelanguage.googleapis.com",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
            style="openai",
            chat_model="gemini-3.5-flash-lite",
            vision_model="gemini-3.5-flash-lite",
            tts_model="gemini-3.8-flash-lite-tts",
            tts_style="gemini",
            tts_voice="Charon",
            tts_languages=("en", "bn"),
            prices={"gemini-3.5-flash-lite": (0.30, 2.50), "gemini-3.8-flash": (1.50, 7.50)},
            tts_per_million_chars=10.0,
            free_plan=True,
            free_plan_trains=True,
            key_page="https://aistudio.google.com/apikey",
            data_note="On Gemini's free plan Google may use what you send to improve its products, so I only send General "
            "content there. Paid use is not used that way.",
        ),
        Provider(
            id="openai",
            name="OpenAI",
            host="api.openai.com",
            base_url="https://api.openai.com/v1",
            style="openai",
            chat_model="gpt-6-luna",
            vision_model="gpt-6-luna",
            stt_model="gpt-4o-mini-transcribe",
            tts_model="gpt-4o-mini-tts",
            tts_voice="onyx",
            tts_languages=("en", "bn"),
            prices={"gpt-6-luna": (0.10, 0.50), "gpt-6.1-terra": (1.00, 5.00), "gpt-6.2-sol": (2.00, 10.00)},
            stt_per_hour=0.18,
            tts_per_million_chars=15.0,
            key_page="https://platform.openai.com/api-keys",
            data_note="Please check OpenAI's current data policy for your account before sending private content.",
        ),
        Provider(
            id="anthropic",
            name="Anthropic Claude",
            host="api.anthropic.com",
            base_url="https://api.anthropic.com/v1",
            style="anthropic",
            chat_model="claude-haiku-5-5",
            vision_model="claude-haiku-5-5",
            prices={"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-6": (2.00, 10.00), "claude-opus-5-6": (4.00, 20.00)},
            key_page="https://platform.claude.com/settings/keys",
            data_note="Please check Anthropic's current data policy for your account before sending private content.",
        ),
    )
}
HOSTS = tuple(p.host for p in PROVIDERS.values())
DOWNLOAD_HOSTS = ("huggingface.co", ".huggingface.co", ".hf.co")


def price(provider: str, model: str) -> tuple[float, float]:
    return PROVIDERS[provider].prices.get(model, UNKNOWN_PRICE)


def cost(provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
    per_in, per_out = price(provider, model)
    return (input_tokens * per_in + output_tokens * per_out) / 1_000_000


def estimate_tokens(text: str) -> int:
    """Rough and deliberately high: about three characters a token in English, one in Bangla."""
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    return ascii_chars // 3 + (len(text) - ascii_chars) + 8
