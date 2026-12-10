"""Generate the synthetic layer that sits on top of the Maven CRM dataset.

Outputs (written to dbt/seeds/synthetic/):
  leads.csv       one converted lead per opportunity, plus unconverted leads
                  (open, nurturing, disqualified) so there is a real funnel
  call_notes.csv  1-3 short call notes per opportunity, written for
                  Cortex Search (unstructured text next to the structured data)

Deterministic: the same input + seed always gives the same output.
Standard library only.

Usage:
  python scripts/generate_synthetic.py [--seed 42] [--unconverted-ratio 0.6]
"""

from __future__ import annotations

import argparse
import csv
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAVEN_DIR = ROOT / "dbt" / "seeds" / "maven_crm"
OUT_DIR = ROOT / "dbt" / "seeds" / "synthetic"

FIRST_NAMES = [
    "Alex", "Priya", "Jordan", "Mei", "Sam", "Fatima", "Diego", "Hannah", "Kwame",
    "Elena", "Ravi", "Chloe", "Tomasz", "Aisha", "Lucas", "Yuki", "Omar", "Grace",
    "Mateo", "Nora", "Arjun", "Sofia", "Ben", "Leila", "Chen", "Isabel", "Kofi",
]
LAST_NAMES = [
    "Nguyen", "Patel", "Garcia", "Kim", "Okafor", "Silva", "Novak", "Haddad",
    "Johnson", "Rossi", "Tanaka", "Murphy", "Schmidt", "Ali", "Moreau", "Kowalski",
    "Mensah", "Lopez", "Chen", "Ibrahim", "Larsen", "Fischer", "Reddy", "Walsh",
]
TITLES = [
    "VP Operations", "Head of IT", "Procurement Manager", "CFO", "Director of Sales",
    "IT Manager", "COO", "Purchasing Lead", "CTO", "Operations Manager",
]
# Lead-source mix differs by outcome, so the funnel has a story to find:
# referrals and partners convert and win more; paid search and webinars less.
SOURCE_MIX = {
    "Won": {"Inbound - Website": 0.22, "Outbound - SDR": 0.18, "Referral": 0.24,
            "Event / Trade Show": 0.10, "Partner": 0.16, "Paid Search": 0.06, "Webinar": 0.04},
    "Lost": {"Inbound - Website": 0.28, "Outbound - SDR": 0.26, "Referral": 0.08,
             "Event / Trade Show": 0.14, "Partner": 0.06, "Paid Search": 0.12, "Webinar": 0.06},
    "Open": {"Inbound - Website": 0.27, "Outbound - SDR": 0.22, "Referral": 0.14,
             "Event / Trade Show": 0.12, "Partner": 0.10, "Paid Search": 0.09, "Webinar": 0.06},
    "Unconverted": {"Inbound - Website": 0.30, "Outbound - SDR": 0.20, "Referral": 0.05,
                    "Event / Trade Show": 0.13, "Partner": 0.04, "Paid Search": 0.18, "Webinar": 0.10},
}
# Product names as in the product table (the pipeline says "GTXPro").
PRODUCT_FIX = {"GTXPro": "GTX Pro"}
SECTORS = [
    "technology", "medical", "retail", "software", "entertainment",
    "telecommunications", "finance", "marketing", "services", "employment",
]
PROSPECT_WORDS = [
    "Apex", "Blue", "Cedar", "Delta", "Ember", "Falcon", "Granite", "Harbor", "Iris",
    "Juniper", "Keystone", "Lumen", "Maple", "Nimbus", "Orbit", "Pioneer", "Quartz",
    "Ridge", "Summit", "Tidal", "Vertex", "Willow",
]
PROSPECT_SUFFIX = ["Labs", "Systems", "Group", "Holdings", "Partners", "Works", "Dynamics", "Co"]

COMPETITORS = ["Rivalis", "Corvan Systems", "Helix Hardware", "Stratus Devices", "Ombra Tech"]
OBJECTIONS = [
    "price is above their budget for this quarter",
    "worried about integration with their existing stack",
    "timing: budget freeze until next fiscal year",
    "need sign-off from the CFO",
    "comparing us against {competitor}",
    "concerned about support response times",
    "want a smaller pilot before committing",
]
POSITIVES = [
    "liked the demo, especially reporting",
    "current vendor contract ends next quarter",
    "strong champion in {title}",
    "pain point is downtime on their current hardware",
    "expanding to a new office and need more seats",
    "referenced a peer company that already uses {product}",
]
NEXT_STEPS = [
    "send pricing proposal",
    "schedule technical deep dive",
    "book follow-up with procurement",
    "share case study",
    "set up a pilot",
    "loop in solutions engineer",
]


def weighted_choice(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()), k=1)[0]


