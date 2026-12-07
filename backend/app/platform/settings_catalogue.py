"""Setting definitions: platform settings plus every registered agent's settings."""

from app.agents.base import SettingDef

PLATFORM_SETTINGS: dict[str, SettingDef] = {
    "ai.enabled": SettingDef(
        True, "Allow AI assistance in this organisation (the server must also have AI_ENABLED=true and an "
              "Anthropic API key)", "bool"),
    "ai.monthly_token_limit": SettingDef(
        0, "Most AI tokens (input + output) this organisation may use per calendar month (UTC); 0 means no limit",
        "int", 0, 1_000_000_000),
    "retention.source_files_days": SettingDef(
        2555, "Retention for uploaded source files in days (default ~7 years)", "int", 30, 36500),
}


def all_setting_defs() -> dict[str, SettingDef]:
    from app.agents.registry import all_agents

    defs = dict(PLATFORM_SETTINGS)
    for agent in all_agents():
        defs.update(agent.settings)
    return defs
