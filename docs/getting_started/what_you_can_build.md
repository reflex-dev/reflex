---
title: What Can You Build with Reflex?
meta_description: Explore Python examples for dashboards, linked charts, streaming AI assistants, model interfaces, and internal tools built with Reflex.
---

# What you can build with Reflex

Start with the interaction you want to build. A form can run a Python function, a chart selection can filter a table, and a chat window can display a response as it arrives. Each example connects [components](/docs/library/) to [state](/docs/state/overview/) through [events](/docs/events/events-overview/).

## Choose a starting point

| I want to build… | Start here | What the example demonstrates |
| --- | --- | --- |
| A pandas data app | [Pandas data app](/docs/getting-started/pandas-data-app/) | CSV upload, literal filtering, complete regional aggregates, and summary download |
| An analytics dashboard | [Dashboard tutorial](/docs/getting-started/dashboard-tutorial/) | A table, an input form, and a chart that update from the same records |
| Linked charts and cross-filtering | [Linked charts tutorial](/docs/getting-started/linked-charts-tutorial/) | Selecting points filters a second chart and a table |
| A custom AI chatbot | [Streaming chat tutorial](/docs/getting-started/chatapp-tutorial/) | Provider SDK calls, streamed responses, conversation state, and error handling |
| A web interface for a Python function | [Function-to-app tutorial](/docs/getting-started/python-function-to-app/) | Validated form input, a Python calculation, and a result view |
| An internal business tool | [Dashboards and internal tools](/docs/guides/dashboards-and-internal-tools/) | Record workflows, data loading, shared filters, and background refresh |
| An AI or document assistant | [AI applications](/docs/guides/ai-applications/) | Extending chat with retrieval, sources, persistence, and tool progress |
| A model or media interface | [Model and media interfaces](/docs/guides/model-and-media-interfaces/) | Local inference plus image and audio upload, processing, preview, and download workflows |

````md guide-callout tip
### Start small

The [payment calculator](/docs/getting-started/python-function-to-app/) runs locally with Reflex alone. You can test the calculation separately before connecting it to a form.
````

## Customize the whole interface

Reflex gives you control over the layout and behavior surrounding a chart, conversation, or model. You compose the interface from components and connect them to your application's state and events.

| What you want to change | How to do it | Working reference |
| --- | --- | --- |
| Page structure and navigation | Compose grids, sidebars, and multiple routes | [Layout recipes](/docs/recipes/layout/sidebar/) and [pages](/docs/pages/overview/) |
| Branding, spacing, and mobile layout | Set CSS properties, themes, responsive values, or custom stylesheets | [Styling](/docs/styling/overview/) and [responsive layouts](/docs/styling/responsive/) |
| A model's input and result experience | Arrange your own controls and result components around the prediction function | [Flower classifier demo](/docs/guides/model-and-media-interfaces/#a-local-prediction-demo) |
| Interaction across components | Store shared selections and derive the related views | [Linked XY charts](/docs/getting-started/linked-charts-tutorial/) |
| A specialized React component | Define a wrapper exposing the props and events your app needs | [Wrapping React](/docs/wrapping-react/overview/) |

You can change the model demo's form, result panel, and surrounding page without changing `predict_flower`. Likewise, a streaming chat's provider call can stay the same while you change its message layout or add a source panel. Existing supported components can be composed directly; integrating a new React library requires wrapper code.

## Understand the performance model

Reflex compiles Python component definitions into a React frontend. An ordinary interaction calls the associated Python event handler and synchronizes changed state; it does not rerun the whole Python page definition. Browser-local interactions and compiled Var expressions can run without a Python event. This lets you keep expensive data loading separate from controls that only change the view.

The [Streamlit and Dash benchmarks](/docs/advanced-onboarding/performance-and-execution/) show where these techniques delivered measurable gains: faster initial dashboard data visibility and faster bulk component updates. Read the results alongside their workload, rendering strategy, and measurement setup, then apply the execution guide to your own app.

## Connect data and services

An event handler can call a Python library, query a database, or await an external service. Follow the [database guide](/docs/database/overview/) for database access and the [background events guide](/docs/events/background-events/) for asynchronous work that can run alongside other events. Keep service credentials on the backend, and put access checks in the operation that reads or changes the data.

## Grow the example into an application

The tutorials deliberately start small. Before deploying a shared application, decide where records and generated files persist, how users authenticate, which operations each user may perform, and how failures are reported. In-memory session state is not a database or an authorization system.

````md guide-cards database server
[Store records](/docs/database/overview/)

Save data that needs to outlive a session.

[Host your app](/docs/hosting/self-hosting/)

Configure a production server and route requests to it.
````

## Choosing between Python frameworks

Explore the [framework comparisons](https://reflex.dev/compare/frameworks/) to find your current framework and understand how its interface, state, and backend fit into Reflex. Then choose a working tutorial above to implement your first workflow.
