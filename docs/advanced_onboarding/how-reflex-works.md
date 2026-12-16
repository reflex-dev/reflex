---
title: How Reflex Works — Python State and React UI
meta_description: Learn how Reflex compiles a React interface and connects it to Python state and event handlers, including browser behavior and backend execution.
---

# How Reflex Works

Enter a GitHub username and press **Tab**. When the field loses focus, the browser sends the username to Python. A handler looks up the profile and updates the avatar and link. If the request fails, the previous profile stays visible.

```python demo exec
import requests
import reflex as rx


class GithubState(rx.State):
    url: str = "https://github.com/reflex-dev"
    profile_image: str = "https://avatars.githubusercontent.com/u/104714959"

    @rx.event
    def set_profile(self, username: str):
        if not username:
            return
        try:
            response = requests.get(
                f"https://api.github.com/users/{username}", timeout=5
            )
            response.raise_for_status()
            profile = response.json()
        except requests.RequestException:
            return
        self.url = profile["html_url"]
        self.profile_image = profile["avatar_url"]


def index():
    return rx.hstack(
        rx.link(
            rx.avatar(src=GithubState.profile_image),
            href=GithubState.url,
        ),
        rx.input(
            placeholder="Your GitHub username",
            on_blur=GithubState.set_profile,
        ),
    )
```

## The Reflex Architecture

The input, avatar, and link run in the browser. The Python server handles the GitHub request and stores the result for this session.

### TLDR

