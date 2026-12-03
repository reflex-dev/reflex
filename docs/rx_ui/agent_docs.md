---
title: "rx.ui Built for Agents"
meta_description: "rx.ui ships Markdown docs and a skill for coding agents: an llms.txt index, a page per component generated from the components, and a skill you install with one command."
---

# Built for Agents

A coding agent builds a good interface when it can look up, quickly and
without guessing, which component does the job, what each prop takes, what an
event hands its handler, and which element a prop ends up on. `rx.ui` ships
that context inside the package, written for agents and generated from the
components themselves, so it always matches the version installed.

## The Agent Docs

The `reflex-components-ui` package carries Markdown docs for agents in its
`docs/` directory. Print where they are with:

```bash
python -m reflex_components_ui.agents docs
```

- `llms.txt` is the index: how to set up rx.ui, the conventions every
  component shares, and a line per component with a link to its page.
- `components/<name>.md` is one page per component of `rx.ui`: an example
  taken from its page in these docs, its parts and what each renders, an
  events table, and an API reference.

Each component's page answers the questions agents otherwise answer by reading
the source:

```md definition
# Which events, and what their handlers receive
Every event of every part, with the types of the arguments its handler gets:
`on_change` hands `rx.ui.switch` a `bool` and `rx.ui.select` a `str`, while
`rx.ui.checkbox_group.root` calls its event `on_value_change` and hands it a
`list[str]`.

# Where attributes land
What happens to `aria_label`, `id`, `class_name`, `style`, `custom_attrs` and
`on_click` given to each part, found by rendering it. The root of a dialog or
a select renders no element, so what it is given reaches no element. The page
says so, and lists what each of its other parts renders, so you can pass them
to the trigger or the content instead.

# How to style each state
The `data-slot` and the state attributes UI SDK sets on each part, such as
`data-open` on a trigger while its popup is open, with what each means, and the
conditions rx.ui's own styles select it by.

# Every prop
Its type as you write the value, `Responsive[...]` where it takes a value per
breakpoint, and its description.
```

The pages are generated from the registry of `rx.ui` and the `doc=` of each
field, so a component added to `rx.ui` gets its page with the next release. The
same reference renders the props and events tables of each rx.ui tab in these
docs.

## The Skill

The rx-ui skill tells an agent how to build with rx.ui: which component to pick
for which job and what not to hand-roll, the Python API conventions, state and
events, styling with tokens, props and state selectors and the two breakpoint
scales, how to name every control, the traps that cost agents the most time,
and how to test the result with Playwright by role and name.

Install it into a project with:

```bash
python -m reflex_components_ui.agents install-skill
```

It finds the project, the nearest directory with `rxconfig.py`, from wherever
you run it, and writes `SKILL.md` and its `references/` to
`.claude/skills/rx-ui/` there, where Claude Code finds project skills. Run it
again and it says the skill is up to date and changes nothing.

`--dest` writes the skill elsewhere, such as the skills directory another
agent reads. A relative directory is under the project, and must stay in it.
The directory must be new, empty, or hold the rx-ui skill already: the
command refuses one with other files in it, such as the project's root or a
directory of other skills.

After upgrading `reflex-components-ui`, a skill that differs from the new one
is left alone unless you pass `--force`, which overwrites the files that
changed and removes the references the skill no longer ships. Without it, the
command lists those references as stale. Either way it lists each file it
changes:

```bash
python -m reflex_components_ui.agents install-skill --dest .agents/skills/rx-ui --force
```

Nothing is installed unless you run the command. The skill points the agent at
the agent docs of the installed version, so it stays correct as the package
moves.

## Without the Skill

An agent that doesn't take skills can still use the docs. Add a note to the
project's `AGENTS.md` or `CLAUDE.md`:

```md
Before building UI with rx.ui, run `python -m reflex_components_ui.agents docs`
and read `llms.txt` in the directory it prints, then the page of each
component you use.
```