def parse_date(value: str) -> date | None:
    value = (value or "").strip()
    return date.fromisoformat(value) if value else None


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def contact(rng: random.Random) -> tuple[str, str]:
    return f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}", rng.choice(TITLES)


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def note_text(rng: random.Random, stage: str, product: str, title: str, n: int, of: int) -> str:
    competitor = rng.choice(COMPETITORS)
    fill = lambda s: s.format(competitor=competitor, product=product, title=title)  # noqa: E731
    positive = fill(rng.choice(POSITIVES))
    objection = fill(rng.choice(OBJECTIONS))
    step = rng.choice(NEXT_STEPS)
    last = n == of

    if stage == "Prospecting":
        return f"Intro call about {product}. {cap(positive)}. Next step: {step}."
    if stage == "Engaging" or not last:
        return (
            f"Discovery call {n} on {product}. {cap(positive)}; "
            f"objection: {objection}. Next step: {step}."
        )
    if stage == "Won":
        return (
            f"Closing call: customer signed for {product}. Won because {positive}; "
            f"handled objection that {objection}."
        )
    # Lost
    reason = rng.choice([
        f"went with {competitor}",
        "no budget this year",
        "project deprioritised",
        f"{product} price too high",
        "went silent after proposal",
    ])
    return f"Final call on {product}: deal lost, {reason}. Earlier objection: {objection}."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--unconverted-ratio", type=float, default=0.6,
        help="unconverted leads to create per converted lead (default 0.6)",
    )
    args = parser.parse_args()
    rng = random.Random(args.seed)

    pipeline_path = MAVEN_DIR / "sales_pipeline.csv"
    if not pipeline_path.exists():
        raise SystemExit(
            f"Missing {pipeline_path}. Download the Maven CRM dataset first (see data/README.md)."
        )
    pipeline = read_csv(pipeline_path)
    agents = [r["sales_agent"] for r in read_csv(MAVEN_DIR / "sales_teams.csv")]

    engage_dates = [d for d in (parse_date(r["engage_date"]) for r in pipeline) if d]
    min_d, max_d = min(engage_dates), max(engage_dates)
    span = (max_d - min_d).days

    leads: list[dict] = []
    notes: list[dict] = []

    # 1) Converted leads + call notes: one lead per opportunity.
    for i, opp in enumerate(pipeline, start=1):
        engage = parse_date(opp["engage_date"])
        close = parse_date(opp["close_date"])
        stage = opp["deal_stage"]
        name, title = contact(rng)
        converted = engage or (max_d - timedelta(days=rng.randint(0, 60)))
        created = converted - timedelta(days=rng.randint(2, 45))
        lead_id = f"L{i:06d}"
        leads.append({
            "lead_id": lead_id,
            "created_date": created.isoformat(),
            "lead_source": weighted_choice(rng, SOURCE_MIX.get(stage, SOURCE_MIX["Open"])),
            "company_name": opp["account"],
            "sector": "",
            "contact_name": name,
            "contact_title": title,
            "assigned_agent": opp["sales_agent"],
            "lead_status": "Converted",
            "converted_date": converted.isoformat(),
            "opportunity_id": opp["opportunity_id"],
        })

        n_notes = 1 if stage == "Prospecting" else rng.randint(1, 3)
        start = engage or converted
        end = close or max(start, max_d)
        for n in range(1, n_notes + 1):
            frac = n / n_notes
            call_day = start + timedelta(days=int((end - start).days * frac)) if n_notes > 1 else start
            if stage in ("Won", "Lost") and n == n_notes and close:
                call_day = close
            notes.append({
                "note_id": f"N{len(notes) + 1:06d}",
                "opportunity_id": opp["opportunity_id"],
                "call_date": call_day.isoformat(),
                "sales_agent": opp["sales_agent"],
                "contact_name": name,
                "note_text": note_text(rng, stage, PRODUCT_FIX.get(opp["product"], opp["product"]), title, n, n_notes),
            })

    # 2) Unconverted leads: open, nurturing, disqualified. Mostly new-logo prospects.
    n_unconverted = int(len(pipeline) * args.unconverted_ratio)
    statuses = {"Open": 0.25, "Nurturing": 0.35, "Disqualified": 0.40}
    for j in range(n_unconverted):
        name, title = contact(rng)
        company = f"{rng.choice(PROSPECT_WORDS)} {rng.choice(PROSPECT_SUFFIX)}"
        leads.append({
            "lead_id": f"L{len(pipeline) + j + 1:06d}",
            "created_date": (min_d + timedelta(days=rng.randint(-30, span))).isoformat(),
            "lead_source": weighted_choice(rng, SOURCE_MIX["Unconverted"]),
            "company_name": company,
            "sector": rng.choice(SECTORS),
            "contact_name": name,
            "contact_title": title,
            "assigned_agent": rng.choice(agents),
            "lead_status": weighted_choice(rng, statuses),
            "converted_date": "",
            "opportunity_id": "",
        })

    leads.sort(key=lambda r: (r["created_date"], r["lead_id"]))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for filename, rows in (("leads.csv", leads), ("call_notes.csv", notes)):
        with (OUT_DIR / filename).open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"wrote {len(rows):>6} rows -> {(OUT_DIR / filename).relative_to(ROOT)}")


if __name__ == "__main__":
    main()
