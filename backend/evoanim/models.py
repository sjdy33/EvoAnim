from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]
Coord = Annotated[float, Field(ge=-8192, le=8192)]
Degrees = Annotated[float, Field(ge=-36000, le=36000)]
ScaleValue = Annotated[float, Field(ge=0.05, le=5)]
Point = Annotated[list[Coord], Field(min_length=2, max_length=2)]
Offset = Annotated[list[Annotated[float, Field(ge=-256, le=256)]], Field(min_length=2, max_length=2)]
Frame = Annotated[int, Field(ge=0, le=1439)]
EndFrame = Annotated[int, Field(ge=1, le=1439)]
Period = Annotated[int, Field(ge=2, le=1440)]
Phase = Annotated[float, Field(ge=-360, le=360)]
Side = Literal["near", "far"]
Ease = Literal["linear", "smooth"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Canvas(StrictModel):
    width: int = Field(ge=320, le=1920, multiple_of=2)
    height: int = Field(ge=240, le=1080, multiple_of=2)
    fps: int = Field(ge=12, le=60)
    duration_frames: Period
    background: Literal["promenade"] | Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class Transform(StrictModel):
    x: Coord = 0
    y: Coord = 0
    rotation: Degrees = 0
    scale: ScaleValue = 1


class Camera(StrictModel):
    x: float = Field(default=0, ge=-1920, le=1920)
    y: float = Field(default=0, ge=-1080, le=1080)
    zoom: float = Field(default=1, ge=0.5, le=2)


class Entity(StrictModel):
    id: Id
    asset_ref: Literal["pelican.side.v1", "bicycle.side.v1"]
    transform: Transform
    z_index: int = Field(ge=-32, le=32)


class Target(StrictModel):
    entity: Id
    part: Id = Field(default=None)  # type: ignore[assignment]


class Anchor(StrictModel):
    entity: Id
    anchor: Id


class Attach(StrictModel):
    type: Literal["attach"]
    source: Anchor
    destination: Anchor
    offset: Offset = Field(default_factory=lambda: [0.0, 0.0])


class Pin(StrictModel):
    type: Literal["pin"]
    source: Anchor
    point: Point


class TwoBoneIK(StrictModel):
    type: Literal["two_bone_ik"]
    rider: Id
    side: Side
    destination: Anchor
    bend: Literal[1, -1] = 1


class PedalIK(StrictModel):
    type: Literal["pedal_ik"]
    rider: Id
    bicycle: Id
    bend: Literal[1, -1] = 1


Constraint = Annotated[Attach | Pin | TwoBoneIK | PedalIK, Field(discriminator="type")]


class Timed(StrictModel):
    target: Target
    start: Frame
    end: EndFrame

    @model_validator(mode="after")
    def chronological(self):
        if self.end <= self.start:
            raise ValueError("Motion end must be greater than start")
        return self


class Eased(Timed):
    ease: Ease = "linear"


class Translate(Eased):
    type: Literal["translate"]
    from_: Point = Field(alias="from")
    to: Point


class Rotate(Eased):
    type: Literal["rotate"]
    from_: Degrees = Field(alias="from")
    to: Degrees


class Scale(Eased):
    type: Literal["scale"]
    from_: ScaleValue = Field(alias="from")
    to: ScaleValue


class Oscillate(Timed):
    type: Literal["oscillate"]
    channel: Literal["x", "y", "rotation"]
    amplitude: float = Field(ge=0, le=16)
    period: Period
    phase: Phase = 0


class ScalarKey(StrictModel):
    frame: Frame
    value: Coord


class AngleKey(StrictModel):
    frame: Frame
    value: Degrees


class Keyframe(Eased):
    type: Literal["keyframe"]
    channel: Literal["x", "y", "rotation", "scale"]
    keys: list[ScalarKey] = Field(min_length=2, max_length=32)


class FollowPath(Eased):
    type: Literal["follow_path"]
    points: list[Point] = Field(min_length=2, max_length=32)


class RollWithTranslation(Timed):
    type: Literal["roll_with_translation"]
    radius: float = Field(ge=1, le=300)
    initial: Degrees = 0


class PoseCycle(Timed):
    type: Literal["pose_cycle"]
    period: Period
    keys: list[AngleKey] = Field(min_length=2, max_length=32)


class PedalCycle(Timed):
    type: Literal["pedal_cycle"]
    period: Period
    phase: Phase = 0


Motion = Annotated[
    Translate | Rotate | Scale | Oscillate | Keyframe | FollowPath | RollWithTranslation | PoseCycle | PedalCycle,
    Field(discriminator="type"),
]


class Scene(StrictModel):
    version: Literal["evoanim.scene.v1"]
    canvas: Canvas
    entities: list[Entity] = Field(min_length=1, max_length=12)
    constraints: list[Constraint] = Field(max_length=24)
    motions: list[Motion] = Field(max_length=80)
    camera: Camera

    def dsl(self):
        return self.model_dump(mode="json", by_alias=True, exclude_unset=True)
