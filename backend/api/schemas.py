"""Schémas Pydantic partagés (ex-main)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from core.identity import DEFAULT_USER_ID

class ChatRequest(BaseModel):
    # Joints + contenu doc : 8k était trop bas (HTTP 422 sur extrait_tableur.md)
    message: str = Field(..., max_length=100_000)

    user_id: str = Field(default=DEFAULT_USER_ID)
    session_id: str = Field(default="default", max_length=128)
    voice: bool = Field(default=False, description="Synthétiser la réponse (Pocket TTS)")
    project_id: str | None = Field(
        default=None,
        description="Scope projet pour une nouvelle session (sinon hors projet)",
    )

class TTSRequest(BaseModel):
    text: str = Field(..., max_length=8000)
    voice: str | None = Field(default=None, max_length=64)

class SessionCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    title: str | None = None
    project_id: str | None = None

class SessionUpdate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    title: str | None = None
    project_id: str | None = None
    clear_project: bool = False

class SessionStripArtifact(BaseModel):
    lang: str = "text"
    body: str
    user_id: str = Field(default=DEFAULT_USER_ID)
    clear_mail_draft: bool = False

class SessionPatchArtifact(BaseModel):
    lang: str = "text"
    old_body: str
    new_body: str
    user_id: str = Field(default=DEFAULT_USER_ID)

class FactCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    content: str = Field(..., max_length=8000)
    tags: list[str] = Field(default_factory=list)
    source: str = Field(default="user", description="user|doc|web|mcp|capteur|inference")
    confiance: float = Field(default=1.0, ge=0.0, le=1.0)
    valid_from: datetime | None = None
    valid_until: datetime | None = None

class FactUpdate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    content: str
    tags: list[str] | None = None
    valid_until: datetime | None = None
    confiance: float | None = Field(default=None, ge=0.0, le=1.0)

class SubsetCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    child: str
    parent: str

class InstanceCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    element: str
    set_name: str
    media_uri: str | None = None

class SetOpCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    result: str
    op: str
    left: str
    right: str

class DeclCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    name: str
    domain: str
    codomain: str

class PairCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    rel_name: str
    left_el: str
    right_el: str

class ToolToggle(BaseModel):
    enabled: bool

class AuthLoginBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    password: str

class AuthPasswordBody(BaseModel):
    old_password: str
    new_password: str

class FileWriteBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    path: str
    content: str
    append: bool = False

class FileReadBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    path: str
    max_chars: int = 0

class FileListBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    path: str | None = None
    max_entries: int = 400
    max_depth: int = 6

class LlmModeBody(BaseModel):
    mode: str  # chat | code
    warm: bool = False

class CodeChatBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    session_id: str = Field(default="default")
    message: str
    path: str | None = None
    file_content: str | None = None
    selection: str | None = None

class MailSendBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    to: str | None = None
    subject: str | None = None
    body: str | None = None
    panel: str | None = None  # texte brut du panneau brouillon

class MailThreadAction(BaseModel):
    user_id: str = DEFAULT_USER_ID
    days: int = 2

class CodeurSuiviCloseBody(BaseModel):
    reason: str = Field(
        default="done",
        description="done = répondu / traité ; no_reply = on ne répond pas",
    )

class MailTriageGuessBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    guess: str  # promo | utile | incertain

class ProjectBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    name: str
    kind: str = "code"  # pro | code
    description: str | None = None
    root_path: str | None = None
    stack: str = "fullstack"
    targets: list[str] | None = None
    test_cmd: str | None = None
    lint_cmd: str | None = None
    ignore_globs: list[str] | None = None
    remote_provider: str | None = None
    remote_url: str | None = None
    default_branch: str = "main"
    activate: bool = False

class CodeApplyBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    path: str | None = None
    content: str | None = None
    message: str = ""

class ToolRequestCreate(BaseModel):
    user_id: str = DEFAULT_USER_ID
    intent: str
    why: str = ""
    name_hint: str | None = None
    priority: int = 5
    source: str = "manual"
    args_schema: dict | None = None

class ToolRequestDecide(BaseModel):
    user_id: str = DEFAULT_USER_ID
    accept: bool

class ToolRequestFulfill(BaseModel):
    user_id: str = DEFAULT_USER_ID
    tool_name: str
    conditions: list[str] | None = None

class ToolExploreBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    max_propose: int = 6
    dry_run: bool = False
    queries: list[str] | None = None

class GitTokenBody(BaseModel):
    provider: str  # github | gitlab
    token: str

class GitCloneBody(BaseModel):
    provider: str
    clone_url: str
    name: str | None = None
    user_id: str = DEFAULT_USER_ID
    default_branch: str = "main"
    activate: bool = True

class GitPRBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    branch: str
    title: str
    body: str = ""
    commit_message: str = "chore: patch SINDIA"
    push: bool = True
    open_mr: bool = True

class RunPythonBody(BaseModel):
    code: str = ""
    path: str | None = None
    user_id: str = DEFAULT_USER_ID
    timeout_s: float | None = None

class CadMakeBoxBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    name: str | None = None
    sx: float = 40.0
    sy: float = 25.0
    sz: float = 3.0

class CadMakeBracketBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    name: str | None = None
    width: float = 40.0
    depth: float = 25.0
    height: float = 20.0
    thickness: float = 3.0

class CadAtelierNewBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    name: str | None = None
    kind: str = "box"
    sx: float | None = None
    sy: float | None = None
    sz: float | None = None
    width: float | None = None
    depth: float | None = None
    height: float | None = None
    thickness: float | None = None
    radius: float | None = None
    diameter: float | None = None
    radius1: float | None = None
    radius2: float | None = None
    radius_major: float | None = None
    radius_minor: float | None = None

class CadAtelierOpBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    part_id: str | None = None
    mesh_id: str | None = None
    op: str
    face: str = "top"
    distance: float | None = None
    height: float | None = None
    radius: float | None = None
    length: float | None = None
    diameter: float | None = None
    depth: float | None = None
    inset: float | None = None
    sx: float | None = None
    sy: float | None = None
    sz: float | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None
    cbore_diameter: float | None = None
    cbore_depth: float | None = None
    entities: list[dict] | None = None
    tool: str | None = None

class CadAtelierSetOpsBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    part_id: str
    ops: list[dict] | None = None
    keep: int | None = None

class CadAtelierExportBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    part_id: str | None = None
    mesh_id: str | None = None

class CadAtelierUndoBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    part_id: str | None = None
    mesh_id: str | None = None

class CadAtelierConsigneBody(BaseModel):
    """Consigne FR libre → LLM parseur CAD → exécution atelier (pas de fast_path)."""

    message: str = Field(..., max_length=4000)
    user_id: str = DEFAULT_USER_ID
    part_id: str | None = None
    face: str | None = None
    name: str | None = None

class McpServerCreate(BaseModel):
    name: str
    commande: list[str] = Field(default_factory=list)
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    env: dict[str, str] = Field(default_factory=dict)
    timeout: float | None = None

class MemoryIngestRequest(BaseModel):
    text: str = Field(..., max_length=200_000)
    source: str = Field(default="doc", max_length=128)
    user_id: str = Field(default=DEFAULT_USER_ID)
    title: str | None = Field(default=None, max_length=512)
    tags: list[str] | None = None
    max_faits: int = Field(default=200, ge=1, le=500)

class ExplorationStartRequest(BaseModel):
    targets: list[str] | None = None
    sujets: list[str] | None = None
    interval_s: int | None = None

class ExplorationSujetsRequest(BaseModel):
    sujets: list[str] = Field(default_factory=list)

class ExplorationLinksRequest(BaseModel):
    urls: list[str] = Field(default_factory=list)
    start: bool = True

class FactResolve(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    fact_id: str

class ConsolidationStart(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    interval_s: int | None = Field(default=None, ge=30)

class MemoryPurgeBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    dry_run: bool = Field(default=True)

class SymbolRename(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    ancien: str
    nouveau: str

class PerceptionJobCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    capteur: str = "machine"
    intervalle_s: int = Field(default=300, ge=10)
    seuils: dict[str, float] = Field(default_factory=dict)
    active: bool = True

class PerceptionJobBaseRun(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)

class PerceptionBootstrap(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    intervalle_s: int = Field(default=120, ge=30)
    include_meteo: bool | None = None

class VisionCommitBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    obs_id: str | None = None

class VisionTrackBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    track_id: str
    label: str | None = None
    box: list[float] | None = None
    score: float | None = None
    objet_id: str | None = None
    gone: bool = False

class CausalRuleCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    metrique: str
    seuil: float
    action_kind: str  # evenement | tool | predire
    op: str = ">"
    declencheur: str = "anomalie"
    periodes: int = Field(default=1, ge=1)
    evenement: str | None = None
    tool_name: str | None = None
    args_json: dict = Field(default_factory=dict)
    prediction: str | None = None
    delai_s: int = Field(default=0, ge=0)
    verification: dict = Field(default_factory=dict)
    anti_spam_s: int = Field(default=300, ge=0)
    active: bool = True

class ActionDecision(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    approuve: bool = False

class ToolApproval(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    tool_name: str
    approuve: bool = True

class WorldSimulateBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    text: str | None = Field(default=None, max_length=4000)
    hypothesis: dict | None = None
    horizon_s: int | None = Field(default=None, ge=0)

class WorldSimulateDigitalBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    overrides: dict[str, float] | None = None
    text: str | None = Field(default=None, max_length=4000)
    horizon_s: int | None = Field(default=None, ge=0)
    run_causal: bool = True

class WorldOpBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    kind: str = Field(default="set", max_length=64)
    slot_id: str = Field(..., max_length=128)
    value: float | None = None
    delta: float | None = None
    reason: str = Field(default="", max_length=500)

class WorldPlanBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    goal: str
    document_id: str | None = None
    filename: str | None = None

class CandidateDecision(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)

class CausalManualSeed(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)


# --- Ajouts post-git (phys / portfolio / workflows) ---------------------------

class PhysResetBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    scene: str = "chute"


class PhysStepBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    n: int = Field(default=1, ge=1, le=600)
    dt: float | None = Field(default=None, gt=0, le=0.5)
    symbolize: bool = False


class PhysSimulateBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    n: int = Field(default=60, ge=1, le=600)
    dt: float | None = Field(default=None, gt=0, le=0.5)
    scene: str | None = None
    from_saved: bool = True


class PhysPhoneSampleBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    samples: list[dict] = Field(default_factory=list)
    symbolize: bool = False
    obs_id: str | None = None


class PhysPredictBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    n: int = Field(default=60, ge=1, le=600)
    dt: float | None = None


class PortfolioMatchBody(BaseModel):
    skills: list[str] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)
    limit: int = Field(default=5, ge=1, le=10)


class WorkflowRegisterBody(BaseModel):
    name: str
    steps: list[dict] = Field(default_factory=list)
    description: str = ""
    source: str = "manual"
    workflow_id: str | None = None
    user_id: str = Field(default=DEFAULT_USER_ID)


class WorkflowExploreBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    query: str = ""
    limit: int = 8
    persist: bool = False


class WorkflowRunBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    dry_run: bool = False
    stop_on_error: bool = True
    context: dict | None = None
