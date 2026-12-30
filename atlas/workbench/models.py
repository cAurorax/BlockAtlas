"""HTTP input schemas shared by the library, workbench, web assistant and game client."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from atlas.gateway.device import DeviceSnapshot

SLUG = r"^[a-zA-Z0-9_-]{1,80}$"
Slug = Annotated[str, StringConstraints(pattern=SLUG)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120, min_length=1)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Resource(Input):
    kind: Literal["mod", "shader"]
    slug: Slug
    title: Label
    description: str = Field(default="", max_length=800)
    version: str = Field(default="", max_length=120)


class ModResource(Resource):
    kind: Literal["mod"]
    quote: str = Field(default="", max_length=3000)
    body: str = Field(default="", max_length=120000)


class ShaderResource(Resource):
    kind: Literal["shader"]


class Text(Input):
    kind: Literal["post", "draft", "excerpt"]
    title: str = Field(default="", max_length=80)
    text: str = Field(max_length=3000)
    tags: list[Label] = Field(default_factory=list, max_length=5)


class SelectedText(Input):
    """A read-only quotation from any player page, separate from editor selections."""

    kind: Literal["text"]
    text: str = Field(min_length=1, max_length=3000, repr=False)


class Frame(Input):
    kind: Literal["frame", "image"]
    image: str = Field(min_length=16, max_length=2_500_000, repr=False)
    text: str = Field(default="", max_length=3000, repr=False)
    second: float = Field(default=0, ge=0, le=86400)
    cropped: bool = False
    # Accepted from older clients only. The saved model capability is authoritative.
    use_vision: bool = False


class LaunchLog(Input):
    kind: Literal["log"]
    token: str = Field(pattern=r"^[a-f0-9]{48}$", repr=False)


class Page(Input):
    name: str = Field(max_length=24)
    visible: list[Label] = Field(default_factory=list, max_length=12)
    count: int | None = Field(default=None, ge=0, le=1_000_000)
    running: bool | None = None
    memory_mb: int | None = Field(default=None, ge=0, le=1048576)


RegistryId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_.-]+:[a-z0-9_./-]+$", max_length=256)]


class GameState(Input):
    time_of_day: int = Field(ge=0, le=2**63 - 1)
    fixed_time: bool
    health: float = Field(ge=0, le=1_000_000)
    max_health: float = Field(gt=0, le=1_000_000)
    food: int = Field(ge=0, le=20)
    armor: int = Field(ge=0, le=1_000_000)
    level: int = Field(ge=0, le=2**31 - 1)
    dimension: RegistryId
    biome: RegistryId | None = None
    main_hand: RegistryId

    def for_model(self):
        data = self.model_dump(exclude={"time_of_day"})
        day, ticks = divmod(self.time_of_day, 24000)
        data["world_day"] = day + 1
        if not self.fixed_time:
            minutes = (360 + ticks * 60 // 1000) % 1440
            data.update(clock=f"{minutes // 60:02d}:{minutes % 60:02d}", day_ticks=ticks)
        return data


class Context(Input):
    game_state: GameState | None = Field(default=None, exclude=True, repr=False)
    device: DeviceSnapshot | None = Field(default=None, repr=False, exclude=True)
    page: Page
    reference: ModResource | ShaderResource | Text | SelectedText | Frame | LaunchLog | None = Field(
        default=None, discriminator="kind"
    )
    online: bool = True
    next_batch: Literal["mod", "shader"] | None = None
    wiki: bool = False

    @property
    def quotes_text(self) -> bool:
        ref = self.reference
        return isinstance(ref, SelectedText) or (isinstance(ref, Frame) and bool(ref.text))


class Import(BaseModel):
    link: str = Field(min_length=1, max_length=250)


class QuickAdd(BaseModel):
    preview_changes: bool = False
    slug: str = Field(min_length=1, max_length=250)


class Action(BaseModel):
    op: Literal[
        "add",
        "remove",
        "lock",
        "unlock",
        "undo",
        "chat",
        "recommend",
        "choose",
        "preview_add",
    ]
    context: Context | None = None
    thread_id: str | None = None
    request_id: str | None = Field(default=None, min_length=1, max_length=80)
    value: str = Field(default="", max_length=400)
