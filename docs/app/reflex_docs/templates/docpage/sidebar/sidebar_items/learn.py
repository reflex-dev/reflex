from reflex_docs.pages.docs import cloud_cliref

from .item import create_item


def get_sidebar_items_learn():
    from reflex_docs.pages.docs import advanced_onboarding, getting_started, guides

    items = [
        create_item(
            "Getting Started",
            children=[
                getting_started.installation,
                getting_started.introduction,
                getting_started.what_you_can_build,
                getting_started.basics,
                getting_started.project_structure,
            ],
        ),
        create_item(
            "Tutorials",
            children=[
                getting_started.dashboard_tutorial,
                getting_started.chatapp_tutorial,
                getting_started.python_function_to_app,
                getting_started.pandas_data_app,
                getting_started.linked_charts_tutorial,
            ],
        ),
        create_item(
            "Application Guides",
            children=[
                guides.dashboards_and_internal_tools,
                guides.ai_applications,
                guides.model_and_media_interfaces,
            ],
        ),
        create_item(
            "Advanced Onboarding",
            children=[
                advanced_onboarding.how_reflex_works,
                advanced_onboarding.performance_and_execution,
                advanced_onboarding.configuration,
                advanced_onboarding.code_structure,
            ],
        ),
    ]
    return items


def get_sidebar_items_frontend():
    from reflex_docs.pages.docs import (
        assets,
        components,
        library_,
        pages,
        rx_ui,
        styling,
        ui,
        wrapping_react,
    )
    from reflex_docs.templates.docpage.sidebar.state import SideBarSection

    items = [
        SideBarSection(
            names="User Interface Overview",
            alt_name_for_next_prev="",
            link=ui.overview.path,
        ),
        create_item(
            "Components",
            children=[
                components.props,
                components.conditional_rendering,
                components.rendering_iterables,
                components.html_to_reflex,
                library_,
            ],
        ),
        create_item(
            "Pages",
            children=[
                pages.overview,
                pages.dynamic_routing,
            ],
        ),
        create_item(
            "Styling",
            children=[
                styling.overview,
                styling.theming,
                styling.responsive,
                styling.custom_stylesheets,
                styling.layout,
                styling.common_props,
                styling.tailwind,
                styling.rx_ui_migration,
            ],
        ),
        create_item(
            "rx.ui",
            children=[
                rx_ui.overview,
                rx_ui.styling,
                rx_ui.theming,
                rx_ui.agents,
                rx_ui.agent_docs,
                rx_ui.wrapping_ui_sdk,
                rx_ui.primitives,
            ],
        ),
        create_item(
            "Assets",
            children=[
                assets.overview,
                assets.upload_and_download_files,
            ],
        ),
        create_item(
            "Wrapping React",
            children=[
                wrapping_react.overview,
                wrapping_react.library_and_tags,
                wrapping_react.props,
                wrapping_react.custom_code_and_hooks,
                wrapping_react.imports_and_styles,
                wrapping_react.local_packages,
                wrapping_react.serializers,
                wrapping_react.example,
                wrapping_react.more_wrapping_examples,
            ],
        ),
    ]
    return items


