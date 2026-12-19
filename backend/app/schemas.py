import math
import uuid
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

Visibility = Literal["private", "unlisted", "public"]
ProjectFormat = Literal["movie", "tv_series"]
ProjectCategory = Literal["fiction", "documentary"]
MemberRole = Literal["editor", "contributor", "viewer"]


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=10000)
    logline: str = Field(default="", max_length=500)
    genre: str = Field(default="", max_length=80)
    format: ProjectFormat = "movie"
    category: ProjectCategory = "fiction"
    visibility: Visibility = "private"

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        return value.strip()


class ProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)
    logline: str | None = Field(default=None, max_length=500)
    genre: str | None = Field(default=None, max_length=80)
    format: ProjectFormat | None = None
    category: ProjectCategory | None = None
    visibility: Visibility | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    description: str
    logline: str
    genre: str
    format: ProjectFormat
    category: ProjectCategory
    visibility: str
    current_phase: str
    owner_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    member_count: int = 0


class MemberRead(BaseModel):
    id: uuid.UUID
    display_name: str | None = None
    email: str | None = None
    invited_email: str | None = None
    user_id: uuid.UUID | None = None
    role: str
    status: str
    created_at: datetime


class ProjectDetail(ProjectRead):
    members: list[MemberRead]


class InvitationCreate(BaseModel):
    email: EmailStr
    role: MemberRole = "contributor"

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return str(value).strip().lower()


class ContributionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=30000)

    @field_validator("title", "body")
    @classmethod
    def trim_text(cls, value: str) -> str:
        return value.strip()


class ContributionRevisionCreate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=30000)

    @field_validator("title", "body")
    @classmethod
    def trim_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class ContributionRevisionRead(BaseModel):
    id: uuid.UUID
    revision_number: int
    title: str
    body: str
    author_user_id: uuid.UUID
    author_display_name: str
    created_at: datetime


class ContributionRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    author_user_id: uuid.UUID
    author_display_name: str
    title: str
    status: str
    current_revision_number: int
    current_revision_id: uuid.UUID
    current_body: str
    created_at: datetime
    updated_at: datetime


class ContributionDetail(ContributionRead):
    revisions: list[ContributionRevisionRead]


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    revision_id: uuid.UUID | None = None
    parent_comment_id: uuid.UUID | None = None

    @field_validator("body")
    @classmethod
    def trim_body(cls, value: str) -> str:
        return value.strip()


class CommentRead(BaseModel):
    id: uuid.UUID
    contribution_id: uuid.UUID
    revision_id: uuid.UUID | None
    parent_comment_id: uuid.UUID | None
    author_user_id: uuid.UUID
    author_display_name: str
    body: str
    created_at: datetime


class SuggestionCreate(BaseModel):
    target_revision_id: uuid.UUID
    title: str = Field(min_length=1, max_length=160)
    rationale: str = Field(default="", max_length=10000)
    proposed_text: str = Field(min_length=1, max_length=30000)

    @field_validator("title", "rationale", "proposed_text")
    @classmethod
    def trim_fields(cls, value: str) -> str:
        return value.strip()


class SuggestionDecisionCreate(BaseModel):
    status: Literal["accepted", "rejected", "deferred"]
    note: str = Field(default="", max_length=5000)

    @field_validator("note")
    @classmethod
    def trim_note(cls, value: str) -> str:
        return value.strip()


