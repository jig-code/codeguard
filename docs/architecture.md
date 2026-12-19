# codeguard's architecture

This document says why codeguard works as it does and the invariants its design keeps. A
change to codeguard must keep every invariant here; a change that would break one needs
the maintainers' approval before it is made. How each part works is in its code.

## How codeguard works

### Purpose

codeguard raises the floor of the quality of code that a coding agent (Claude Code or
Codex) writes on its own. It does that by defining rules the agent follows in its
development loop, and by reviewing every change against those rules when the agent stops
and in CI. Rules cover architecture and design as well as code-level practice. Each rule
is defined once and applies wherever code is written or reviewed.

- Prevention, giving the writing agent a rule's text before it edits, is a future
  enhancement.
- Correction: every change is reviewed by deterministic checks and an LLM judge. The
  review runs when the agent stops and in CI, and errors block.

codeguard has no rules built in. Projects and rule packages supply all of them.
codeguard keeps private rules of its own for dogfooding, and ships no public rules.
Language data ships in the codeguard package: for each language it supports, a set of
roles files, which are ast-grep rules (see **Languages** below).

### Non-goals

- codeguard doesn't enforce that a skill is loaded before an edit, because enforcing a
  skill load is out of scope and not important.
- codeguard doesn't re-send a judge request that times out, because that would block CI
  for minutes: a call that regularly takes over 60 seconds means something is wrong.

### Rules

A rule states one convention for code and why it matters. Each convention is checked
by one kind of rule, never both:

- A pattern rule is an ast-grep rule, for a convention that can be checked mechanically.
  Only code checks it, never a model. Its note explains why the convention exists and
  how to fix a violation.
- A judge rule is one plain Markdown file, `rules/judge/<id>.md`, for a convention that
  needs judgment: a title, one sentence stating the convention, and a `## Why` section
  saying why it matters. Every binding names it with `rule: <id>`. The judge grades
  against the file's text, which it gets unparsed. There is no separate rubric.

Rules live in a project's `.codeguard/` directory or come from rule packages fetched from
git and pinned to a tag. Every surface reviews with the same rules.

Use the writing-rules skill's
[tool-selection guidance](../plugin/skills/writing-rules/references/choosing-a-tool.md)
to decide whether a convention belongs to a static analysis tool other than codeguard, a
pattern rule or a judge rule. Passing one rule does not excuse violations owned by other checks.

### Components

**Bindings** map files to a rule by path globs. A binding sets the rule's severity, its
triggers and `ignore` list, and its judge provider and model.

**Triggers and `ignore`** decide which changes a rule runs on. Two filters apply in
order: `ignore` drops changes, then `triggers` keep only the changes the rule cares about.
Both are set on the binding.

| Setting    | What it does                                              | Default             |
| ---------- | --------------------------------------------------------- | ------------------- |
| `ignore`   | Drops these kinds of change before anything else          | `[comment, import]` |
| `triggers` | Keeps only changes inside these roles or gates            | `[any]`             |

To run on something `ignore` drops by default, a rule leaves it out of its own `ignore`.
A rule about comments, for example, leaves out `comment`.

`removal` is not in the default. A rule lists it to skip changes that only remove lines.
Doing so says that removing lines can never make the rule fail, and the rule's author
makes that call.

Roles and gates are defined under **Languages** below. Triggers only choose which changes
run the rule. They never change what the judge is sent.

**Languages** are described by data in the codeguard package
([`syntax/`](../src/codeguard/syntax/)), not by code. Each language has roles files:
ast-grep YAML rules, written by codeguard, that capture eight roles, among them function,
class, parameter, comment, test and import. A trigger names a role. The change-kind names
that earlier bindings use, such as `function-body`, still work as aliases for roles or
gates.

- **Grammars.** Roles and gates are both ast-grep rules, so only ast-grep's built-in
  grammars work: Python, Ruby, TypeScript, TSX and JavaScript. codeguard loads no other
  grammar and builds none.
- **Python docstrings.** Python's `comment` role includes a rule matching docstrings: a
  string that is the first statement in a function, class or module body.
