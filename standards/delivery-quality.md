# Delivery quality standard

<!-- New in Matriarch, from the owner's rules for work a customer is about to
receive. -->

What every task must deliver besides working code. `plan` writes it into the
spec and the prompts, `exec` builds it, `check` and `review` verify it. A tight
deadline cuts scope, never these rules.

Order of importance: tests, then CI/CD, then docs and code comments.

## 1. Tests

Three levels. The spec's Quality section names, for each, the tests to write or
the reason the level does not apply. The owner approves a reason with the spec.

| Level | Proves | Applies when |
| --- | --- | --- |
| **Unit** | one rule or calculation, with its edge cases | the change has logic |
| **Integration** | the parts work together against the real kind of dependency (database, queue, HTTP), not a mock of it | the change crosses a boundary: storage, an API, a message, another module |
| **Automation** (end to end) | a user's flow works from its entry point to its result, run by a script and not by hand | the change adds or alters a flow a user or a client follows |

- Every business rule has at least one test that carries its example.
- A bug fix starts with a test that fails before the fix.
- Never skip, disable or loosen a test to get a green run.

## 2. CI/CD

- All three levels run in CI on every pull request, with the build and the
  repository's lint checks. A test that runs only on one machine does not count.
- A new test suite or module is added to CI in the same task.
- No CI yet, or CI cannot run a level: setting it up is a sub-task, or a task
  the owner schedules. Say so in the spec; do not leave it out silently.
- A change to how the product is deployed updates the pipeline and says how to
  roll back. Production steps still wait for the owner.
- A pull request is ready for review when its checks are green.

## 3. Docs and comments

- Docs that the change makes wrong or incomplete change in the same pull
  request: API contract, README, setup, runbook, area guide.
- A new flow has a short "how to try it": steps, test data, expected result.
- Code comments say why: the business rule behind the code, a limit, a
  surprising choice. Public types and methods say what they promise. A comment
  that repeats the code is noise.

## 4. The owner's trial and new rules

- The owner and the team review and try the flow. Hand it to them with the "how
  to try it" steps. Passing tests do not replace their trial, and their trial
  does not replace tests.
- The owner sends business rules and changes while the work runs. For each one:
  record it at once as a Decisions row, update the spec, write or change its
  test first, then the code. A locked test changes only this way, with the
  owner's approval, and is locked again.