def get_sidebar_items_backend():
    from reflex_docs.pages.docs import (
        api_routes,
        client_storage,
        database,
        enterprise,
        events,
        state,
        state_structure,
        utility_methods,
        vars,
    )
    from reflex_docs.templates.docpage.sidebar.state import SideBarItem, SideBarSection

    items = [
        SideBarSection(
            names="State Overview", alt_name_for_next_prev="", link=state.overview.path
        ),
        create_item(
            "Vars",
            children=[
                vars.base_vars,
                vars.computed_vars,
                vars.hybrid_properties,
                vars.var_operations,
                vars.custom_vars,
            ],
        ),
        create_item(
            "Events",
            children=[
                events.events_overview,
                events.event_arguments,
                events.yield_events,
                events.chaining_events,
                events.special_events,
                events.page_load_events,
                events.background_events,
                events.event_actions,
                events.decentralized_event_handlers,
            ],
        ),
        create_item(
            "State Structure",
            children=[
                state_structure.overview,
                state_structure.component_state,
                state_structure.mixins,
                state_structure.shared_state,
            ],
        ),
        create_item(
            "API Routes",
            children=[
                api_routes.overview,
            ],
        ),
        create_item(
            "Client Storage",
            children=[
                client_storage.overview,
            ],
        ),
        create_item(
            "Database",
            children=[
                database.overview,
                database.tables,
                database.queries,
                database.relationships,
                database.admin_dashboard,
            ],
        ),
        SideBarItem(
            names="Authentication",
            children=[
                # Cross-reference to the enterprise docs, excluded from the
                # prev/next chain so that page keeps its enterprise-flow footer.
                SideBarItem(
                    names="Overview",
                    link=enterprise.auth.overview.path,
                    exclude_from_prev_next=True,
                ),
            ],
        ),
        create_item(
            "Utility Methods",
            children=[
                utility_methods.router_attributes,
                utility_methods.lifespan_tasks,
                utility_methods.exception_handlers,
                utility_methods.other_methods,
            ],
        ),
    ]
    return items


def get_sidebar_items_workflows():
    from reflex_docs.pages.docs import workflows
    from reflex_docs.templates.docpage.sidebar.state import SideBarSection

    return [
        SideBarSection(
            names="Workflows Overview",
            alt_name_for_next_prev="",
            link=workflows.overview.path,
        ),
        create_item("Tutorial", children=[workflows.tutorial]),
        create_item(
            "Building Workflows",
            children=[
                workflows.defining_workflows,
                workflows.steps,
                workflows.runs,
                workflows.events,
                workflows.schedules,
                workflows.fan_out,
                workflows.concurrency,
            ],
        ),
        create_item(
            "Running Workflows",
            children=[
                workflows.workers,
                workflows.inspecting_runs,
            ],
        ),
        create_item("How It Works", children=[workflows.how_it_works]),
        create_item("API Reference", children=[workflows.reference]),
    ]


def get_sidebar_items_hosting():
    from reflex_docs.pages.docs import cloud, hosting
    from reflex_docs.templates.docpage.sidebar.state import SideBarItem

    items = [
        SideBarItem(
            names="Overview",
            children=[
                SideBarItem(
                    names="Overview",
                    alt_name_for_next_prev="Cloud Overview",
                    link=cloud.overview.path,
                )
            ],
        ),
        create_item(
            "Deploy Quick Start",
            children=[
                hosting.deploy_quick_start,
            ],
        ),
        create_item(
            "Project",
            children=[
                hosting.project_members,
                hosting.project_settings,
            ],
        ),
        create_item(
            "App",
            children=[
                hosting.app_management,
                hosting.machine_types,
                hosting.regions,
                hosting.logs,
                hosting.secrets_environment_vars,
                hosting.custom_domains,
                hosting.config_file,
                hosting.tokens,
                hosting.security_scan,
                hosting.deploy_with_github_actions,
            ],
        ),
        create_item(
            "Usage",
            children=[
                hosting.billing,
                hosting.compute,
            ],
        ),
        create_item("CLI Reference", children=cloud_cliref.pages),
        create_item(
            "Self Hosting",
            children=[
                hosting.self_hosting,
                hosting.scaling,
                hosting.databricks,
                hosting.cloud_providers,
                hosting.bring_your_own_cloud,
                hosting.deploy_to_gcp,
            ],
        ),
    ]
    return items


def get_sidebar_items_hosting_cli_ref():
    items = [
        create_item("CLI Reference", children=cloud_cliref.pages),
    ]
    return items


learn = get_sidebar_items_learn()
frontend = get_sidebar_items_frontend()
backend = get_sidebar_items_backend()
workflows = get_sidebar_items_workflows()
hosting = get_sidebar_items_hosting()
cli_ref = get_sidebar_items_hosting_cli_ref()
