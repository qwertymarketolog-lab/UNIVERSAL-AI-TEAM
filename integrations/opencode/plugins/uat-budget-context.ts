import { Plugin } from "@opencode/plugin"
import { randomUUID } from "node:crypto"

const ALLOWED_BUDGETS = new Set([30, 60, 90, 120])
const ENV_BUDGET = Number(process.env.UAT_TASK_BUDGET_RUB ?? 60)
const DEFAULT_BUDGET = ALLOWED_BUDGETS.has(ENV_BUDGET) ? ENV_BUDGET : 60
const MAX_PARENT_DEPTH = 32

export default Plugin.define({
  id: "uat-budget-context",
  async setup(ctx) {
    const sessionBudgets = new Map<string, number>()

    // Resolve every request to the top-level OpenCode session. OpenCode child
    // sessions expose parentID; the root session ID is the shared ledger key.
    // Any lookup failure is fail-closed: the paid gateway receives no task ID.
    const resolveRootTaskID = async (sessionID: string): Promise<string | undefined> => {
      let current = sessionID
      const visited = new Set<string>()

      for (let depth = 0; depth < MAX_PARENT_DEPTH; depth += 1) {
        if (!current || visited.has(current)) return undefined
        visited.add(current)

        let session
        try {
          session = await ctx.session.get({ sessionID: current })
        } catch {
          return undefined
        }
        if (!session) return undefined

        const parentID = session.parentID
        if (typeof parentID !== "string" || !parentID.trim()) return current
        current = parentID
      }

      // A broken/cyclic/unreasonably deep ancestry must never create a
      // separate child budget by falling back to the child session ID.
      return undefined
    }

    await ctx.session.hook("http.request", async (event) => {
      let requestedBudget: unknown
      try {
        const body = await event.request.clone().json() as {
          metadata?: { budget_rub?: unknown }
        }
        requestedBudget = body?.metadata?.budget_rub
      } catch {
        // Non-JSON native provider traffic is not budget-routed.
      }

      const rootTaskID = await resolveRootTaskID(event.sessionID)
      if (
        rootTaskID &&
        typeof requestedBudget === "number" &&
        Number.isInteger(requestedBudget) &&
        ALLOWED_BUDGETS.has(requestedBudget)
      ) {
        sessionBudgets.set(rootTaskID, requestedBudget)
      }
      if (rootTaskID) {
        event.request.headers.set("x-uat-task-id", rootTaskID)
      } else {
        event.request.headers.delete("x-uat-task-id")
      }
      const budget = rootTaskID
        ? sessionBudgets.get(rootTaskID) ?? DEFAULT_BUDGET
        : DEFAULT_BUDGET
      event.request.headers.set("x-uat-request-id", randomUUID())
      event.request.headers.set("x-uat-budget-rub", String(budget))
    }, { providerID: "uatmodelhub" })
  },
})
