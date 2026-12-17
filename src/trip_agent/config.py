"""Model and credential settings, read from the environment (and `.env`)."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

DEFAULT_MODEL = "google:gemini-3.8-flash"

# The Google provider accepts either name.
GOOGLE_KEY_VARIABLES = ("GOOGLE_API_KEY", "GEMINI_API_KEY")


class MissingCredentialsError(RuntimeError):
    """The configured model needs an API key that is not set."""


@dataclass(frozen=True)
class Settings:
    model: str


def load_settings() -> Settings:
    """Read `TRIP_AGENT_MODEL` and check the key it needs is present.

    Raises:
        MissingCredentialsError: a Google model is configured and no key is set.
            Raised before any model call, so a missing key is never mistaken
            for a planning failure.
    """
    load_dotenv()
    model = os.environ.get("TRIP_AGENT_MODEL") or DEFAULT_MODEL

    if model.startswith("google") and not any(
        os.environ.get(name) for name in GOOGLE_KEY_VARIABLES
    ):
        raise MissingCredentialsError(
            f"GOOGLE_API_KEY is not set, and the model '{model}' needs it. "
            "Copy .env.example to .env and add a key from "
            "https://aistudio.google.com/apikey."
        )
    return Settings(model=model)
