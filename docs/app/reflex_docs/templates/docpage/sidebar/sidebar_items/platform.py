"""Platform navigation shared by the desktop sidebar, drawer and page links."""

from reflex_site_shared.route import Route

from reflex_docs.pages.docs import ai_builder, cloud_cliref, hosting, platform
from reflex_docs.templates.docpage.sidebar.sidebar_items.item import create_item
from reflex_docs.templates.docpage.sidebar.state import SideBarItem


def _page(label: str, route: Route) -> SideBarItem:
    """Give a guide a task-specific label while keeping its original route."""
    return SideBarItem(names=label, link=route.path)


def _group(label: str, *items: SideBarItem) -> SideBarItem:
    """Group guides under a collapsible sidebar label."""
    return SideBarItem(names=label, children=list(items))


def _automation_link(label: str, anchor: str) -> SideBarItem:
    """Link to an automation topic without repeating the guide in the pager."""
    return SideBarItem(
        names=label,
        link=f"{ai_builder.features.workflows.path}#{anchor}",
        exclude_from_prev_next=True,
    )


def _guides(label: str, *routes: Route) -> SideBarItem:
    """Use the original guide names for provider and reference pages."""
    if len(routes) == 1:
        return _group(label, _page(label, routes[0]))
    return _group(label, *(create_item(route) for route in routes))


onboarding = _group(
    "Onboarding",
    _group(
        "Getting Started",
        _page("Platform Overview", platform.index),
        _page("Connect Data & Context", platform.connect_data),
        _page("Start Your First Thread", platform.first_thread),
        _page("Onboard Your Team", platform.onboard_team),
    ),
)

threads = _group(
    "Threads",
    _group(
        "Asking Questions",
        _page("How Threads Work", ai_builder.overview.what_is_reflex_build),
        _page("Working with Threads", ai_builder.features.apps_and_threads),
        _page("Prompting Tips", ai_builder.overview.best_practices),
        _page("Attachments", ai_builder.features.image_as_prompt),
    ),
    _group(
        "Working with the Agent",
        _page("Planning", ai_builder.features.planning),
        _page("Agent Tools", ai_builder.features.agent_tools),
        _page("Controls & Collaboration", ai_builder.features.generation_controls),
        _automation_link("Schedule a Thread", "schedule-an-agent-thread"),
    ),
)

data = _group(
    "Data & Context",
    _group(
        "Data Sources",
        _page("Connect a Source", ai_builder.features.integration_shortcut),
        _page("Data Explorer", ai_builder.features.data_explorer),
        _page("Project & App Secrets", ai_builder.features.secrets),
    ),
    _group(
        "Company Context",
        _page("Knowledge", ai_builder.features.knowledge),
        _page("Design Systems", ai_builder.features.design_systems),
    ),
    _group(
        "Databases",
        _page("External Databases", ai_builder.integrations.database),
        _page("Managed Databases", ai_builder.features.managed_database),
    ),
    _group(
        "Files & References",
        _page("Files", ai_builder.files),
        _page("Images", ai_builder.images),
        _page("URLs", ai_builder.urls),
        _page("Figma References", ai_builder.figma),
    ),
    _group(
        "APIs & Webhooks",
        _page("Call an External API", ai_builder.apis),
        _page("Send a Webhook", ai_builder.webhooks),
    ),
)

apps = _group(
    "Apps",
    _group(
        "Create an App",
        _page("Build Your First App", ai_builder.overview.tutorial),
        _page("Templates", ai_builder.overview.templates),
    ),
    _group(
        "Editor & Preview",
        _page("Review Changes", ai_builder.features.editor_modes),
        _page("Restore a Checkpoint", ai_builder.features.restore_checkpoint),
    ),
    _group(
        "Code & Git",
        _page("Code Workspace", ai_builder.features.file_tree),
        _page("Python Libraries", ai_builder.python_libraries),
        _page("Install Packages", ai_builder.features.installing_external_packages),
        _page("Project Repositories", ai_builder.features.connect_to_git_providers),
        _page("Connect to GitHub", ai_builder.features.connect_to_github),
    ),
    _group(
        "Testing & Security",
        _page("Automated Testing", ai_builder.features.automated_testing),
        _page("Scan App Code", hosting.security_scan),
    ),
    _group(
        "Settings & Access",
        _page("App Settings", ai_builder.app_lifecycle.general),
        _page("User Authentication", ai_builder.features.user_authentication),
        _page("Share an App", ai_builder.app_lifecycle.share_app),
    ),
    _group(
        "Reuse & Export",
        _page("Copy an App", ai_builder.app_lifecycle.copy_app),
        _page("Fork an App", ai_builder.app_lifecycle.fork_app),
        _page("Download Source", ai_builder.app_lifecycle.download_app),
    ),
)

