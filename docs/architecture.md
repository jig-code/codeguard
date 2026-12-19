# codeguard's architecture

This document is for anyone reading codeguard's code or proposing a change to it. It gives
the shape of the system and the constraints its design keeps, so changes don't drift. How
each part works is in its code; it isn't repeated here. Names below are modules and
types to find with symbol search.

Each **Invariant** is a constraint every change must keep. A change that would break one
needs the maintainers' approval before it is made.

## Bird's-eye view

codeguard raises the floor of the quality of code that a coding agent (Claude Code or
Codex) writes on its own. Rules state conventions. Every change is reviewed against them
when the agent stops and in CI, by deterministic checks and an LLM judge, and errors
block. Rules cover architecture and design as well as code-level practice.

codeguard has no rules built in. Projects and rule packages supply all of them. It keeps
private rules of its own for dogfooding and ships no public rules. What ships in the
package is language data: ast-grep rules that say what the code in each supported
language is made of.

**Invariant:** the framework has no rules built in; rules are discovered at runtime.

Not goals:

- Prevention, giving the writing agent a rule's text before it edits, is a future
  enhancement.
- Enforcing that a skill is loaded before an edit is out of scope.
- A judge request that times out isn't re-sent. That would block CI for minutes, and a
  call that regularly takes over 60 seconds means something is wrong.

### Rules

A rule states one convention for code and why it matters. A convention has one kind of
rule, never both:

- A pattern rule is an ast-grep rule, for a convention that can be checked mechanically.
  Only code checks it, never an LLM. It matches one language, so a convention covering
  several languages gets one pattern rule per language and no other copy.