- **Scope entries.** A roles file also holds internal entries for blocks, handlers and
  guarded blocks, used only to bound the lines the judge sees (#20). Rules can't name
  them in `triggers`, so the public vocabulary stays at eight roles. Code, not the
  judge's instructions, enforces the bound: the lines codeguard selects leave out every
  sibling block of a statement the change lies in, such as the `except` or `else` of a
  `try` whose body changed. There is no language-free statement
  widening.
- **Platforms.** Linux and macOS are supported; CI runs on Linux.

**A gate** is a per-language ast-grep rule that a rule owns and names in its `triggers`.
Add one only when a rule's cost warrants it: first measure the rule's fire and skip rate
and its verdicts, per language. If the rule fires on changes it can't fail on, write a
gate that matches only the code it can fail on.

**A source file that doesn't parse** is skipped: no rule runs on it, and a non-blocking
diagnostic names the file and the parse error. A config, roles file or rule that fails to
load is a fatal error at startup.

**The review pipeline** ([`review/review.py`](../src/codeguard/review/review.py)) is the
same code on every surface, so a commit gets the same review at the agent's Stop, in CI
and from `codeguard review` (#4). Triggers and gates run first and cheaply, so the judge,
the costly step, is called only for a rule the change could make fail (#20). Pattern
rules run before the judge, and a file with a blocking pattern diagnostic skips it,
because that file has to change anyway.

**The judge** grades one rule against one file's change, through the `claude` or `codex`
CLI, Gemini on Vertex AI or Amazon Bedrock. Its instructions are
[`review/judge.md`](../src/codeguard/review/judge.md).

*What it is sent.* libgit2 computes the diff, with rename detection and line numbers.
codeguard never computes a diff; it only chooses which lines of it the judge sees, because
libgit2 can't widen context to a whole function. It picks the enclosing function and the
changed statement with its `except` or `else` clauses, but never an unchanged sibling
block, and renders them as numbered rows with file line numbers, marking where it omits
lines.

*What it may read.*

- The prompt holds only what the judge will certainly have to read; the judge decides
  from the rule what else to read, and reads it with its tools. The prompt never says
  what to read or when, so a rule's verdict rests on the rule's text alone. When a model
  fails to read what an obvious case needs, that is a finding about the model, not a
  reason to change the prompt.
- Each provider runs isolated (#6): no user or project config, instructions, hooks,
  plugins, memory or skills reach it, so a verdict depends only on the rule and the
  repository.

*What it returns.*

- The judge reports violations, never fixes (#21), with a reason for its verdict as
  context for whoever troubleshoots it.
- Output that fails the verdict schema fails the run loudly (#11).

*Which model.* A configured model is passed to the provider by its full id.
**The verdict cache** below says how that keys verdicts.

**The verdict cache** ([`review/cached_judge.py`](../src/codeguard/review/cached_judge.py))
reuses a verdict until something the judge's answer depends on changes, so an agent that
stops again without changing a file doesn't pay for the same judgement twice. Evals and
CI never use it: an eval tests the rule, and CI judges a commit fresh. A model a binding,
the project or a package names keys its verdicts, so changing it judges afresh. With none
named, the `claude` CLI runs its own default and verdicts are keyed on `default`:
codeguard doesn't know which model that is, so a user who changes the CLI's default clears
the cache themselves.

**Host adapters** turn a hook payload into a CLI call, and the CLI's result into a block
or a pass. The only adapter is for the Stop hook, which blocks every time the agent stops
while errors remain.

**The CLI** is the core interface: `review` reviews a changeset; `test` runs pattern rule
and gate tests, with no model; `eval` runs judge rule evals, repeated N times; `config`
prints a setting. The plugin runs the CLI release the major tag `v0` names, and the GitHub
Action runs it in CI.

### Testing a rule

- Pattern rules and gates: `codeguard test`, with valid and invalid cases and snapshots.
- Roles files: tests check that each roles rule loads and that each language's role
  captures match their snapshots.
- Judge rules: `codeguard eval`. Each case is a small fixture repository plus a change,
  with the expected violations. A case passes only when it gets the right verdict on
  every run. The eval prints the judge's reason for every case, as context
  for fixing the rule's wording; nothing checks it.
- Rule failures: fix a failing case in the rule's wording or in the case. Never:
  - re-run it until it passes;
  - steer the judge in the prompt;
  - add the case's code to the rule as an example.
- Cases follow the writing-rules
  [eval case guidance](../plugin/skills/writing-rules/references/judge-rules.md#write-a-few-clear-eval-cases).
  codeguard's judge fixtures test the judge instead, and follow the
  [LLM test guidelines](../.claude/skills/test-quality/references/eval-testing-guidelines.md#cases).

### Planned, not built

These steps are in the design and the invariants but not in the code. Today the judge is
the only step that calls a model.

- **Preset list:** a built-in list of critical rules that apply to every review whatever
  the bindings say. Today only bindings choose rules.
- **Change classification (model):** a model step that reads a change and drops the rules
  it can't make fail. It is not the same as the deterministic classification in
  [`syntax/change_classifier.py`](../src/codeguard/syntax/change_classifier.py), which
  uses ast-grep to label what a change touches so triggers can work.
- **Verify:** a second model call that confirms each violation the judge reports before
  it is reported. It would run only when a violation needs confirming.
- **Recall tests:** repeated tests that the model still finds known violations, so a
  model step's variation stays bounded. Nothing has this name today. The closest thing
  is the rule evals, which run each case several times (see
  [testing.md](testing.md)).

## Invariants

Every design must satisfy these. Each number is a stable identifier that other docs and
the code refer to.

**Single source**

1. Each convention is checked by one kind of rule, never both: a pattern rule when it can
   be checked mechanically, otherwise a judge rule. A judge rule is one file, whatever
   languages the code it reviews is in. A pattern rule matches one language, so a
   convention gets one pattern rule for each language of the code the convention covers,
   and no other copy. A pattern rule is checked only by code, never by an LLM.
2. Everything the judge enforces for a rule is in its rule file, `rules/judge/<id>.md`,
   and the judge gets that file's text unparsed. There is no separate review rubric.
3. Each file-to-rule mapping is defined in exactly one place: the bindings.

**The same review locally and in CI**

4. Local and CI reviews run the same engine: the same routing, checks, judge template and
   diagnostic schema.
5. Every judge input is deterministic: the same files and rule file give the same
   prompt on every surface and machine. What the judge reads with its tools comes from the
   same files on every surface, and providers with file-read tracking record those
   dependencies. The verdict itself may vary, within the bounds #8 sets.
6. The judge sees only what the harness passes it and what it reads with read-only tools
   from the review's files. No user or project config, CLAUDE.md, hooks, plugins or skills
   reach it.

**Deterministic except where stated**

7. Code decides the candidate rules and each step's prompt.
   - Bindings map files to rules, a preset list (planned) adds critical concerns, and
     triggers remove the rules whose code the change can't reach.
   - Change classification (model, planned) may remove a candidate only by deciding the
     change cannot make it fail. A failed or timed-out classification keeps every
     candidate.
   - Listing `removal` in a rule's `ignore` is the rule author making that decision for
     removal-only changes.
   - Choosing rules that no binding maps is out of scope until it can satisfy #2.
8. At most three steps call a model: change classification and verify (both planned) and
   the judge. Today only the judge does. Caching and recall tests (planned) bound their
   variation. Every other step is deterministic.
9. Hook inputs come only from documented host payloads, never from the transcript.

**Progress and blocking**

11. An internal error fails loud: a visible message and an error span. A failed judge
    call takes its rule's severity, and where it goes depends on the surface:
    - Locally, it goes to the developer and never blocks the agent, which can't fix it.
      A rule's own error still blocks every stop until it is fixed.
    - In CI, it fails the review unless the PR carries the `codeguard-allow-judge-errors`
      label. A bypass is explicit and per change, never the default.
12. Write-time hooks block only for a failed deterministic check or a judged `error`
    violation. Findings that don't block go only to the person, because anything sent to
    the agent at Stop continues its turn and acts as a block.
13. Severity decides blocking: an `error` blocks the Stop hook and CI; `warning`, `info`
    and `hint` never block.
    - A pattern rule's severity is in its YAML; a judge rule's is its binding's (default
      `error`).
    - A project may override a package rule's severity or exclude the rule. An override is
      a bypass, and the Stop hook tells the agent not to use one to silence errors.
    - CI never makes fixes.

**Scale and cost**

14. Independent concerns are judged in parallel, one request each, on every surface.
    Their diagnostics merge into one result.
15. Every stage records its time and cost. Optimizations wait until metrics show where
    time and cost go.
16. Local judging can use a Claude subscription. CI authentication comes from the
    environment.

**Portability**

17. The framework has no rules built in. Language data (roles files) ships in the
    codeguard package; rules are discovered at runtime.
18. Claude Code and Codex are supported equally, each through its own adapter.
19. An existing tool or host feature is used whenever it satisfies the other invariants.

**What a review checks**

20. A review checks the change, not the files it touches:
    - A rule runs only when the change could make it fail.
    - A violation is reported only when the changed code is part of it, whether or not
      the base already had it. A changed line that breaks a rule is reported, so code a
      change touches ends up conforming.
    - Untouched code is not reported, even inside the changed function or class.
    - Scope extends up, never sideways. The enclosing function, class and module count
      only for violations the changed code is part of: an added method that gives its
      class a new responsibility is reported, on the added code. Siblings never count:
      other functions, and the other blocks of a statement (an edit to a `try` block
      doesn't make its untouched `except` part of the change). The judge may read them as
      context.
21. The judge reports violations, never fixes. At Stop, the agent's session decides the
    fix; CI only reports. A rule file states what breaks the rule, not how to change the
    code.