Under the hood, Reflex compiles the interface to a [React](https://react.dev) frontend connected to a Starlette backend. Ordinary Python state handlers run on the server. Component-local behavior, compiled Var expressions, and explicitly added JavaScript can run in the browser. Reflex uses [WebSockets](https://developer.mozilla.org/en-US/docs/Web/API/WebSockets_API) to send events from the frontend to the backend, and to send state updates from the backend to the frontend.

The diagram below provides a detailed overview of how a Reflex app works. We'll go through each part in more detail in the following sections.


```python eval
rx.el.a(
    rx.image(
        src="https://web.reflex-assets.dev/other/architecture.webp",
        alt="Reflex app architecture diagram",
    ),
    href="https://web.reflex-assets.dev/other/architecture.webp",
    target="_blank",
)
```

```python eval
rx.box(height="1em")
```

## Frontend

When you run `uv run reflex run`, Reflex compiles the frontend to a React application and serves it on a port (by default `3000`) that you can access in your browser.

The frontend reflects the app's state and sends events to the backend when an interaction is connected to a Python handler. Not every interaction requires that round trip: a component can handle local browser behavior, and custom components can include [JavaScript hooks](/docs/wrapping-react/custom-code-and-hooks/). Read [performance and execution](/docs/advanced-onboarding/performance-and-execution/) for the costs of each path.

### Components

Reflex frontends are built using components that can be composed together to create complex UIs. Instead of using a templating language that mixes HTML and Python, we just use Python functions to define the UI.

```python
def index():
    return rx.hstack(
        rx.link(
            rx.avatar(src=GithubState.profile_image),
            href=GithubState.url,
        ),
        rx.input(
            placeholder="Your GitHub username",
            on_blur=GithubState.set_profile,
        ),
    )
```

In our example app, we have components such as `rx.hstack`, `rx.avatar`, and `rx.input`. These components can have different **props** that affect their appearance and functionality - for example the `rx.input` component has a `placeholder` prop to display the default text.

We can make our components respond to user interactions with events such as `on_blur`, which we will discuss more below.

Under the hood, these components compile down to React components. For example, the above code compiles down to the following React code:

```jsx
<HStack>
    <Link href={GithubState.url}>
        <Avatar src={GithubState.profile_image}/>
    </Link>
    <Input
        placeholder="Your GitHub username"
        // This would actually be a websocket call to the backend.
        onBlur={GithubState.set_profile}
    >
</HStack>
```

Many of our core components are based on [Radix](https://radix-ui.com/), a popular React component library. We also have many other components for graphing, datatables, and more.

We chose React because it is a popular library with a huge ecosystem. Our goal isn't to recreate the web ecosystem, but to make it accessible to Python developers.

This also lets our users bring their own components if we don't have a component they need. Users can [wrap their own React components](/docs/wrapping-react/overview/) for use in their apps.

### Styling

We wanted to make sure Reflex apps look good out of the box, while still giving developers full control over the appearance of their app.

We have a core [theming system](/docs/styling/theming/) that lets you set high level styling options such as dark mode and accent color throughout your app to give it a unified look and feel.

Beyond this, Reflex components can be styled using the full power of CSS. We leverage the [Emotion](https://emotion.sh/docs/introduction) library to allow "CSS-in-Python" styling, so you can pass any CSS prop as a keyword argument to a component. This includes [responsive props](/docs/styling/responsive/) by passing a list of values.

## Backend

Now let's look at how we added interactivity to our apps.

Run `uv run reflex run` to start the Python backend on port `8000` by default. The browser sends events to this server over a WebSocket.

Backend state and event handlers are defined within a `State` class.

```python
class GithubState(rx.State):
    url: str = "https://github.com/reflex-dev"
    profile_image: str = "https://avatars.githubusercontent.com/u/104714959"

    @rx.event
    def set_profile(self, username: str):
        if not username:
            return
        try:
            response = requests.get(
                f"https://api.github.com/users/{username}", timeout=5
            )
            response.raise_for_status()
            profile = response.json()
        except requests.RequestException:
            return
        self.url = profile["html_url"]
        self.profile_image = profile["avatar_url"]
```

The state is made up of **vars** and **event handlers**.

Vars are any values in your app that can change over time. They are defined as class attributes on your `State` class, and may be any Python type that can be serialized to JSON. In our example, `url` and `profile_image` are vars.

Event handlers are methods in your `State` class that are called when the user interacts with the UI. They are the only way that we can modify the vars in Reflex, and can be called in response to user actions, such as clicking a button or typing in a text box. In our example, `set_profile` is an event handler that updates the `url` and `profile_image` vars.

Since event handlers are run on the backend, you can use any Python library within them. In our example, we use the `requests` library to make an API call to GitHub to get the user's profile image.

## Event Processing

Follow the username from the input to the handler and back to the avatar.

### Event Triggers

The user can interact with the UI in many ways, such as clicking a button, typing in a text box, or hovering over an element. In Reflex, we call these **event triggers**.

```python
rx.input(
    placeholder="Your GitHub username",
    on_blur=GithubState.set_profile,
)
```

In our example we bind the `on_blur` event trigger to the `set_profile` event handler. This means that when the user types in the input field and then clicks away, the `set_profile` event handler is called.

### Event Queue

On the frontend, we maintain an event queue of all pending events. An event consists of three major pieces of data:

- **client token**: Each client (browser tab) has a unique token to identify it. The backend uses it to find the session state.
- **event handler**: The event handler to run on the state.
- **arguments**: The arguments to pass to the event handler.

For `picklelo`, the relevant parts of the event look like this in simplified form.

```json
{
  "client_token": "abc123",
  "event_handler": "GithubState.set_profile",
  "arguments": ["picklelo"]
}
```

The browser queues ordinary events and waits for each handler to finish before sending the next one.

````md guide-callout note
### Background events can overlap

A [background event](/docs/events/background-events/) can keep running while the browser sends another event. Use `async with self` when reading or changing state from a background handler.
````

### Event Handling

The browser sends the next event to the backend over the WebSocket connection.

### State Manager

Once the event is received, it is processed on the backend.

The **state manager** uses the client token to find the session’s state. The default configuration uses disk storage. For multiple workers, see [scaling with shared state](/docs/hosting/scaling/).

Once we have the user's state, the next step is to run the event handler with the arguments.

```python
@rx.event
def set_profile(self, username: str):
    if not username:
        return
    try:
        response = requests.get(f"https://api.github.com/users/{username}", timeout=5)
        response.raise_for_status()
        profile = response.json()
    except requests.RequestException:
        return
    self.url = profile["html_url"]
    self.profile_image = profile["avatar_url"]
```

In our example, the `set_profile` event handler is run on the user's state. This makes an API call to GitHub to get the user's profile image, and then updates the state's `url` and `profile_image` vars.

### State Updates

Every time an event handler returns (or [yields](/docs/events/yield-events/)), we save the state in the state manager and send the **state updates** to the frontend to update the UI.

To maintain performance as your state grows, internally Reflex keeps track of vars that were updated during the event handler (**dirty vars**). When the event handler is done processing, we find all the dirty vars and create a state update to send to the frontend.

In our case, the state update may look something like this:

```json
{
  "url": "https://github.com/picklelo",
  "profile_image": "https://avatars.githubusercontent.com/u/104714959"
}
```

We store the new state in our state manager, and then send the state update to the frontend. The frontend then updates the UI to reflect the new state. In our example, the new GitHub profile image is displayed.