class SuggestionDecisionRead(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    actor_display_name: str
    previous_status: str | None
    new_status: str
    note: str
    created_at: datetime


class SuggestionRead(BaseModel):
    id: uuid.UUID
    contribution_id: uuid.UUID
    target_revision_id: uuid.UUID
    author_user_id: uuid.UUID
    author_display_name: str
    title: str
    rationale: str
    proposed_text: str
    status: str
    created_at: datetime
    updated_at: datetime
    decisions: list[SuggestionDecisionRead] = Field(default_factory=list)



class NarrativeDraftSourceSelection(BaseModel):
    revision_id: uuid.UUID
    accepted_suggestion_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class NarrativeDraftCompile(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    sources: list[NarrativeDraftSourceSelection] = Field(min_length=1, max_length=30)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class NarrativeDraftVersionCreate(BaseModel):
    base_version_id: uuid.UUID
    title: str | None = Field(default=None, min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=100000)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        return value.strip()


class NarrativeDraftSourceRead(BaseModel):
    id: uuid.UUID
    source_order: int
    source_kind: str
    contribution_id: uuid.UUID
    contribution_revision_id: uuid.UUID
    suggestion_id: uuid.UUID | None
    source_title: str
    source_text_snapshot: str


class NarrativeDraftVersionRead(BaseModel):
    id: uuid.UUID
    version_number: int
    title: str
    content: str
    status: str
    origin: str
    provider_name: str | None
    model_name: str | None
    prompt_version: str | None
    author_user_id: uuid.UUID
    author_display_name: str
    parent_version_id: uuid.UUID | None
    created_at: datetime
    sources: list[NarrativeDraftSourceRead] = Field(default_factory=list)


class NarrativeDraftDetail(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    current_version_number: int
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    versions: list[NarrativeDraftVersionRead] = Field(default_factory=list)



ApprovalMode = Literal["owner_only", "majority"]
ApprovalChoice = Literal["approve", "reject"]
ApprovalOutcome = Literal["approved", "rejected"]


class ApprovalRuleUpdate(BaseModel):
    mode: ApprovalMode


class ApprovalRuleRead(BaseModel):
    mode: ApprovalMode
    configured: bool
    updated_by_user_id: uuid.UUID | None = None
    updated_at: datetime | None = None


class ApprovalVoteCreate(BaseModel):
    choice: ApprovalChoice
    note: str = Field(default="", max_length=3000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str) -> str:
        return value.strip()


class ApprovalVoteRead(BaseModel):
    id: uuid.UUID
    version_id: uuid.UUID
    voter_user_id: uuid.UUID
    voter_display_name: str
    choice: ApprovalChoice
    note: str
    created_at: datetime
    is_latest: bool
    counts_toward_result: bool


class ApprovalDecisionRead(BaseModel):
    id: uuid.UUID
    version_id: uuid.UUID
    actor_user_id: uuid.UUID
    actor_display_name: str
    outcome: ApprovalOutcome
    rule_mode: ApprovalMode
    eligible_voter_count: int
    approve_count: int
    reject_count: int
    required_votes: int
    note: str
    created_at: datetime


class ApprovalVersionStatusRead(BaseModel):
    version_id: uuid.UUID
    version_number: int
    is_current_version: bool
    rule_mode: ApprovalMode
    ballot_opened_at: datetime | None = None
    eligible_voter_count: int
    required_votes: int
    approve_count: int
    reject_count: int
    current_user_vote: ApprovalChoice | None = None
    can_vote: bool
    can_finalize: bool
    decision_outcome: ApprovalOutcome | None = None
    votes: list[ApprovalVoteRead] = Field(default_factory=list)
    decision: ApprovalDecisionRead | None = None


class PhaseTransitionRead(BaseModel):
    id: uuid.UUID
    from_phase: str
    to_phase: str
    actor_user_id: uuid.UUID
    actor_display_name: str
    narrative_version_id: uuid.UUID | None
    reason: str
    created_at: datetime


class ApprovalOverview(BaseModel):
    project_id: uuid.UUID
    current_phase: str
    rule: ApprovalRuleRead
    versions: list[ApprovalVersionStatusRead] = Field(default_factory=list)
    phase_history: list[PhaseTransitionRead] = Field(default_factory=list)


class ApprovalDecisionCreate(BaseModel):
    note: str = Field(default="", max_length=3000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str) -> str:
        return value.strip()


# M1.1 storyboard and creative asset contracts
class CharacterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=10000)
    visual_description: str = Field(default="", max_length=10000)
    personality_notes: str = Field(default="", max_length=10000)
    controller_type: Literal["user", "ai_agent", "script_engine", "system"] = "ai_agent"
    controller_user_id: uuid.UUID | None = None
    control_mode: Literal["direct", "command", "assisted", "autonomous", "scripted"] = "autonomous"
    control_settings: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name", "description", "visual_description", "personality_notes")
    @classmethod
    def clean_character_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("name")
    @classmethod
    def require_character_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Character name cannot be blank.")
        return value.strip()


class CharacterUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)
    visual_description: str | None = Field(default=None, max_length=10000)
    personality_notes: str | None = Field(default=None, max_length=10000)
    status: Literal["active", "archived"] | None = None
    controller_type: Literal["user", "ai_agent", "script_engine", "system"] | None = None
    controller_user_id: uuid.UUID | None = None
    control_mode: Literal["direct", "command", "assisted", "autonomous", "scripted"] | None = None
    control_settings: dict[str, Any] | None = None

    @field_validator("name", "description", "visual_description", "personality_notes")
    @classmethod
    def clean_character_fields(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("name")
    @classmethod
    def require_character_name_when_set(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Character name cannot be blank.")
        return value.strip() if value is not None else None


class CharacterRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str
    visual_description: str
    personality_notes: str
    controller_type: Literal["user", "ai_agent", "script_engine", "system"]
    controller_user_id: uuid.UUID | None = None
    control_mode: Literal["direct", "command", "assisted", "autonomous", "scripted"]
    control_settings: dict[str, Any] = Field(default_factory=dict)
    source_project_id: uuid.UUID | None = None
    source_character_id: uuid.UUID | None = None
    status: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class CharacterImportCreate(BaseModel):
    source_project_id: uuid.UUID
    source_character_id: uuid.UUID


class LocationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=10000)
    environment_type: str = Field(default="unspecified", max_length=40)
    time_period: str = Field(default="", max_length=120)
    visual_notes: str = Field(default="", max_length=10000)
    background_activity_profiles: list[dict[str, Any]] = Field(default_factory=list, max_length=30)
    condition_presets: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    environment_elements: list[dict[str, Any]] = Field(default_factory=list, max_length=300)
    layout_map: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name", "description", "environment_type", "time_period", "visual_notes")
    @classmethod
    def clean_location_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("name")
    @classmethod
    def require_location_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Location name cannot be blank.")
        return value.strip()


class LocationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)
    environment_type: str | None = Field(default=None, max_length=40)
    time_period: str | None = Field(default=None, max_length=120)
    visual_notes: str | None = Field(default=None, max_length=10000)
    background_activity_profiles: list[dict[str, Any]] | None = Field(default=None, max_length=30)
    condition_presets: list[dict[str, Any]] | None = Field(default=None, max_length=50)
    environment_elements: list[dict[str, Any]] | None = Field(default=None, max_length=300)
    layout_map: dict[str, Any] | None = None
    status: Literal["active", "archived"] | None = None

    @field_validator("name", "description", "environment_type", "time_period", "visual_notes")
    @classmethod
    def clean_location_fields(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("name")
    @classmethod
    def require_location_name_when_set(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Location name cannot be blank.")
        return value.strip() if value is not None else None


class LocationRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str
    environment_type: str
    time_period: str
    visual_notes: str
    background_activity_profiles: list[dict[str, Any]] = Field(default_factory=list)
    condition_presets: list[dict[str, Any]] = Field(default_factory=list)
    environment_elements: list[dict[str, Any]] = Field(default_factory=list)
    layout_map: dict[str, Any] = Field(default_factory=dict)
    status: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class StoryboardSceneCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(default="", max_length=10000)
    requirements: str = Field(default="", max_length=10000)
    estimated_duration_seconds: int | None = Field(default=None, gt=0, le=86400)
    location_id: uuid.UUID | None = None
    environment_conditions: dict[str, Any] = Field(default_factory=dict)
    episode_id: uuid.UUID | None = None
    character_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)

    @field_validator("title", "summary", "requirements")
    @classmethod
    def clean_scene_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("title")
    @classmethod
    def require_scene_title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Scene title cannot be blank.")
        return value.strip()


class StoryboardSceneUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    summary: str | None = Field(default=None, max_length=10000)
    requirements: str | None = Field(default=None, max_length=10000)
    estimated_duration_seconds: int | None = Field(default=None, gt=0, le=86400)
    location_id: uuid.UUID | None = None
    environment_conditions: dict[str, Any] | None = None
    episode_id: uuid.UUID | None = None
    character_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)

    @field_validator("title", "summary", "requirements")
    @classmethod
    def clean_scene_fields(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("title")
    @classmethod
    def require_scene_title_when_set(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Scene title cannot be blank.")
        return value.strip() if value is not None else None


class SceneReorder(BaseModel):
    episode_id: uuid.UUID | None = None
    scene_ids: list[uuid.UUID] = Field(max_length=200)


class ScenePassageCreate(BaseModel):
    passage_text: str = Field(min_length=1, max_length=10000)
    occurrence: int = Field(default=1, ge=1, le=100)

    @field_validator("passage_text")
    @classmethod
    def validate_passage_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Passage text cannot be blank.")
        # Preserve all whitespace: the route searches for an exact source excerpt.
        return value


class ScenePassageRead(BaseModel):
    id: uuid.UUID
    reference_order: int
    start_offset: int
    end_offset: int
    passage_snapshot: str
    created_by_user_id: uuid.UUID
    created_at: datetime


ScriptElementType = Literal["action", "dialogue", "parenthetical", "transition", "production_note"]


class SceneScriptElementCreate(BaseModel):
    element_type: ScriptElementType
    content: str = Field(min_length=1, max_length=50000)
    character_id: uuid.UUID | None = None

    @field_validator("content")
    @classmethod
    def clean_element_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Script element content cannot be blank.")
        return value.strip()

    @model_validator(mode="after")
    def validate_character_assignment(self):
        if self.element_type == "dialogue" and self.character_id is None:
            raise ValueError("Dialogue elements must identify the speaking character.")
        if self.element_type in ("action", "transition", "production_note") and self.character_id is not None:
            raise ValueError("Only dialogue and parenthetical elements may reference a character.")
        return self


class SceneScriptElementRead(BaseModel):
    id: uuid.UUID
    element_order: int
    element_type: ScriptElementType
    content: str
    character_id: uuid.UUID | None
    character_name: str | None
    created_at: datetime


class SceneScriptVersionCreate(BaseModel):
    base_version_id: uuid.UUID | None = None
    content: str | None = Field(default=None, min_length=1, max_length=50000)
    elements: list[SceneScriptElementCreate] | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("content")
    @classmethod
    def clean_script_content(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Script content cannot be blank.")
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def require_one_script_representation(self):
        has_text = self.content is not None
        has_elements = bool(self.elements)
        if has_text == has_elements:
            raise ValueError("Provide either plain-text content or a non-empty list of structured elements.")
        if self.elements and sum(len(item.content) for item in self.elements) > 50000:
            raise ValueError("Combined screenplay element text cannot exceed 50,000 characters.")
        return self


class SceneScriptVersionRead(BaseModel):
    id: uuid.UUID
    revision_number: int
    content: str
    parent_version_id: uuid.UUID | None
    author_user_id: uuid.UUID
    author_display_name: str
    created_at: datetime
    elements: list[SceneScriptElementRead] = Field(default_factory=list)


class SceneCharacterRead(BaseModel):
    id: uuid.UUID
    name: str
    role_label: str
    notes: str


class StoryboardEpisodeCreate(BaseModel):
    episode_number: int = Field(ge=1, le=1000)
    title: str = Field(min_length=1, max_length=160)
    logline: str = Field(default="", max_length=500)
    synopsis: str = Field(default="", max_length=10000)
    estimated_duration_seconds: int | None = Field(default=None, gt=0, le=86400)

    @field_validator("title", "logline", "synopsis")
    @classmethod
    def clean_episode_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("title")
    @classmethod
    def require_episode_title(cls, value: str) -> str:
        if not value:
            raise ValueError("Episode title cannot be blank.")
        return value


class StoryboardEpisodeUpdate(BaseModel):
    episode_number: int | None = Field(default=None, ge=1, le=1000)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    logline: str | None = Field(default=None, max_length=500)
    synopsis: str | None = Field(default=None, max_length=10000)
    estimated_duration_seconds: int | None = Field(default=None, gt=0, le=86400)
    status: Literal["active", "archived"] | None = None

    @field_validator("title", "logline", "synopsis")
    @classmethod
    def clean_episode_update_fields(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("title")
    @classmethod
    def require_episode_title_when_set(cls, value: str | None) -> str | None:
        if value is not None and not value:
            raise ValueError("Episode title cannot be blank.")
        return value


class StoryboardEpisodeRead(BaseModel):
    id: uuid.UUID
    season_id: uuid.UUID
    episode_number: int
    title: str
    logline: str
    synopsis: str
    estimated_duration_seconds: int | None
    status: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class StoryboardSeasonCreate(BaseModel):
    season_number: int = Field(ge=1, le=100)
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=10000)
    story_arc: str = Field(default="", max_length=10000)

    @field_validator("title", "description", "story_arc")
    @classmethod
    def clean_season_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("title")
    @classmethod
    def require_season_title(cls, value: str) -> str:
        if not value:
            raise ValueError("Season title cannot be blank.")
        return value


class StoryboardSeasonUpdate(BaseModel):
    season_number: int | None = Field(default=None, ge=1, le=100)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)
    story_arc: str | None = Field(default=None, max_length=10000)
    status: Literal["active", "archived"] | None = None

    @field_validator("title", "description", "story_arc")
    @classmethod
    def clean_season_update_fields(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("title")
    @classmethod
    def require_season_title_when_set(cls, value: str | None) -> str | None:
        if value is not None and not value:
            raise ValueError("Season title cannot be blank.")
        return value


class StoryboardSeasonRead(BaseModel):
    id: uuid.UUID
    storyboard_id: uuid.UUID
    season_number: int
    title: str
    description: str
    story_arc: str
    status: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    episodes: list[StoryboardEpisodeRead] = Field(default_factory=list)


class StoryboardSceneRead(BaseModel):
    id: uuid.UUID
    scene_order: int
    title: str
    summary: str
    requirements: str
    estimated_duration_seconds: int | None
    location_id: uuid.UUID | None
    environment_conditions: dict[str, Any] = Field(default_factory=dict)
    location_name: str | None
    episode_id: uuid.UUID | None
    episode_title: str | None
    season_number: int | None
    episode_number: int | None
    characters: list[SceneCharacterRead] = Field(default_factory=list)
    passages: list[ScenePassageRead] = Field(default_factory=list)
    script_versions: list[SceneScriptVersionRead] = Field(default_factory=list)
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class StoryboardDetail(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    narrative_version_id: uuid.UUID
    narrative_version_number: int
    narrative_title: str
    narrative_content: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    scenes: list[StoryboardSceneRead] = Field(default_factory=list)
    seasons: list[StoryboardSeasonRead] = Field(default_factory=list)
    characters: list[CharacterRead] = Field(default_factory=list)
    locations: list[LocationRead] = Field(default_factory=list)


DocumentarySourceType = Literal[
    "article", "book", "academic_paper", "official_record",
    "government_data", "interview", "archival_record", "website", "other",
]
DocumentaryEvidenceRelation = Literal["supports", "challenges", "context"]
DocumentaryReviewResult = Literal["supported", "contested", "not_supported", "insufficient_evidence"]


class DocumentarySourceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    source_type: DocumentarySourceType = "article"
    creator: str = Field(default="", max_length=500)
    publisher: str = Field(default="", max_length=240)
    publication_date: str = Field(default="", max_length=80)
    url: str | None = Field(default=None, max_length=2048)
    accessed_at: datetime | None = None
    citation_text: str = Field(default="", max_length=10000)
    research_notes: str = Field(default="", max_length=10000)

    @field_validator("title", "creator", "publisher", "publication_date", "citation_text", "research_notes")
    @classmethod
    def clean_source_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("title")
    @classmethod
    def require_source_title(cls, value: str) -> str:
        if not value:
            raise ValueError("Source title cannot be blank.")
        return value

    @field_validator("url")
    @classmethod
    def validate_source_url(cls, value: str | None) -> str | None:
        cleaned = value.strip() if value else None
        if cleaned and not cleaned.startswith(("https://", "http://")):
            raise ValueError("Source URLs must begin with http:// or https://.")
        return cleaned


class DocumentarySourceUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    source_type: DocumentarySourceType | None = None
    creator: str | None = Field(default=None, max_length=500)
    publisher: str | None = Field(default=None, max_length=240)
    publication_date: str | None = Field(default=None, max_length=80)
    url: str | None = Field(default=None, max_length=2048)
    citation_text: str | None = Field(default=None, max_length=10000)
    research_notes: str | None = Field(default=None, max_length=10000)
    status: Literal["active", "archived"] | None = None

    @field_validator("title", "creator", "publisher", "publication_date", "citation_text", "research_notes")
    @classmethod
    def clean_source_update_fields(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("title")
    @classmethod
    def require_source_title_when_set(cls, value: str | None) -> str | None:
        if value is not None and not value:
            raise ValueError("Source title cannot be blank.")
        return value

    @field_validator("url")
    @classmethod
    def validate_source_update_url(cls, value: str | None) -> str | None:
        cleaned = value.strip() if value else None
        if cleaned and not cleaned.startswith(("https://", "http://")):
            raise ValueError("Source URLs must begin with http:// or https://.")
        return cleaned


class DocumentarySourceRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    source_type: DocumentarySourceType
    creator: str
    publisher: str
    publication_date: str
    url: str | None
    citation_text: str
    research_notes: str
    status: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    accessed_at: datetime


class DocumentaryClaimCreate(BaseModel):
    statement: str = Field(min_length=1, max_length=5000)
    context: str = Field(default="", max_length=10000)
    origin: Literal["human", "ai_assisted"] = "human"

    @field_validator("statement", "context")
    @classmethod
    def clean_claim_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("statement")
    @classmethod
    def require_claim_statement(cls, value: str) -> str:
        if not value:
            raise ValueError("Claim statement cannot be blank.")
        return value


class DocumentaryClaimUpdate(BaseModel):
    status: Literal["active", "archived"]


class DocumentaryClaimEvidenceCreate(BaseModel):
    source_id: uuid.UUID
    evidence_relation: DocumentaryEvidenceRelation
    excerpt: str = Field(default="", max_length=12000)
    locator: str = Field(default="", max_length=240)
    notes: str = Field(default="", max_length=5000)

    @field_validator("excerpt", "locator", "notes")
    @classmethod
    def clean_evidence_fields(cls, value: str) -> str:
        return value.strip()


class DocumentaryClaimReviewCreate(BaseModel):
    result: DocumentaryReviewResult
    rationale: str = Field(min_length=1, max_length=10000)

    @field_validator("rationale")
    @classmethod
    def require_review_rationale(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("A review rationale is required.")
        return cleaned


class DocumentaryClaimEvidenceRead(BaseModel):
    id: uuid.UUID
    source_id: uuid.UUID
    source_title: str
    source_type: DocumentarySourceType
    source_url: str | None
    source_status: str
    evidence_relation: DocumentaryEvidenceRelation
    excerpt: str
    locator: str
    notes: str
    created_by_user_id: uuid.UUID
    created_at: datetime


class DocumentaryClaimReviewRead(BaseModel):
    id: uuid.UUID
    previous_status: str
    result: DocumentaryReviewResult
    rationale: str
    reviewed_evidence_snapshot: list[dict]
    reviewer_user_id: uuid.UUID
    reviewer_display_name: str
    created_at: datetime


class DocumentaryClaimRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    statement: str
    context: str
    origin: Literal["human", "ai_assisted"]
    status: str
    current_review_status: str
    created_by_user_id: uuid.UUID
    created_by_display_name: str
    created_at: datetime
    updated_at: datetime
    evidence: list[DocumentaryClaimEvidenceRead] = Field(default_factory=list)
    reviews: list[DocumentaryClaimReviewRead] = Field(default_factory=list)


class DocumentaryResearchOverview(BaseModel):
    project_id: uuid.UUID
    sources: list[DocumentarySourceRead] = Field(default_factory=list)
    claims: list[DocumentaryClaimRead] = Field(default_factory=list)


# M1.6 — documentary interview, consent, media-rights and production-reference contracts.
DocumentaryIdentityMode = Literal["named", "pseudonym", "anonymous"]
DocumentarySessionFormat = Literal["in_person", "remote", "phone", "written", "other"]
DocumentaryConsentUse = Literal[
    "research", "storyboard", "script", "narration", "lower_third",
    "caption", "promotion", "publication", "trailer", "social",
]
DocumentaryReleaseScope = Literal["project", "production", "release"]
DocumentaryReleaseStatus = Literal["draft", "signed", "withdrawn", "expired"]
DocumentaryAssetType = Literal["transcript", "audio", "video", "image", "document", "release_document", "other"]
DocumentaryRightsBasis = Literal["owned", "licensed", "public_domain", "permission", "fair_use", "research_only", "unknown"]
DocumentaryRightsStatus = Literal["active", "needs_review", "withdrawn", "superseded"]
DocumentaryClaimUsageType = Literal["outline", "scene", "script", "narration", "lower_third", "caption"]


class DocumentaryInterviewSubjectCreate(BaseModel):
    name_or_pseudonym: str = Field(min_length=1, max_length=200)
    identity_mode: DocumentaryIdentityMode = "named"
    role_or_relationship: str = Field(default="", max_length=240)
    background_notes: str = Field(default="", max_length=10000)

    @field_validator("name_or_pseudonym", "role_or_relationship", "background_notes")
    @classmethod
    def clean_subject_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("name_or_pseudonym")
    @classmethod
    def require_subject_label(cls, value: str) -> str:
        if not value:
            raise ValueError("A name or pseudonym is required.")
        return value


class DocumentaryInterviewSubjectUpdate(BaseModel):
    name_or_pseudonym: str | None = Field(default=None, min_length=1, max_length=200)
    identity_mode: DocumentaryIdentityMode | None = None
    role_or_relationship: str | None = Field(default=None, max_length=240)
    background_notes: str | None = Field(default=None, max_length=10000)
    status: Literal["active", "archived"] | None = None

    @field_validator("name_or_pseudonym", "role_or_relationship", "background_notes")
    @classmethod
    def clean_subject_update_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("name_or_pseudonym")
    @classmethod
    def require_subject_update_label(cls, value: str | None) -> str | None:
        if value is not None and not value:
            raise ValueError("A name or pseudonym is required.")
        return value


class DocumentaryInterviewSubjectRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name_or_pseudonym: str
    identity_mode: DocumentaryIdentityMode
    role_or_relationship: str
    background_notes: str
    status: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class DocumentaryInterviewSessionCreate(BaseModel):
    subject_id: uuid.UUID
    session_date: datetime
    interviewer_name: str = Field(default="", max_length=200)
    session_format: DocumentarySessionFormat = "in_person"
    location_or_platform: str = Field(default="", max_length=240)
    transcript_notes: str = Field(default="", max_length=20000)

    @field_validator("interviewer_name", "location_or_platform", "transcript_notes")
    @classmethod
    def clean_session_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("session_date")
    @classmethod
    def require_timezone_aware_session_date(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Interview session dates must include a timezone.")
        return value


class DocumentaryInterviewSessionUpdate(BaseModel):
    interviewer_name: str | None = Field(default=None, max_length=200)
    session_format: DocumentarySessionFormat | None = None
    location_or_platform: str | None = Field(default=None, max_length=240)
    transcript_notes: str | None = Field(default=None, max_length=20000)
    status: Literal["active", "archived"] | None = None

    @field_validator("interviewer_name", "location_or_platform", "transcript_notes")
    @classmethod
    def clean_session_update_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class DocumentaryInterviewSessionRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    subject_id: uuid.UUID
    subject_label: str
    session_date: datetime
    interviewer_name: str
    session_format: DocumentarySessionFormat
    location_or_platform: str
    transcript_notes: str
    status: str
    media_asset_ids: list[uuid.UUID] = Field(default_factory=list)
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class DocumentaryReleaseCreate(BaseModel):
    subject_id: uuid.UUID
    interview_session_id: uuid.UUID | None = None
    scope_type: DocumentaryReleaseScope = "project"
    scope_label: str = Field(default="", max_length=240)
    consent_scope: str = Field(min_length=1, max_length=10000)
    withdrawal_terms: str = Field(default="", max_length=10000)
    permitted_uses: list[DocumentaryConsentUse] = Field(default_factory=list, max_length=10)
    status: Literal["draft", "signed"] = "draft"
    signed_at: datetime | None = None
    expires_at: datetime | None = None
    release_document_asset_id: uuid.UUID | None = None

    @field_validator("scope_label", "consent_scope", "withdrawal_terms")
    @classmethod
    def clean_release_text(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_release_state(self):
        for label, value in (("signed_at", self.signed_at), ("expires_at", self.expires_at)):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"{label} must include a timezone.")
        if not self.consent_scope:
            raise ValueError("Consent scope is required.")
        if self.status == "signed" and self.signed_at is None:
            raise ValueError("A signed release requires the signing date.")
        if self.status == "draft" and self.signed_at is not None:
            raise ValueError("A draft release cannot have a signing date.")
        if self.expires_at is not None and self.signed_at is not None and self.expires_at < self.signed_at:
            raise ValueError("Release expiry cannot precede its signing date.")
        if self.scope_type == "release" and not self.scope_label:
            raise ValueError("A release-scoped consent record needs a scope label.")
        return self


class DocumentaryReleaseEventRead(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    previous_status: str | None
    new_status: str
    reason: str
    created_at: datetime


class DocumentaryReleaseRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    subject_id: uuid.UUID
    subject_label: str
    interview_session_id: uuid.UUID | None
    scope_type: DocumentaryReleaseScope
    scope_label: str
    consent_scope: str
    withdrawal_terms: str
    permitted_uses: list[DocumentaryConsentUse]
    status: DocumentaryReleaseStatus
    signed_at: datetime | None
    expires_at: datetime | None
    release_document_asset_id: uuid.UUID | None
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    events: list[DocumentaryReleaseEventRead] = Field(default_factory=list)


class DocumentaryMediaRightsCreate(BaseModel):
    rights_holder: str = Field(default="", max_length=240)
    rights_basis: DocumentaryRightsBasis = "unknown"
    license_name: str = Field(default="", max_length=240)
    license_url: str = Field(default="", max_length=2048)
    territory: str = Field(default="Worldwide", min_length=1, max_length=240)
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    permitted_uses: list[DocumentaryConsentUse] = Field(default_factory=list, max_length=10)
    attribution_required: bool = False
    attribution_text: str = Field(default="", max_length=5000)
    restrictions: str = Field(default="", max_length=10000)

    @field_validator("rights_holder", "license_name", "territory", "attribution_text", "restrictions")
    @classmethod
    def clean_rights_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("license_url")
    @classmethod
    def validate_license_url(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned and not cleaned.startswith(("https://", "http://")):
            raise ValueError("Licence URLs must begin with http:// or https://.")
        return cleaned

    @model_validator(mode="after")
    def validate_rights_record(self):
        for label, value in (("valid_from", self.valid_from), ("valid_until", self.valid_until)):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"{label} must include a timezone.")
        if not self.territory:
            raise ValueError("A territory or jurisdiction is required.")
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("Rights expiry cannot precede the effective date.")
        if self.rights_basis == "licensed" and not self.license_name:
            raise ValueError("Licensed media must identify the licence.")
        return self


class DocumentaryMediaRightsRead(BaseModel):
    id: uuid.UUID
    media_asset_id: uuid.UUID
    version_number: int
    supersedes_rights_id: uuid.UUID | None
    rights_holder: str
    rights_basis: DocumentaryRightsBasis
    license_name: str
    license_url: str
    territory: str
    valid_from: datetime | None
    valid_until: datetime | None
    permitted_uses: list[DocumentaryConsentUse]
    attribution_required: bool
    attribution_text: str
    restrictions: str
    status: DocumentaryRightsStatus
    created_by_user_id: uuid.UUID
    created_at: datetime


class DocumentaryMediaAssetRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    source_id: uuid.UUID | None
    interview_session_id: uuid.UUID | None
    title: str
    asset_type: DocumentaryAssetType
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    duration_seconds: int | None
    status: str
    download_url: str
    latest_rights: DocumentaryMediaRightsRead | None
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class DocumentaryClaimUsageCreate(BaseModel):
    usage_type: DocumentaryClaimUsageType
    scene_id: uuid.UUID | None = None
    script_version_id: uuid.UUID | None = None
    reference_text: str = Field(default="", max_length=10000)

    @field_validator("reference_text")
    @classmethod
    def clean_usage_reference(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_usage_target(self):
        if self.usage_type in ("scene", "script", "lower_third", "caption") and self.scene_id is None:
            raise ValueError("This usage type must identify a storyboard scene.")
        if self.usage_type == "script" and self.script_version_id is None:
            raise ValueError("A screenplay usage must identify an exact script revision.")
        if self.usage_type != "script" and self.script_version_id is not None:
            raise ValueError("Only a screenplay usage can identify a script revision.")
        return self


class DocumentaryClaimUsageRead(BaseModel):
    id: uuid.UUID
    claim_id: uuid.UUID
    claim_statement: str
    claim_review_status: str
    usage_type: DocumentaryClaimUsageType
    scene_id: uuid.UUID | None
    scene_title: str | None
    script_version_id: uuid.UUID | None
    script_revision_number: int | None
    reference_text: str
    created_by_user_id: uuid.UUID
    created_at: datetime


class DocumentaryProductionOverview(BaseModel):
    project_id: uuid.UUID
    subjects: list[DocumentaryInterviewSubjectRead] = Field(default_factory=list)
    sessions: list[DocumentaryInterviewSessionRead] = Field(default_factory=list)
    releases: list[DocumentaryReleaseRead] = Field(default_factory=list)
    media_assets: list[DocumentaryMediaAssetRead] = Field(default_factory=list)
    claim_usages: list[DocumentaryClaimUsageRead] = Field(default_factory=list)


class DocumentaryReleaseWithdraw(BaseModel):
    reason: str = Field(min_length=1, max_length=10000)

    @field_validator("reason")
    @classmethod
    def clean_withdrawal_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("A withdrawal reason is required.")
        return cleaned


ControllerType = Literal["user", "ai_agent", "script_engine", "system"]
ControlMode = Literal["direct", "command", "assisted", "autonomous", "scripted"]
CastingStatus = Literal["active", "ended", "replaced"]


class ActorCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)
    biography: str = Field(default="", max_length=10000)
    performance_notes: str = Field(default="", max_length=10000)

    @field_validator("display_name", "biography", "performance_notes")
    @classmethod
    def trim_actor_text(cls, value: str) -> str:
        return value.strip()


class ActorUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    biography: str | None = Field(default=None, max_length=10000)
    performance_notes: str | None = Field(default=None, max_length=10000)
    status: Literal["active", "archived"] | None = None

    @field_validator("display_name", "biography", "performance_notes")
    @classmethod
    def trim_actor_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class ActorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    owner_user_id: uuid.UUID
    display_name: str
    biography: str
    performance_notes: str
    status: str
    created_at: datetime
    updated_at: datetime


class PerformanceSettingsUpdate(BaseModel):
    default_controller_type: ControllerType | None = None
    default_control_mode: ControlMode | None = None
    allow_actor_reuse: bool | None = None
    allow_character_recasting: bool | None = None


class PerformanceSettingsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    default_controller_type: ControllerType
    default_control_mode: ControlMode
    allow_actor_reuse: bool
    allow_character_recasting: bool
    updated_by_user_id: uuid.UUID
    updated_at: datetime


class CastingAssignmentCreate(BaseModel):
    actor_id: uuid.UUID
    character_id: uuid.UUID
    role_label: str = Field(default="Cast", min_length=1, max_length=100)
    controller_type: ControllerType | None = None
    controller_user_id: uuid.UUID | None = None
    control_mode: ControlMode | None = None
    control_settings: dict = Field(default_factory=dict)

    @field_validator("role_label")
    @classmethod
    def trim_role_label(cls, value: str) -> str:
        return value.strip()


class CastingAssignmentUpdate(BaseModel):
    role_label: str | None = Field(default=None, min_length=1, max_length=100)
    status: CastingStatus | None = None
    controller_type: ControllerType | None = None
    controller_user_id: uuid.UUID | None = None
    control_mode: ControlMode | None = None
    control_settings: dict | None = None


class CastingAssignmentRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    actor_id: uuid.UUID
    actor_name: str
    character_id: uuid.UUID
    character_name: str
    role_label: str
    status: CastingStatus
    controller_type: ControllerType
    controller_user_id: uuid.UUID | None
    control_mode: ControlMode
    control_settings: dict
    assigned_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class CastMemberInstanceRead(BaseModel):
    id: uuid.UUID
    casting_assignment_id: uuid.UUID | None = None
    actor_id: uuid.UUID | None = None
    character_id: uuid.UUID
    actor_name_snapshot: str
    character_name_snapshot: str
    role_label_snapshot: str
    controller_type: ControllerType
    controller_user_id: uuid.UUID | None
    control_mode: ControlMode
    control_settings: dict
    instance_status: str
    authority_epoch: int = 1


class SceneRunCreate(BaseModel):
    scene_id: uuid.UUID


class ProjectExtraCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=3000)
    visual_description: str = Field(default="", max_length=3000)
    behavior_notes: str = Field(default="", max_length=3000)


class ProjectExtraRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str
    visual_description: str
    behavior_notes: str
    status: str
    created_at: datetime


class ScenePeopleMarkersUpdate(BaseModel):
    people_markers: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


class SceneRunRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    storyboard_id: uuid.UUID
    scene_id: uuid.UUID
    scene_title: str
    location_id: uuid.UUID | None = None
    narrative_version_id: uuid.UUID
    status: str
    authority_epoch: int
    created_by_user_id: uuid.UUID
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    cast_members: list[CastMemberInstanceRead] = Field(default_factory=list)
    uncast_character_ids: list[uuid.UUID] = Field(default_factory=list)
    people_markers: list[dict[str, Any]] = Field(default_factory=list)
    environment_layout_snapshot: dict[str, Any] = Field(default_factory=dict)
    environment_context_snapshot: dict[str, Any] = Field(default_factory=dict)


PerformanceEventType = Literal["transform", "gesture", "expression", "voice_marker", "camera", "cue"]


class PerformanceEventCreate(BaseModel):
    sequence_number: int = Field(ge=0)
    timestamp_ms: int = Field(ge=0)
    event_type: PerformanceEventType
    cast_member_instance_id: uuid.UUID | None = None
    authority_epoch: int | None = Field(default=None, ge=1)
    payload: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_camera_keyframe(self):
        version = self.payload.get("track_version")
        if self.event_type != "camera" and version is not None:
            raise ValueError("Camera track metadata is only valid on camera events.")
        if version is None:
            return self
        if isinstance(version, bool) or version != 1 or self.payload.get("keyframe") is not True:
            raise ValueError("Camera keyframes must use track_version 1 and keyframe=true.")
        for field_name in ("position", "target", "rotation_euler"):
            vector = self.payload.get(field_name)
            if not isinstance(vector, list) or len(vector) != 3 or any(
                isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
                for value in vector
            ):
                raise ValueError(f"Camera keyframe {field_name} must contain three finite coordinates.")
        for field_name in ("fov_degrees", "focus_distance_m", "focal_length_mm"):
            value = self.payload.get(field_name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"Camera keyframe {field_name} must be finite.")
            invalid = (
                value <= 0 if field_name in ("fov_degrees", "focal_length_mm")
                else value < 0
            ) or (field_name == "fov_degrees" and value >= 179)
            if invalid:
                raise ValueError(f"Camera keyframe {field_name} is outside its valid range.")
        return self


class PerformanceCaptureChunkCreate(BaseModel):
    chunk_index: int = Field(ge=0)
    samples: list[dict] = Field(min_length=1, max_length=120)

    @field_validator("samples")
    @classmethod
    def validate_capture_samples(cls, samples: list[dict]) -> list[dict]:
        previous = -1
        for sample in samples:
            timestamp = sample.get("timestamp_ms")
            if not isinstance(timestamp, int) or timestamp < 0 or timestamp < previous:
                raise ValueError("Capture sample timestamps must be non-negative, integer and monotonic.")
            previous = timestamp
            for key in ("head", "left_wrist", "right_wrist"):
                value = sample.get(key)
                if value is not None:
                    if not isinstance(value, dict) or any(
                        not isinstance(value.get(axis), (int, float)) or not math.isfinite(value.get(axis)) for axis in ("x", "y", "z")
                    ):
                        raise ValueError(f"{key} must be a 3D position or null.")
            orientation = sample.get("head_orientation")
            if orientation is not None and (
                not isinstance(orientation, dict) or any(
                    not isinstance(orientation.get(axis), (int, float)) or not math.isfinite(orientation.get(axis)) for axis in ("x", "y", "z", "w")
                )
            ):
                raise ValueError("head_orientation must be a quaternion or null.")
            skeleton = sample.get("skeleton")
            if skeleton is not None:
                if not isinstance(skeleton, dict) or (
                    skeleton.get("format") != "storyforge.humanoid"
                    or skeleton.get("version") != 1
                    or skeleton.get("coordinate_space") != "actor-local-meters"
                ):
                    raise ValueError("skeleton must use storyforge.humanoid v1 in actor-local metres.")
                joints = skeleton.get("joints")
                if not isinstance(joints, dict) or not joints:
                    raise ValueError("skeleton.joints must be a non-empty joint map.")
                for joint_name, joint in joints.items():
                    if not isinstance(joint_name, str) or not isinstance(joint, dict) or any(
                        not isinstance(joint.get(axis), (int, float)) or not math.isfinite(joint.get(axis))
                        for axis in ("x", "y", "z")
                    ):
                        raise ValueError("Every canonical skeleton joint must contain finite x, y and z coordinates.")
                for field_name in ("tracked", "inferred"):
                    labels = skeleton.get(field_name)
                    if not isinstance(labels, list) or any(not isinstance(label, str) for label in labels):
                        raise ValueError(f"skeleton.{field_name} must be a list of joint names.")
        return samples


class PerformanceCaptureChunkRead(BaseModel):
    id: uuid.UUID
    chunk_index: int
    sample_count: int
    start_timestamp_ms: int
    end_timestamp_ms: int
    size_bytes: int
    sha256: str
    created_at: datetime
    download_url: str


class PerformanceCaptureTakeRead(BaseModel):
    id: uuid.UUID
    scene_run_id: uuid.UUID
    cast_member_instance_id: uuid.UUID | None
    take_number: int
    title: str
    status: str
    duration_ms: int | None
    created_at: datetime
    sample_count: int = 0




class CaptureClockAnchor(BaseModel):
    source_timestamp_ms: float = Field(ge=0, allow_inf_nan=False)
    scene_timestamp_ms: float = Field(ge=0, allow_inf_nan=False)


class CaptureClockQuality(BaseModel):
    """Measured quality of the source-to-scene clock synchronization."""

    offset_ms: float | None = Field(default=None, allow_inf_nan=False)
    drift_ppm: float | None = Field(default=None, allow_inf_nan=False)
    jitter_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    uncertainty_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    round_trip_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    rms_residual_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    max_residual_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    sample_count: int | None = Field(default=None, ge=1, le=100000)
    measured_at: datetime | None = None

    @model_validator(mode="after")
    def require_quality_measurement(self):
        if all(getattr(self, name) is None for name in (
            "offset_ms", "drift_ppm", "jitter_ms", "uncertainty_ms",
            "round_trip_ms", "rms_residual_ms", "max_residual_ms", "sample_count",
            "measured_at",
        )):
            raise ValueError("Clock quality must contain at least one measurement.")
        return self


class CaptureChannelEnvelope(BaseModel):
    channel: Literal["body", "face", "voice", "camera"]
    source: str = Field(min_length=1, max_length=120)
    device: dict = Field(default_factory=dict)
    device_capabilities: dict = Field(default_factory=dict)
    clock_id: str = Field(min_length=1, max_length=120)
    anchors: list[CaptureClockAnchor] = Field(min_length=1, max_length=100)
    expected_interval_ms: float = Field(gt=0, le=60000, allow_inf_nan=False)
    calibration_snapshot: dict = Field(default_factory=dict)
    clock_quality: CaptureClockQuality | None = None
    capture_started_at: datetime | None = None
    capture_ended_at: datetime | None = None

    @field_validator("source", "clock_id")
    @classmethod
    def clean_identity(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Capture source and clock identity cannot be blank.")
        return value

    @model_validator(mode="after")
    def validate_clock_anchors(self):
        for previous, current in zip(self.anchors, self.anchors[1:]):
            if current.source_timestamp_ms <= previous.source_timestamp_ms:
                raise ValueError("Clock source anchors must increase strictly.")
            if current.scene_timestamp_ms <= previous.scene_timestamp_ms:
                raise ValueError("Clock scene anchors must increase strictly.")
        if self.capture_started_at and self.capture_ended_at and self.capture_ended_at < self.capture_started_at:
            raise ValueError("Capture end time cannot precede capture start time.")
        return self


class CaptureMetadataEnvelope(BaseModel):
    schema_version: Literal[1] = 1
    clock_id: str = Field(min_length=1, max_length=120)
    channels: list[CaptureChannelEnvelope] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def validate_channels(self):
        names = [channel.channel for channel in self.channels]
        if len(names) != len(set(names)):
            raise ValueError("Capture metadata cannot contain duplicate channel names.")
        if any(channel.clock_id != self.clock_id for channel in self.channels):
            raise ValueError("All capture channels must target this SceneRun clock.")
        return self


class PerformanceTakeCreate(BaseModel):
    title: str = Field(default="Take", min_length=1, max_length=160)
    cast_member_instance_id: uuid.UUID | None = None
    camera_snapshot: dict = Field(default_factory=dict)
    state_snapshot: dict = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def clean_take_title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Take title cannot be blank.")
        return value.strip()


class PerformanceTakeFinalize(BaseModel):
    duration_ms: int = Field(ge=0)


class PerformanceEventRead(BaseModel):
    id: uuid.UUID
    sequence_number: int
    timestamp_ms: int
    event_type: PerformanceEventType
    cast_member_instance_id: uuid.UUID | None = None
    authority_epoch: int | None = None
    payload: dict


class PerformanceTakeRead(BaseModel):
    id: uuid.UUID
    scene_run_id: uuid.UUID
    cast_member_instance_id: uuid.UUID | None
    take_number: int
    title: str
    status: str
    camera_snapshot: dict
    state_snapshot: dict = Field(default_factory=dict)
    capture_metadata: dict | None = None
    duration_ms: int | None
    created_by_user_id: uuid.UUID
    created_at: datetime
    finalized_at: datetime | None
    events: list[PerformanceEventRead] = Field(default_factory=list)


class CameraTrackKeyframe(BaseModel):
    timestamp_ms: int = Field(ge=0, strict=True)
    position: tuple[float, float, float]
    target: tuple[float, float, float]
    rotation_euler: tuple[float, float, float]
    fov_degrees: float
    focus_distance_m: float = Field(ge=0)
    focal_length_mm: float = Field(gt=0)

    @field_validator("position", "target", "rotation_euler", mode="before")
    @classmethod
    def validate_camera_vector(cls, value):
        if not isinstance(value, (list, tuple)) or len(value) != 3 or any(
            isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item)
            for item in value
        ):
            raise ValueError("Camera vectors must contain exactly three finite numeric coordinates.")
        return tuple(float(item) for item in value)

    @field_validator("fov_degrees", "focus_distance_m", "focal_length_mm", mode="before")
    @classmethod
    def validate_camera_optics(cls, value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("Camera optical values must be finite numbers.")
        return float(value)

    @model_validator(mode="after")
    def validate_optics(self):
        if not 0 < self.fov_degrees < 179:
            raise ValueError("Camera FOV must be between 0 and 179 degrees.")
        if self.focus_distance_m < 0 or self.focal_length_mm <= 0:
            raise ValueError("Focus distance cannot be negative and focal length must be positive.")
        return self


class CameraTrackSave(BaseModel):
    expected_revision: int = Field(ge=0, strict=True)
    keyframes: list[CameraTrackKeyframe] = Field(max_length=500)

    @field_validator("keyframes")
    @classmethod
    def validate_camera_track_order(cls, keyframes):
        timestamps = [frame.timestamp_ms for frame in keyframes]
        if timestamps != sorted(timestamps) or len(timestamps) != len(set(timestamps)):
            raise ValueError("Camera keyframe timestamps must be strictly increasing and unique.")
        return keyframes


class CameraTrackRead(BaseModel):
    take_id: uuid.UUID
    revision: int
    keyframes: list[CameraTrackKeyframe] = Field(default_factory=list)
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime | None = None


class SceneRunStatusUpdate(BaseModel):
    status: Literal["running", "paused", "completed", "aborted"]


class CastMemberControllerUpdate(BaseModel):
    controller_type: ControllerType
    controller_user_id: uuid.UUID | None = None
    control_mode: ControlMode
    reason: str = Field(default="controller_changed", max_length=500)


class PossessionLeaseCreate(BaseModel):
    duration_seconds: int = Field(default=30, ge=5, le=120)


class PossessionLeaseAction(BaseModel):
    lease_token: uuid.UUID


class PossessionLeaseRead(BaseModel):
    id: uuid.UUID
    scene_run_id: uuid.UUID
    cast_member_instance_id: uuid.UUID
    authority_epoch: int
    controller_type: str
    controller_user_id: uuid.UUID | None
    lease_token: uuid.UUID
    created_by_user_id: uuid.UUID
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


class PerformanceTakeSelect(BaseModel):
    selected: bool = True


class EditSequenceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    sequence_type: Literal["production", "final_cut"] = "production"
    scene_id: uuid.UUID | None = None
    target_duration_ms: int | None = Field(default=None, gt=0)

    @field_validator("name")
    @classmethod
    def clean_edit_sequence_name(cls, value: str) -> str:
        return value.strip()


class EditSequenceItemCreate(BaseModel):
    take_id: uuid.UUID | None = None
    ai_production_job_id: uuid.UUID | None = None
    production_video_asset_id: uuid.UUID | None = None
    scene_rendered_asset_id: uuid.UUID | None = None
    in_ms: int = Field(default=0, ge=0)
    out_ms: int = Field(gt=0)
    transition: Literal["cut", "fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright", "smoothleft", "smoothright", "circleopen", "circleclose", "fadeblack", "fadewhite", "pixelize"] = "cut"
    title_overlay: str = Field(default="", max_length=500)
    effects: dict = Field(default_factory=dict)
    audio_cue: str = Field(default="", max_length=5000)


class EditSequenceItemUpdate(BaseModel):
    in_ms: int | None = Field(default=None, ge=0)
    out_ms: int | None = Field(default=None, gt=0)
    transition: Literal["cut", "fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright", "smoothleft", "smoothright", "circleopen", "circleclose", "fadeblack", "fadewhite", "pixelize"] | None = None
    title_overlay: str | None = Field(default=None, max_length=500)
    effects: dict | None = None
    audio_cue: str | None = Field(default=None, max_length=5000)


class EditSequenceReorder(BaseModel):
    item_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class EditSequenceItemRead(BaseModel):
    id: uuid.UUID
    sequence_id: uuid.UUID
    take_id: uuid.UUID | None
    ai_production_job_id: uuid.UUID | None = None
    production_video_asset_id: uuid.UUID | None = None
    scene_rendered_asset_id: uuid.UUID | None = None
    scene_id: uuid.UUID | None
    item_order: int
    in_ms: int
    out_ms: int
    transition: str
    title_overlay: str
    effects: dict
    audio_cue: str
    created_at: datetime


class EditSequenceRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    sequence_type: Literal["production", "final_cut"] = "production"
    scene_id: uuid.UUID | None = None
    target_duration_ms: int | None = None
    status: str
    revision_number: int
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    items: list[EditSequenceItemRead] = Field(default_factory=list)


class SubtitleCueCreate(BaseModel):
    start_ms: int = Field(ge=0, le=28800000)
    end_ms: int = Field(gt=0, le=28800000)
    speaker: str = Field(default="", max_length=120)
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("speaker", "text")
    @classmethod
    def clean_subtitle_text(cls, value: str) -> str:
        return value.strip()


class SubtitleCueUpdate(BaseModel):
    start_ms: int | None = Field(default=None, ge=0, le=28800000)
    end_ms: int | None = Field(default=None, gt=0, le=28800000)
    speaker: str | None = Field(default=None, max_length=120)
    text: str | None = Field(default=None, min_length=1, max_length=2000)

    @field_validator("speaker", "text")
    @classmethod
    def clean_optional_subtitle_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class SubtitleCueRead(BaseModel):
    id: uuid.UUID
    sequence_id: uuid.UUID
    cue_order: int
    start_ms: int
    end_ms: int
    speaker: str
    text: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class EditExportRead(BaseModel):
    id: uuid.UUID
    sequence_id: uuid.UUID
    export_number: int
    sequence_revision: int
    manifest: dict
    created_by_user_id: uuid.UUID
    created_at: datetime


class SceneRenderManifestRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    scene_id: uuid.UUID
    sequence_id: uuid.UUID
    edit_export_id: uuid.UUID
    sequence_revision: int
    manifest_json: dict
    manifest_sha256: str
    duration_ms: int
    target_duration_ms: int | None
    created_by_user_id: uuid.UUID
    created_at: datetime



class ProductionPhaseActivate(BaseModel):
    reason: str = Field(default="Storyboard and casting approved for production.", max_length=1000)

    @field_validator("reason")
    @classmethod
    def clean_production_phase_reason(cls, value: str) -> str:
        return value.strip() or "Storyboard and casting approved for production."



AudioTrackRole = Literal["dialogue", "music", "effects", "ambience", "voiceover"]


class ProductionMediaAssetRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    duration_ms: int | None
    status: str
    download_url: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class AudioAutomationKeyframe(BaseModel):
    time_ms: int = Field(ge=0, le=28_800_000)
    gain: float = Field(ge=0, le=2)


class AudioDuckingSettings(BaseModel):
    enabled: bool = True
    source_track_id: uuid.UUID
    threshold_db: float = Field(default=-24.0, ge=-60, le=0)
    ratio: float = Field(default=4.0, ge=1, le=20)
    attack_ms: int = Field(default=20, ge=1, le=500)
    release_ms: int = Field(default=250, ge=10, le=5000)


class AudioTrackCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    role: AudioTrackRole = "effects"
    gain: float = Field(default=1.0, ge=0, le=2)
    pan: float = Field(default=0.0, ge=-1, le=1)
    gain_automation: list[AudioAutomationKeyframe] = Field(default_factory=list, max_length=200)
    ducking: AudioDuckingSettings | None = None


class AudioTrackUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    role: AudioTrackRole | None = None
    gain: float | None = Field(default=None, ge=0, le=2)
    pan: float | None = Field(default=None, ge=-1, le=1)
    muted: bool | None = None
    solo: bool | None = None
    gain_automation: list[AudioAutomationKeyframe] | None = Field(default=None, max_length=200)
    ducking: AudioDuckingSettings | None = None


class AudioClipCreate(BaseModel):
    media_asset_id: uuid.UUID
    source_in_ms: int = Field(default=0, ge=0)
    source_out_ms: int = Field(gt=0)
    timeline_start_ms: int = Field(default=0, ge=0)
    gain: float = Field(default=1.0, ge=0, le=2)
    fade_in_ms: int = Field(default=0, ge=0)
    fade_out_ms: int = Field(default=0, ge=0)


class AudioClipUpdate(BaseModel):
    source_in_ms: int | None = Field(default=None, ge=0)
    source_out_ms: int | None = Field(default=None, gt=0)
    timeline_start_ms: int | None = Field(default=None, ge=0)
    gain: float | None = Field(default=None, ge=0, le=2)
    fade_in_ms: int | None = Field(default=None, ge=0)
    fade_out_ms: int | None = Field(default=None, ge=0)


class AudioClipRead(BaseModel):
    id: uuid.UUID
    track_id: uuid.UUID
    media_asset_id: uuid.UUID
    asset_title: str
    original_filename: str
    content_type: str
    download_url: str
    asset_duration_ms: int | None
    clip_order: int
    source_in_ms: int
    source_out_ms: int
    timeline_start_ms: int
    gain: float
    fade_in_ms: int
    fade_out_ms: int
    created_at: datetime


class AudioTrackRead(BaseModel):
    id: uuid.UUID
    sequence_id: uuid.UUID
    name: str
    role: AudioTrackRole
    track_order: int
    gain: float
    pan: float
    muted: bool
    solo: bool
    gain_automation: list[AudioAutomationKeyframe] = Field(default_factory=list)
    ducking: AudioDuckingSettings | None = None
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    clips: list[AudioClipRead] = Field(default_factory=list)



class AudioRenderJobRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    sequence_id: uuid.UUID
    sequence_revision: int
    status: Literal["queued", "running", "completed", "failed"]
    output_content_type: str | None
    output_size_bytes: int | None
    output_sha256: str | None
    duration_ms: int | None
    error_message: str
    download_url: str | None
    created_by_user_id: uuid.UUID
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class TitleCardCreate(BaseModel):
    start_ms: int = Field(ge=0, le=28800000)
    end_ms: int = Field(gt=0, le=28800000)
    kind: Literal["opening", "intertitle", "closing"] = "intertitle"
    title: str = Field(min_length=1, max_length=240)
    subtitle: str = Field(default="", max_length=500)
    style: Literal["cinematic", "minimal", "credits"] = "cinematic"
    background_color: str = Field(default="#08090d", pattern=r"^#[0-9a-fA-F]{6}$")
    text_color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    subtitle_color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    font_family: Literal["sans", "serif", "mono"] = "sans"
    font_weight: Literal["normal", "bold"] = "normal"
    title_font_size: int = Field(default=64, ge=18, le=180)
    subtitle_font_size: int = Field(default=30, ge=12, le=100)
    alignment: Literal["left", "center", "right"] = "center"
    vertical_position: Literal["top", "center", "bottom"] = "center"

    @field_validator("title", "subtitle")
    @classmethod
    def clean_title_card_text(cls, value: str) -> str:
        return value.strip()


class TitleCardUpdate(BaseModel):
    start_ms: int | None = Field(default=None, ge=0, le=28800000)
    end_ms: int | None = Field(default=None, gt=0, le=28800000)
    kind: Literal["opening", "intertitle", "closing"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=240)
    subtitle: str | None = Field(default=None, max_length=500)
    style: Literal["cinematic", "minimal", "credits"] | None = None
    background_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    text_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    subtitle_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    font_family: Literal["sans", "serif", "mono"] | None = None
    font_weight: Literal["normal", "bold"] | None = None
    title_font_size: int | None = Field(default=None, ge=18, le=180)
    subtitle_font_size: int | None = Field(default=None, ge=12, le=100)
    alignment: Literal["left", "center", "right"] | None = None
    vertical_position: Literal["top", "center", "bottom"] | None = None

    @field_validator("title", "subtitle")
    @classmethod
    def clean_optional_title_card_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class TitleCardRead(BaseModel):
    id: uuid.UUID
    sequence_id: uuid.UUID
    start_ms: int
    end_ms: int
    kind: str
    title: str
    subtitle: str
    style: str
    background_color: str
    text_color: str
    subtitle_color: str
    font_family: str
    font_weight: str
    title_font_size: int
    subtitle_font_size: int
    alignment: str
    vertical_position: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class FinalCutRenderCreate(BaseModel):
    resolution: Literal["720p", "1080p", "1440p", "4k"] = "1080p"
    frame_rate: Literal[24, 25, 30, 48, 50, 60] = 24
    subtitle_font_size: int = Field(default=36, ge=18, le=72)
    subtitle_position: Literal["bottom", "middle", "top"] = "bottom"
    subtitle_box_opacity: float = Field(default=0.72, ge=0, le=1)
    subtitle_text_color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    subtitle_font_family: Literal["sans", "serif", "mono"] = "sans"
    subtitle_font_weight: Literal["normal", "bold"] = "normal"
    subtitle_alignment: Literal["left", "center", "right"] = "center"
    subtitle_outline_width: int = Field(default=2, ge=0, le=8)
    delivery_profile: Literal["web_streaming", "broadcast", "archive", "social"] = "web_streaming"


class VideoRenderJobRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    sequence_id: uuid.UUID
    sequence_revision: int
    status: Literal["queued", "running", "completed", "failed"]
    render_source: Literal["webm_upload", "headless_animatic", "headless_3d", "final_cut"]
    input_size_bytes: int | None
    output_size_bytes: int | None
    output_sha256: str | None
    duration_ms: int | None
    width: int | None
    height: int | None
    error_message: str
    download_url: str | None
    preview_url: str | None = None
    created_by_user_id: uuid.UUID
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class ProductionVideoAssetRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    sequence_id: uuid.UUID
    render_job_id: uuid.UUID
    sequence_revision: int
    title: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    duration_ms: int
    width: int
    height: int
    status: str
    download_url: str
    created_by_user_id: uuid.UUID
    created_at: datetime


class ProductionAssetUpload(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=10000)
    asset_kind: Literal["character", "location", "prop"]
    target_id: uuid.UUID | None = None

    @field_validator("name", "description")
    @classmethod
    def clean_asset_text(cls, value: str) -> str:
        return value.strip()


class ProductionAssetRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    asset_kind: Literal["character", "location", "prop"]
    name: str
    description: str
    original_filename: str
    file_format: Literal["glb", "gltf"]
    content_type: str
    size_bytes: int
    sha256: str
    version: int
    gltf_version: str
    metadata_json: dict
    status: Literal["active", "archived"]
    download_url: str
    created_by_user_id: uuid.UUID
    created_at: datetime


class ProductionAssetTransformUpdate(BaseModel):
    position: list[float] | None = Field(default=None, min_length=3, max_length=3)
    rotation: list[float] | None = Field(default=None, min_length=3, max_length=3)
    scale: list[float] | None = Field(default=None, min_length=3, max_length=3)


class ProductionAssetBindingRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    asset_id: uuid.UUID
    target_type: Literal["character", "location"]
    target_id: uuid.UUID
    updated_by_user_id: uuid.UUID
    updated_at: datetime
    transform_json: dict
    asset: ProductionAssetRead




HumanoidJoint = Literal[
    "pelvis", "spine", "chest", "neck", "head",
    "left_shoulder", "left_elbow", "left_wrist", "left_hand",
    "right_shoulder", "right_elbow", "right_wrist", "right_hand",
    "left_hip", "left_knee", "left_ankle", "left_foot",
    "right_hip", "right_knee", "right_ankle", "right_foot",
]


class HumanoidRigBoneBinding(BaseModel):
    bone: str = Field(min_length=1, max_length=200)
    start: HumanoidJoint
    end: HumanoidJoint

    @field_validator("bone")
    @classmethod
    def clean_bone_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Bone name cannot be blank.")
        return cleaned


class HumanoidRigProfileData(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=120)
    bindings: list[HumanoidRigBoneBinding] = Field(default_factory=list, max_length=32)
    target_height_m: float | None = Field(default=None, gt=0.05, le=20, alias="targetHeightM")
    fit_canonical_height: bool | None = Field(default=None, alias="fitCanonicalHeight")

    model_config = ConfigDict(populate_by_name=True)

    @model_validator(mode="after")
    def validate_bindings(self):
        segment_pairs = [(item.start, item.end) for item in self.bindings]
        if len(segment_pairs) != len(set(segment_pairs)):
            raise ValueError("A canonical segment can only be mapped once.")
        bone_names = [item.bone for item in self.bindings]
        if len(bone_names) != len(set(bone_names)):
            raise ValueError("A rig bone can only be assigned to one canonical segment.")
        allowed_pairs = {
            ("pelvis", "spine"), ("spine", "chest"), ("chest", "neck"), ("neck", "head"),
            ("chest", "left_shoulder"), ("chest", "right_shoulder"),
            ("left_shoulder", "left_elbow"), ("left_elbow", "left_wrist"),
            ("right_shoulder", "right_elbow"), ("right_elbow", "right_wrist"),
            ("left_hip", "left_knee"), ("left_knee", "left_ankle"),
            ("right_hip", "right_knee"), ("right_knee", "right_ankle"),
        }
        if any(pair not in allowed_pairs for pair in segment_pairs):
            raise ValueError("Rig profile contains an unsupported canonical segment mapping.")
        return self


class HumanoidRigProfileSave(BaseModel):
    profile: HumanoidRigProfileData
    expected_revision: int = Field(ge=0)
    rig_signature: str | None = Field(default=None, max_length=128)


class HumanoidRigProfileRead(BaseModel):
    asset_id: uuid.UUID
    asset_version: int
    revision: int
    rig_signature: str | None
    profile: HumanoidRigProfileData
    updated_by_user_id: uuid.UUID
    updated_at: datetime


class PublishedReleaseCreate(BaseModel):
    video_asset_id: uuid.UUID
    storyboard_id: uuid.UUID
    trailer_video_asset_id: uuid.UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=240)
    synopsis: str | None = Field(default=None, max_length=20000)

    @field_validator("title", "synopsis")
    @classmethod
    def clean_release_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class PublishedReleaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    release_number: int
    slug: str
    title: str
    synopsis: str
    visibility: Literal["private", "unlisted", "public"]
    storyboard_id: uuid.UUID
    narrative_version_id: uuid.UUID
    video_asset_id: uuid.UUID
    manifest_json: dict
    published_by_user_id: uuid.UUID
    published_at: datetime


class ProjectCreditConsentCreate(BaseModel):
    category: Literal["contributor", "cast", "production"]
    role_label: str = Field(min_length=1, max_length=100)
    public_name: str = Field(min_length=1, max_length=160)
    actor_id: uuid.UUID | None = None

    @field_validator("role_label", "public_name")
    @classmethod
    def clean_credit_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Credit name and role label cannot be blank.")
        return cleaned


class ProjectCreditConsentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    category: Literal["contributor", "cast", "production"]
    role_label: str
    public_name: str
    actor_id: uuid.UUID | None
    consented_at: datetime
    revoked_at: datetime | None


class ReleaseRatingUpsert(BaseModel):
    score: int = Field(ge=1, le=10)


class ReleaseReviewUpsert(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    contains_spoilers: bool = False

    @field_validator("body")
    @classmethod
    def clean_review_body(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Review text cannot be blank.")
        return cleaned


class ReleaseReviewReportCreate(BaseModel):
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_report_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Please provide a short reason for the report.")
        return cleaned


class FacialPerformanceTakeCreate(BaseModel):
    scene_run_id: uuid.UUID
    cast_member_instance_id: uuid.UUID
    title: str = Field(default="Facial take", min_length=1, max_length=160)
    capture_source: Literal["mediapipe_face_landmarker_webcam"] = "mediapipe_face_landmarker_webcam"
    channel_schema: Literal["arkit_52"] = "arkit_52"
    neutral_calibrated: bool = False
    performer_consent_confirmed: bool
    performer_name_snapshot: str | None = Field(default=None, max_length=160)


class FacialPerformanceSample(BaseModel):
    timestamp_ms: int = Field(ge=0)
    channels: dict[str, float]

    @field_validator("channels")
    @classmethod
    def validate_channels(cls, value: dict[str, float]) -> dict[str, float]:
        allowed = {
            "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
            "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft", "eyeBlinkRight",
            "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft",
            "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft", "eyeSquintRight",
            "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen", "jawRight", "mouthClose",
            "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft", "mouthFrownRight", "mouthFunnel",
            "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight", "mouthPressLeft", "mouthPressRight",
            "mouthPucker", "mouthRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower",
            "mouthShrugUpper", "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
            "mouthUpperUpLeft", "mouthUpperUpRight", "noseSneerLeft", "noseSneerRight", "tongueOut",
        }
        if not value or set(value) - allowed:
            raise ValueError("Facial samples must contain canonical ARKit 52 channels only.")
        if any(not math.isfinite(v) or v < 0 or v > 1 for v in value.values()):
            raise ValueError("Facial channel values must be finite and between 0 and 1.")
        return value


class FacialPerformanceChunkCreate(BaseModel):
    chunk_index: int = Field(ge=0)
    samples: list[FacialPerformanceSample] = Field(min_length=1, max_length=120)

    @field_validator("samples")
    @classmethod
    def validate_timestamps(cls, samples: list[FacialPerformanceSample]) -> list[FacialPerformanceSample]:
        previous = -1
        for sample in samples:
            if sample.timestamp_ms < previous:
                raise ValueError("Facial sample timestamps must be monotonic.")
            previous = sample.timestamp_ms
        return samples


class FacialPerformanceFinalize(BaseModel):
    duration_ms: int = Field(ge=0)
    sample_count: int = Field(gt=0)


class FacialRigProfileSave(BaseModel):
    profile: dict
    expected_revision: int = Field(ge=0)
    rig_signature: str | None = Field(default=None, max_length=128)

    @field_validator("profile")
    @classmethod
    def validate_profile(cls, value: dict) -> dict:
        if value.get("schema") != "storyforge.facial-rig-profile" or value.get("version") != 1:
            raise ValueError("Unsupported facial rig profile schema.")
        mappings = value.get("mappings")
        scales = value.get("scales", {})
        if not isinstance(mappings, dict) or not isinstance(scales, dict):
            raise ValueError("Facial rig profile mappings and scales must be objects.")
        allowed = {
            "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
            "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft", "eyeBlinkRight",
            "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft",
            "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft", "eyeSquintRight",
            "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen", "jawRight", "mouthClose",
            "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft", "mouthFrownRight", "mouthFunnel",
            "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight", "mouthPressLeft", "mouthPressRight",
            "mouthPucker", "mouthRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower",
            "mouthShrugUpper", "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
            "mouthUpperUpLeft", "mouthUpperUpRight", "noseSneerLeft", "noseSneerRight", "tongueOut",
        }
        if set(mappings) - allowed or set(scales) - allowed:
            raise ValueError("Facial rig profile contains an unknown canonical channel.")
        if any(v is not None and (not isinstance(v, str) or len(v) > 200) for v in mappings.values()):
            raise ValueError("Morph target mappings must be target names or null.")
        if any(not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 or v > 2 for v in scales.values()):
            raise ValueError("Facial rig scales must be finite and between 0 and 2.")
        if len(set(v for v in mappings.values() if v)) != len([v for v in mappings.values() if v]):
            raise ValueError("A morph target can only be assigned to one facial channel.")
        return value


class FacialRigProfileRead(BaseModel):
    asset_id: uuid.UUID
    asset_version: int
    revision: int
    rig_signature: str | None
    profile: dict
    updated_by_user_id: uuid.UUID
    updated_at: datetime


class FacialPerformanceTakeRead(BaseModel):
    id: uuid.UUID
    scene_run_id: uuid.UUID
    cast_member_instance_id: uuid.UUID
    title: str
    status: str
    duration_ms: int | None
    sample_count: int
    metadata_json: dict
    created_by_user_id: uuid.UUID
    created_at: datetime
    finalized_at: datetime | None


class FacialPerformanceChunkRead(BaseModel):
    id: uuid.UUID
    chunk_index: int
    sample_count: int
    start_timestamp_ms: int
    end_timestamp_ms: int
    size_bytes: int
    sha256: str
    created_at: datetime
    download_url: str



CharacterReferenceRole = Literal[
    "identity_portrait", "turnaround", "expression", "wardrobe",
    "movement", "approved_render", "previous_shot", "voice_sample", "other",
]


class CharacterVisualProfileReferenceInput(BaseModel):
    asset_id: uuid.UUID
    usage_role: CharacterReferenceRole
    order_index: int = Field(default=0, ge=0, le=1000)
    notes: str = Field(default="", max_length=10000)


class CharacterVisualProfileCreate(BaseModel):
    expected_revision: int = Field(ge=0)
    appearance_json: dict = Field(default_factory=dict)
    wardrobe_json: dict = Field(default_factory=dict)
    voice_json: dict = Field(default_factory=dict)
    performance_json: dict = Field(default_factory=dict)
    prompt_guidance: str = Field(default="", max_length=10000)
    references: list[CharacterVisualProfileReferenceInput] = Field(default_factory=list, max_length=100)

    @field_validator("prompt_guidance")
    @classmethod
    def clean_character_prompt_guidance(cls, value: str) -> str:
        return value.strip()


class CharacterReferenceAssetRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    character_id: uuid.UUID
    label: str
    reference_role: CharacterReferenceRole
    media_type: Literal["image", "video", "audio"]
    original_filename: str
    file_format: str
    content_type: str
    size_bytes: int
    sha256: str
    version: int
    metadata_json: dict
    status: Literal["active", "archived"]
    download_url: str
    created_by_user_id: uuid.UUID
    created_at: datetime


class CharacterVisualProfileReferenceRead(BaseModel):
    asset: CharacterReferenceAssetRead
    usage_role: CharacterReferenceRole
    order_index: int
    notes: str


class CharacterVisualProfileRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    character_id: uuid.UUID
    revision: int
    appearance_json: dict
    wardrobe_json: dict
    voice_json: dict
    performance_json: dict
    prompt_guidance: str
    references: list[CharacterVisualProfileReferenceRead] = Field(default_factory=list)
    created_by_user_id: uuid.UUID
    created_at: datetime


class AIProductionShotCreate(BaseModel):
    shot_key: str = Field(min_length=1, max_length=100)
    shot_order: int = Field(ge=1, le=9999)
    title: str = Field(min_length=1, max_length=200)
    duration_ms: int = Field(gt=0, le=600000)
    shot_intent: str = Field(default="", max_length=10000)
    prompt: str = Field(default="", max_length=20000)
    camera_spec: dict = Field(default_factory=dict)
    generation_constraints: dict = Field(default_factory=dict)
    performance_composition_revision_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    continuity_reference_asset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    production_asset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    previs_video_asset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    audio_reference_asset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)

    @field_validator("shot_key", "title")
    @classmethod
    def clean_shot_labels(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Shot key and title cannot be blank.")
        return cleaned

    @field_validator("shot_key")
    @classmethod
    def validate_shot_key(cls, value: str) -> str:
        import re
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", value):
            raise ValueError("Shot key may contain letters, numbers, dots, underscores and hyphens.")
        return value


class AIProductionShotPackageRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    scene_run_id: uuid.UUID
    shot_key: str
    shot_order: int
    revision: int
    title: str
    duration_ms: int
    status: Literal["prepared", "queued", "processing", "generated", "approved", "rejected"]
    manifest_json: dict
    manifest_sha256: str
    created_by_user_id: uuid.UUID
    created_at: datetime


class ShowcaseProfileUpdate(BaseModel):
    visibility: Literal["private", "unlisted", "public"] = "private"
    tagline: str = Field(default="", max_length=300)
    synopsis: str = Field(default="", max_length=20000)
    selected_trailer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=8)
    screenshots: list[dict] = Field(default_factory=list, max_length=20)
    hero_screenshot_index: int | None = Field(default=None, ge=0, le=19)

    @field_validator("tagline", "synopsis")
    @classmethod
    def clean_showcase_text(cls, value: str) -> str:
        return value.strip()


class ShowcaseRatingUpsert(BaseModel):
    subject_type: Literal["idea", "trailer"] = "idea"
    trailer_asset_id: uuid.UUID | None = None
    score: int = Field(ge=1, le=10)


class ShowcaseReviewReportCreate(BaseModel):
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_showcase_report_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Please provide a short reason for the report.")
        return cleaned


class ShowcaseReviewModerationUpdate(BaseModel):
    status: Literal["visible", "hidden"]
    reason: str = Field(default="", max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_moderation_reason(cls, value: str) -> str:
        return value.strip()


class ShowcaseReviewUpsert(BaseModel):
    subject_type: Literal["idea", "trailer"] = "idea"
    trailer_asset_id: uuid.UUID | None = None
    body: str = Field(min_length=1, max_length=10000)

    @field_validator("body")
    @classmethod
    def clean_showcase_review(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Review text cannot be blank.")
        return cleaned
