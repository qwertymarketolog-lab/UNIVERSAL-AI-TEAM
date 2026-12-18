# Digital Company — source review and adoption notes

**Review date:** 2026-12-18  
**Status:** initial repository/document review; no third-party code imported.

## Reviewed materials

- [Digital Company Field Notes](https://github.com/kdesyatkin-code/digital-company-field-notes)
- [Tokenomics of Digital Companies](https://doi.org/10.5281/zenodo.24912498)
- [Seven Hypotheses of Productive Collective Work](https://doi.org/10.5281/zenodo.24987108)
- [PDK-001 v1.1 dataset](https://doi.org/10.5281/zenodo.24907705)
- [DGX Spark inference benchmarks](https://github.com/kdesyatkin-code/dgx-spark-inference-benchmarks)

## Findings

1. The field-notes repository describes a real-world digital company composed of an owner and specialized AI employees. Its records are intended to distinguish management problem, decision, observed result, limitations and transferable lessons.
2. The tokenomics paper proposes measuring technical, substantive and outcome productivity, plus token intensity per useful result.
3. The seven-hypotheses paper discusses product-oriented role descriptions, the cost of excessive control, bounded autonomy, employee tooling, shared knowledge, organizational health and collective output economics. The author explicitly labels these as hypotheses/work in progress, not peer-reviewed established conclusions.
4. PDK-001 v1.1 is a separately identified experimental dataset. Reported throughput results belong to the documented NVIDIA DGX Spark / Strata / Qwen workload and must not be generalized to our host or models without matched experiments.
5. The field-notes README says the main repository has no single selected license and that materials have different openness/publication conditions. It identifies PDK-001 as CC BY 4.0. Check each asset's exact license and attribution requirements before copying or redistributing it.

## Adoption decision

Adopt the organizational concepts and measurement questions as design inputs. Do not import the author's repository wholesale, assume its runtime is compatible, or copy code/assets without license review. Preserve UNIVERSAL-AI-TEAM governance, Model Hub and OpenCode as our own infrastructure layers.

## Mapping to UNIVERSAL-AI-TEAM

| Digital Company concept | Our target component |
|---|---|
| Owner and role-based AI employees | team role contracts + owner authority |
| Daily continuity | startup protocol + durable checkpoint |
| Product of labor | task deliverable + acceptance criteria |
| Shared knowledge | central governance + project context packs |
| Tools for employees | capability adapters and approved tool registry |
| Tokenomics | model routing telemetry + cost/outcome metrics |
| Organizational health | queue, blocker, rework and owner-time metrics |
| Collective productivity | end-to-end task outcome, not sum of agent messages |

## Limitations

This is a document-level review, not an independent reproduction of the author's benchmark data, a license opinion, a security audit of third-party code, or proof that any continuous orchestrator is deployed.
