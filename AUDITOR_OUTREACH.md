# Auditor Outreach — Draft Package

How to use: pick a firm, personalize the email below, attach/link
`AUDITOR_BRIEF.md` + `AUDIT_EVIDENCE.md`, and share repo access at the
pinned tag `audit-baseline-2026-11-25` (commit `c5af8aa`).

## Suggested firms (blockchain consensus experience)

- **Zellic** — EVM/L1 consensus audits, exploit research
- **OtterSec** — Solana/Aptos/Sui focus but general L1 capability
- **Trail of Bits** — cryptography + consensus, formal methods
- **Coinspect** — Bitcoin/Ethereum client audits
- **Kudelski Security** — blockchain practice
- **Sigma Prime** — L1/L2 audits
- **Nethermind** — client + consensus audits
- **Least Authority** — formal verification angle

Get 2–3 quotes; consensus+crypto scope typically runs 4–8 weeks.

## Cold-email draft

> **Subject:** Smart-contract-free L1 consensus audit — hybrid PoW+PoS
> blockchain, 21M cap, pre-mainnet
>
> Hello,
>
> We're building Alpha Blockchain — a new proof-of-work + proof-of-stake
> layer-1 (Python, secp256k1, ~21M ALPHA hard cap, 120s blocks). The codebase
> is complete and testnet-live; we're seeking an independent security audit
> **before mainnet launch**, which is blocked until findings are resolved.
>
> Attached/linked:
> - `AUDITOR_BRIEF.md` — full engagement brief: scope by file, consensus
>   rules, parameters, known limitations (disclosed honestly), test
>   evidence, reproduction steps, expected deliverables.
> - `AUDIT_EVIDENCE.md` — raw test/fuzz/benchmark output at the pinned
>   baseline.
>
> Scope highlights: custom consensus (`blockchain.py`, `block.py`,
> `transaction.py`, `script.py`), PoS finality layer with bonds,
> delegation, reward claims, key rotation (`pos.py`), custom+audited-lib
> crypto paths (`crypto.py`), wallet encryption, P2P/RPC/stratum.
>
> Baseline: git tag `audit-baseline-2026-11-25`, commit `c5af8aa`.
> 121 tests passing, 400k-case fuzz clean, live testnet available for
> coordinated testing.
>
> We'd like a quote for a consensus + crypto + network review with a
> findings report and remediation verification. Happy to jump on a call.
>
> Regards,
> [Your name]

## Before sending — checklist

- [ ] Repo access method decided (private repo invite vs. tarball)
- [ ] Decide disclosure policy: private audit report first, then
      coordinated disclosure timeline
- [ ] Budget range approved (consensus audits are not cheap — get quotes)
- [ ] Secrets rotated FIRST — never give auditors access while
      `_vps.py` / `community_main.json` / VPS password are live on disk
- [ ] Decide testnet coordination contact (who responds to auditor
      questions during the engagement)