- A judge rule is one plain Markdown file, `rules/judge/<id>.md`, for a convention that
  needs judgment, whatever languages the code is in. Its format is in
  [Rule formats](rule-formats.md#a-judge-rules-binding).

**Invariant:** everything the judge enforces for a rule is in its rule file, and the judge
gets that file's text unparsed. There is no separate review rubric.

Rules live in a project's `.codeguard/` directory or come from rule packages fetched from
git and pinned to a tag. **Invariant:** each file-to-rule mapping is defined in one
place, the bindings.

The writing-rules skill's
[tool-selection guidance](../plugin/skills/writing-rules/references/choosing-a-tool.md)
says whether a convention belongs to a static analysis tool other than codeguard, a
pattern rule or a judge rule. Passing one rule does not excuse violations owned by other
checks.

### How a review runs

The same review engine runs on every surface: the agent's Stop hook, CI and
`codeguard review`. It selects rules by binding and trigger, runs pattern rules, then
calls the judge for each rule a change could make fail. What a review reports is in
[How a review works](how-a-review-works.md).

**Invariant:** local and CI reviews run the same engine, with the same routing, checks,
judge template and diagnostic schema.

## Code map

`review/` is the review engine: bindings, the pipeline in `review.py`, the judge and its
instructions (`judge.md`), the verdict cache and diagnostics. Everything a review does
is here, and it is the only code that decides what a review runs.

`syntax/` and its `languages/` data turn a file into the roles a trigger can name. Languages
are data (ast-grep YAML), not code, so only ast-grep's built-in grammars work and adding a
language adds no Python.

`pattern_rules/`, `ast_grep/` and `rule_validation/` load, validate and test pattern rules
and gates.

`claude_provider/`, `codex_provider/` and `api_provider/` carry a judge request to a model.
Each is the only code that knows its provider; `review/` knows none.

`config/`, `project/`, `packages/` and `repository/` find a project's configuration, its
rule packages and the git changeset under review.

`cli/` is the core interface: reviewing, testing rules, evaluating judge rules and printing
settings. `plugin/` holds the host integration. The plugin runs the CLI release the major
tag `v0` names, and the GitHub Action runs it in CI. Claude Code and Codex are supported
equally, each through its own adapter. **Invariant:** an existing tool or host feature is
used whenever it satisfies the other invariants.

`judge_evals/` runs judge rule evals. `tests/` and `evals/` test codeguard itself.

### Boundaries

- The review engine never sees a host. Adapters turn a hook payload into a CLI call and
  its result into a block or a pass. **Invariant:** hook inputs come only from documented
  host payloads, never from the transcript. The Stop hook blocks every time the agent
  stops while errors remain.
- Triggers and `ignore` only choose which changes run a rule. They never change what the
  judge is sent. Both are set on the binding
  ([Triggers and ignore](rule-formats.md#triggers-and-ignore)).
- Internal roles (blocks, handlers, guarded blocks) bound the lines the judge sees. They
  can't be named in `triggers`. Code, not the judge's instructions, enforces that bound.
- A gate is a per-language ast-grep rule a rule owns and names in its `triggers`. Add one
  only when a rule's cost warrants it: first measure the rule's fire and skip rate and its
  verdicts, per language.

## Cross-cutting concerns

### What a review checks

A review checks the change, not the files it touches.

**Invariant:** a rule runs only when the change could make it fail.

**Invariant:** a violation is reported only when the changed code is part of it, whether
or not the base already had it. A changed line that breaks a rule is reported, so code a
change touches ends up conforming. Untouched code is not reported, even inside the changed
function or class.

**Invariant:** scope extends up, never sideways. The enclosing function, class and module
count only for violations the changed code is part of: an added method that gives its class
a new responsibility is reported, on the added code. Siblings never count: other
functions, and the other blocks of a statement (an edit to a `try` block doesn't make its
untouched `except` part of the change). The judge may read them as context.

A rule that lists `removal` in its `ignore` skips removal-only changes: its author asserts
that a removal can't make it fail.

### What the judge is given and may do

libgit2 computes the diff, with rename detection and line numbers. codeguard never
computes a diff; it only chooses which lines the judge sees, because libgit2 can't widen
context to a whole function.

**Invariant:** the prompt holds only what the judge will certainly have to read. The judge
decides from the rule what else to read, with its tools, and the prompt never says what to
read or when, so a rule's verdict rests on the rule's text alone. When a model fails to
read what an obvious case needs, that is a finding about the model, not a reason to change
the prompt.

**Invariant:** the judge sees only what the harness passes it and what it reads with
read-only tools from the review's files. No user or project config, CLAUDE.md, hooks,
plugins or skills reach it. Each provider runs isolated.

**Invariant:** the judge reports violations, never fixes. A rule file states what breaks
the rule, not how to change the code. At Stop the agent's session decides the fix; CI
only reports. The judge gives a reason for its verdict as context for whoever troubleshoots
it, and nothing checks the reason.

### Determinism and caching

**Invariant:** code decides the candidate rules and each step's prompt, and every judge
input is deterministic: the same files and rule file give the same prompt on every
surface and machine. What the judge reads with its tools comes from the same files on every
surface, and providers with file-read tracking record those dependencies.

**Invariant:** only the judge calls a model. Every other step is deterministic, and
caching bounds the judge's variation.

The verdict cache (`review/cached_judge.py`) reuses a verdict until something the judge's
answer depends on changes, so an agent that stops again without changing a file doesn't
pay for the same judgement twice. Evals and CI never use it: an eval tests the rule, and CI
judges a commit fresh. A configured model keys the verdicts. With none configured, the
`claude` CLI runs its own default and verdicts are keyed on `default`: codeguard doesn't
know which model that is, so a user who changes the CLI's default clears the cache
themselves.

Choosing rules that no binding maps is out of scope until it can satisfy the rule-file
invariant above.

### Failure and blocking

**Invariant:** an internal error fails loud, with a visible message and an error span.
Output that fails the verdict schema fails the run. A source file that doesn't parse is
skipped with a non-blocking diagnostic; a config, roles file or rule that fails to load is
a fatal error at startup.

A failed judge call takes its rule's severity, and where it goes depends on the surface:

- Locally, it goes to the developer and never blocks the agent, which can't fix it. A
  rule's own error still blocks every stop until it is fixed.
- In CI, it fails the review unless a bypass allows it. A bypass is explicit and per
  change, never the default.

**Invariant:** severity decides blocking. An `error` blocks the Stop hook and CI;
`warning`, `info` and `hint` never block. A pattern rule's severity is in its YAML; a judge
rule's is its binding's (default `error`). A project may override a package rule's
severity or exclude the rule. An override is a bypass, and the Stop hook tells the agent
not to use one to silence errors. CI never makes fixes.

**Invariant:** write-time hooks block only for a failed deterministic check or a judged
`error` violation. Findings that don't block go only to the person, because anything sent
to the agent at Stop continues its turn and acts as a block.

### Scale and cost

**Invariant:** independent concerns are judged in parallel, one request each, on every
surface. Their diagnostics merge into one result.

**Invariant:** every stage records its time and cost. Optimizations wait until metrics
show where time and cost go.

Local judging can use a Claude subscription. CI authentication comes from the
environment.

### Testing a rule

- Pattern rules and gates: `codeguard test`, with valid and invalid cases and snapshots.
- Roles files: tests check that each roles rule loads and that each language's role
  captures match their snapshots.
- Judge rules: `codeguard eval`. Each case is a small fixture repository plus a change,
  with the expected violations. A case passes only when it gets the right verdict on every
  run. The eval prints the judge's reason for every case, as context for fixing the rule's
  wording.
- Rule failures: fix a failing case in the rule's wording or in the case. Never:
  - re-run it until it passes;
  - steer the judge in the prompt;
  - add the case's code to the rule as an example.
- Cases follow the writing-rules
  [eval case guidance](../plugin/skills/writing-rules/references/judge-rules.md#write-a-few-clear-eval-cases).
  codeguard's judge fixtures test the judge instead, and follow the
  [LLM test guidelines](../.claude/skills/test-quality/references/eval-testing-guidelines.md#cases).
