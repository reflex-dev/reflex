from ..state import SideBarItem
from .item import create_item


def get_sidebar_items_platform_get_started():
    """Build the Platform sidebar's Get Started section.

    Returns:
        The Platform overview and the Reflex Build introduction pages.
    """
    from reflex_docs.pages.docs import ai_builder, platform

    return [
        SideBarItem(
            names="Overview",
            children=[
                SideBarItem(
                    names="Overview",
                    alt_name_for_next_prev="Platform Overview",
                    link=platform.index.path,
                )
            ],
        ),
        create_item(
            "Reflex Build",
            children=[
                ai_builder.overview.what_is_reflex_build,
                ai_builder.overview.tutorial,
                ai_builder.overview.best_practices,
                ai_builder.overview.templates,
                ai_builder.overview.project_overview,
            ],
        ),
    ]


def get_sidebar_items_platform_build():
    """Build the Platform sidebar's Build section.

    Returns:
        The Reflex Build guides, grouped by task.
    """
    from reflex_docs.pages.docs import ai_builder

    return [
        create_item(
            "Builder",
            children=[
                ai_builder.features.editor_modes,
                ai_builder.features.apps_and_threads,
                ai_builder.features.planning,
                ai_builder.features.generation_controls,
                ai_builder.features.agent_tools,
                ai_builder.features.restore_checkpoint,
                ai_builder.features.knowledge,
                ai_builder.features.design_systems,
                ai_builder.features.image_as_prompt,
            ],
        ),
        create_item(
            "Code",
            children=[
                ai_builder.features.file_tree,
                ai_builder.features.installing_external_packages,
                ai_builder.features.connect_to_github,
                ai_builder.features.connect_to_git_providers,
                ai_builder.features.automated_testing,
                ai_builder.features.agent_toolkit,
            ],
        ),
        create_item(
            "App Features",
            children=[
                ai_builder.features.secrets,
                ai_builder.features.user_authentication,
                ai_builder.features.workflows,
                ai_builder.features.integration_shortcut,
                ai_builder.features.data_explorer,
                ai_builder.features.managed_database,
            ],
        ),
        create_item(
            "App Lifecycle",
            children=[
                ai_builder.app_lifecycle.general,
                ai_builder.app_lifecycle.download_app,
                ai_builder.app_lifecycle.copy_app,
                ai_builder.app_lifecycle.fork_app,
                ai_builder.app_lifecycle.share_app,
            ],
        ),
        create_item("API", children=[ai_builder.generations_api]),
    ]


def get_sidebar_items_platform_deploy():
    """Build the Platform sidebar's Deploy section.

    Returns:
        The deployment, hosting, and Cloud CLI reference pages, grouped by task.
    """
    from reflex_docs.pages.docs import ai_builder, cloud_cliref, hosting

    return [
        create_item(
            "Deploy",
            children=[
                ai_builder.app_lifecycle.deploy_app,
                hosting.deploy_quick_start,
                hosting.deploy_with_github_actions,
                hosting.config_file,
            ],
        ),
        create_item(
            "Configure",
            children=[
                ai_builder.app_lifecycle.deployment_environments,
                hosting.machine_types,
                hosting.regions,
                hosting.secrets_environment_vars,
                hosting.custom_domains,
            ],
        ),
        create_item(
            "Operate",
            children=[
                hosting.app_management,
                hosting.logs,
                ai_builder.app_lifecycle.observability,
                hosting.security_scan,
            ],
        ),
        create_item(
            "Your Own Infrastructure",
            children=[
                hosting.cloud_providers,
                hosting.bring_your_own_cloud,
                hosting.deploy_to_gcp,
                hosting.databricks,
                hosting.self_hosting,
                hosting.scaling,
            ],
        ),
        create_item("CLI Reference", children=cloud_cliref.pages),
    ]


def get_sidebar_items_platform_organization():
    """Build the Platform sidebar's Organization section.

    Returns:
        The organization, project, and billing pages.
    """
    from reflex_docs.pages.docs import ai_builder, hosting

    return [
        create_item(
            "Organization",
            children=[
                ai_builder.organization.overview,
                ai_builder.organization.members,
                ai_builder.organization.teams,
                ai_builder.organization.roles_and_permissions,
                ai_builder.organization.domains,
                ai_builder.organization.sso,
                ai_builder.organization.provisioning,
                ai_builder.organization.automated_provisioning,
                ai_builder.organization.service_accounts,
                hosting.tokens,
                ai_builder.organization.cloud_providers,
                ai_builder.organization.policies_and_limits,
                ai_builder.organization.audit_logs,
                ai_builder.organization.moving_projects_and_apps,
            ],
        ),
        create_item(
            "Projects",
            children=[
                hosting.project_settings,
                ai_builder.organization.project_access,
                ai_builder.organization.custom_roles,
                ai_builder.organization.deployment_approvals,
            ],
        ),
        create_item(
            "Billing and Usage",
            children=[
                hosting.billing,
                hosting.compute,
                ai_builder.organization.usage,
            ],
        ),
    ]


