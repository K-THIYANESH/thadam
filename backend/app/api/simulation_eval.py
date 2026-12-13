import json
import random
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from ..agents.claim_verification import verify_claim_text
from ..agents.social_propagation import analyze_propagation_network
from ..core.database import get_db
from ..core.models import (
    Account,
    AgentExecution,
    AuditEvent,
    Claim,
    EvaluationDataset,
    EvaluationRun,
    Evidence,
    EvidenceLink,
    FindingReview,
    Investigation,
    InvestigationMedia,
    InvestigationNote,
    InvestigationTeamShare,
    PropagationEvent,
    ReportVersion,
    SimulationExperiment,
    SimulationScenario,
    SocialPost,
    User,
)
from ..core.security import require_permission, uid
from ..services.evaluation import compute_dataset_hash, evaluate_predictions
from ..services.seed import SCENARIOS, seed_database

router = APIRouter(tags=["SimuSocial, Analytics & Evaluation"])

SIMULATION: dict[str, Any] = {
    "status": "PAUSED",
    "speed": 1.0,
    "ticks": 0,
    "seed": 20261129,
    "injected_events": 0,
    "is_synthetic": True,
}
_SIM_RNG = random.Random(20261129)


class InjectPost(BaseModel):
    scenario_id: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    caption: str = Field(min_length=5, max_length=3000)
    account_id: str | None = None
    event_type: Literal["PUBLISH", "REPOST", "INJECTED", "COORDINATED_BURST"] = "INJECTED"
    parent_post_id: str | None = None


class GenerateAccountsRequest(BaseModel):
    count: int = Field(default=6, ge=1, le=50)
    seed: int = 20261129
    prefix: str = Field(default="synth", min_length=2, max_length=24, pattern=r"^[a-zA-Z0-9_]+$")


class ConfigureScenarioRequest(BaseModel):
    scenario_id: str = Field(default="scenario_09", min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=1500)
    seed: int = 20261129
    post_count: int = Field(default=12, ge=3, le=80)
    branching_factor: int = Field(default=3, ge=1, le=10)
    burst_window_seconds: int = Field(default=300, ge=30, le=86400)
    claim_template: str = Field(
        default="Synthetic claim for controlled misinformation diffusion research.",
        min_length=5,
        max_length=1500,
    )
    regenerate_posts: bool = True


class ExperimentCreateRequest(BaseModel):
    scenario_id: str = Field(min_length=3, max_length=64)
    name: str = Field(min_length=2, max_length=200)
    seed: int | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class EngagePost(BaseModel):
    action: Literal["like", "repost"]
    account_id: str | None = None


class SimulationControl(BaseModel):
    speed: float = Field(default=1.0, ge=0.25, le=5.0)
    seed: int | None = None


class DatasetRecordInput(BaseModel):
    sample_id: str
    label: int = Field(ge=0, le=1)
    text: str | None = None
    sha256: str | None = None
    note: str = ""


class DatasetCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    version: str = Field(default="1.0", max_length=64)
    modality: Literal["visual", "audio", "claim", "multimodal"] = "claim"
    split: Literal["train", "validation", "test"] = "test"
    provenance: str = Field(min_length=3, max_length=1000)
    license_info: str = Field(default="Research / User-provided", max_length=200)
    records: list[DatasetRecordInput] = Field(min_length=1, max_length=5000)


class PredictionInput(BaseModel):
    sample_id: str
    predicted_label: int = Field(ge=0, le=1)
    score: float | None = Field(default=None, ge=0.0, le=1.0)


class EvaluationRunRequest(BaseModel):
    dataset_id: str
    model_name: str = Field(default="unconfigured", max_length=160)
    model_version: str = Field(default="none", max_length=80)
    predictions: list[PredictionInput] | None = None