automations = _group(
    "Automations",
    _group(
        "Create & Test",
        _page("Automation Overview", ai_builder.features.workflows),
        _automation_link("Create an Automation", "create-an-automation"),
        _automation_link("Add a Step", "add-a-step-from-the-canvas"),
        _automation_link("Test an Automation", "test-an-automation"),
    ),
    _group(
        "Triggers",
        _automation_link("Trigger Overview", "triggers"),
        _automation_link("Webhook Triggers", "webhook-triggers"),
        _automation_link("Schedules", "schedule-triggers"),
    ),
    _group(
        "Monitor Automations",
        _automation_link("Runs & Events", "runs-and-events"),
        _automation_link("Retries", "retries"),
        _automation_link("Troubleshooting", "troubleshooting"),
    ),
)

deployments = _group(
    "Deployments",
    _group(
        "Publish an App",
        _page("Publish from Apps", ai_builder.app_lifecycle.deploy_app),
        _page("Deploy from the CLI", hosting.deploy_quick_start),
        _page("GitHub Actions", hosting.deploy_with_github_actions),
    ),
    _group(
        "Manage Deployments",
        _page("Environments", ai_builder.app_lifecycle.deployment_environments),
        _page("Releases & Rollbacks", hosting.app_management),
        _page("Scaling", hosting.scaling),
    ),
    _group(
        "Configuration",
        _page("Cloud Config File", hosting.config_file),
        _page("Machine Types", hosting.machine_types),
        _page("Regions", hosting.regions),
        _page("Environment Variables", hosting.secrets_environment_vars),
        _page("Custom Domains", hosting.custom_domains),
    ),
    _group(
        "Hosting Options",
        _page("Connected Clouds", hosting.cloud_providers),
        _page("Bring Your Own Cloud", hosting.bring_your_own_cloud),
        _page("Google Cloud Run", hosting.deploy_to_gcp),
        _page("Databricks", hosting.databricks),
        _page("Self-Hosting", hosting.self_hosting),
    ),
)

observability = _group(
    "Observability",
    _group(
        "Monitor Apps",
        _page("Observability Overview", ai_builder.app_lifecycle.observability),
        _page("Runtime Logs", hosting.logs),
    ),
)

