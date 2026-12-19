# codeguard's architecture

This document says why codeguard works as it does, so anyone reading its code or
proposing a change has the high-level picture and changes don't drift from the design.
How each part works is in its code. A change must keep every invariant below; a change
that would break one needs the maintainers' approval before it is made.

## How this document is organized

It follows the [ARCHITECTURE.md format](https://matklad.github.io/2021/02/06/ARCHITECTURE.md.html),
in three parts:

1. **Bird's-eye view** says what codeguard is for and what it won't do.
2. **Code map** says what each part is for and where it lives, naming modules and types
   but not their contents.
3. **Cross-cutting concerns** covers what no single part owns.

Keep these rules when you change it:

- Say each thing once, in the section it belongs to. Link to it from anywhere else.
- Leave out anything the code or another doc shows, such as signatures, defaults, option
  lists and formats. Link to the doc or the code that owns it.
- State an invariant where it applies, as a paragraph that starts with **Invariant** and
  a short name in parentheses. Say what is absent or forbidden, since that is what a
  reader can't see in the code. Invariants have no numbers. Cite one by its name and
  link to its section.
- Name a module or type only to say what it is for. Don't list the functions in it.
- Define a term where it is first used, or link to the doc that does.

## Bird's-eye view

codeguard raises the floor of the quality of code that a coding agent (Claude Code or
Codex) writes on its own. Rules state conventions the code should follow, covering
architecture and design as well as code-level practice. codeguard reviews every change
against them when the agent stops and in CI, with deterministic checks and an LLM judge (a model asked whether a change breaks one rule), and errors block. The Stop hook is the command Claude Code or Codex runs each time the agent finishes a turn; codeguard's review runs from it and blocks the stop while errors remain. Each rule is defined once and applies wherever code is written or
reviewed. [How a review works](how-a-review-works.md) says what a review reports.

**Invariant (no built-in rules):** codeguard has no rules built in. Projects and rule packages (versioned sets of rules fetched from git, described in [Rule packages](rule-packages.md)) supply all of them, and rules are discovered at runtime. codeguard keeps private
rules of its own for dogfooding and ships no public rules.

What codeguard won't do:

- It doesn't prevent violations by giving the writing agent a rule's text before it edits.
  That is a future enhancement.
- It doesn't enforce that a skill is loaded before an edit, because that isn't important
  enough to build.
- It doesn't re-send a judge request that times out, because that would block CI for
  minutes: a call that regularly takes over 60 seconds means something is wrong.

## Code map

### Rules

A rule states one convention for code and why it matters. It is one of two kinds:

- A pattern rule is an [ast-grep](https://ast-grep.github.io/) rule, for a convention
  that can be checked mechanically. Its note explains why the convention exists and how
  to fix a violation.
- A judge rule is one plain Markdown file, `rules/judge/<id>.md`, for a convention that
  needs judgment. Its format is in [Rule formats](rule-formats.md#a-judge-rules-binding).

Rules live in a project's `.codeguard/` directory or come from rule packages fetched from
git and pinned to a tag. Every surface reviews with the same rules. The writing-rules
skill's
[tool-selection guidance](../plugin/skills/writing-rules/references/choosing-a-tool.md)
says whether a convention belongs to another static analysis tool, a pattern rule or a
judge rule. Passing one rule doesn't excuse violations owned by other checks.

**Invariant (one kind of rule):** each convention is checked by one kind of rule, never
both: a pattern rule when it can be checked mechanically, otherwise a judge rule. A judge
rule is one file, whatever languages the code it reviews is in. A pattern rule matches one
language, so a convention gets one pattern rule for each language it covers, and no other
copy. A pattern rule is checked only by code, never by an LLM.

**Invariant (rule file is the rubric):** everything the judge enforces for a rule is in
its rule file, and the judge gets that file's text unparsed. There is no separate review
rubric.

### Languages

[`syntax/`](../src/codeguard/syntax/) holds each language as data, not code. A language's
roles file is a set of ast-grep rules, written by codeguard, that find the kinds of code a
rule can care about: its roles, which are the `NodeKind` values in
[`syntax_table.py`](../src/codeguard/syntax/syntax_table.py). A rule's binding (see [Bindings](#bindings)) can name a role in its `triggers`, except the internal ones for blocks, handlers and guarded blocks, which bound the lines
the judge sees. Code, not the judge's instructions, enforces that bound. Language data
ships in the codeguard package. Only ast-grep's built-in grammars work, and codeguard
loads no other.

A source file that doesn't parse is skipped with a non-blocking diagnostic, the kind of finding a review reports. A config, roles file or rule that fails to load is a fatal error
at startup.

### Bindings

A binding maps files to a rule by path globs, and sets the rule's severity, triggers,
`ignore` list, and judge provider and model.

**Invariant (one mapping):** each file-to-rule mapping is defined in exactly one place:
the bindings.

### Triggers, ignore and gates

A trigger is an entry in a binding's `triggers` that names a role or a gate. `ignore` then `triggers` decide which changes a rule
runs on: `ignore` drops changes, then `triggers` keep only the changes the rule cares
about. Their use is in [Triggers and ignore](rule-formats.md#triggers-and-ignore).
Triggers only choose which changes run the rule. They never change what the judge is sent.

A gate is a per-language ast-grep rule that a rule owns and names in its `triggers`. Add
one only when a rule's cost warrants it: first measure the rule's fire and skip rate and
its verdicts, per language. If the rule fires on changes it can't fail on, write a gate
that matches only the code it can fail on.

A rule that lists `removal` in its `ignore` skips removal-only changes: its author asserts
that a removal can't make it fail.

**Invariant (code picks the rules):** code, not a model, decides which rules run. Choosing
rules that no binding maps is out of scope until it can satisfy the
[rule file is the rubric](#rules) invariant.

### Review pipeline

[`review/review.py`](../src/codeguard/review/review.py) runs a review. Triggers and gates
run first and cheaply, so the judge, the costly step, is called only for a rule the change
could make fail. Pattern rules run before the judge, and a file with a blocking pattern
diagnostic skips it, because that file has to change anyway. The judge runs once per rule
and file, and independent ones run in parallel.

**Invariant (one engine):** the pipeline is the same code on every surface, so a commit
gets the same review at the agent's Stop, in CI and from `codeguard review`: the same
routing, checks, judge template and diagnostic schema.

**Invariant (parallel judging):** independent concerns are judged in parallel, one request
each, on every surface. Their diagnostics merge into one result.

### Judge

The judge grades one rule against one file's change, through a provider, the CLI or API that runs the model, from the list in [Choose a judge](judges.md). Its instructions are
[`review/judge.md`](../src/codeguard/review/judge.md).

[libgit2](https://libgit2.org/) computes the diff. codeguard never computes a diff; it
only chooses which lines of it the judge sees, by the scope under
[What a review checks](#what-a-review-checks), because libgit2 can't widen context to a
whole function.

The prompt holds only what the judge will certainly have to read. The judge decides from
the rule what else to read, and reads it with its tools. The prompt never says what to
read or when, so a rule's verdict rests on the rule's text alone. When a model fails to
read what an obvious case needs, that is a finding about the model, not a reason to change
the prompt.

**Invariant (isolated judge):** the judge sees only what codeguard passes it and what it
reads with read-only tools from the review's files. No user or project config, CLAUDE.md,
hooks, plugins or skills reach it. Each provider runs isolated.

**Invariant (deterministic input):** every judge input is deterministic: the same files and
rule file give the same prompt on every surface and machine. What the judge reads with its
tools comes from the same files on every surface, and providers with file-read tracking
record those dependencies. The verdict itself may vary, within the bounds of the
[determinism](#determinism) invariant.

**Invariant (judge never fixes):** the judge reports violations and never fixes them. At
Stop, the agent's session decides the fix; CI only reports. A rule file states what breaks
the rule, not how to change the code. The judge gives a reason for its verdict, as context
for whoever troubleshoots it.

### Verdict cache

[`review/cached_judge.py`](../src/codeguard/review/cached_judge.py) reuses a verdict until
something the judge's answer depends on changes, so an agent that stops again without
changing a file doesn't pay for the same judgement twice. A rule eval, which runs a judge
rule against example edits to check its verdicts ([The rule eval](rule-formats.md#the-rule-eval)), never uses it, because an eval tests the rule, and
CI judges a commit fresh. The model a review uses keys its verdicts, so changing it judges
afresh.

### Host adapters

A host is the agent product codeguard runs inside, Claude Code or Codex. A host adapter turns the payload a host's hook sends into a CLI call, and the CLI's result into a block or
a pass. The only adapter is for Claude Code's Stop and SubagentStop hooks, which block
every time the agent stops while errors remain.

**Invariant (documented payloads only):** hook inputs come only from documented host
payloads, never from the transcript.

**Invariant (equal hosts):** Claude Code and Codex are supported equally, each through its
own adapter.

### CLI

The CLI is the core interface to reviewing, testing and evaluating rules
([CLI reference](cli.md)). The Claude Code plugin in [`plugin/`](../plugin/) runs the CLI release the major tag `v0` names, and
the GitHub Action runs it in CI.

## Cross-cutting concerns

### What a review checks

**Invariant (the change, not the file):** a review checks the change, not the files it
touches.

- A rule runs only when the change could make it fail.
- A violation is reported only when the changed code is part of it, whether or not the base
  already had it. A changed line that breaks a rule is reported, so code a change touches
  ends up conforming.
- Untouched code is not reported, even inside the changed function or class.
- Scope extends up, never sideways. The enclosing function, class and module count only for
  violations the changed code is part of: an added method that gives its class a new
  responsibility is reported, on the added code. Siblings never count: other functions, and
  the other blocks of a statement (an edit to a `try` block doesn't make its untouched
  `except` part of the change). The judge may read them as context.

### Determinism

**Invariant (only the judge calls a model):** only the judge calls a model. Caching bounds
its variation. Every other step is deterministic, and code decides each step's prompt.

### Errors and blocking

**Invariant (fail loud):** an internal error fails loud: a visible message and an error span (a trace record, see [Telemetry](telemetry.md)). A failed judge call takes its rule's severity, and where it goes depends on the
surface:

- Locally, it goes to the developer and never blocks the agent, which can't fix it. A rule's
  own error still blocks every stop until it is fixed.
- In CI, it fails the review unless a bypass allows it. A bypass is explicit and per change,
  never the default.

**Invariant (write-time blocking):** write-time hooks block only for a failed deterministic
check or a judged `error` violation. Findings that don't block go only to the person,
because anything sent to the agent at Stop continues its turn and acts as a block.

**Invariant (severity decides blocking):** an `error` blocks the Stop hook and CI;
`warning`, `info` and `hint` never block. CI never makes fixes.

- A pattern rule's severity is in its YAML; a judge rule's is its binding's.
- A project may override a package rule's severity or exclude the rule. An override is a
  bypass, and the Stop hook tells the agent not to use one to silence errors.

### Cost and authentication

**Invariant (measured cost):** every stage records its time and cost. Optimizations wait
until metrics show where time and cost go.

**Invariant (authentication):** local judging can use a Claude subscription. CI
authentication comes from the environment.

### Reuse

**Invariant (reuse):** an existing tool or host feature is used whenever it satisfies the
other invariants.
