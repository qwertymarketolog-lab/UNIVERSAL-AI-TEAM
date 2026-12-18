import { Plugin } from "@opencode/plugin"
import { randomUUID } from "node:crypto"

const ALLOWED_BUDGETS = new Set([30, 60, 90, 120])
const ENV_BUDGET = Number(process.env.UAT_TASK_BUDGET_RUB ?? 30)
const DEFAULT_BUDGET = ALLOWED_BUDGETS.has(ENV_BUDGET) ? ENV_BUDGET : 30

export default Plugin.define({
  id: "uat-budget-context",
  async setup(ctx) {
    // Budget is selected on the lead model's variant and then reused by every
    // request in this OpenCode session, including role-agent calls.
    const sessionBudgets = new Map<string, number>()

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

      if (
        typeof requestedBudget === "number" &&
        Number.isInteger(requestedBudget) &&
        ALLOWED_BUDGETS.has(requestedBudget)
      ) {
        sessionBudgets.set(event.sessionID, requestedBudget)
      }

      const budget = sessionBudgets.get(event.sessionID) ?? DEFAULT_BUDGET
      event.request.headers.set("x-uat-task-id", event.sessionID)
      event.request.headers.set("x-uat-request-id", randomUUID())
      event.request.headers.set("x-uat-budget-rub", String(budget))
    }, { providerID: "uatmodelhub" })
  },
})
