import hashlib
import random
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.models import (
    Account,
    Evidence,
    Investigation,
    Organization,
    PropagationEvent,
    SimulationScenario,
    SocialPost,
    Team,
    TeamMember,
    User,
)
from ..core.security import hash_password

settings = get_settings()

SCENARIOS = [
    ("Authentic video with truthful claim", "A verified public safety briefing was published by the city emergency office."),
    ("Manipulated video with false claim", "A fabricated clip falsely claims the central bridge has collapsed."),
    ("Authentic video with misleading caption", "Authentic footage is paired with a caption claiming a different location."),
    ("Manipulated audio with truthful claim", "An edited voice recording accompanies a statement independently documented elsewhere."),
    ("Authentic but outdated footage", "A real storm video from a prior year is presented as current."),
    ("Synthetic video with insufficient claim evidence", "A synthetic-looking clip makes a claim for which no reliable evidence is available."),
    ("Reposted old footage falsely presented as recent", "An older incident recording is recirculated as breaking news."),
    ("Misleading translated transcript", "A translated caption changes the meaning of a documented statement."),
    ("Manipulated video with coordinated amplification", "A manipulated clip spreads through a concentrated repost cluster."),
    ("Authentic video with misleading contextual editing", "Authentic footage is cut to remove context and alter its apparent meaning."),
]


def seed_identity_defaults(db: Session) -> None:
    """Seed default organization, team, and local development role accounts when enabled."""
    org = db.get(Organization, "org_thadam_default")
    if not org:
        org = Organization(id="org_thadam_default", name="THADAM Research Lab", slug="thadam-lab")
        db.add(org)
        db.flush()

    team = db.get(Team, "team_core_forensics")
    if not team:
        team = Team(
            id="team_core_forensics",
            organization_id=org.id,
            name="Core Forensics Unit",
            description="Default multidisciplinary investigation team",
        )
        db.add(team)
        db.flush()

    if not settings.seed_demo_data or settings.env == "production":
        db.commit()
        return

    demo_users = [
        ("usr_admin", "admin@thadam.local", "admin", "Platform Administrator", "platform_admin", "Admin!2026"),
        ("usr_orgadmin", "lead@thadam.local", "orglead", "Organization Lead", "org_admin", "Lead!2026"),
        ("usr_investigator", "investigator@thadam.local", "investigator", "Lead Investigator", "investigator", "Investigator!2026"),
        ("usr_analyst", "analyst@thadam.local", "analyst", "Senior Analyst", "analyst", "Analyst!2026"),
        ("usr_researcher", "researcher@thadam.local", "researcher", "Forensics Researcher", "researcher", "Researcher!2026"),
        ("usr_viewer", "viewer@thadam.local", "viewer", "Read-Only Observer", "viewer", "Viewer!2026"),
    ]
    for uid_val, email, uname, full_name, role, raw_pw in demo_users:
        existing = db.get(User, uid_val)
        if not existing:
            db.add(
                User(
                    id=uid_val,
                    email=email,
                    username=uname,
                    full_name=full_name,
                    password_hash=hash_password(raw_pw),
                    role=role,
                    organization_id=org.id,
                    is_active=True,
                    email_verified=True,
                )
            )
            db.flush()
        if not db.query(TeamMember).filter_by(team_id=team.id, user_id=uid_val).first():
            db.add(
                TeamMember(
                    id=f"tm_{uid_val}",
                    team_id=team.id,
                    user_id=uid_val,
                    role_in_team="lead" if role in {"platform_admin", "org_admin", "investigator"} else "member",
                )
            )
    db.commit()