def get_sidebar_items_platform_integrations():
    """Build the Platform sidebar's Integrations section.

    Returns:
        The integration guides, grouped by category with legacy cards last.
    """
    from reflex_docs.pages.docs import ai_builder

    return [
        create_item("Overview", children=[ai_builder.integrations.overview]),
        create_item(
            "AI Models",
            children=[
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
            ],
        ),
        create_item(
            "Authentication",
            children=[
                ai_builder.integrations.auth0,
                ai_builder.integrations.clerk,
                ai_builder.integrations.custom_oidc,
                ai_builder.integrations.google,
                ai_builder.integrations.keycloak,
                ai_builder.integrations.microsoft_entra_id,
                ai_builder.integrations.okta,
            ],
        ),
        create_item(
            "Data Infrastructure",
            children=[
                ai_builder.integrations.atlan,
                ai_builder.integrations.aws,
                ai_builder.integrations.bigquery,
                ai_builder.integrations.box,
                ai_builder.integrations.clay,
                ai_builder.integrations.database,
                ai_builder.integrations.databricks,
                ai_builder.integrations.google_docs,
                ai_builder.integrations.google_drive,
                ai_builder.integrations.google_sheets,
                ai_builder.integrations.google_slides,
                ai_builder.integrations.hubspot,
                ai_builder.integrations.mongodb,
                ai_builder.integrations.notion,
                ai_builder.integrations.onedrive,
                ai_builder.integrations.snowflake,
                ai_builder.integrations.supabase,
            ],
        ),
        create_item(
            "Communication",
            children=[
                ai_builder.integrations.circleback,
                ai_builder.integrations.gmail,
                ai_builder.integrations.google_calendar,
                ai_builder.integrations.nooks,
                ai_builder.integrations.outlook_calendar,
                ai_builder.integrations.outlook_mail,
                ai_builder.integrations.resend,
                ai_builder.integrations.twilio,
                ai_builder.integrations.zoom,
            ],
        ),
        create_item(
            "Developer Tools",
            children=[
                ai_builder.integrations.aggrid,
                ai_builder.integrations.agno,
                ai_builder.integrations.github,
                ai_builder.integrations.http_api,
                ai_builder.integrations.jira,
                ai_builder.integrations.linear,
                ai_builder.integrations.lucid,
                ai_builder.integrations.private_http_api,
            ],
        ),
        create_item("Payments", children=[ai_builder.integrations.stripe]),
        create_item(
            "Python Libraries",
            children=[
                ai_builder.python_libraries,
            ],
        ),
        create_item(
            "APIs",
            children=[
                ai_builder.apis,
            ],
        ),
        create_item(
            "Webhooks",
            children=[
                ai_builder.webhooks,
            ],
        ),
        create_item(
            "URLs",
            children=[
                ai_builder.urls,
            ],
        ),
        create_item(
            "Databases",
            children=[
                ai_builder.integrations.database,
            ],
        ),
        create_item(
            "Files",
            children=[
                ai_builder.files,
            ],
        ),
        create_item(
            "Images",
            children=[
                ai_builder.images,
            ],
        ),
        create_item(
            "Figma",
            children=[
                ai_builder.figma,
            ],
        ),
        # Superseded cards, kept for projects that still have such a connection.
        create_item(
            "Legacy",
            children=[
                ai_builder.integrations.azure_auth,
                ai_builder.integrations.descope,
                ai_builder.integrations.google_auth,
                ai_builder.integrations.okta_auth,
            ],
        ),
    ]


def get_sidebar_items_agent_toolkit():
    from reflex_docs.pages.docs import ai_builder

    return [
        SideBarItem(
            names="Agent Toolkit",
            link=ai_builder.integrations.agent_toolkit.path,
        ),
    ]


def get_sidebar_items_mcp():
    from reflex_docs.pages.docs import ai_builder

    return [
        SideBarItem(
            names="Overview",
            link=ai_builder.integrations.mcp_overview.path,
        ),
        SideBarItem(
            names="Installation",
            link=ai_builder.integrations.mcp_installation.path,
        ),
    ]


def get_sidebar_items_skills():
    from reflex_docs.pages.docs import ai_builder

    return [
        SideBarItem(
            names="Overview",
            link=ai_builder.integrations.skills.path,
        ),
        SideBarItem(
            names="AGENTS.md / CLAUDE.md",
            link=ai_builder.integrations.agents_md.path,
        ),
    ]


platform_get_started_items = get_sidebar_items_platform_get_started()
platform_build_items = get_sidebar_items_platform_build()
platform_integrations_items = get_sidebar_items_platform_integrations()
platform_deploy_items = get_sidebar_items_platform_deploy()
platform_organization_items = get_sidebar_items_platform_organization()
agent_toolkit_items = get_sidebar_items_agent_toolkit()
mcp_items = get_sidebar_items_mcp()
skills_items = get_sidebar_items_skills()
