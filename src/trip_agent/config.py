"""Model and credential settings, read from the environment (and `.env`)."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

MODEL_VARIABLE = "TRIP_AGENT_MODEL"

# The Google provider accepts either name.
GOOGLE_KEY_VARIABLES = ("GOOGLE_API_KEY", "GEMINI_API_KEY")


class ConfigurationError(RuntimeError):
    """A required setting is missing from the environment."""


class MissingCredentialsError(ConfigurationError):
    """The configured model needs an API key that is not set."""


@dataclass(frozen=True)
class Settings:
    model: str


def load_settings() -> Settings:
    """Read `TRIP_AGENT_MODEL` and check the key it needs is present.

    The model has no default in code: the environment is the only place it is
    set, so `.env.example` shows the one value to change.

    Raises:
        ConfigurationError: `TRIP_AGENT_MODEL` is not set.
        MissingCredentialsError: a Google model is configured and no key is set.
            Both are raised before any model call, so a setup problem is never
            mistaken for a planning failure.
    """
    load_dotenv()
    model = os.environ.get(MODEL_VARIABLE)
    if not model:
        raise ConfigurationError(
            f"{MODEL_VARIABLE} is not set. Copy .env.example to .env, or set it "
            "to a Pydantic AI model id such as the one in .env.example."
        )

    if model.startswith("google") and not any(
        os.environ.get(name) for name in GOOGLE_KEY_VARIABLES
    ):
        raise MissingCredentialsError(
            f"GOOGLE_API_KEY is not set, and the model '{model}' needs it. "
            "Copy .env.example to .env and add a key from "
            "https://aistudio.google.com/apikey."
        )
    return Settings(model=model)