def seed_database(db: Session, reset: bool = False) -> None:
    seed_identity_defaults(db)

    if reset:
        for model in [Evidence, PropagationEvent, SocialPost, Account]:
            db.query(model).delete()
        db.flush()

    dataset_ready = db.query(Account).count() >= 40 and db.query(SocialPost).count() >= 150
    fixtures_ready = db.query(Evidence).filter(Evidence.investigation_id == "seed_reference").count() >= 9
    events_ready = (
        db.query(PropagationEvent).count() >= db.query(SocialPost).count()
        and db.query(SimulationScenario).count() == 10
    )
    if dataset_ready and fixtures_ready and events_ready:
        return

    rng = random.Random(20261129)
    now = datetime.now(timezone.utc)
    accounts = []
    for i in range(48):
        aid = f"acct_{i+1:03d}"
        accounts.append(aid)
        if not db.get(Account, aid):
            db.add(
                Account(
                    id=aid,
                    handle=f"observer_{i+1:03d}",
                    display_name=f"SimuSocial Observer {i+1:03d}",
                    followers=rng.randint(15, 18000),
                    created_at=now - timedelta(days=rng.randint(30, 1600)),
                )
            )
    db.flush()

    captions = [
        "City officials publish a public update on the current situation.",
        "A clip circulating online is claimed to show an emergency near the station.",
        "Residents share footage and ask for confirmation from trusted sources.",
        "A translated quote is spreading without the original recording.",
        "This video is being reposted with a new date and location.",
    ]
    pending_events = []
    for si, (name, claim) in enumerate(SCENARIOS):
        scenario = f"scenario_{si+1:02d}"
        root = f"post_{si+1:03d}_root"
        if not db.get(SimulationScenario, scenario):
            db.add(
                SimulationScenario(
                    id=scenario,
                    name=name,
                    description=claim,
                    seed=20261129,
                    is_synthetic=True,
                )
            )
        for j in range(18):
            pid = root if j == 0 else f"post_{si+1:03d}_{j:02d}"
            parent = None if j == 0 else (root if j < 7 else f"post_{si+1:03d}_{rng.randint(1, j-1):02d}")
            caption = claim if j == 0 else rng.choice(captions) + " " + claim[:75]
            created = (
                now - timedelta(seconds=(18 - j) * 20)
                if si == 8
                else now - timedelta(minutes=(18 - j) * rng.randint(1, 14))
            )
            account_id = accounts[(si * 5 + j) % len(accounts)]
            if not db.get(SocialPost, pid):
                db.add(
                    SocialPost(
                        id=pid,
                        account_id=account_id,
                        caption=caption,
                        scenario_id=scenario,
                        parent_post_id=parent,
                        likes=rng.randint(0, 2500),
                        shares=rng.randint(0, 900),
                        comments=rng.randint(0, 350),
                        is_synthetic=True,
                        created_at=created,
                    )
                )
            event_id = f"event_{pid}"
            if not db.get(PropagationEvent, event_id):
                pending_events.append(
                    PropagationEvent(
                        id=event_id,
                        scenario_id=scenario,
                        post_id=pid,
                        parent_post_id=parent,
                        account_id=account_id,
                        event_type="REPOST" if parent else "PUBLISH",
                        created_at=created,
                    )
                )
    db.flush()
    for ev_obj in pending_events:
        db.add(ev_obj)
    db.flush()

    if not db.get(Investigation, "seed_reference"):
        db.add(
            Investigation(
                id="seed_reference",
                title="Synthetic Reference Fixture Corpus",
                description="Internal container for scenario-scoped synthetic retrieval fixtures.",
                category="reference_corpus",
                priority="LOW",
                status="ARCHIVED",
                current_stage="SEEDED",
                summary="Internal synthetic reference fixtures (excluded from live case metrics).",
            )
        )
        db.flush()

    fixtures = [
        ("scenario_01:source:city-office-briefing", "The city emergency office published an official public safety briefing and confirms the bridge remains open.", True, False),
        ("scenario_02:source:city-status-bulletin", "The official city status bulletin confirms the central bridge remains open; the circulating collapse claim is false.", False, True),
        ("scenario_03:source:original-location-record", "The original publisher's archive identifies this authentic footage as a different location from the caption.", False, True),
        ("scenario_04:source:public-record", "The public record independently documents the factual statement contained in the edited voice recording.", True, False),
        ("scenario_05:source:archive-index", "The footage archive records the storm clip as captured in 2023, not today.", False, True),
        ("scenario_07:source:archive-index", "The original incident archive dates this footage to a prior year; it is not recent breaking news.", False, True),
        ("scenario_08:source:transcript-original", "The original-language transcript does not contain the wording used in the translated social caption.", False, True),
        ("scenario_09:source:city-status-bulletin", "The official status bulletin contradicts the false bridge-collapse claim amplified by the repost cluster.", False, True),
        ("scenario_10:source:full-context-record", "The unedited source recording includes context omitted by the circulating excerpt; the excerpt changes the apparent meaning.", False, True),
    ]
    for i, (source, obs, support, contra) in enumerate(fixtures):
        eid = f"seed_evidence_{i+1}"
        digest = hashlib.sha256(obs.encode()).hexdigest()
        existing = db.get(Evidence, eid)
        if existing:
            existing.source_id = source
            existing.observation = obs
            existing.supports_claim = support
            existing.contradicts_claim = contra
            existing.reliability_information = "Bundled synthetic training fixture; use only for demonstrating retrieval behavior, not real-world factual adjudication."
            existing.evidence_hash = digest
            existing.model_version = "fixture-v1"
        else:
            db.add(
                Evidence(
                    id=eid,
                    investigation_id="seed_reference",
                    source_id=source,
                    agent_name="Curated Local Evidence",
                    evidence_type="reference_document",
                    observation=obs,
                    reliability_information="Bundled synthetic training fixture; use only for demonstrating retrieval behavior, not real-world factual adjudication.",
                    supports_claim=support,
                    contradicts_claim=contra,
                    evidence_hash=digest,
                    model_version="fixture-v1",
                )
            )
    db.commit()
