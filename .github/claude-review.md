Review this pull request for narrow interfaces, deep modules, blueprint adherence, and work-order scope discipline:

1. **Narrow Interfaces & Deep Modules:**
   - Flag shallow pass-through classes/wrappers that add indirection without hiding complexity or enforcing a real contract.
   - Flag cross-package imports that bypass a package's public barrel (`src/index.ts`) or leak internal database/SQL/transport types across boundaries.
   - Flag controllers (`*Controller.ts`) that execute raw SQL, hold `pg` pools directly, or duplicate domain validation logic that belongs in a service/validator module.

2. **Container & Invariant Isolation (`CMD` / 8090)** — applies only where these paths exist in this repo; otherwise skip this section:
   - `apps/triage-web` must never import database clients (`pg`, `@supabase/*`) or backend domain packages (`work-item-routing`, `ontology-read`, `writeback-gate`).
   - `apps/mcp-server` must remain strictly read-only (`INV-CMD-5`): flag any writeback imports, mutation SQL (`INSERT`/`UPDATE`/`DELETE`), `ops.work_items` writes, or R2 signing keys.
   - `migrations/ops/` must never declare foreign keys referencing `public.*` or `writeback.*` (`INV-CMD-2`).
   - Every `CompanySlice` path must unconditionally populate `completeness` counts (`INV-CMD-4`).
   - Every writeback path must enforce explicit `human_confirmed === true` before touching any database (`INV-CMD-3`).

3. **Work Order Scope Discipline:**
   - Flag code changes that implement items explicitly listed in the linked Work Order's **Out of Scope** section.
   - Verify every System Contract named in the linked Blueprints is honoured and covered by tests.

**Risk guide:** low = docs, tests, styling, copy, small refactors inside one package with tests passing. Anything touching the invariants above, migrations, auth, secrets, CI or deployment is at least medium.