catalog = _group(
    "Integration Catalog",
    _guides("Browse Integrations", ai_builder.integrations.overview),
    _guides(
        "AI Models",
        ai_builder.integrations.anthropic,
        ai_builder.integrations.cartesia,
        ai_builder.integrations.cohere,
        ai_builder.integrations.gemini,
        ai_builder.integrations.groq,
        ai_builder.integrations.hugging_face,
        ai_builder.integrations.openai,
        ai_builder.integrations.perplexity,
        ai_builder.integrations.replicate,
        ai_builder.integrations.roboflow,
        ai_builder.integrations.together,
    ),
    _guides(
        "Authentication",
        ai_builder.integrations.auth0,
        ai_builder.integrations.clerk,
        ai_builder.integrations.custom_oidc,
        ai_builder.integrations.google,
        ai_builder.integrations.keycloak,
        ai_builder.integrations.microsoft_entra_id,
        ai_builder.integrations.okta,
    ),
    _guides(
        "Data Platforms",
        ai_builder.integrations.atlan,
        ai_builder.integrations.aws,
        ai_builder.integrations.bigquery,
        ai_builder.integrations.databricks,
        ai_builder.integrations.mongodb,
        ai_builder.integrations.snowflake,
        ai_builder.integrations.supabase,
    ),
    _guides(
        "Documents & Storage",
        ai_builder.integrations.box,
        ai_builder.integrations.google_docs,
        ai_builder.integrations.google_drive,
        ai_builder.integrations.google_sheets,
        ai_builder.integrations.google_slides,
        ai_builder.integrations.notion,
        ai_builder.integrations.onedrive,
    ),
    _guides(
        "Sales & CRM",
        ai_builder.integrations.clay,
        ai_builder.integrations.hubspot,
        ai_builder.integrations.nooks,
    ),
    _guides(
        "Email & Calendars",
        ai_builder.integrations.circleback,
        ai_builder.integrations.gmail,
        ai_builder.integrations.google_calendar,
        ai_builder.integrations.outlook_calendar,
        ai_builder.integrations.outlook_mail,
        ai_builder.integrations.resend,
        ai_builder.integrations.twilio,
        ai_builder.integrations.zoom,
    ),
    _guides(
        "Developer Tools",
        ai_builder.integrations.aggrid,
        ai_builder.integrations.agno,
        ai_builder.integrations.github,
        ai_builder.integrations.http_api,
        ai_builder.integrations.jira,
        ai_builder.integrations.linear,
        ai_builder.integrations.lucid,
        ai_builder.integrations.private_http_api,
    ),
    _guides("Stripe", ai_builder.integrations.stripe),
    _guides(
        "Legacy Integrations",
        ai_builder.integrations.azure_auth,
        ai_builder.integrations.descope,
        ai_builder.integrations.google_auth,
        ai_builder.integrations.okta_auth,
    ),
)

administration = _group(
    "Organization & Access",
    _group(
        "Organization",
        _page("Organization Overview", ai_builder.organization.overview),
        _page("Cloud Accounts", ai_builder.organization.cloud_providers),
        _page("Policies & Limits", ai_builder.organization.policies_and_limits),
        _page("Audit Logs", ai_builder.organization.audit_logs),
    ),
    _group(
        "Projects",
        _page("Project Overview", ai_builder.overview.project_overview),
        _page("Project Settings", hosting.project_settings),
        _page("Project Access", ai_builder.organization.project_access),
        _page("Custom Project Roles", ai_builder.organization.custom_roles),
        _page("Project Approvals", ai_builder.organization.deployment_approvals),
        _page("Move Projects & Apps", ai_builder.organization.moving_projects_and_apps),
    ),
    _group(
        "Members & Teams",
        _page("Members & Seats", ai_builder.organization.members),
        _page("Teams", ai_builder.organization.teams),
        _page("Roles & Permissions", ai_builder.organization.roles_and_permissions),
    ),
    _group(
        "Identity & Provisioning",
        _page("Domains & Auto-Join", ai_builder.organization.domains),
        _page("Single Sign-On", ai_builder.organization.sso),
        _page("Directory Sync (SCIM)", ai_builder.organization.provisioning),
        _page("Auto-Provisioning", ai_builder.organization.automated_provisioning),
        _page("Service Accounts", ai_builder.organization.service_accounts),
        _page("API Tokens", hosting.tokens),
    ),
    _group(
        "Billing & Usage",
        _page("Billing", hosting.billing),
        _page("Compute", hosting.compute),
        _page("Usage", ai_builder.organization.usage),
    ),
)

developer_tools = _group(
    "Developer Tools",
    _group(
        "Agent Toolkit",
        _page("Local Coding Assistants", ai_builder.integrations.agent_toolkit),
        _page("Project Setup", ai_builder.features.agent_toolkit),
        _page("Reflex MCP Overview", ai_builder.integrations.mcp_overview),
        _page("Install Reflex MCP", ai_builder.integrations.mcp_installation),
        _page("Agent Skills", ai_builder.integrations.skills),
        _page("AGENTS.md & CLAUDE.md", ai_builder.integrations.agents_md),
    ),
    _guides("Generations API", ai_builder.generations_api),
    _guides("CLI Reference", *cloud_cliref.pages),
)

platform_items = [
    _group(
        "Platform",
        onboarding,
        threads,
        data,
        apps,
        automations,
        deployments,
        observability,
        developer_tools,
    ),
    _group("Integrations", catalog),
    _group("Administration", administration),
]
