"""Secrets from the environment or v2/.env. Settings that are not secret live in adlc.yaml.

Service-account tokens only (adlc-bot), never a personal token.
"""

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_ignore_empty=True,  # `NAME=` counts as not set
        extra="ignore",  # .env also holds POSTGRES_* for Docker Compose
        hide_input_in_errors=True,  # a validation error must not echo a value
    )

    # SecretStr prints as ******; call .get_secret_value() only where the value is used.
    database_url: SecretStr
    sentry_auth_token: SecretStr | None = None
    elastic_url: str | None = None
    elastic_api_key: SecretStr | None = None
    jira_url: str | None = None  # e.g. https://jira.company.com (Data Center base URL)
    jira_pat: SecretStr | None = None  # Personal Access Token of the adlc-bot account
    # Jira Cloud signs in with these two, over Atlassian's MCP server (agent-interface scopes)
    jira_email: str | None = None
    jira_api_token: SecretStr | None = None
    # How to sign in. "": an email and API token mean mcp, else a PAT. Cookie is never guessed.
    jira_auth: Literal["", "mcp", "cookie", "pat"] = ""
    jira_cookie: SecretStr | None = None  # a browser's Cookie header: acts as that person
    jira_webhook_secret: SecretStr | None = None  # shared with Jira's webhook, signs each call
    aws_profile: str | None = None  # Bedrock, from D0.2
    github_token: SecretStr | None = Field(  # either name works in .env
        default=None, validation_alias=AliasChoices("GITHUB_TOKEN", "ADLC_GITHUB_TOKEN")
    )  # fine-grained, one repo: only for pull_requests: github
    anthropic_api_key: SecretStr | None = None  # paid: only used when a model says `anthropic`
    openai_api_key: SecretStr | None = None  # paid: only used when a model says `openai`
    langfuse_host: str | None = None  # self-hosted, see infra/langfuse/
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_project_id: str = "adlc"  # infra/langfuse sets this id on its first start
    alert_webhook_url: SecretStr | None = None  # a Teams or Slack incoming webhook
    adlc_scenario: str = ""  # demo mode: a folder with recorded events, logs and model answers
    adlc_tickets: str = ""  # a tickets JSON file instead of Jira
    adlc_config: str = ""  # another adlc.yaml (the demo uses one)
    # "password": the dashboard asks for an email and password (add people with `adlc user`)
    adlc_login: Literal["off", "password"] = "off"
    adlc_secure_cookie: bool = False  # True once the dashboard is served over https
    adlc_prs: str = ""  # where local pull requests are written; empty = v2/prs
    adlc_models: str = ""  # a name from `model_sets` in adlc.yaml: "openai" or "anthropic"


def load_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
