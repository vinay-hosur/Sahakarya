"""Server-owned catalog for adapters that SAHAKARYA actually implements."""

PROVIDER_REGISTRY: dict[str, dict[str, str | tuple[str, ...]]] = {
    "github": {
        "display_name": "GitHub",
        "auth_method": "Fine-grained GitHub token or Descope Outbound App",
        "endpoint": "https://api.githubcopilot.com/mcp/",
        "protocol": "MCP Streamable HTTP",
        "read_capabilities": (
            "Repository metadata, README, file tree, and selected source files",
            "Read-only MCP issue, code, and pull request search",
        ),
        "verification_behavior": (
            "MCP initialization and tool discovery against the fixed GitHub endpoint"
        ),
        "descope_app_setting": "descope_github_outbound_app_id",
        "descope_app_default": "github",
    },
    "slack": {
        "display_name": "Slack",
        "auth_method": "Slack user OAuth or Descope Outbound App",
        "endpoint": "https://mcp.slack.com/mcp",
        "protocol": "MCP Streamable HTTP",
        "read_capabilities": (
            "Read-only Slack MCP search tools with a query input",
            "Conversation context permitted by the connected user's scopes",
        ),
        "verification_behavior": "OAuth token exchange, then MCP initialization and tool discovery",
        "descope_app_setting": "descope_slack_outbound_app_id",
        "descope_app_default": "slack",
    },
    "telegram": {
        "display_name": "Telegram",
        "auth_method": "Telegram Bot API token",
        "endpoint": "https://api.telegram.org",
        "protocol": "Telegram Bot API webhook",
        "read_capabilities": ("New text and caption messages from explicitly enabled groups",),
        "verification_behavior": "getMe, setWebhook, and getWebhookInfo URL verification",
    },
}

MCP_PROVIDERS = {
    provider: details
    for provider, details in PROVIDER_REGISTRY.items()
    if details["protocol"] == "MCP Streamable HTTP"
}