@router.get("/api/v1/feed")
@router.get("/api/feed")
def feed(
    scenario_id: str | None = None,
    limit: int = 100,
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    q = db.query(SocialPost)
    if scenario_id:
        q = q.filter(SocialPost.scenario_id == scenario_id)
    rows = q.order_by(desc(SocialPost.created_at)).limit(min(limit, 300)).all()
    return [
        {
            "id": p.id,
            "account_id": p.account_id,
            "handle": (db.get(Account, p.account_id).handle if db.get(Account, p.account_id) else p.account_id),
            "platform": p.platform,
            "caption": p.caption,
            "scenario_id": p.scenario_id,
            "parent_post_id": p.parent_post_id,
            "media_type": p.media_type,
            "likes": p.likes,
            "shares": p.shares,
            "comments": p.comments,
            "is_synthetic": p.is_synthetic,
            "created_at": p.created_at.isoformat(),
        }
        for p in rows
    ]


@router.get("/api/v1/scenarios")
@router.get("/api/scenarios")
def scenarios(user: User = Depends(require_permission("investigations:read")), db: Session = Depends(get_db)):
    rows = db.query(SimulationScenario).order_by(SimulationScenario.id).all()
    if rows:
        return [
            {
                "id": s.id,
                "name": s.name,
                "description": s.description,
                "seed": s.seed,
                "config": json.loads(s.config_json or "{}"),
                "is_synthetic": True,
            }
            for s in rows
        ]
    return [
        {"id": f"scenario_{i+1:02d}", "name": s[0], "description": s[1], "seed": 20261129, "config": {}, "is_synthetic": True}
        for i, s in enumerate(SCENARIOS)
    ]


@router.post("/api/v1/posts/{post_id}/engage")
@router.post("/api/posts/{post_id}/engage")
def engage_post(
    post_id: str,
    body: EngagePost,
    user: User = Depends(require_permission("simulation:manage")),
    db: Session = Depends(get_db),
):
    post = db.get(SocialPost, post_id)
    if not post:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Post not found")
    if body.action == "like":
        post.likes += 1
        account_id = body.account_id or db.query(Account).order_by(Account.id).first().id
        db.add(PropagationEvent(id=uid("event"), scenario_id=post.scenario_id, post_id=post.id, parent_post_id=None, account_id=account_id, event_type="LIKE"))
        db.commit()
        return {"status": "liked", "post_id": post_id, "likes": post.likes}

    account_id = body.account_id or db.query(Account).order_by(Account.id).first().id
    if not db.get(Account, account_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    repost = SocialPost(
        id=uid("repost"),
        account_id=account_id,
        caption=post.caption,
        scenario_id=post.scenario_id,
        parent_post_id=post.id,
        media_type=post.media_type,
        likes=0,
        shares=0,
        comments=0,
        is_synthetic=True,
        created_at=datetime.now(timezone.utc),
    )
    post.shares += 1
    db.add(repost)
    db.flush()
    db.add(PropagationEvent(id=uid("event"), scenario_id=post.scenario_id, post_id=repost.id, parent_post_id=post.id, account_id=account_id, event_type="REPOST"))
    db.commit()
    return {"status": "reposted", "post_id": repost.id, "parent_post_id": post.id}


@router.get("/api/v1/simulation/status")
@router.get("/api/simulation/status")
def simulation_status(user: User = Depends(require_permission("investigations:read"))):
    return dict(SIMULATION)


@router.post("/api/v1/simulation/start")
@router.post("/api/simulation/start")
def simulation_start(body: SimulationControl, user: User = Depends(require_permission("simulation:manage"))):
    if body.seed is not None:
        SIMULATION["seed"] = body.seed
        _SIM_RNG.seed(body.seed)
    SIMULATION.update(status="RUNNING", speed=body.speed)
    return dict(SIMULATION)


@router.post("/api/v1/simulation/pause")
@router.post("/api/simulation/pause")
def simulation_pause(user: User = Depends(require_permission("simulation:manage"))):
    SIMULATION["status"] = "PAUSED"
    return dict(SIMULATION)


@router.post("/api/v1/simulation/resume")
@router.post("/api/simulation/resume")
def simulation_resume(user: User = Depends(require_permission("simulation:manage"))):
    SIMULATION["status"] = "RUNNING"
    return dict(SIMULATION)


@router.post("/api/v1/simulation/tick")
@router.post("/api/simulation/tick")
def simulation_tick(
    user: User = Depends(require_permission("simulation:manage")),
    db: Session = Depends(get_db),
):
    if SIMULATION["status"] != "RUNNING":
        return {"status": "PAUSED", "created": False}
    posts = db.query(SocialPost).order_by(SocialPost.id).all()
    if not posts:
        return {"status": "EMPTY", "created": False}
    source = _SIM_RNG.choice(posts)
    accounts = db.query(Account).order_by(Account.id).all()
    account = _SIM_RNG.choice(accounts)
    p = SocialPost(
        id=uid("simpost"),
        account_id=account.id,
        caption="Simulated repost: " + source.caption,
        scenario_id=source.scenario_id,
        parent_post_id=source.id,
        likes=0,
        shares=0,
        comments=0,
        is_synthetic=True,
        created_at=datetime.now(timezone.utc),
    )
    db.add(p)
    db.flush()
    source.shares += 1
    db.add(PropagationEvent(id=uid("event"), scenario_id=source.scenario_id, post_id=p.id, parent_post_id=source.id, account_id=account.id, event_type="SIMULATED_REPOST"))
    db.commit()
    SIMULATION["ticks"] += 1
    return {"status": "RUNNING", "created": True, "post_id": p.id, "scenario_id": p.scenario_id, "tick": SIMULATION["ticks"], "is_synthetic": True}


@router.post("/api/v1/simulation/reset")
@router.post("/api/simulation/reset")
def reset_simulation(
    seed: int = 20261129,
    user: User = Depends(require_permission("simulation:manage")),
    db: Session = Depends(get_db),
):
    SIMULATION.update(status="PAUSED", speed=1.0, ticks=0, seed=seed)
    _SIM_RNG.seed(seed)
    for model in [
        AuditEvent,
        ReportVersion,
        AgentExecution,
        EvidenceLink,
        Evidence,
        Claim,
        InvestigationNote,
        FindingReview,
        InvestigationTeamShare,
        InvestigationMedia,
        EvaluationRun,
        PropagationEvent,
        Investigation,
        SocialPost,
        Account,
    ]:
        db.query(model).delete()
    db.commit()
    seed_database(db)
    return {"status": "reset", "seed": seed, "posts": db.query(SocialPost).count(), "accounts": db.query(Account).count(), "is_synthetic": True}


@router.post("/api/v1/simulation/inject")
@router.post("/api/simulation/inject")
def inject(
    body: InjectPost,
    user: User = Depends(require_permission("simulation:manage")),
    db: Session = Depends(get_db),
):
    aid = body.account_id or db.query(Account).order_by(Account.id).first().id
    if not db.get(Account, aid):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    p = SocialPost(
        id=uid("post"),
        account_id=aid,
        caption=body.caption,
        scenario_id=body.scenario_id,
        parent_post_id=body.parent_post_id,
        likes=0,
        shares=0,
        comments=0,
        is_synthetic=True,
        created_at=datetime.now(timezone.utc),
    )
    db.add(p)
    db.flush()
    db.add(
        PropagationEvent(
            id=uid("event"),
            scenario_id=body.scenario_id,
            post_id=p.id,
            parent_post_id=body.parent_post_id,
            account_id=aid,
            event_type=body.event_type,
        )
    )
    db.commit()
    SIMULATION["injected_events"] = SIMULATION.get("injected_events", 0) + 1
    return {"post_id": p.id, "status": "injected", "event_type": body.event_type, "is_synthetic": True}


@router.post("/api/v1/simulation/accounts/generate")
def generate_synthetic_accounts(
    body: GenerateAccountsRequest,
    user: User = Depends(require_permission("simulation:manage")),
    db: Session = Depends(get_db),
):
    rng = random.Random(body.seed)
    now = datetime.now(timezone.utc)
    created = []
    for i in range(body.count):
        aid = uid(body.prefix)
        acct = Account(
            id=aid,
            handle=f"{body.prefix}_{body.seed % 1000}_{i+1:02d}",
            display_name=f"Synthetic Research Account {i+1:02d}",
            followers=rng.randint(25, 25000),
            created_at=now - timedelta(days=rng.randint(15, 1200)),
        )
        db.add(acct)
        created.append({"id": acct.id, "handle": acct.handle, "followers": acct.followers})
    db.commit()
    return {"is_synthetic": True, "seed": body.seed, "created_count": len(created), "accounts": created}


@router.post("/api/v1/simulation/scenarios/configure")
def configure_scenario(
    body: ConfigureScenarioRequest,
    user: User = Depends(require_permission("simulation:manage")),
    db: Session = Depends(get_db),
):
    rng = random.Random(body.seed)
    cfg = {
        "seed": body.seed,
        "post_count": body.post_count,
        "branching_factor": body.branching_factor,
        "burst_window_seconds": body.burst_window_seconds,
        "claim_template": body.claim_template,
    }
    scen = db.get(SimulationScenario, body.scenario_id)
    if not scen:
        scen = SimulationScenario(
            id=body.scenario_id,
            name=body.name or f"Custom Synthetic Scenario ({body.scenario_id})",
            description=body.description or body.claim_template,
            seed=body.seed,
            config_json=json.dumps(cfg),
            is_synthetic=True,
        )
        db.add(scen)
    else:
        if body.name:
            scen.name = body.name
        if body.description:
            scen.description = body.description
        scen.seed = body.seed
        scen.config_json = json.dumps(cfg)

    created_posts = 0
    if body.regenerate_posts:
        accounts = db.query(Account).order_by(Account.id).all()
        if not accounts:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "No accounts available for synthesis.")
        # Clear previous posts/events for this scenario only if not referenced by persisted investigations
        existing_posts = db.query(SocialPost).filter_by(scenario_id=body.scenario_id).all()
        referenced_post_ids = {
            r[0]
            for r in db.query(Investigation.post_id).filter(Investigation.post_id.isnot(None)).all()
        }
        removable_ids = [p.id for p in existing_posts if p.id not in referenced_post_ids]
        if removable_ids:
            db.query(PropagationEvent).filter(PropagationEvent.post_id.in_(removable_ids)).delete(synchronize_session=False)
            db.query(SocialPost).filter(SocialPost.id.in_(removable_ids)).delete(synchronize_session=False)
            db.flush()

        now = datetime.now(timezone.utc)
        post_ids: list[str] = []
        for idx in range(body.post_count):
            pid = f"{body.scenario_id}_s{body.seed % 10000}_{idx:03d}"
            if db.get(SocialPost, pid):
                pid = uid("simpost")
            parent = None
            if idx > 0 and post_ids:
                parent_idx = max(0, (idx - 1) // max(1, body.branching_factor))
                parent = post_ids[min(parent_idx, len(post_ids) - 1)]
            acct = accounts[rng.randrange(len(accounts))]
            offset_s = int((idx / max(1, body.post_count - 1)) * body.burst_window_seconds)
            created_dt = now - timedelta(seconds=max(0, body.burst_window_seconds - offset_s))
            caption = body.claim_template if idx == 0 else f"[SYNTHETIC AMPLIFICATION #{idx}] {body.claim_template[:140]}"
            db.add(
                SocialPost(
                    id=pid,
                    account_id=acct.id,
                    caption=caption,
                    scenario_id=body.scenario_id,
                    parent_post_id=parent,
                    likes=rng.randint(0, 400),
                    shares=rng.randint(0, 120),
                    comments=rng.randint(0, 45),
                    is_synthetic=True,
                    created_at=created_dt,
                )
            )
            db.flush()
            db.add(
                PropagationEvent(
                    id=uid("event"),
                    scenario_id=body.scenario_id,
                    post_id=pid,
                    parent_post_id=parent,
                    account_id=acct.id,
                    event_type="REPOST" if parent else "PUBLISH",
                    created_at=created_dt,
                )
            )
            post_ids.append(pid)
            created_posts += 1

    db.commit()
    return {
        "is_synthetic": True,
        "scenario_id": scen.id,
        "name": scen.name,
        "seed": scen.seed,
        "config": cfg,
        "posts_synthesized": created_posts,
    }


@router.post("/api/v1/simulation/scenarios/{scenario_id}/analyze")
def analyze_simulation_scenario(
    scenario_id: str,
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    posts = db.query(SocialPost).filter_by(scenario_id=scenario_id).order_by(SocialPost.created_at).all()
    if not posts:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No synthetic posts found for scenario '{scenario_id}'")
    prop = analyze_propagation_network(f"sim_{scenario_id}", posts[0], posts)
    ev_rows = [e for e in db.query(Evidence).filter(Evidence.investigation_id == "seed_reference").all() if e.source_id.startswith(scenario_id + ":")]
    claim = verify_claim_text(f"sim_{scenario_id}", posts[0].caption, ev_rows, allow_external=False)
    return {
        "is_synthetic": True,
        "disclaimer": "SYNTHETIC SIMULATION OUTPUT ONLY: Does not represent real-world social media observations.",
        "scenario_id": scenario_id,
        "propagation": prop,
        "claim_verification": claim,
    }


@router.get("/api/v1/simulation/experiments")
def list_simulation_experiments(
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    rows = db.query(SimulationExperiment).order_by(desc(SimulationExperiment.created_at)).limit(50).all()
    return [
        {
            "id": r.id,
            "scenario_id": r.scenario_id,
            "name": r.name,
            "seed": r.seed,
            "config": json.loads(r.config_json or "{}"),
            "ticks_executed": r.ticks_executed,
            "injected_events": r.injected_events,
            "metrics": json.loads(r.metrics_json or "{}"),
            "is_synthetic": r.is_synthetic,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/api/v1/simulation/experiments", status_code=status.HTTP_201_CREATED)
def record_simulation_experiment(
    body: ExperimentCreateRequest,
    user: User = Depends(require_permission("simulation:manage")),
    db: Session = Depends(get_db),
):
    posts = db.query(SocialPost).filter_by(scenario_id=body.scenario_id).all()
    if not posts:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Scenario '{body.scenario_id}' has no posts")
    prop = analyze_propagation_network(f"exp_{body.scenario_id}", posts[0], posts)["findings"]
    exp = SimulationExperiment(
        id=uid("simexp"),
        scenario_id=body.scenario_id,
        name=body.name.strip(),
        seed=body.seed if body.seed is not None else SIMULATION["seed"],
        config_json=json.dumps(body.config or {}),
        ticks_executed=SIMULATION["ticks"],
        injected_events=SIMULATION.get("injected_events", 0),
        metrics_json=json.dumps(prop),
        is_synthetic=True,
        created_by=user.id,
    )
    db.add(exp)
    db.commit()
    return {
        "id": exp.id,
        "scenario_id": exp.scenario_id,
        "name": exp.name,
        "seed": exp.seed,
        "ticks_executed": exp.ticks_executed,
        "injected_events": exp.injected_events,
        "metrics": prop,
        "is_synthetic": True,
        "created_at": exp.created_at.isoformat(),
    }


@router.get("/api/v1/simulation/compare")
def compare_scenarios(
    a: str = "scenario_01",
    b: str = "scenario_09",
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    posts_a = db.query(SocialPost).filter_by(scenario_id=a).all()
    posts_b = db.query(SocialPost).filter_by(scenario_id=b).all()
    if not posts_a or not posts_b:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "One or both scenarios have no posts")
    res_a = analyze_propagation_network("compare_a", posts_a[0], posts_a)["findings"]
    res_b = analyze_propagation_network("compare_b", posts_b[0], posts_b)["findings"]
    return {
        "is_synthetic": True,
        "scenario_a": {"id": a, "metrics": res_a},
        "scenario_b": {"id": b, "metrics": res_b},
    }


@router.get("/api/v1/analytics")
@router.get("/api/analytics")
def analytics(
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    verdicts = [
        "SUPPORTED",
        "CONTRADICTED",
        "PARTIALLY_SUPPORTED",
        "MISLEADING",
        "UNVERIFIED",
        "INSUFFICIENT_EVIDENCE",
        "CONFLICTING_EVIDENCE",
        "OUTDATED_CONTEXT",
    ]
    statuses = ["DRAFT", "SUBMITTED", "QUEUED", "PROCESSING", "UNDER_REVIEW", "COMPLETED", "FAILED", "CANCELLED", "ARCHIVED", "NEEDS_MORE_EVIDENCE"]
    return {
        "scenario_count": db.query(SimulationScenario).count(),
        "post_count": db.query(SocialPost).count(),
        "account_count": db.query(Account).count(),
        "investigation_count": db.query(Investigation).filter(Investigation.id != "seed_reference").count(),
        "evidence_count": db.query(Evidence).count(),
        "agent_runs": db.query(AgentExecution).count(),
        "claim_verdicts": {v: db.query(Investigation).filter(Investigation.id != "seed_reference", Investigation.claim_verdict == v).count() for v in verdicts},
        "investigation_statuses": {s: db.query(Investigation).filter(Investigation.id != "seed_reference", Investigation.status == s).count() for s in statuses},
        "evaluation_runs_count": db.query(EvaluationRun).count(),
        "note": "Counts are live database records. Synthetic scenario data is not real-world detection evaluation.",
    }


@router.get("/api/v1/evaluation/datasets")
def list_eval_datasets(
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    rows = db.query(EvaluationDataset).order_by(desc(EvaluationDataset.created_at)).all()
    return [
        {
            "id": d.id,
            "name": d.name,
            "version": d.version,
            "modality": d.modality,
            "split": d.split,
            "provenance": d.provenance,
            "license_info": d.license_info,
            "sample_count": d.sample_count,
            "dataset_hash": d.dataset_hash,
            "created_at": d.created_at.isoformat(),
        }
        for d in rows
    ]


@router.post("/api/v1/evaluation/datasets", status_code=status.HTTP_201_CREATED)
def create_eval_dataset(
    body: DatasetCreateRequest,
    user: User = Depends(require_permission("evaluation:run")),
    db: Session = Depends(get_db),
):
    recs = [r.model_dump() for r in body.records]
    ds = EvaluationDataset(
        id=uid("evalds"),
        name=body.name.strip(),
        version=body.version.strip(),
        modality=body.modality,
        split=body.split,
        provenance=body.provenance.strip(),
        license_info=body.license_info.strip(),
        sample_count=len(recs),
        records_json=json.dumps(recs, ensure_ascii=False),
        dataset_hash=compute_dataset_hash(recs),
        created_by=user.id,
    )
    db.add(ds)
    db.commit()
    return {
        "id": ds.id,
        "name": ds.name,
        "version": ds.version,
        "split": ds.split,
        "sample_count": ds.sample_count,
        "dataset_hash": ds.dataset_hash,
    }


@router.post("/api/v1/evaluation/run")
def run_model_evaluation(
    body: EvaluationRunRequest,
    user: User = Depends(require_permission("evaluation:run")),
    db: Session = Depends(get_db),
):
    ds = db.get(EvaluationDataset, body.dataset_id)
    if not ds:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation dataset not found")
    preds = [p.model_dump() for p in body.predictions] if body.predictions else None
    try:
        return evaluate_predictions(db, ds, body.model_name, body.model_version, predictions=preds, created_by=user.id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))


@router.get("/api/v1/evaluation/runs")
def list_eval_runs(
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    rows = db.query(EvaluationRun).order_by(desc(EvaluationRun.created_at)).limit(50).all()
    return [
        {
            "id": r.id,
            "dataset_id": r.dataset_id,
            "dataset_name": r.dataset_name,
            "model_name": r.model_name,
            "model_version": r.model_version,
            "sample_count": r.sample_count,
            "metrics": json.loads(r.metrics_json or "{}"),
            "confusion_matrix": json.loads(r.confusion_matrix_json or "{}"),
            "error_analysis": json.loads(r.error_analysis_json or "{}"),
            "limitation": r.limitation,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/api/v1/evaluate")
@router.post("/api/evaluate")
def run_fixture_evaluation(
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    report = {
        "evaluation_type": "synthetic_fixture_integrity_and_coverage",
        "scenario_count": db.query(SimulationScenario).count(),
        "account_count": db.query(Account).count(),
        "post_count": db.query(SocialPost).count(),
        "model_metrics": {
            "accuracy": None,
            "precision": None,
            "recall": None,
            "f1": None,
            "roc_auc": None,
            "pr_auc": None,
            "reason": "No pretrained manipulation model is configured; no inference predictions exist.",
        },
        "real_world_accuracy_claim": False,
        "limitations": [
            "Synthetic ground truth is not representative of real-world media.",
            "No model predictions are produced while model adapters are unavailable.",
            "Fixture coverage is not classifier performance.",
        ],
    }
    run = EvaluationRun(
        id=uid("eval"),
        dataset_name="SimuSocial deterministic fixtures",
        model_name="unconfigured",
        model_version="none",
        sample_count=report["post_count"],
        metrics_json=json.dumps(report),
        limitation="Synthetic fixture coverage only; no model accuracy claim.",
        created_by=user.id,
    )
    db.add(run)
    db.commit()
    report["evaluation_run_id"] = run.id
    return report
