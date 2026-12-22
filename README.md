[![Fly Deploy](https://github.com/heriberto-codes/hrcodes/actions/workflows/fly-deploy.yml/badge.svg)](https://github.com/heriberto-codes/hrcodes/actions/workflows/fly-deploy.yml)
[![wakatime](https://wakatime.com/badge/user/3a78d911-a08a-40c2-bf2c-782c4d20eb23/project/1682f28b-b9f7-452f-b0b2-e931f33d3524.svg)](https://wakatime.com/badge/user/3a78d911-a08a-40c2-bf2c-782c4d20eb23/project/1682f28b-b9f7-452f-b0b2-e931f33d3524)

![Hroman.codes gif](./static/pages/images/HromanCodesDemo.gif)

## Live Demo 
[https://heriberto.codes](https://heriberto.codes)

## Process
##### ```Agile Software Development```
- [Trello](https://trello.com/b/yOVitfLV/hromancodes-portfolio-site)

##### ```Design & Prototyping```
- Figma
    - [Logo Design](https://www.figma.com/file/WEta53OsXH1s4ATRhpSkpQ/hroman_Codes?type=design&mode=design&t=2ZuafYJo6gH8xAhF-0)    

## Tech Stack
##### ```Scaffolding```
- HTML
- Django Template Language
##### ```Styling``` 
- CSS
- Bootstrap
##### ```Library```
- Django / Python
- Javascript
##### ```Deployment/Hosting Infrastructure```
- Heroku 
##### ```Animation```
- animate.css

## Turtle AI Workflow

This repository includes [Turtle AI v2.7.0](https://github.com/heriberto-codes/turtle_ai/releases/tag/v2.7.0) as a project-local Codex workflow. The installation includes all 30 skills under `.agents/skills/`, the four shared workflow documents under `docs/system/`, and the [MIT license notice](docs/licenses/turtle-ai-LICENSE.txt). It is pinned to upstream commit `483f488acbcc385204c9e3b60dea5339c1eab0db`.

Start a fresh Codex chat in this project to discover the updated skills. The required implementation loop is:

```text
EXECUTE -> VERIFY -> ENGINEER CHECKPOINT -> TEST -> PLAN STEP UPDATE
```

Use DEBUG when a failure needs diagnosis. TEST and PLAN STEP UPDATE require a [verifiable engineer checkpoint PASS](docs/system/rules.md#checkpoint-pass-evidence) for the active step and implementation.

Foundation context for this project lives in [agents.md](agents.md), [architecture.md](architecture.md), and [repo_map.md](repo_map.md).

### Choose Your Workflow

- Use the [Engineering Workflow](docs/guides/planning_workflow.md) for maintenance, backend work, and changes with an established design.
- Use the [Design Workflow](docs/system/design-workflow.md) when you need to explore and approve a design before planning.

`$turtle-engineer-commit` creates a commit by default. Use `$turtle-engineer-commit message only` to draft a message. Invoke staging, committing, pushing, and optional pull request creation as separate steps.
